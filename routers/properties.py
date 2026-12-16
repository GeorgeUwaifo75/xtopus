from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from typing import Optional
from datetime import datetime, timedelta
import logging
import uuid
import os
import requests

router = APIRouter()
logger = logging.getLogger(__name__)

from database import db
from security import security
from notify import send_emailjs_notification, create_notification
from access import is_property_staff, find_property, can_manage_property
from database import new_id


def visible_messages(messages: list, property_item: dict, current_user: dict, users: list) -> list:
    """Property staff see every conversation about the property; anyone else
    sees only messages they sent or received (other prospects' enquiries
    used to be visible to every logged-in user)."""
    if is_property_staff(current_user, property_item, users):
        return messages
    uid = current_user.get("user_id")
    return [m for m in messages if uid in (m.get("sender_id"), m.get("receiver_id"))]


def mark_read_for(messages: list, user_id: str) -> bool:
    changed = False
    for m in messages:
        if m.get("receiver_id") == user_id and not m.get("read", False):
            m["read"] = True
            changed = True
    return changed



# ============================================
# CONVERSATIONS
# A conversation is one enquirer (the "thread user") talking to the staff of
# one property. Chat notifications carry property_id + thread_user so the
# app can open the right conversation from a notification, and so a reply
# marks that conversation's notifications as treated.
# ============================================
CHAT_NOTIFICATION = "property_message"


def thread_user_of(message: dict, property_item: dict, users: list) -> Optional[str]:
    """The enquirer a message belongs to (older messages have no thread_user)."""
    if message.get("thread_user"):
        return message["thread_user"]
    sender = next((u for u in users if u.get("user_id") == message.get("sender_id")), None)
    if sender and is_property_staff(sender, property_item, users):
        return message.get("receiver_id")
    return message.get("sender_id")


def thread_messages(messages: list, property_item: dict, users: list, thread_user: str) -> list:
    pid = property_item.get("_id") or property_item.get("id")
    return [m for m in messages if m.get("property_id") in (pid, property_item.get("id"))
            and thread_user_of(m, property_item, users) == thread_user]


def _note_thread(n: dict):
    rd = n.get("related_data") or {}
    return rd.get("property_id"), rd.get("thread_user") or rd.get("sender")


def mark_thread_treated(data: dict, property_id: str, thread_user: str, staff_side: bool) -> int:
    """A reply was sent in this conversation: its notifications on the
    replying side are dealt with. Staff side = everyone but the enquirer."""
    now = datetime.now().isoformat()
    changed = 0
    for n in data.get("notifications", []):
        if n.get("type") != CHAT_NOTIFICATION or n.get("treated"):
            continue
        rd = n.get("related_data") or {}
        if rd.get("property_id") != property_id:
            continue
        if staff_side:
            if n.get("user_id") == thread_user or _note_thread(n)[1] != thread_user:
                continue
        elif n.get("user_id") != thread_user:
            continue
        n.update({"treated": True, "treated_at": now, "read": True})
        changed += 1
    return changed


def get_current_user(request: Request):
    """Get current user from session token"""
    token = request.cookies.get("session_token")
    if not token:
        return None
    user_data = security.get_current_user(token)
    if not user_data:
        return None
    return user_data


