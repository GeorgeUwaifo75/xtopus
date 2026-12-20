from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from typing import Optional
from datetime import datetime
import logging
import uuid
import os
import requests

router = APIRouter()
logger = logging.getLogger(__name__)

from database import db
from rent import rent_terms, period_at_signing
from security import security
from notify import send_emailjs_notification, create_notification
from access import can_manage_property, managed_property_ids
from database import new_id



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
# CREATE AGREEMENT / CONTRACT
# ============================================
# An agreement can be created before the property has a tenant (status
# "unassigned"), for example straight after the property is created. A tenant
# is attached later with POST /attach_tenant, which then works exactly like
# creating the agreement for that tenant: they are notified and asked to sign.

def _date_ok(value):
    try:
        return datetime.fromisoformat(str(value)[:10]).date()
    except (TypeError, ValueError):
        return None


def _tenant_assigned_to(tenant_user, property_item, property_id):
    return (tenant_user.get("assigned_property_id") == property_id
            or property_item.get("occupied_by") == tenant_user.get("user_id"))


def _link_agreement_to_tenant(agreement, tenant_user, property_item, current_user):
    """Point the tenant at the agreement and tell them to sign it."""
    tenant_id = tenant_user.get("user_id")
    rent_amount = agreement.get("rent_amount")
    updates = {"agreement_id": agreement["_id"], "agreement_status": "pending"}
    # While rent is still unpaid, the agreement's rent becomes the amount the
    # tenant pays, so the agreement and the payment can't disagree.
    if tenant_user.get("tenant_status") == "pending_payment":
        updates["rent_amount"] = float(rent_amount)
    db.update_collection_item("users", tenant_user.get("_id"), updates)
    db.update_collection_item("properties", property_item.get("_id") or property_item.get("id"),
                              {"agreement_id": agreement["_id"], "agreement_status": "pending"})
    paid = tenant_user.get("tenant_status") == "pending_agreement" or tenant_user.get("payment_status") == "paid"
    if paid:
        next_text = "Your rent is already paid, so signing activates your tenancy."
    else:
        next_text = (f"After signing, pay your rent of {float(rent_amount):,.0f} from your dashboard. "
                     "Your tenancy becomes active once the agreement is signed and the rent is paid.")
    create_notification(
        tenant_id, "agreement_created",
        f"Your tenancy agreement for '{property_item.get('name')}' is ready. Please review and sign it on your dashboard. {next_text}",
        {"agreement_id": agreement["_id"], "property_name": property_item.get("name"), "rent_amount": rent_amount})
    send_emailjs_notification(
        tenant_user.get("email"),
        "Xtopus - Tenancy Agreement Ready for Signing",
        f"""Hello {tenant_user.get('first_name', 'Tenant')},

A tenancy agreement has been prepared for the property '{property_item.get('name')}'.

Agreement Details:
- Property: {property_item.get('name')}
- Rental Period: {agreement.get('start_date')} to {agreement.get('end_date')}
- Rent: {float(rent_amount):,.0f}

Please sign in to review and sign the agreement.
{next_text}

Regards,
Xtopus Team
""")
    create_notification(
        current_user.get("user_id"), "agreement_created",
        f"Agreement for '{property_item.get('name')}' sent to {tenant_id} for signing.",
        {"agreement_id": agreement["_id"], "property_name": property_item.get("name")})


# ============================================
# NEXT STEP AFTER A TENANCY IS APPROVED
# An approved tenant needs an agreement for their property: either one that
# is waiting for a tenant ("attach") or a new one ("create").
# ============================================
def tenancy_agreement_step(data: dict, tenant_id: str, property_id: str) -> dict:
    agreements = data.get("agreements", [])
    linked = [a for a in agreements if a.get("tenant_id") == tenant_id and a.get("property_id") == property_id
              and a.get("status") not in ("terminated", "cancelled")]
    if linked:
        a = sorted(linked, key=lambda a: a.get("created_at") or "")[-1]
        return {"step": "linked", "agreement_id": a.get("_id"), "signed": bool(a.get("signed"))}
    waiting = [a for a in agreements if a.get("property_id") == property_id and a.get("status") == "unassigned"]
    if waiting:
        return {"step": "attach", "agreements": [
            {"_id": a.get("_id"), "name": a.get("name"), "rent_amount": a.get("rent_amount"),
             "start_date": a.get("start_date"), "end_date": a.get("end_date")}
            for a in sorted(waiting, key=lambda a: a.get("created_at") or "", reverse=True)]}
    return {"step": "create"}


