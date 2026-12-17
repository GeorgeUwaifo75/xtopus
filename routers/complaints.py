from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from typing import Optional, List
from datetime import datetime, timedelta
import logging
import uuid
import threading
import time
import os
import tempfile

router = APIRouter()
logger = logging.getLogger(__name__)

from database import db
from security import security
from notify import send_emailjs_notification, create_notification
from access import can_manage_property, find_property
from database import new_id

# ============================================
# ESCALATION CHECKER (Background Thread)
# ============================================

# How often to look for complaints to escalate. The threshold is 3 days, so a
# check every 10 minutes is plenty and saves data-store requests.
ESCALATION_CHECK_SECONDS = int(os.getenv("ESCALATION_CHECK_SECONDS", "600"))
_escalation_started = False
_escalation_lock_file = None


def check_and_escalate_complaints():
    """Background task to check for complaints that need escalation after 3 days"""
    while True:
        try:
            time.sleep(ESCALATION_CHECK_SECONDS)
            logger.info("Checking for complaints that need escalation...")
            
            complaints = db.get_collection("complaints")
            current_time = datetime.now()
            
            for complaint in complaints:
                if complaint.get("status") == "unattended":
                    created_at = complaint.get("created_at")
                    if created_at:
                        try:
                            created_dt = datetime.fromisoformat(created_at)
                            time_diff = current_time - created_dt
                            
                            if time_diff >= timedelta(days=3):
                                if not complaint.get("escalated"):
                                    assignee_id = complaint.get("assignee_id")
                                    users = db.get_collection("users")
                                    
                                    property_id = complaint.get("property_id")
                                    properties = db.get_collection("properties")
                                    property_item = None
                                    for p in properties:
                                        if p.get("_id") == property_id or p.get("id") == property_id:
                                            property_item = p
                                            break
                                    
                                    if property_item:
                                        admin_id = property_item.get("created_by")
                                        if admin_id:
                                            admin_user = None
                                            for u in users:
                                                if u.get("user_id") == admin_id:
                                                    admin_user = u
                                                    break
                                            
                                            if admin_user:
                                                admin_name = f"{admin_user.get('first_name', '')} {admin_user.get('last_name', '')}".strip() or admin_id
                                                
                                                complaint["assignee_id"] = admin_id
                                                complaint["assignee_name"] = admin_name
                                                complaint["escalated"] = True
                                                complaint["escalation_level"] = 1
                                                complaint["escalated_at"] = datetime.now().isoformat()
                                                complaint["escalation_reason"] = "Auto-escalated after 3 days of no response"
                                                complaint["updated_at"] = datetime.now().isoformat()
                                                
                                                if "escalation_history" not in complaint:
                                                    complaint["escalation_history"] = []
                                                complaint["escalation_history"].append({
                                                    "from": assignee_id,
                                                    "to": admin_id,
                                                    "reason": "Auto-escalated after 3 days of no response",
                                                    "timestamp": datetime.now().isoformat()
                                                })
                                                
                                                data = db.get_data()
                                                for idx, c in enumerate(data.get("complaints", [])):
                                                    if c.get("_id") == complaint.get("_id"):
                                                        data["complaints"][idx] = complaint
                                                        db.update_data(data)
                                                        break
                                                
                                                create_notification(
                                                    admin_id,
                                                    "complaint_escalated",
                                                    f"⚠️ Complaint '{complaint.get('subject')}' has been escalated to you after 3 days of no response.",
                                                    {
                                                        "complaint_id": complaint.get("_id"),
                                                        "subject": complaint.get("subject"),
                                                        "tenant_id": complaint.get("tenant_id")
                                                    }
                                                )
                                                
                                                create_notification(
                                                    complaint.get("tenant_id"),
                                                    "complaint_escalated",
                                                    f"⚠️ Your complaint '{complaint.get('subject')}' has been escalated to an Administrator after 3 days.",
                                                    {
                                                        "complaint_id": complaint.get("_id"),
                                                        "subject": complaint.get("subject")
                                                    }
                                                )
                                                
                                                logger.info(f"Complaint {complaint.get('_id')} escalated from {assignee_id} to {admin_id}")
                                                
                        except Exception as e:
                            logger.error(f"Error processing escalation for complaint {complaint.get('_id')}: {e}")
                                
        except Exception as e:
            logger.error(f"Error in escalation checker: {e}")