# ============================================
# GET AVAILABLE PROPERTIES WITH AGENT INFO
# ============================================
@router.get("/get_available")
async def get_available_properties(request: Request):
    """Get all available properties with agent info"""
    try:
        all_properties = db.get_collection("properties")
        available_properties = []
        
        # Get all users for agent info lookup
        users = db.get_collection("users")
        user_map = {}
        for u in users:
            user_id = u.get("user_id")
            if user_id:
                user_map[user_id] = {
                    "name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or user_id,
                    "phone": u.get("phone", "Not provided"),
                    "email": u.get("email", "Not provided"),
                    "user_category": u.get("user_category", "User")
                }
        
        for p in all_properties:
            if p.get("available", True):
                # Add agent info
                created_by = p.get("created_by")
                agent_info = user_map.get(created_by, {
                    "name": "Property Manager",
                    "phone": "Not provided",
                    "email": "Not provided",
                    "user_category": "Administrator"
                })
                p["agent_name"] = agent_info["name"]
                p["agent_phone"] = agent_info["phone"]
                p["agent_email"] = agent_info["email"]
                p["agent_category"] = agent_info["user_category"]
                available_properties.append(p)
        
        # Sort by created_at (newest first)
        available_properties.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        return JSONResponse({
            "success": True,
            "properties": available_properties,
            "count": len(available_properties)
        })
        
    except Exception as e:
        logger.error(f"Error getting available properties: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# GET PROPERTY DETAILS WITH AGENT AND ESCALATION INFO
# ============================================
@router.get("/get_property_details/{property_id}")
async def get_property_details(request: Request, property_id: str):
    """Get detailed information about a property including agent info and escalation contacts"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        properties = db.get_collection("properties")
        property_item = None
        for p in properties:
            if p.get("_id") == property_id or p.get("id") == property_id:
                property_item = p
                break
        
        if not property_item:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Property not found"}
            )
        
        # Get all users
        users = db.get_collection("users")
        user_map = {}
        for u in users:
            user_id = u.get("user_id")
            if user_id:
                user_map[user_id] = {
                    "name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or user_id,
                    "phone": u.get("phone", "Not provided"),
                    "email": u.get("email", "Not provided"),
                    "user_category": u.get("user_category", "User"),
                    "user_id": user_id
                }
        
        # Get the creator (agent/admin) of the property
        created_by = property_item.get("created_by")
        agent_info = user_map.get(created_by, {
            "name": "Property Manager",
            "phone": "Not provided",
            "email": "Not provided",
            "user_category": "Administrator",
            "user_id": created_by
        })
        
        # Build escalation chain
        escalation_contacts = []
        
        # 1st level: Agent (if the creator is an Agent)
        if agent_info.get("user_category") == "Agent":
            escalation_contacts.append({
                "level": 1,
                "role": "Agent",
                "name": agent_info["name"],
                "phone": agent_info["phone"],
                "email": agent_info["email"],
                "user_id": agent_info["user_id"],
                "response_time": "Expected within 3 hours"
            })
            
            # Find the Admin/Sub-Admin who created this agent
            for u in users:
                if u.get("user_id") == created_by:
                    # Check if agent was created by someone
                    created_by_admin = u.get("created_by")
                    if created_by_admin:
                        admin_info = user_map.get(created_by_admin, {})
                        if admin_info:
                            admin_role = admin_info.get("user_category", "Administrator")
                            escalation_contacts.append({
                                "level": 2,
                                "role": admin_role if admin_role in ["Administrator", "Sub-Administrator"] else "Administrator",
                                "name": admin_info.get("name", "Administrator"),
                                "phone": admin_info.get("phone", "Not provided"),
                                "email": admin_info.get("email", "Not provided"),
                                "user_id": admin_info.get("user_id"),
                                "response_time": "Escalated if no response in 3 hours"
                            })
        else:
            # Creator is Admin or Sub-Admin directly
            escalation_contacts.append({
                "level": 1,
                "role": agent_info.get("user_category", "Administrator"),
                "name": agent_info["name"],
                "phone": agent_info["phone"],
                "email": agent_info["email"],
                "user_id": agent_info["user_id"],
                "response_time": "Expected within 3 hours"
            })
        
        # If no escalation contacts found, add a generic admin contact
        if not escalation_contacts:
            # Find any Super Admin
            for u in users:
                if u.get("user_category") == "Super Administrator":
                    escalation_contacts.append({
                        "level": 1,
                        "role": "Super Administrator",
                        "name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id"),
                        "phone": u.get("phone", "Not provided"),
                        "email": u.get("email", "Not provided"),
                        "user_id": u.get("user_id"),
                        "response_time": "Expected within 3 hours"
                    })
                    break
        
        # Get chat messages for this property (only the ones this user may see)
        chat_data = db.get_data()
        chat_messages = chat_data.get("chat_messages", [])
        property_chats = visible_messages(
            [m for m in chat_messages if m.get("property_id") == property_id],
            property_item, current_user, users)
        
        # Mark messages as read for current user if they are receiver
        if mark_read_for(property_chats, current_user.get("user_id")):
            db.update_data(chat_data)
        
        # Get the last 50 messages for display
        recent_chats = property_chats[-50:] if len(property_chats) > 50 else property_chats
        
        return JSONResponse({
            "success": True,
            "property": property_item,
            "agent": agent_info,
            "escalation_contacts": escalation_contacts,
            "chat_messages": recent_chats,
            "chat_count": len(property_chats)
        })
        
    except Exception as e:
        logger.error(f"Error getting property details: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# SEND PROPERTY MESSAGE WITH ESCALATION
# ============================================
@router.post("/send_property_message")
async def send_property_message(request: Request):
    """Send a message about a property with escalation logic"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        body = await request.json()
        property_id = body.get("property_id")
        message = body.get("message")
        to_user_id = (body.get("to_user_id") or "").strip() or None
        
        message = (message or "").strip()
        if not property_id or not message:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Property ID and message are required"}
            )
        if len(message) > 2000:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Message is too long (max 2000 characters)"}
            )
        
        # Find property
        properties = db.get_collection("properties")
        property_item = None
        for p in properties:
            if p.get("_id") == property_id or p.get("id") == property_id:
                property_item = p
                break
        
        if not property_item:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Property not found"}
            )
        
        # Get all users
        users = db.get_collection("users")
        user_map = {}
        for u in users:
            user_id = u.get("user_id")
            if user_id:
                user_map[user_id] = {
                    "name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or user_id,
                    "phone": u.get("phone", "Not provided"),
                    "email": u.get("email", "Not provided"),
                    "user_category": u.get("user_category", "User"),
                    "user_id": user_id,
                    "created_by": u.get("created_by")
                }
        
        # Get creator of property
        created_by = property_item.get("created_by")
        agent_info = user_map.get(created_by, {})
        
        # Determine recipients with escalation
        recipients = []
        
        # Primary recipient: Agent or Admin who created the property
        if agent_info:
            recipients.append({
                "user_id": agent_info.get("user_id"),
                "email": agent_info.get("email"),
                "name": agent_info.get("name"),
                "role": agent_info.get("user_category", "Administrator"),
                "level": 1
            })
        
        # Secondary recipients: Admin/Sub-Admin (if agent is primary)
        if agent_info and agent_info.get("user_category") == "Agent":
            created_by_admin = agent_info.get("created_by")
            if created_by_admin:
                admin_info = user_map.get(created_by_admin, {})
                if admin_info:
                    recipients.append({
                        "user_id": admin_info.get("user_id"),
                        "email": admin_info.get("email"),
                        "name": admin_info.get("name"),
                        "role": admin_info.get("user_category", "Administrator"),
                        "level": 2
                    })
        
        # Save the chat message
        chat_data = db.get_data()
        if "chat_messages" not in chat_data:
            chat_data["chat_messages"] = []
        
        # Who should receive this message: a prospect's message goes to the
        # property's creator; a staff reply goes to the last prospect who
        # wrote about this property. (receiver_id was never set here, so the
        # unread-message counts never counted these messages.)
        sender_id = current_user.get("user_id")
        receiver_id = created_by
        staff_side = sender_id == created_by or is_property_staff(current_user, property_item, users)
        if staff_side:
            all_users = chat_data.get("users", [])
            if to_user_id:
                # Replying to a chosen enquirer: they must have written about this property
                requested = any(r.get("user_id") == to_user_id and r.get("property_id") == property_id
                                for r in chat_data.get("property_requests", []))
                if not requested and not thread_messages(chat_data.get("chat_messages", []), property_item, all_users, to_user_id):
                    return JSONResponse(status_code=400, content={"success": False,
                        "detail": "That person has no conversation about this property"})
                receiver_id = to_user_id
            else:
                receiver_id = None
                for m in reversed(chat_data.get("chat_messages", [])):
                    if m.get("property_id") == property_id and m.get("sender_id") not in (sender_id, created_by):
                        receiver_id = m.get("sender_id")
                        break
        thread_user = receiver_id if staff_side else sender_id
        
        chat_message = {
            "_id": new_id("chat"),
            "property_id": property_id,
            "property_name": property_item.get("name"),
            "sender_id": sender_id,
            "receiver_id": receiver_id,
            "sender_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
            "sender_email": current_user.get("email", ""),
            "thread_user": thread_user,
            "message": message,
            "read": False,
            "escalated": False,
            "escalated_at": None,
            "created_at": datetime.now().isoformat()
        }
        chat_data["chat_messages"].append(chat_message)
        # Replying deals with this conversation's notifications on the sender's side,
        # and anything the other side wrote is now read
        if thread_user:
            mark_thread_treated(chat_data, property_id, thread_user, staff_side)
            for m in thread_messages(chat_data["chat_messages"], property_item, chat_data.get("users", []), thread_user):
                if m is not chat_message and not m.get("read") and (
                        (staff_side and m.get("sender_id") == thread_user) or
                        (not staff_side and m.get("sender_id") != thread_user)):
                    m["read"] = True
        db.update_data(chat_data)
        
        # A staff reply notifies the prospect instead of the staff chain
        if receiver_id != created_by:
            target = next((u for u in users if u.get("user_id") == receiver_id), None)
            recipients = [{
                "user_id": receiver_id, "email": target.get("email") if target else None,
                "name": f"{target.get('first_name', '')} {target.get('last_name', '')}".strip() if target else "",
                "role": "User", "level": 1,
            }] if receiver_id else []
        
        # Send notifications to all recipients
        notification_sent = False
        for recipient in recipients:
            if recipient.get("user_id"):
                # Create notification
                sender_label = f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id")
                create_notification(
                    recipient.get("user_id"),
                    CHAT_NOTIFICATION,
                    f"{sender_label} wrote about '{property_item.get('name')}': {message[:80]}{'…' if len(message) > 80 else ''}",
                    {
                        "property_id": property_id,
                        "property_name": property_item.get("name"),
                        "thread_user": thread_user,
                        "chat_message_id": chat_message["_id"],
                        "sender": current_user.get("user_id"),
                        "message": message,
                        "sender_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip(),
                        "level": recipient.get("level", 1)
                    }
                )
                
                # Send email with EmailJS
                sender_name = f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id")
                sender_email = current_user.get("email", "")
                property_name = property_item.get("name")
                recipient_name = recipient.get('name', 'User')
                
                # Create the email body
                email_body = f"""Hello {recipient_name},

You have received a new message about property '{property_name}'.

From: {sender_name} ({sender_email})
Message: {message}

Please login to respond.

Regards,
Xtopus Team"""
                
                # Create template parameters for EmailJS
                # The template expects: seller_email, to_name, name, email, message, subject
                template_params = {
                    'seller_email': recipient.get("email"),  # Recipient email (matches template variable)
                    'to_name': recipient_name,               # Recipient name
                    'name': sender_name,                     # Sender name
                    'email': sender_email,                   # Reply-to email
                    'message': message,                      # The actual message content
                    'subject': f"Xtopus - New Message about {property_name}" ,  # Subject
                    'product_name': property_name
                }
                
                # Send the email
                email_sent = send_emailjs_notification(
                    to_email=recipient.get("email"),
                    subject=f"Xtopus - New Message about {property_name}",
                    body=email_body,
                    template_params=template_params  # Pass the template params
                )
                
                if email_sent:
                    logger.info(f"Email sent to {recipient.get('email')} for property {property_name}")
                else:
                    logger.error(f"Failed to send email to {recipient.get('email')}")
                
                notification_sent = True
        
        # Notify the sender that their message was sent
        create_notification(
            current_user.get("user_id"),
            "property_message_sent",
            f"Your message about '{property_item.get('name')}' has been sent to the agent.",
            {
                "property_id": property_id,
                "property_name": property_item.get("name")
            }
        )
        
        # Generate response with escalation info
        if recipients:
            primary_contact = recipients[0]
            response_message = f"Thank you for your interest in '{property_item.get('name')}'. Your message has been sent to {primary_contact.get('name')} ({primary_contact.get('role')})."
            
            if len(recipients) > 1:
                response_message += f" If you don't receive a response within 3 hours, your message will be escalated to {recipients[1].get('name')} ({recipients[1].get('role')})."
            
            # Add contact info
            response_message += f"\n\nContact Information:\n📞 Phone: {property_item.get('agent_phone', 'Not provided')}\n✉️ Email: {property_item.get('agent_email', 'Not provided')}"
        else:
            response_message = f"Thank you for your interest in '{property_item.get('name')}'. The property manager has been notified and will respond shortly."
        
        return JSONResponse({
            "success": True,
            "message": "Message sent successfully",
            "response": response_message,
            "recipients": len(recipients),
            "escalation_available": len(recipients) > 1
        })
        
    except Exception as e:
        logger.error(f"Error sending property message: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
# ============================================
# ESCALATE CHAT MESSAGE
# ============================================
@router.post("/escalate_chat")
async def escalate_chat(request: Request):
    """Escalate the signed-in user's conversation about a property.
    Accepts {"property_id"} (what the dashboard sends) or {"chat_id"}."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})

        body = await request.json()
        chat_id = body.get("chat_id")
        property_id = body.get("property_id")
        if not chat_id and not property_id:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Property ID or chat ID is required"})

        uid = current_user.get("user_id")
        chat_data = db.get_data()
        messages = chat_data.get("chat_messages", [])

        if chat_id:
            targets = [m for m in messages if m.get("_id") == chat_id and m.get("sender_id") == uid]
        else:
            targets = [m for m in messages if m.get("property_id") == property_id
                       and m.get("sender_id") == uid and not m.get("escalated")]
        if not targets:
            return JSONResponse(status_code=404, content={"success": False, "detail": "Send a message first - there is nothing of yours to escalate yet"})

        now = datetime.now().isoformat()
        for m in targets:
            m["escalated"] = True
            m["escalated_at"] = now
            m["escalated_by"] = uid
        db.update_data(chat_data)

        property_id = targets[-1].get("property_id")
        property_name = targets[-1].get("property_name", "Property")
        sender_name = targets[-1].get("sender_name", uid)
        last_message = targets[-1].get("message", "")

        # Notify the property's management chain (creator's parent) and the
        # Super Administrators - not every administrator in the system.
        users = chat_data.get("users", [])
        property_item = find_property(chat_data.get("properties", []), property_id)
        creator = property_item.get("created_by") if property_item else None
        creator_user = next((u for u in users if u.get("user_id") == creator), None)
        recipient_ids = {creator_user.get("created_by")} if creator_user else set()
        recipient_ids |= {u.get("user_id") for u in users if u.get("user_category") == "Super Administrator"}
        recipient_ids.discard(None)
        if not recipient_ids and creator:
            recipient_ids.add(creator)

        for admin in [u for u in users if u.get("user_id") in recipient_ids]:
            create_notification(
                admin.get("user_id"), "chat_escalated",
                f"⚠️ Chat escalated: {sender_name} about '{property_name}'. Please respond.",
                {"property_id": property_id, "property_name": property_name, "sender": uid, "message": last_message}
            )
            email_body = f"""
Hello {admin.get('first_name', 'Admin')},

A chat message has been escalated and requires your attention.

Property: {property_name}
From: {sender_name}
Message: {last_message}

Please login to respond.

Regards,
Xtopus Team
"""
            send_emailjs_notification(admin.get("email"), f"Xtopus - Escalated Chat: {property_name}", email_body,
                                      {"to_name": admin.get('first_name', 'Admin'), "product_name": property_name})

        return JSONResponse({"success": True, "message": "Chat escalated successfully. Administrators have been notified."})

    except Exception as e:
        logger.error(f"Error escalating chat: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to escalate chat"})
# ============================================
# GET PROPERTY CHATS
# ============================================
@router.get("/my_conversations")
async def my_conversations(request: Request):
    """Conversations waiting for the signed-in user's reply (one item per
    conversation), newest first. Used by the bell and the dashboards."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        data = db.get_data()
        uid = current_user.get("user_id")
        threads = {}
        for n in data.get("notifications", []):
            if n.get("user_id") != uid or n.get("type") != CHAT_NOTIFICATION or n.get("treated") or n.get("read"):
                continue
            pid, tu = _note_thread(n)
            if not pid:
                continue
            rd = n.get("related_data") or {}
            key = (pid, tu)
            t = threads.setdefault(key, {"property_id": pid, "property_name": rd.get("property_name"),
                                         "thread_user": tu, "count": 0, "last_at": "", "preview": "",
                                         "from_name": rd.get("sender_name") or rd.get("sender")})
            t["count"] += 1
            if (n.get("created_at") or "") >= t["last_at"]:
                t["last_at"] = n.get("created_at") or ""
                t["preview"] = (rd.get("message") or n.get("message") or "")[:120]
                t["from_name"] = rd.get("sender_name") or rd.get("sender")
        # "with": the person on the other side of the conversation
        out = []
        for t in threads.values():
            t["with"] = t["thread_user"] if t["thread_user"] != uid else None
            out.append(t)
        out.sort(key=lambda t: t["last_at"], reverse=True)
        return JSONResponse({"success": True, "conversations": out, "count": len(out)})
    except Exception as e:
        logger.error(f"Error listing conversations: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to load conversations"})