def tenancy_summary(data: dict, tenant: dict, property_item: dict) -> dict:
    pid = property_item.get("_id") or property_item.get("id")
    return {
        "user_id": tenant.get("user_id"),
        "user_name": f"{tenant.get('first_name', '')} {tenant.get('last_name', '')}".strip() or tenant.get("user_id"),
        "property_id": pid,
        "property_name": property_item.get("name"),
        "rent_amount": tenant.get("rent_amount") or property_item.get("price"),
        "rental_start_date": tenant.get("rental_start_date"),
        "rental_end_date": tenant.get("rental_end_date"),
        "tenant_status": tenant.get("tenant_status"),
        "next": tenancy_agreement_step(data, tenant.get("user_id"), pid),
    }


@router.get("/tenancies_needing_agreement")
async def tenancies_needing_agreement(request: Request):
    """Approved tenants on properties this administrator manages who have no
    agreement yet, with what to do next (attach or create)."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        if current_user.get("user_category") not in ("Super Administrator", "Administrator"):
            return JSONResponse({"success": True, "tenancies": [], "count": 0})
        data = db.get_data()
        users = data.get("users", [])
        props = {p.get("_id") or p.get("id"): p for p in data.get("properties", [])}
        out = []
        for u in users:
            if u.get("user_category") != "Tenant" or u.get("tenant_status") not in ("pending_payment", "pending_agreement"):
                continue
            p = props.get(u.get("assigned_property_id"))
            if not p or not can_manage_property(current_user, p, users):
                continue
            t = tenancy_summary(data, u, p)
            if t["next"]["step"] != "linked":
                out.append(t)
        return JSONResponse({"success": True, "tenancies": out, "count": len(out)})
    except Exception as e:
        logger.error(f"Error listing tenancies needing agreements: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to load"})


@router.post("/create_agreement")
async def create_agreement(request: Request):
    """Create a tenancy agreement. tenant_id is optional: without it the
    agreement is saved for the property and a tenant is attached later."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        if current_user.get("user_category", "") not in ["Super Administrator", "Administrator"]:
            return JSONResponse(status_code=403, content={"success": False, "detail": "Only Administrators can create agreements"})

        body = await request.json()
        property_id = body.get("property_id")
        tenant_id = (body.get("tenant_id") or "").strip() or None
        start_date = body.get("start_date") or None
        end_date = body.get("end_date") or None
        rent_amount = body.get("rent_amount")
        terms = body.get("terms")
        name = (body.get("name") or "").strip()

        if not all([property_id, rent_amount, terms]):
            return JSONResponse(status_code=400, content={"success": False, "detail": "Property, rent amount and terms are required"})
        # A tenancy needs its dates; an agreement waiting for a tenant may leave them for later
        if tenant_id and not (start_date and end_date):
            return JSONResponse(status_code=400, content={"success": False, "detail": "Start and end dates are required when a tenant is selected"})
        if (start_date or end_date):
            s_d, e_d = _date_ok(start_date), _date_ok(end_date)
            if (start_date and not s_d) or (end_date and not e_d):
                return JSONResponse(status_code=400, content={"success": False, "detail": "Dates must be valid (YYYY-MM-DD)"})
            if s_d and e_d and e_d <= s_d:
                return JSONResponse(status_code=400, content={"success": False, "detail": "End date must be after the start date"})
        try:
            if float(rent_amount) <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return JSONResponse(status_code=400, content={"success": False, "detail": "Rent amount must be a positive number"})

        properties = db.get_collection("properties")
        property_item = next((p for p in properties if p.get("_id") == property_id or p.get("id") == property_id), None)
        if not property_item:
            return JSONResponse(status_code=404, content={"success": False, "detail": "Property not found"})

        users = db.get_collection("users")
        # Administrators may only act on properties they manage
        if not can_manage_property(current_user, property_item, users):
            return JSONResponse(status_code=403, content={"success": False, "detail": "You can only manage documents for properties you manage"})

        tenant_user = None
        if tenant_id:
            tenant_user = next((u for u in users if u.get("user_id") == tenant_id), None)
            if not tenant_user:
                return JSONResponse(status_code=404, content={"success": False, "detail": "Tenant not found"})
            if not _tenant_assigned_to(tenant_user, property_item, property_id):
                return JSONResponse(status_code=400, content={"success": False, "detail": "This tenant is not assigned to the selected property"})

        agreement_id = new_id("agr")
        now = datetime.now().isoformat()
        agreement = {
            "_id": agreement_id,
            "id": agreement_id,
            "name": name or f"Agreement - {property_item.get('name')}",
            "property_id": property_id,
            "property_name": property_item.get("name"),
            "tenant_id": tenant_id,
            "tenant_name": (f"{tenant_user.get('first_name', '')} {tenant_user.get('last_name', '')}".strip() or tenant_id) if tenant_user else None,
            "tenant_email": tenant_user.get("email") if tenant_user else None,
            "start_date": start_date,
            "end_date": end_date,
            "rent_amount": float(rent_amount),
            "terms": terms,
            "status": "pending" if tenant_user else "unassigned",  # unassigned, pending, signed, ...
            "signed": False,
            "signed_at": None,
            "created_by": current_user.get("user_id"),
            "created_by_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
            "created_at": now,
            "updated_at": now,
        }

        data = db.get_data()
        data.setdefault("agreements", []).append(agreement)
        if not db.update_data(data):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to create agreement"})

        if tenant_user:
            _link_agreement_to_tenant(agreement, tenant_user, property_item, current_user)
            message = "Agreement created and sent to the tenant for signing"
        else:
            db.update_collection_item("properties", property_item.get("_id") or property_item.get("id"),
                                      {"agreement_id": agreement_id, "agreement_status": "unassigned"})
            message = "Agreement saved. Attach a tenant to it from Agreements when the property is let."
        return JSONResponse({"success": True, "message": message, "agreement": agreement})

    except Exception as e:
        logger.error(f"Error creating agreement: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": str(e)})