def start_escalation_checker():
    """Start the checker once per machine. With several worker processes,
    each used to run its own copy and send duplicate escalations; an
    exclusive file lock now lets only the first process run it."""
    global _escalation_started, _escalation_lock_file
    if _escalation_started:
        return
    try:
        import fcntl
        lock_path = os.path.join(tempfile.gettempdir(), "xtopus_escalation.lock")
        _escalation_lock_file = open(lock_path, "w")
        fcntl.flock(_escalation_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        logger.info("Escalation checker already running in another process")
        return
    except Exception as e:
        # fcntl is unavailable on Windows; there we run a single process anyway
        logger.warning(f"Escalation lock unavailable ({e}); starting checker without it")
    _escalation_started = True
    thread = threading.Thread(target=check_and_escalate_complaints, daemon=True)
    thread.start()
    logger.info("Escalation checker started")

# ============================================
# HELPER FUNCTIONS
# ============================================

def get_current_user(request: Request):
    """Get current user from session token"""
    token = request.cookies.get("session_token")
    if not token:
        return None
    user_data = security.get_current_user(token)
    if not user_data:
        return None
    return user_data

def record_expense(description: str, amount: float, category: str, complaint_id: str, created_by: str):
    """Record an expense for P&L reporting"""
    data = db.get_data()
    if "expenses" not in data:
        data["expenses"] = []
    
    expense = {
        "_id": new_id("exp"),
        "description": description,
        "amount": amount,
        "category": category,
        "complaint_id": complaint_id,
        "created_by": created_by,
        "created_at": datetime.now().isoformat(),
        "status": "verified"
    }
    data["expenses"].append(expense)
    db.update_data(data)
    return True

def allowed_assignee_ids(tenant: dict, users: list, properties: list) -> set:
    """Staff who may handle this tenant's complaints: the property's creator,
    the creator's parent (e.g. the Admin over an Agent), staff the creator
    created, and Super Administrators. Not every Administrator in the system."""
    staff_roles = ["Agent", "Sub-Administrator", "Administrator", "Super Administrator"]
    prop = find_property(properties, tenant.get("assigned_property_id"))
    creator = prop.get("created_by") if prop else None
    creator_user = next((u for u in users if u.get("user_id") == creator), None)
    creator_parent = creator_user.get("created_by") if creator_user else None
    ids = set()
    for u in users:
        if u.get("user_category") not in staff_roles:
            continue
        uid = u.get("user_id")
        if u.get("user_category") == "Super Administrator" or uid in (creator, creator_parent) \
                or (creator and u.get("created_by") == creator):
            ids.add(uid)
    return ids


def is_complaint_visible_to_user(complaint: dict, user_id: str) -> bool:
    """
    Check if a complaint is visible to a user.
    A complaint is visible if:
    1. User is the tenant who created it
    2. User is the assignee
    3. User is a Super Administrator or Administrator
    4. User is a Sub-Administrator and the assignee is their child
    5. User is an Agent and the assignee is their parent
    """
    assignee_id = complaint.get("assignee_id")
    tenant_id = complaint.get("tenant_id")
    
    # User can see complaints they created (as tenant)
    if tenant_id == user_id:
        return True
    
    # User can see complaints assigned to them
    if assignee_id == user_id:
        return True
    
    # Get user info
    users = db.get_collection("users")
    current_user = None
    for u in users:
        if u.get("user_id") == user_id:
            current_user = u
            break
    
    if not current_user:
        return False
    
    user_category = current_user.get("user_category", "User")
    
    # Super Administrators see all; Administrators see their own properties'
    if user_category == "Super Administrator":
        return True
    if user_category == "Administrator":
        prop = find_property(db.get_collection("properties"), complaint.get("property_id"))
        if can_manage_property(current_user, prop, users):
            return True
    
    # Sub-Administrator: can see complaints assigned to their children
    if user_category == "Sub-Administrator":
        for u in users:
            if u.get("created_by") == user_id:
                if u.get("user_id") == assignee_id:
                    return True
                for u2 in users:
                    if u2.get("created_by") == u.get("user_id") and u2.get("user_id") == assignee_id:
                        return True
    
    # Agent: can see complaints assigned to their parent
    if user_category == "Agent":
        created_by = current_user.get("created_by")
        if created_by == assignee_id:
            return True
    
    # Check if user is the property creator
    property_id = complaint.get("property_id")
    if property_id:
        properties = db.get_collection("properties")
        for p in properties:
            if p.get("_id") == property_id or p.get("id") == property_id:
                if p.get("created_by") == user_id:
                    return True
                break
    
    return False

# ============================================
# COMPLAINT CONVERSATIONS
# Each complaint carries a "messages" list: the tenant and the staff who can
# see the complaint write to each other. A message notifies the other side;
# replying marks the replier's notifications for that complaint as treated.
# ============================================
COMPLAINT_NOTE_TYPES = ("complaint_assigned", "complaint_message", "complaint_updated",
                        "complaint_completed", "complaint_escalated", "complaint_resolution_confirmed")


def can_see_complaint(user: dict, complaint: dict) -> bool:
    return bool(user) and (user.get("user_category") == "Super Administrator"
                           or is_complaint_visible_to_user(complaint, user.get("user_id")))


def complaint_thread(complaint: dict, viewer_id: str) -> list:
    """The original complaint, then the messages (oldest first)."""
    thread = [{
        "sender_id": complaint.get("tenant_id"),
        "sender_name": complaint.get("tenant_name") or complaint.get("tenant_id"),
        "role": "tenant",
        "message": complaint.get("description", ""),
        "created_at": complaint.get("created_at"),
        "kind": "complaint",
    }]
    messages = list(complaint.get("messages") or [])
    # Comments saved before conversations existed
    if not messages and complaint.get("admin_comment"):
        messages.append({"sender_id": complaint.get("assignee_id"), "sender_name": complaint.get("assignee_name"),
                         "role": "staff", "message": complaint["admin_comment"],
                         "created_at": complaint.get("updated_at")})
    thread += sorted(messages, key=lambda m: m.get("created_at") or "")
    for m in thread:
        m["mine"] = m.get("sender_id") == viewer_id
    return thread


def mark_complaint_treated(data: dict, complaint_id: str, user_id: str) -> None:
    now = datetime.now().isoformat()
    for n in data.get("notifications", []):
        if (n.get("user_id") == user_id and n.get("type") in COMPLAINT_NOTE_TYPES
                and (n.get("related_data") or {}).get("complaint_id") == complaint_id and not n.get("treated")):
            n.update({"treated": True, "treated_at": now, "read": True})


def complaint_staff_to_notify(complaint: dict, exclude: str) -> list:
    """The assignee and the property's creator (if different)."""
    ids = [complaint.get("assignee_id")]
    prop = find_property(db.get_collection("properties"), complaint.get("property_id"))
    if prop and prop.get("created_by"):
        ids.append(prop.get("created_by"))
    out = []
    for i in ids:
        if i and i != exclude and i not in out:
            out.append(i)
    return out


# ============================================
# GET ASSIGNEES FOR COMPLAINT DROPDOWN
# ============================================
@router.get("/get_assignees")
async def get_assignees(request: Request):
    """Get list of users who can be assigned complaints"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        if current_user.get("user_category") != "Tenant":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only tenants can create complaints"}
            )
        
        users = db.get_collection("users")
        properties = db.get_collection("properties")
        assignees = []
        
        assigned_property_id = current_user.get("assigned_property_id")
        property_creator = None
        
        if assigned_property_id:
            for p in properties:
                if p.get("_id") == assigned_property_id or p.get("id") == assigned_property_id:
                    property_creator = p.get("created_by")
                    break
        
        tenant_record = next((u for u in users if u.get("user_id") == current_user.get("user_id")), current_user)
        allowed = allowed_assignee_ids(tenant_record, users, properties)
        for user in users:
            if user.get("user_id") in allowed:
                assignees.append({
                    "user_id": user.get("user_id"),
                    "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user.get("user_id"),
                    "user_category": user.get("user_category", ""),
                })
        
        return JSONResponse({
            "success": True,
            "assignees": assignees
        })
        
    except Exception as e:
        logger.error(f"Error getting assignees: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# CREATE COMPLAINT (Tenant) - FIXED
# ============================================
@router.post("/create")
async def create_complaint(request: Request):
    """Create a new complaint"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        if current_user.get("user_category") != "Tenant":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only tenants can create complaints"}
            )
        
        body = await request.json()
        subject = body.get("subject")
        description = body.get("description")
        assignee_id = body.get("assignee_id")
        priority = body.get("priority", "medium")
        
        if not subject or not description or not assignee_id:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Subject, description, and assignee are required"}
            )
        
        valid_priorities = ["low", "medium", "high", "emergency"]
        if priority not in valid_priorities:
            priority = "medium"
        
        users = db.get_collection("users")
        assignee = None
        for u in users:
            if u.get("user_id") == assignee_id:
                assignee = u
                break
        
        if not assignee:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Assignee not found"}
            )
        if current_user.get("tenant_status") != "active":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only active tenants can create complaints"}
            )
        if assignee_id not in allowed_assignee_ids(current_user, users, db.get_collection("properties")):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Please choose someone who manages your property"}
            )
        
        property_id = current_user.get("assigned_property_id")
        
        # Log the complaint creation
        logger.info(f"Creating complaint for tenant {current_user.get('user_id')} assigned to {assignee_id}")
        logger.info(f"Property ID: {property_id}")
        
        complaint = {
            "_id": new_id("comp"),
            "tenant_id": current_user.get("user_id"),
            "tenant_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
            "assignee_id": assignee_id,
            "assignee_name": f"{assignee.get('first_name', '')} {assignee.get('last_name', '')}".strip() or assignee_id,
            "property_id": property_id,
            "subject": subject,
            "description": description,
            "priority": priority,
            "status": "unattended",
            "cost": 0,
            "admin_comment": "",
            "resolved": None,
            "escalated": False,
            "escalation_level": 0,
            "escalated_at": None,
            "escalation_reason": None,
            "escalation_history": [],
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat()
        }
        
        success = db.add_to_collection("complaints", complaint)
        
        if success:
            logger.info(f"Complaint created successfully with ID: {complaint['_id']}")
            
            create_notification(
                assignee_id,
                "complaint_assigned",
                f"📋 New complaint from {complaint['tenant_name']}: {subject}",
                {
                    "complaint_id": complaint["_id"],
                    "subject": subject,
                    "tenant_id": current_user.get("user_id"),
                    "priority": priority
                }
            )
            
            create_notification(
                current_user.get("user_id"),
                "complaint_submitted",
                f"✅ Your complaint '{subject}' has been submitted and assigned to {complaint['assignee_name']}.",
                {
                    "complaint_id": complaint["_id"],
                    "subject": subject
                }
            )
            
            return JSONResponse({
                "success": True,
                "message": "Complaint submitted successfully",
                "complaint": complaint
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to create complaint"}
            )
            
    except Exception as e:
        logger.error(f"Error creating complaint: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET MY COMPLAINTS (Tenant)
# ============================================
@router.get("/my")
async def get_my_complaints(request: Request):
    """Get all complaints for the current tenant"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        if current_user.get("user_category") != "Tenant":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only tenants can view their complaints"}
            )
        
        complaints = db.get_collection("complaints")
        user_complaints = [c for c in complaints if c.get("tenant_id") == current_user.get("user_id")]
        
        user_complaints.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        return JSONResponse({
            "success": True,
            "complaints": user_complaints,
            "count": len(user_complaints)
        })
        
    except Exception as e:
        logger.error(f"Error getting my complaints: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET ASSIGNED COMPLAINTS - FIXED
# ============================================
@router.get("/assigned")
async def get_assigned_complaints(
    request: Request,
    status: Optional[str] = None,
    priority: Optional[str] = None
):
    """Get complaints visible to the current user"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        user_category = current_user.get("user_category", "")
        user_id = current_user.get("user_id")
        
        logger.info(f"===== GET ASSIGNED COMPLAINTS =====")
        logger.info(f"User ID: {user_id}, Category: {user_category}")
        
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent", "Tenant"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        all_complaints = db.get_collection("complaints")
        logger.info(f"Total complaints in DB: {len(all_complaints)}")
        
        visible_complaints = []
        
        for complaint in all_complaints:
            complaint_id = complaint.get("_id")
            complaint_assignee = complaint.get("assignee_id")
            complaint_tenant = complaint.get("tenant_id")
            
            is_visible = is_complaint_visible_to_user(complaint, user_id)
            
            if is_visible:
                logger.info(f"✅ Complaint {complaint_id} is VISIBLE - assignee: {complaint_assignee}, tenant: {complaint_tenant}")
                visible_complaints.append(complaint)
            else:
                logger.info(f"❌ Complaint {complaint_id} is NOT VISIBLE - assignee: {complaint_assignee}, tenant: {complaint_tenant}")
        
        logger.info(f"Visible complaints: {len(visible_complaints)}")
        
        if status and status != "all":
            visible_complaints = [c for c in visible_complaints if c.get("status") == status]
        
        if priority and priority != "all":
            visible_complaints = [c for c in visible_complaints if c.get("priority") == priority]
        
        priority_order = {"emergency": 0, "high": 1, "medium": 2, "low": 3}
        status_order = {"unattended": 0, "contacted": 1, "in_progress": 2, "completed": 3, "resolved": 4, "not_resolved": 5}
        
        visible_complaints.sort(key=lambda x: (
            priority_order.get(x.get("priority", "medium"), 2),
            status_order.get(x.get("status", "unattended"), 0),
            x.get("created_at", "")
        ))
        
        return JSONResponse({
            "success": True,
            "complaints": visible_complaints,
            "count": len(visible_complaints),
            "user_role": user_category,
            "debug": {
                "total_complaints": len(all_complaints),
                "visible_count": len(visible_complaints)
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting assigned complaints: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET COMPLAINT STATS - FIXED
# ============================================
@router.get("/stats")
async def get_complaint_stats(request: Request):
    """Get complaint statistics for dashboard"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        user_category = current_user.get("user_category", "")
        user_id = current_user.get("user_id")
        
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent", "Tenant"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        all_complaints = db.get_collection("complaints")
        visible_complaints = []
        
        for c in all_complaints:
            if is_complaint_visible_to_user(c, user_id):
                visible_complaints.append(c)
        
        stats = {
            "total": len(visible_complaints),
            "unattended": len([c for c in visible_complaints if c.get("status") == "unattended"]),
            "contacted": len([c for c in visible_complaints if c.get("status") == "contacted"]),
            "in_progress": len([c for c in visible_complaints if c.get("status") == "in_progress"]),
            "completed": len([c for c in visible_complaints if c.get("status") == "completed"]),
            "resolved": len([c for c in visible_complaints if c.get("status") == "resolved"]),
            "not_resolved": len([c for c in visible_complaints if c.get("status") == "not_resolved"]),
            "escalated": len([c for c in visible_complaints if c.get("escalated") == True])
        }
        
        return JSONResponse({
            "success": True,
            "stats": stats
        })
        
    except Exception as e:
        logger.error(f"Error getting complaint stats: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# DEBUG: GET ALL COMPLAINTS (Super Admin only)
# ============================================
@router.get("/debug/all")
async def debug_all_complaints(request: Request):
    """DEBUG: Get all complaints with full details"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        if current_user.get("user_category") != "Super Administrator":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        complaints = db.get_collection("complaints")
        users = db.get_collection("users")
        
        user_map = {}
        for u in users:
            user_map[u.get("user_id")] = {
                "name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id"),
                "category": u.get("user_category", "Unknown")
            }
        
        result = []
        for c in complaints:
            result.append({
                "id": c.get("_id"),
                "subject": c.get("subject"),
                "tenant_id": c.get("tenant_id"),
                "tenant_name": c.get("tenant_name"),
                "assignee_id": c.get("assignee_id"),
                "assignee_name": c.get("assignee_name"),
                "assignee_info": user_map.get(c.get("assignee_id"), {}),
                "tenant_info": user_map.get(c.get("tenant_id"), {}),
                "property_id": c.get("property_id"),
                "status": c.get("status"),
                "priority": c.get("priority"),
                "escalated": c.get("escalated", False),
                "escalation_level": c.get("escalation_level", 0),
                "created_at": c.get("created_at"),
                "updated_at": c.get("updated_at")
            })
        
        return JSONResponse({
            "success": True,
            "total": len(result),
            "complaints": result
        })
        
    except Exception as e:
        logger.error(f"Error in debug endpoint: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )# ============================================
# GET COMPLAINT BY ID
# ============================================
@router.get("/my_threads")
async def my_complaint_threads(request: Request):
    """Complaints with news waiting for the signed-in user, one item per
    complaint (used by the bell)."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        data = db.get_data()
        uid = current_user.get("user_id")
        by_id = {c.get("_id"): c for c in data.get("complaints", [])}
        threads = {}
        for n in data.get("notifications", []):
            if (n.get("user_id") != uid or n.get("type") not in COMPLAINT_NOTE_TYPES
                    or n.get("read") or n.get("treated")):
                continue
            cid = (n.get("related_data") or {}).get("complaint_id")
            c = by_id.get(cid)
            if not c:
                continue
            t = threads.setdefault(cid, {"complaint_id": cid, "subject": c.get("subject"), "status": c.get("status"),
                                         "count": 0, "last_at": "", "preview": ""})
            t["count"] += 1
            if (n.get("created_at") or "") >= t["last_at"]:
                t["last_at"] = n.get("created_at") or ""
                t["preview"] = (n.get("message") or "")[:120]
        out = sorted(threads.values(), key=lambda t: t["last_at"], reverse=True)
        return JSONResponse({"success": True, "threads": out, "count": len(out)})
    except Exception as e:
        logger.error(f"Error listing complaint threads: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to load"})


@router.get("/{complaint_id}/messages")
async def get_complaint_messages(request: Request, complaint_id: str):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        complaint = next((c for c in db.get_collection("complaints") if c.get("_id") == complaint_id), None)
        if not complaint:
            return JSONResponse(status_code=404, content={"success": False, "detail": "Complaint not found"})
        if not can_see_complaint(current_user, complaint):
            return JSONResponse(status_code=403, content={"success": False, "detail": "You can't view this complaint"})
        uid = current_user.get("user_id")
        is_tenant = complaint.get("tenant_id") == uid
        return JSONResponse({
            "success": True,
            "complaint": {k: complaint.get(k) for k in ("_id", "subject", "status", "priority", "tenant_name",
                                                         "assignee_name", "property_name", "cost", "created_at")},
            "is_tenant": is_tenant,
            "can_confirm": is_tenant and complaint.get("status") == "completed",
            "messages": complaint_thread(complaint, uid),
        })
    except Exception as e:
        logger.error(f"Error loading complaint messages: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to load the conversation"})


@router.post("/{complaint_id}/messages")
async def add_complaint_message(request: Request, complaint_id: str):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        body = await request.json()
        text = (body.get("message") or "").strip()
        if not text:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Write a message first"})
        if len(text) > 2000:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Messages can be up to 2000 characters"})
        data = db.get_data()
        complaint = next((c for c in data.get("complaints", []) if c.get("_id") == complaint_id), None)
        if not complaint:
            return JSONResponse(status_code=404, content={"success": False, "detail": "Complaint not found"})
        if not can_see_complaint(current_user, complaint):
            return JSONResponse(status_code=403, content={"success": False, "detail": "You can't write on this complaint"})

        uid = current_user.get("user_id")
        is_tenant = complaint.get("tenant_id") == uid
        name = f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or uid
        now = datetime.now().isoformat()
        complaint.setdefault("messages", []).append({
            "_id": new_id("cmsg"), "sender_id": uid, "sender_name": name,
            "role": "tenant" if is_tenant else "staff", "message": text, "created_at": now,
        })
        complaint["updated_at"] = now
        if not is_tenant and complaint.get("status") == "unattended":
            # A reply from staff is attention: stop the escalation clock
            complaint["status"] = "contacted"
            complaint["escalated"] = False
            complaint["escalation_level"] = 0
        mark_complaint_treated(data, complaint_id, uid)
        if not db.update_data(data):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save the message"})

        recipients = complaint_staff_to_notify(complaint, uid) if is_tenant else [complaint.get("tenant_id")]
        for r in recipients:
            if not r:
                continue
            create_notification(
                r, "complaint_message",
                f"{name} wrote on the complaint '{complaint.get('subject')}': {text[:80]}{'…' if len(text) > 80 else ''}",
                {"complaint_id": complaint_id, "subject": complaint.get("subject"), "sender": uid})
        return JSONResponse({"success": True, "message": "Message sent", "status": complaint.get("status"),
                             "messages": complaint_thread(complaint, uid)})
    except Exception as e:
        logger.error(f"Error adding complaint message: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to send the message"})


@router.get("/{complaint_id}")
async def get_complaint(request: Request, complaint_id: str):
    """Get a specific complaint by ID"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        complaints = db.get_collection("complaints")
        complaint = None
        for c in complaints:
            if c.get("_id") == complaint_id:
                complaint = c
                break
        
        if not complaint:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Complaint not found"}
            )
        
        user_id = current_user.get("user_id")
        user_category = current_user.get("user_category", "")
        
        if user_category == "Super Administrator":
            return JSONResponse({
                "success": True,
                "complaint": complaint
            })
        
        if not is_complaint_visible_to_user(complaint, user_id):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You don't have permission to view this complaint"}
            )
        
        return JSONResponse({
            "success": True,
            "complaint": complaint
        })
        
    except Exception as e:
        logger.error(f"Error getting complaint: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# UPDATE COMPLAINT (Admin/Agent)
# ============================================
@router.put("/{complaint_id}")
async def update_complaint(request: Request, complaint_id: str):
    """Update a complaint (status, cost, comment)"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        user_category = current_user.get("user_category", "")
        user_id = current_user.get("user_id")
        
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        complaints = db.get_collection("complaints")
        complaint = None
        complaint_index = -1
        for idx, c in enumerate(complaints):
            if c.get("_id") == complaint_id:
                complaint = c
                complaint_index = idx
                break
        
        if not complaint:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Complaint not found"}
            )
        
        assignee_id = complaint.get("assignee_id")
        property_id = complaint.get("property_id")
        
        can_update = False
        
        if user_id == assignee_id:
            can_update = True
        
        if user_category == "Super Administrator":
            can_update = True
        if user_category == "Administrator" and is_complaint_visible_to_user(complaint, user_id):
            can_update = True
        
        if property_id:
            properties = db.get_collection("properties")
            for p in properties:
                if p.get("_id") == property_id or p.get("id") == property_id:
                    if p.get("created_by") == user_id:
                        can_update = True
                    break
        
        if not can_update:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You don't have permission to update this complaint"}
            )
        
        body = await request.json()
        new_status = body.get("status")
        cost = body.get("cost")
        admin_comment = body.get("admin_comment")
        
        valid_statuses = ["unattended", "contacted", "in_progress", "completed"]
        if new_status and new_status not in valid_statuses:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": f"Invalid status. Must be one of: {', '.join(valid_statuses)}"}
            )
        
        if new_status:
            complaint["status"] = new_status
            if new_status != "unattended":
                complaint["escalated"] = False
                complaint["escalation_level"] = 0
        
        if cost is not None:
            complaint["cost"] = float(cost)
        
        if admin_comment is not None:
            if admin_comment.strip() and admin_comment.strip() != (complaint.get("admin_comment") or "").strip():
                complaint.setdefault("messages", []).append({
                    "_id": new_id("cmsg"), "sender_id": user_id,
                    "sender_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or user_id,
                    "role": "staff", "message": admin_comment.strip(), "created_at": datetime.now().isoformat(),
                })
            complaint["admin_comment"] = admin_comment
        
        complaint["updated_at"] = datetime.now().isoformat()
        
        data = db.get_data()
        data["complaints"][complaint_index] = complaint
        mark_complaint_treated(data, complaint_id, user_id)
        success = db.update_data(data)
        
        if success:
            tenant_id = complaint.get("tenant_id")
            if tenant_id:
                status_labels = {
                    "unattended": "Unattended",
                    "contacted": "Contacted Tenant",
                    "in_progress": "In Progress",
                    "completed": "Completed - Awaiting Your Confirmation"
                }
                status_label = status_labels.get(complaint.get("status"), complaint.get("status"))
                
                if complaint.get("status") == "completed":
                    message = f"📋 Your complaint '{complaint.get('subject')}' has been marked as COMPLETED. Please confirm if it has been resolved."
                    notification_type = "complaint_completed"
                else:
                    message = f"📋 Your complaint '{complaint.get('subject')}' has been updated to: {status_label}"
                    notification_type = "complaint_updated"
                
                if admin_comment:
                    message += f"\n\nNote: {admin_comment}"
                message += "\n\nTap to open the conversation and reply."
                if complaint.get("cost", 0) > 0:
                    message += f"\n\n💰 Cost: ₦{complaint.get('cost', 0)}"
                
                create_notification(
                    tenant_id,
                    notification_type,
                    message,
                    {
                        "complaint_id": complaint_id,
                        "status": complaint.get("status"),
                        "cost": complaint.get("cost", 0)
                    }
                )
            
            if complaint.get("cost", 0) > 0 and complaint.get("status") == "completed":
                expense_description = f"Complaint Resolution: {complaint.get('subject', 'Unknown')}"
                record_expense(
                    description=expense_description,
                    amount=complaint.get("cost", 0),
                    category="Complaint Resolution",
                    complaint_id=complaint_id,
                    created_by=current_user.get("user_id")
                )
                logger.info(f"Expense recorded for complaint {complaint_id}: ₦{complaint.get('cost', 0)}")
            
            return JSONResponse({
                "success": True,
                "message": "Complaint updated successfully",
                "complaint": complaint
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to update complaint"}
            )
            
    except Exception as e:
        logger.error(f"Error updating complaint: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# CONFIRM RESOLUTION (Tenant)
# ============================================
@router.post("/confirm_resolution")
async def confirm_resolution(request: Request):
    """Tenant confirms if a complaint has been resolved"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        if current_user.get("user_category") != "Tenant":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only tenants can confirm resolution"}
            )
        
        body = await request.json()
        complaint_id = body.get("complaint_id")
        resolved = body.get("resolved")
        
        if not complaint_id:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Complaint ID is required"}
            )
        
        if resolved is None:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Resolved status is required (true/false)"}
            )
        
        complaints = db.get_collection("complaints")
        complaint = None
        complaint_index = -1
        for idx, c in enumerate(complaints):
            if c.get("_id") == complaint_id:
                complaint = c
                complaint_index = idx
                break
        
        if not complaint:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Complaint not found"}
            )
        
        if complaint.get("tenant_id") != current_user.get("user_id"):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You can only confirm resolution for your own complaints"}
            )
        
        if complaint.get("status") != "completed":
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Complaint must be in 'completed' status before confirming resolution"}
            )
        
        complaint["resolved"] = resolved
        if resolved:
            complaint["status"] = "resolved"
        else:
            complaint["status"] = "not_resolved"
        complaint["updated_at"] = datetime.now().isoformat()
        complaint.setdefault("messages", []).append({
            "_id": new_id("cmsg"), "sender_id": current_user.get("user_id"),
            "sender_name": complaint.get("tenant_name") or current_user.get("user_id"), "role": "tenant",
            "message": "Confirmed: the problem is resolved." if resolved else "The problem is NOT resolved yet.",
            "created_at": datetime.now().isoformat(), "kind": "confirmation",
        })
        
        data = db.get_data()
        data["complaints"][complaint_index] = complaint
        mark_complaint_treated(data, complaint_id, current_user.get("user_id"))
        success = db.update_data(data)
        
        if success:
            assignee_id = complaint.get("assignee_id")
            if assignee_id:
                resolution_status = "✅ RESOLVED" if resolved else "❌ NOT RESOLVED"
                create_notification(
                    assignee_id,
                    "complaint_resolution_confirmed",
                    f"📋 Tenant has confirmed complaint '{complaint.get('subject')}' as: {resolution_status}",
                    {
                        "complaint_id": complaint_id,
                        "resolved": resolved,
                        "tenant_id": current_user.get("user_id")
                    }
                )
            
            if resolved:
                property_id = complaint.get("property_id")
                if property_id:
                    properties = db.get_collection("properties")
                    for p in properties:
                        if p.get("_id") == property_id or p.get("id") == property_id:
                            admin_id = p.get("created_by")
                            if admin_id:
                                create_notification(
                                    admin_id,
                                    "complaint_resolved",
                                    f"✅ Complaint '{complaint.get('subject')}' has been confirmed as RESOLVED by the tenant.",
                                    {
                                        "complaint_id": complaint_id,
                                        "tenant_id": current_user.get("user_id")
                                    }
                                )
                            break
            
            return JSONResponse({
                "success": True,
                "message": f"Complaint marked as {'resolved' if resolved else 'not resolved'}",
                "complaint": complaint
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to update complaint"}
            )
            
    except Exception as e:
        logger.error(f"Error confirming resolution: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