@router.get("/get_conversation/{property_id}")
async def get_conversation(request: Request, property_id: str, with_user: Optional[str] = None):
    """One conversation about a property. Staff pass with_user (the enquirer);
    an enquirer sees their own conversation. Opening it marks messages read
    but does not mark notifications treated; only a reply does that."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        data = db.get_data()
        users = data.get("users", [])
        property_item = find_property(data.get("properties", []), property_id)
        if not property_item:
            return JSONResponse(status_code=404, content={"success": False, "detail": "Property not found"})
        uid = current_user.get("user_id")
        staff = is_property_staff(current_user, property_item, users)
        thread_user = with_user if staff else uid
        if staff and not thread_user:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Choose whose conversation to open"})
        msgs = thread_messages(data.get("chat_messages", []), property_item, users, thread_user)
        changed = False
        for m in msgs:
            mine = (m.get("sender_id") != thread_user) if staff else (m.get("sender_id") == uid)
            if not mine and not m.get("read"):
                m["read"] = True
                changed = True
        if changed:
            db.update_data(data)
        other = next((u for u in users if u.get("user_id") == thread_user), None) if staff else None
        title = (f"{other.get('first_name', '')} {other.get('last_name', '')}".strip() or thread_user) if other else (thread_user or "")
        return JSONResponse({"success": True, "property_id": property_id, "property_name": property_item.get("name"),
                             "thread_user": thread_user, "is_staff": staff,
                             "with_name": title if staff else "the property team",
                             "messages": [{**{k: m.get(k) for k in ("_id", "sender_id", "sender_name", "message", "created_at")},
                                           "mine": (m.get("sender_id") != thread_user) if staff else (m.get("sender_id") == uid)}
                                          for m in sorted(msgs, key=lambda m: m.get("created_at") or "")]})
    except Exception as e:
        logger.error(f"Error loading conversation: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to load the conversation"})


@router.get("/get_property_chats/{property_id}")
async def get_property_chats(request: Request, property_id: str):
    """Messages about a property that the signed-in user may see."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})

        chat_data = db.get_data()
        property_item = find_property(chat_data.get("properties", []), property_id)
        property_messages = visible_messages(
            [m for m in chat_data.get("chat_messages", []) if m.get("property_id") == property_id],
            property_item, current_user, chat_data.get("users", []))

        if mark_read_for(property_messages, current_user.get("user_id")):
            db.update_data(chat_data)

        return JSONResponse({"success": True, "messages": property_messages, "count": len(property_messages)})

    except Exception as e:
        logger.error(f"Error getting property chats: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to load messages"})





# ============================================
# TEST EMAIL (Super Admin only - sends to your own address)
# ============================================
@router.get("/test_email_simple")
async def test_email_simple(request: Request):
    """Send a test email to the signed-in Super Administrator."""
    current_user = get_current_user(request)
    if not current_user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    if current_user.get("user_category") != "Super Administrator":
        return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
    sent = send_emailjs_notification(
        current_user.get("email"),
        "Xtopus - Direct Test",
        "This is a direct test from Xtopus.",
        {"to_name": current_user.get("first_name", "User"), "name": "Xtopus Test"},
        wait=True,
    )
    return JSONResponse({"success": sent, "sent_to": current_user.get("email")})


# ============================================
# REQUEST PROPERTY (Interest)
# ============================================
# ============================================
# PROPERTY REQUESTS
# "Request property" from a listing. The request waits in the property
# staff's "Property requests" list until someone assigns the person as a
# tenant (POST /api/admin/request_tenant_assignment closes it) or declines it.
# ============================================
PROPERTY_REQUEST_TYPES = ("property_request", "property_request_escalation")


def property_request_staff(property_item: dict, users: list) -> list:
    """Who should hear about a request: the property's creator, the creator's
    own administrator, and any Administrator who manages it. The Super Admin
    only when nobody else does."""
    staff = [u for u in users if u.get("user_category") in ("Administrator", "Sub-Administrator", "Agent")
             and is_property_staff(u, property_item, users)]
    if not staff:
        staff = [u for u in users if u.get("user_category") == "Super Administrator"]
    return staff


def close_property_requests(data: dict, user_id: str, property_id: str = None, status: str = "accepted",
                            decided_by: str = None, reason: str = None) -> list:
    """Close pending requests from user_id (for one property, or all) and
    mark their notifications as treated. Returns the closed requests."""
    now = datetime.now().isoformat()
    closed = []
    for r in data.get("property_requests", []):
        if r.get("status") == "pending" and r.get("user_id") == user_id and (property_id is None or r.get("property_id") == property_id):
            r.update({"status": status, "decided_at": now, "decided_by": decided_by})
            if reason:
                r["reason"] = reason
            closed.append(r)
    ids = {r["_id"] for r in closed}
    for n in data.get("notifications", []):
        if n.get("type") in PROPERTY_REQUEST_TYPES and (n.get("related_data") or {}).get("request_id") in ids:
            n.update({"read": True, "treated": True, "treated_at": now})
    return closed


@router.post("/request_property")
async def request_property(request: Request):
    """A signed-in user asks for a property."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Please sign in to request a property"})
        body = await request.json()
        property_id = body.get("property_id")
        note = (body.get("message") or "").strip()[:500]
        if not property_id:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Property ID is required"})

        data = db.get_data()
        users = data.get("users", [])
        property_item = find_property(data.get("properties", []), property_id)
        if not property_item:
            return JSONResponse(status_code=404, content={"success": False, "detail": "Property not found"})
        if not property_item.get("available", True):
            return JSONResponse(status_code=400, content={"success": False, "detail": "This property has already been let"})
        uid = current_user.get("user_id")
        if current_user.get("user_category") != "User":
            return JSONResponse(status_code=400, content={"success": False,
                "detail": "Only user accounts can request a property" if current_user.get("user_category") != "Tenant" else "You already have a tenancy"})
        if is_property_staff(current_user, property_item, users):
            return JSONResponse(status_code=400, content={"success": False, "detail": "You manage this property"})
        existing = next((r for r in data.get("property_requests", [])
                         if r.get("user_id") == uid and r.get("property_id") == property_id and r.get("status") == "pending"), None)
        if existing:
            return JSONResponse({"success": True, "already_requested": True,
                                 "message": f"You already requested '{property_item.get('name')}'. The landlord has been told and will contact you."})

        name = f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or uid
        now = datetime.now().isoformat()
        req = {
            "_id": new_id("propreq"),
            "property_id": property_id,
            "property_name": property_item.get("name"),
            "property_price": property_item.get("price"),
            "user_id": uid,
            "user_name": name,
            "user_email": current_user.get("email", ""),
            "message": note,
            "status": "pending",
            "created_at": now,
        }
        data.setdefault("property_requests", []).append(req)
        staff = property_request_staff(property_item, users)
        req["notified"] = [u.get("user_id") for u in staff]
        if not db.update_data(data):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save your request"})

        for u in staff:
            create_notification(
                u.get("user_id"), "property_request",
                f"{name} has requested '{property_item.get('name')}'." + (f' Note: "{note}"' if note else "") + " See Property requests on your dashboard.",
                {"request_id": req["_id"], "property_id": property_id, "property_name": property_item.get("name"),
                 "requester": uid, "thread_user": uid})
            send_emailjs_notification(
                u.get("email"),
                f"Xtopus - Property request: {property_item.get('name')}",
                f"""Hello {u.get('first_name', '')},

{name} ({current_user.get('email', '')}) has requested the property '{property_item.get('name')}'.
{('Their note: ' + note) if note else ''}

Sign in to Xtopus and open Property requests on your dashboard to assign them as a tenant, reply, or decline.

Regards,
Xtopus Team
""")
        return JSONResponse({"success": True, "request_id": req["_id"],
                             "message": f"Your request for '{property_item.get('name')}' has been sent to the landlord. You'll be notified when they respond."})
    except Exception as e:
        logger.error(f"Error requesting property: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not send your request"})


@router.get("/property_requests")
async def list_property_requests(request: Request):
    """Pending requests for properties the signed-in staff member looks after."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        data = db.get_data()
        users = data.get("users", [])
        props = {p.get("_id") or p.get("id"): p for p in data.get("properties", [])}
        out = []
        for r in data.get("property_requests", []):
            if r.get("status") != "pending":
                continue
            p = props.get(r.get("property_id"))
            if p and is_property_staff(current_user, p, users):
                out.append({**r, "property_available": p.get("available", True)})
        out.sort(key=lambda r: r.get("created_at") or "", reverse=True)
        return JSONResponse({"success": True, "requests": out, "count": len(out)})
    except Exception as e:
        logger.error(f"Error listing property requests: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to load property requests"})


@router.post("/decline_property_request")
async def decline_property_request(request: Request):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        body = await request.json()
        reason = (body.get("reason") or "").strip()[:300]
        data = db.get_data()
        req = next((r for r in data.get("property_requests", []) if r.get("_id") == body.get("request_id")), None)
        if not req or req.get("status") != "pending":
            return JSONResponse(status_code=404, content={"success": False, "detail": "Request not found or already dealt with"})
        p = find_property(data.get("properties", []), req.get("property_id"))
        if not p or not is_property_staff(current_user, p, data.get("users", [])):
            return JSONResponse(status_code=403, content={"success": False, "detail": "You don't manage this property"})
        close_property_requests(data, req["user_id"], req["property_id"], "declined", current_user.get("user_id"), reason)
        if not db.update_data(data):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save"})
        create_notification(req["user_id"], "property_request_declined",
                            f"Your request for '{req.get('property_name')}' was declined" + (f": {reason}" if reason else "."),
                            {"property_id": req["property_id"], "property_name": req.get("property_name")})
        return JSONResponse({"success": True, "message": f"Request from {req.get('user_name')} declined"})
    except Exception as e:
        logger.error(f"Error declining property request: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not decline the request"})