def _agreement_for_admin(request, agreement_id):
    """(current_user, data, agreement, property_item, users) or a JSONResponse error."""
    current_user = get_current_user(request)
    if not current_user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    if current_user.get("user_category", "") not in ["Super Administrator", "Administrator"]:
        return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
    data = db.get_data()
    agreement = next((a for a in data.get("agreements", []) if agreement_id and agreement_id in (a.get("_id"), a.get("id"))), None)
    if not agreement:
        return JSONResponse(status_code=404, content={"success": False, "detail": "Agreement not found"})
    property_item = next((p for p in data.get("properties", []) if agreement.get("property_id") in (p.get("_id"), p.get("id"))), None)
    if not property_item:
        return JSONResponse(status_code=404, content={"success": False, "detail": "The agreement's property no longer exists"})
    users = data.get("users", [])
    if not can_manage_property(current_user, property_item, users):
        return JSONResponse(status_code=403, content={"success": False, "detail": "You can only manage documents for properties you manage"})
    return current_user, data, agreement, property_item, users


@router.get("/eligible_tenants/{agreement_id}")
async def eligible_tenants(request: Request, agreement_id: str):
    """Tenants who can be attached to an agreement: those assigned to its property."""
    try:
        found = _agreement_for_admin(request, agreement_id)
        if isinstance(found, JSONResponse):
            return found
        _, _, agreement, property_item, users = found
        pid = agreement.get("property_id")
        tenants = [{
            "user_id": u.get("user_id"),
            "name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id"),
            "tenant_status": u.get("tenant_status"),
            "rental_start_date": u.get("rental_start_date"),
            "rental_end_date": u.get("rental_end_date"),
            "has_agreement": bool(u.get("agreement_id")) and u.get("agreement_id") != agreement.get("_id"),
        } for u in users if u.get("user_category") == "Tenant" and _tenant_assigned_to(u, property_item, pid)]
        return JSONResponse({"success": True, "tenants": tenants, "property_name": property_item.get("name"), "property_id": pid})
    except Exception as e:
        logger.error(f"Error listing eligible tenants: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": str(e)})


@router.post("/attach_tenant")
async def attach_tenant(request: Request):
    """Attach a tenant to an agreement that was created without one."""
    try:
        body = await request.json()
        found = _agreement_for_admin(request, body.get("agreement_id"))
        if isinstance(found, JSONResponse):
            return found
        current_user, data, agreement, property_item, users = found
        if agreement.get("status") != "unassigned" or agreement.get("tenant_id"):
            return JSONResponse(status_code=400, content={"success": False, "detail": "This agreement already has a tenant"})

        tenant_user = next((u for u in users if u.get("user_id") == body.get("tenant_id")), None)
        if not tenant_user or tenant_user.get("user_category") != "Tenant":
            return JSONResponse(status_code=404, content={"success": False, "detail": "Tenant not found"})
        if not _tenant_assigned_to(tenant_user, property_item, agreement.get("property_id")):
            return JSONResponse(status_code=400, content={"success": False, "detail": "This tenant is not assigned to the agreement's property"})

        # Dates: the ones given now, else the agreement's, else the tenancy's
        start_date = body.get("start_date") or agreement.get("start_date") or tenant_user.get("rental_start_date")
        end_date = body.get("end_date") or agreement.get("end_date") or tenant_user.get("rental_end_date")
        s_d, e_d = _date_ok(start_date), _date_ok(end_date)
        if not (s_d and e_d):
            return JSONResponse(status_code=400, content={"success": False, "detail": "Start and end dates are required"})
        if e_d <= s_d:
            return JSONResponse(status_code=400, content={"success": False, "detail": "End date must be after the start date"})

        agreement.update({
            "tenant_id": tenant_user.get("user_id"),
            "tenant_name": f"{tenant_user.get('first_name', '')} {tenant_user.get('last_name', '')}".strip() or tenant_user.get("user_id"),
            "tenant_email": tenant_user.get("email"),
            "start_date": s_d.isoformat(),
            "end_date": e_d.isoformat(),
            "status": "pending",
            "attached_by": current_user.get("user_id"),
            "attached_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        })
        if not db.update_data(data):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to save the agreement"})
        _link_agreement_to_tenant(agreement, tenant_user, property_item, current_user)
        return JSONResponse({"success": True, "message": f"Agreement sent to {agreement['tenant_name']} for signing", "agreement": agreement})
    except Exception as e:
        logger.error(f"Error attaching tenant: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": str(e)})


# ============================================
# CREATE WARNING LETTER
# ============================================
@router.post("/create_warning")
async def create_warning(request: Request):
    """Create a warning letter for a tenant"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Check if user has permission
        user_category = current_user.get("user_category", "")
        if user_category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only Administrators can send warnings"}
            )
        
        body = await request.json()
        property_id = body.get("property_id")
        tenant_id = body.get("tenant_id")
        subject = body.get("subject")
        warning_body = body.get("body")
        warning_date = body.get("date")
        
        # Validate required fields
        if not all([property_id, tenant_id, subject, warning_body, warning_date]):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "All fields are required"}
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
        
        # Find tenant
        users = db.get_collection("users")
        tenant_user = None
        for u in users:
            if u.get("user_id") == tenant_id:
                tenant_user = u
                break
        
        if not tenant_user:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Tenant not found"}
            )
        
        # Administrators may only act on properties they manage, and only for
        # the tenant actually assigned to that property.
        if not can_manage_property(current_user, property_item, users):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You can only manage documents for properties you manage"}
            )
        if tenant_user.get("assigned_property_id") != property_id and property_item.get("occupied_by") != tenant_id:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "This tenant is not assigned to the selected property"}
            )
        
        # Create warning letter
        warning_id = new_id("warn")
        
        warning = {
            "_id": warning_id,
            "id": warning_id,
            "property_id": property_id,
            "property_name": property_item.get("name"),
            "tenant_id": tenant_id,
            "tenant_name": f"{tenant_user.get('first_name', '')} {tenant_user.get('last_name', '')}".strip() or tenant_id,
            "tenant_email": tenant_user.get("email"),
            "subject": subject,
            "body": warning_body,
            "date": warning_date,
            "status": "sent",
            "created_by": current_user.get("user_id"),
            "created_by_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
            "created_at": datetime.now().isoformat()
        }
        
        # Store in database
        data = db.get_data()
        if "warnings" not in data:
            data["warnings"] = []
        data["warnings"].append(warning)
        success = db.update_data(data)
        
        if success:
            # Notify the tenant
            create_notification(
                tenant_id,
                "warning_received",
                f"⚠️ A warning letter regarding '{property_item.get('name')}' has been issued. Subject: {subject}",
                {
                    "warning_id": warning_id,
                    "property_name": property_item.get("name"),
                    "subject": subject
                }
            )
            
            # Send email to tenant
            email_body = f"""
Hello {tenant_user.get('first_name', 'Tenant')},

A warning letter has been issued regarding your tenancy at '{property_item.get('name')}'.

Subject: {subject}

Message:
{warning_body}

Date: {warning_date}

Please take appropriate action and contact the management if you have any questions.

Regards,
Xtopus Team
"""
            send_emailjs_notification(
                tenant_user.get("email"),
                f"Xtopus - Warning Letter: {subject}",
                email_body
            )
            
            # Notify the admin
            create_notification(
                current_user.get("user_id"),
                "warning_sent",
                f"⚠️ Warning sent to {tenant_id} - Subject: {subject}",
                {
                    "warning_id": warning_id,
                    "tenant_id": tenant_id
                }
            )
            
            return JSONResponse({
                "success": True,
                "message": "Warning letter sent successfully",
                "warning": warning
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to send warning"}
            )
            
    except Exception as e:
        logger.error(f"Error creating warning: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# CREATE EVICTION NOTICE
# ============================================
@router.post("/create_eviction")
async def create_eviction(request: Request):
    """Create an eviction notice for a tenant"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Check if user has permission
        user_category = current_user.get("user_category", "")
        if user_category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only Administrators can issue eviction notices"}
            )
        
        body = await request.json()
        property_id = body.get("property_id")
        tenant_id = body.get("tenant_id")
        reason = body.get("reason")
        eviction_date = body.get("eviction_date")
        details = body.get("details", "")
        
        # Validate required fields
        if not all([property_id, tenant_id, reason, eviction_date]):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "All required fields must be filled"}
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
        
        # Find tenant
        users = db.get_collection("users")
        tenant_user = None
        for u in users:
            if u.get("user_id") == tenant_id:
                tenant_user = u
                break
        
        if not tenant_user:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Tenant not found"}
            )
        
        # Administrators may only act on properties they manage, and only for
        # the tenant actually assigned to that property.
        if not can_manage_property(current_user, property_item, users):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You can only manage documents for properties you manage"}
            )
        if tenant_user.get("assigned_property_id") != property_id and property_item.get("occupied_by") != tenant_id:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "This tenant is not assigned to the selected property"}
            )
        
        # Create eviction notice
        eviction_id = new_id("evict")
        
        eviction = {
            "_id": eviction_id,
            "id": eviction_id,
            "property_id": property_id,
            "property_name": property_item.get("name"),
            "tenant_id": tenant_id,
            "tenant_name": f"{tenant_user.get('first_name', '')} {tenant_user.get('last_name', '')}".strip() or tenant_id,
            "tenant_email": tenant_user.get("email"),
            "reason": reason,
            "eviction_date": eviction_date,
            "details": details,
            "status": "issued",  # issued, contested, executed
            "created_by": current_user.get("user_id"),
            "created_by_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
            "created_at": datetime.now().isoformat()
        }
        
        # Store in database
        data = db.get_data()
        if "evictions" not in data:
            data["evictions"] = []
        data["evictions"].append(eviction)
        success = db.update_data(data)
        
        if success:
            # Update tenant status
            for u in users:
                if u.get("user_id") == tenant_id:
                    db.update_collection_item("users", u.get("_id"), {
                        "eviction_status": "issued", "eviction_id": eviction_id, "eviction_date": eviction_date})
                    break
            
            # Notify the tenant
            create_notification(
                tenant_id,
                "eviction_issued",
                f"🚫 An eviction notice has been issued for '{property_item.get('name')}'. Reason: {reason}",
                {
                    "eviction_id": eviction_id,
                    "property_name": property_item.get("name"),
                    "reason": reason,
                    "eviction_date": eviction_date
                }
            )
            
            # Send email to tenant
            email_body = f"""
Hello {tenant_user.get('first_name', 'Tenant')},

An EVICTION NOTICE has been issued regarding your tenancy at '{property_item.get('name')}'.

Reason for Eviction:
{reason}

Eviction Date: {eviction_date}

Additional Details:
{details or 'No additional details provided.'}

Please take immediate action. If you wish to contest this eviction, please contact management as soon as possible.

Regards,
Xtopus Team
"""
            send_emailjs_notification(
                tenant_user.get("email"),
                f"Xtopus - EVICTION NOTICE: {reason}",
                email_body
            )
            
            # Notify all admins
            admins = [u for u in users if u.get("user_category") in ["Super Administrator", "Administrator"]]
            for admin in admins:
                if admin.get("user_id") != current_user.get("user_id"):
                    create_notification(
                        admin.get("user_id"),
                        "eviction_issued",
                        f"🚫 Eviction notice issued for {tenant_id} - Property: {property_item.get('name')}",
                        {
                            "eviction_id": eviction_id,
                            "tenant_id": tenant_id,
                            "property_name": property_item.get("name")
                        }
                    )
            
            return JSONResponse({
                "success": True,
                "message": "Eviction notice issued successfully",
                "eviction": eviction
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to issue eviction notice"}
            )
            
    except Exception as e:
        logger.error(f"Error creating eviction: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# GET AGREEMENT STATUS
# ============================================
@router.get("/get_agreement_status/{agreement_id}")
async def get_agreement_status(request: Request, agreement_id: str):
    """Get the status of a specific agreement"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        data = db.get_data()
        agreements = data.get("agreements", [])
        
        agreement = None
        for a in agreements:
            if a.get("_id") == agreement_id or a.get("id") == agreement_id:
                agreement = a
                break
        
        if not agreement:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Agreement not found"}
            )
        
        uid = current_user.get("user_id")
        allowed = uid in (agreement.get("tenant_id"), agreement.get("created_by"))
        if not allowed:
            prop = next((p for p in data.get("properties", [])
                         if agreement.get("property_id") in (p.get("_id"), p.get("id"))), None)
            allowed = can_manage_property(current_user, prop, data.get("users", []))
        if not allowed:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        preview = None
        if not agreement.get("signed"):
            preview = _signing_period(db.get_data(), agreement)
        return JSONResponse({
            "success": True,
            "signing_period": preview,
            "agreement": agreement
        })
        
    except Exception as e:
        logger.error(f"Error getting agreement status: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# SIGN AGREEMENT (Tenant)
# ============================================
def _long(iso) -> str:
    try:
        d = datetime.strptime(str(iso)[:10], "%Y-%m-%d")
        return f"{d.day} {d.strftime('%b %Y')}"
    except (TypeError, ValueError):
        return str(iso or "")


def _signing_period(data: dict, agreement: dict) -> dict:
    """The period that applies if the tenant signs today (see period_at_signing)."""
    pid = agreement.get("property_id")
    prop = next((p for p in data.get("properties", []) if pid in (p.get("_id"), p.get("id"))), None)
    months = rent_terms(prop)["rent_months"] if prop else None
    if not months:
        # No property terms: keep the agreement's own length
        try:
            s_d = datetime.strptime(str(agreement.get("start_date"))[:10], "%Y-%m-%d")
            e_d = datetime.strptime(str(agreement.get("end_date"))[:10], "%Y-%m-%d")
            months = max(1, min(12, round((e_d - s_d).days / 30.4)))
        except (TypeError, ValueError):
            months = 12
    return {**period_at_signing(agreement.get("start_date"), agreement.get("end_date"), months), "months": months}


@router.post("/sign_agreement")
async def sign_agreement(request: Request):
    """Tenant signs an agreement"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        body = await request.json()
        agreement_id = body.get("agreement_id")
        
        if not agreement_id:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Agreement ID is required"}
            )
        
        data = db.get_data()
        agreements = data.get("agreements", [])
        
        agreement = None
        agreement_index = None
        for i, a in enumerate(agreements):
            if a.get("_id") == agreement_id or a.get("id") == agreement_id:
                agreement = a
                agreement_index = i
                break
        
        if not agreement:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Agreement not found"}
            )
        
        # Check if the current user is the tenant
        if agreement.get("tenant_id") != current_user.get("user_id"):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You are not authorized to sign this agreement"}
            )
        
        if agreement.get("signed"):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "This agreement has already been signed"}
            )
        
        # The tenancy period starts when the tenant actually signs, if the
        # planned start has already passed (planned dates are kept for the record)
        period = _signing_period(data, agreement)
        if period["adjusted"]:
            agreement["planned_start_date"] = agreement.get("start_date")
            agreement["planned_end_date"] = agreement.get("end_date")
            agreement["start_date"] = period["start_date"]
            agreement["end_date"] = period["end_date"]
            agreement["dates_adjusted_at_signing"] = True

        # Update agreement
        agreement["signed"] = True
        agreement["signed_at"] = datetime.now().isoformat()
        agreement["status"] = "signed"
        agreement["updated_at"] = datetime.now().isoformat()
        
        data["agreements"][agreement_index] = agreement
        success = db.update_data(data)
        
        if success:
            # Update user
            users = db.get_collection("users")
            for u in users:
                if u.get("user_id") == current_user.get("user_id"):
                    u["agreement_status"] = "signed"
                    if u.get("assigned_property_id") in (None, agreement.get("property_id")):
                        # The tenancy runs for the signed period
                        u["rental_start_date"] = agreement.get("start_date")
                        u["rental_end_date"] = agreement.get("end_date")
                    
                    # If rent payment was already confirmed and this tenant
                    # was only waiting on the signature, the assignment is
                    # now complete - finalize activation here.
                    if u.get("tenant_status") == "pending_agreement" and \
                            u.get("assigned_property_id") in (None, agreement.get("property_id")):
                        u["tenant_status"] = "active"
                        u["rental_start_date"] = agreement.get("start_date")
                        u["rental_end_date"] = agreement.get("end_date")
                        u["tenant_activated_by"] = "System (Agreement Signed)"
                        u["tenant_activated_at"] = datetime.now().isoformat()
                        u["awaiting_agreement_signature"] = False
                        
                        create_notification(
                            u.get("user_id"),
                            "tenant_assignment_completed",
                            f"🎉 Your tenancy for '{agreement.get('property_name')}' is now fully active - payment and agreement are both confirmed."
                        )
                        assigned_by = u.get("tenant_assigned_by")
                        if assigned_by:
                            create_notification(
                                assigned_by,
                                "tenant_assignment_completed",
                                f"✅ {u.get('user_id')} has signed the agreement for '{agreement.get('property_name')}' and their tenancy is now active."
                            )
                    
                    db.update_collection_item("users", u.get("_id"), u)
                    break
            
            # Update property
            properties = db.get_collection("properties")
            property_id = agreement.get("property_id")
            for p in properties:
                if p.get("_id") == property_id or p.get("id") == property_id:
                    p["agreement_status"] = "signed"
                    if p.get("occupied_by") in (None, current_user.get("user_id")) and agreement.get("start_date"):
                        p["rental_start_date"] = agreement.get("start_date")
                        p["rental_end_date"] = agreement.get("end_date")
                    db.update_collection_item("properties", p.get("_id"), p)
                    break
            
            # Notify the admin
            created_by = agreement.get("created_by")
            if created_by:
                create_notification(
                    created_by,
                    "agreement_signed",
                    f"✅ Tenant {current_user.get('user_id')} has signed the agreement for '{agreement.get('property_name')}'"
                    + (f". The tenancy now runs {_long(agreement.get('start_date'))} to {_long(agreement.get('end_date'))} (planned start {_long(agreement.get('planned_start_date'))} had passed)."
                       if agreement.get("dates_adjusted_at_signing") and period["adjusted"] else ""),
                    {
                        "agreement_id": agreement_id,
                        "tenant_id": current_user.get("user_id"),
                        "property_name": agreement.get("property_name")
                    }
                )
            
            return JSONResponse({
                "success": True,
                "message": f"Agreement signed. Your tenancy runs {_long(agreement.get('start_date'))} to {_long(agreement.get('end_date'))}.",
                "dates_adjusted": period["adjusted"],
                "agreement": agreement
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to sign agreement"}
            )
            
    except Exception as e:
        logger.error(f"Error signing agreement: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# GET ALL AGREEMENTS
# ============================================
@router.get("/get_all_agreements")
async def get_all_agreements(request: Request):
    """Get all agreements for management"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        user_category = current_user.get("user_category", "")
        if user_category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        data = db.get_data()
        agreements = data.get("agreements", [])
        managed = managed_property_ids(current_user, data)
        if managed is not None:
            agreements = [a for a in agreements if a.get("property_id") in managed]
        
        return JSONResponse({
            "success": True,
            "agreements": agreements,
            "count": len(agreements)
        })
        
    except Exception as e:
        logger.error(f"Error getting agreements: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )