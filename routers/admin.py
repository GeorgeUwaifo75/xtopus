from fastapi import APIRouter, HTTPException, Request, Response, UploadFile, File, Form
from fastapi.responses import JSONResponse
from typing import Optional, List
from datetime import datetime
import logging
import uuid
import os
import requests
import firebase_admin
from firebase_admin import credentials, storage, initialize_app
from firebase_admin import auth as firebase_auth
import tempfile
import json
import re
from rent import apply_rent_terms, rent_terms, rental_end_date
import base64

router = APIRouter()
logger = logging.getLogger(__name__)

from access import is_normal_account, NORMAL_ACCOUNT_MESSAGE, ACCOUNT_TYPES, team_owner_id, has_create_permission, can_use_building, can_edit_permissions, holds_permission, PERMISSION_KEYS, PERMISSION_LABELS, can_modify_item
from regions import validate_location, DEFAULT_COUNTRY
from database import db, new_id
from security import security, public_user
from access import (find_property as _find_property, can_manage_property as _can_manage_property,
                    managed_property_ids as _managed_property_ids,
                    report_property_ids, report_staff_ids, REPORT_CATEGORIES, landlord_ids, house_owner_id, users_in_scope, can_manage_account, is_protected_account)
from notify import send_emailjs_notification, create_notification
from models.user import UserCategory

# Firebase Storage bucket (bucket name is not a secret; credentials come from
# FIREBASE_CREDENTIALS_BASE64 / FIREBASE_CREDENTIALS_PATH / FIREBASE_PRIVATE_KEY)
FIREBASE_STORAGE_BUCKET = os.getenv('FIREBASE_STORAGE_BUCKET', 'giteksolhub-project.firebasestorage.app')




# ============================================
# FIREBASE INITIALIZATION (with Base64 support)
# ============================================



def initialize_firebase():
    """Initialize Firebase from environment variables"""
    try:
        # Check if Firebase is already initialized
        try:
            firebase_admin.get_app()
            logger.info("Firebase already initialized")
            return
        except ValueError:
            pass
        
        # Try Base64 encoded credentials first (for Render)
        firebase_cred_base64 = os.getenv('FIREBASE_CREDENTIALS_BASE64')
        if firebase_cred_base64:
            try:
                cred_json = base64.b64decode(firebase_cred_base64).decode('utf-8')
                cred_dict = json.loads(cred_json)
                cred = credentials.Certificate(cred_dict)
                firebase_admin.initialize_app(cred, {
                    'storageBucket': FIREBASE_STORAGE_BUCKET
                })
                logger.info("✅ Firebase initialized from Base64 credentials")
                return
            except Exception as e:
                logger.error(f"❌ Failed to initialize Firebase from Base64: {e}")
        
        # Try file-based initialization
        firebase_cred_path = os.getenv('FIREBASE_CREDENTIALS_PATH', 'firebase-credentials.json')
        if os.path.exists(firebase_cred_path):
            cred = credentials.Certificate(firebase_cred_path)
            firebase_admin.initialize_app(cred, {
                'storageBucket': FIREBASE_STORAGE_BUCKET
            })
            logger.info(f"✅ Firebase initialized from file: {firebase_cred_path}")
            return
        
        # Try individual environment variables
        private_key = os.getenv('FIREBASE_PRIVATE_KEY', '')
        if private_key:
            cred = credentials.Certificate({
                "type": "service_account",
                "project_id": FIREBASE_PROJECT_ID,
                "private_key_id": os.getenv('FIREBASE_PRIVATE_KEY_ID', ''),
                "private_key": private_key.replace('\\n', '\n'),
                "client_email": os.getenv('FIREBASE_CLIENT_EMAIL', ''),
                "client_id": os.getenv('FIREBASE_CLIENT_ID', ''),
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
                "client_x509_cert_url": os.getenv('FIREBASE_CLIENT_CERT_URL', '')
            })
            firebase_admin.initialize_app(cred, {
                'storageBucket': FIREBASE_STORAGE_BUCKET
            })
            logger.info("✅ Firebase initialized from environment variables")
            return
        
        logger.warning("❌ No Firebase credentials found.")
        
    except Exception as e:
        logger.error(f"❌ Firebase initialization error: {e}")

# Call the function
initialize_firebase()



# Allowed image types
ALLOWED_IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/gif', 'image/webp', 'image/jpg']
MAX_IMAGE_SIZE = 5 * 1024 * 1024
MAX_PHOTOS = 4

def upload_to_firebase(file: UploadFile, folder: str = "buildings") -> str:
    try:
        file_extension = file.filename.split('.')[-1] if '.' in file.filename else 'jpg'
        filename = f"{folder}/{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.{file_extension}"
        content = file.file.read()
        bucket = storage.bucket()
        blob = bucket.blob(filename)
        blob.upload_from_string(content, content_type=file.content_type)
        blob.make_public()
        return blob.public_url
    except Exception as e:
        logger.error(f"Failed to upload to Firebase: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to upload image: {str(e)}")

def filter_empty_uploads(photos: Optional[List[UploadFile]]) -> List[UploadFile]:
    """Browsers submit a file <input> as an empty part (filename='') when the
    user leaves it untouched, rather than omitting it entirely. Without this
    filter, edit forms that only touch text fields still send a bogus 'photo'
    that fails validation and gets misreported as a 500."""
    if not photos:
        return []
    return [p for p in photos if p.filename]


def validate_photos(photos: List[UploadFile]) -> None:
    if not photos:
        return
    if len(photos) > MAX_PHOTOS:
        raise HTTPException(status_code=400, detail=f"Maximum {MAX_PHOTOS} photos allowed")
    for photo in photos:
        if photo.content_type not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {photo.content_type}")
        content = photo.file.read(MAX_IMAGE_SIZE + 1)
        photo.file.seek(0)
        if len(content) > MAX_IMAGE_SIZE:
            raise HTTPException(status_code=400, detail=f"File too large: {photo.filename}")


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
# GET USERS FOR DROPDOWN (Fixed for Sub-Admins & Agents)
# ============================================
@router.get("/get_users_for_dropdown")
async def get_users_for_dropdown(request: Request):
    """Get regular users who are NOT assigned as tenants for dropdown selection"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Check if user has permission to assign tenants
        user_category = current_user.get("user_category", "")
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You do not have permission to assign tenants"}
            )
        
        all_users = db.get_collection("users")
        available_users = []
        
        for user in all_users:
            user_category = user.get("user_category", "User")
            tenant_status = user.get("tenant_status", "")
            
            # Skip users who are already tenants or pending
            if user_category == "Tenant" or tenant_status in ["pending", "active", "pending_payment"]:
                continue
            
            # Skip admin roles (but allow Agents and Sub-Admins to see regular users)
            # Regular users have category "User"
            if user_category not in ["User"]:
                continue
            
            available_users.append({
                "user_id": user.get("user_id"),
                "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user.get("user_id"),
                "email": user.get("email")
            })
        
        return JSONResponse({
            "success": True,
            "users": available_users
        })
        
    except Exception as e:
        logger.error(f"Error getting users for dropdown: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# REQUEST TENANT ASSIGNMENT (Agent/Sub-Admin/Admin)
# ============================================
@router.post("/request_tenant_assignment")
async def request_tenant_assignment(request: Request):
    """Agent, Sub-Administrator, or Administrator requests tenant assignment for a user"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Check if user has permission to request tenant assignments
        user_category = current_user.get("user_category", "")
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You do not have permission to request tenant assignments"}
            )
        
        body = await request.json()
        target_user_id = body.get("user_id")
        property_id = body.get("property_id")
        rental_start_date = body.get("rental_start_date")
        rental_end_date = body.get("rental_end_date")
        
        if not target_user_id or not property_id:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "User ID and Property ID are required"}
            )
        
        # Find target user
        users = db.get_collection("users")
        target_user = None
        for u in users:
            if u.get("user_id") == target_user_id:
                target_user = u
                break
        
        if not target_user:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "User not found"}
            )
        
        # Check if user is already a tenant
        if target_user.get("user_category") == "Tenant" or target_user.get("tenant_status") in ["active", "pending", "pending_payment"]:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "User is already a tenant or has a pending request"}
            )
        
        
        # Plan limits are the landlord's: count tenants assigned by the whole team
        user_id = current_user.get("user_id")
        users = db.get_collection("users")
        owner_id = team_owner_id(user_id, users)
        owner = next((u for u in users if u.get("user_id") == owner_id), current_user)
        payment_status = "paid" if user_category == "Super Administrator" else owner.get("payment_status", "free")
        existing_tenants = [u for u in users if u.get("user_category") == "Tenant"
                            and u.get("tenant_assigned_by") and team_owner_id(u.get("tenant_assigned_by"), users) == owner_id]
        
        # Check if free user has reached limit
        if payment_status != "paid" and len(existing_tenants) >= 1:
            return JSONResponse(
                status_code=403,
                content={
                    "success": False, 
                    "detail": "Free plan users can only assign 1 tenant. Please upgrade your plan to assign more."
                }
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
        
        # Only the property's own team (or the Super Admin) can assign tenants to it
        if not is_property_staff_check(current_user, property_item, users):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You can only assign tenants to properties your team manages"}
            )
        # An Administrator assigning to a property they manage approves it there and then
        # (Approval needs the rental dates; without them the assignment waits as a
        # normal request, to be completed from Tenant requests.)
        implicit = bool(rental_start_date and rental_end_date) and (
            user_category == "Super Administrator" or (
                user_category == "Administrator" and _can_manage_property(current_user, property_item, users)))

        # Check if property is available
        if not property_item.get("available", True):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Property is not available"}
            )
        
        # Create tenant request
        request_id = new_id("tenant_req")
        
        # Update user with pending status
        target_user["tenant_status"] = "pending"
        target_user["assigned_property_id"] = property_id
        target_user["assigned_building_id"] = property_item.get("building_id")
        target_user["tenant_assigned_by"] = current_user.get("user_id")
        target_user["tenant_assigned_at"] = datetime.now().isoformat()
        target_user["needs_approval"] = True
        target_user["request_id"] = request_id
        # Keep user_category as "User" until approved
        target_user["updated_at"] = datetime.now().isoformat()
        
        # Save user update
        data = db.get_data()
        for i, u in enumerate(data["users"]):
            if u.get("user_id") == target_user_id:
                data["users"][i] = target_user
                break
        
        # Save the request with pending status (dates will be added at approval)
        if "tenant_requests" not in data:
            data["tenant_requests"] = []
        
        tenant_request = {
            "id": request_id,
            "user_id": target_user_id,
            "property_id": property_id,
            "requested_by": current_user.get("user_id"),
            "requested_at": datetime.now().isoformat(),
            "status": "pending",
            "user_name": f"{target_user.get('first_name', '')} {target_user.get('last_name', '')}".strip() or target_user_id,
            "property_name": property_item.get("name"),
            "property_price": property_item.get("price", 0)
        }
        
        # Add rental dates if provided (optional at request time)
        if rental_start_date:
            tenant_request["rental_start_date"] = rental_start_date
        if rental_end_date:
            tenant_request["rental_end_date"] = rental_end_date
        
        data["tenant_requests"].append(tenant_request)

        # This deals with any "Request property" the person made for it
        from routers.properties import close_property_requests
        close_property_requests(data, target_user_id, property_id, "accepted", current_user.get("user_id"))

        success = db.update_data(data)

        if success and implicit:
            # No approval step: approve now and report the result (with the next step: the agreement)
            result = await decide_tenant_request(current_user, request_id, "approve", rental_start_date, rental_end_date)
            try:
                payload = json.loads(result.body)
            except Exception:
                payload = {}
            if result.status_code == 200 and payload.get("success"):
                payload["auto_approved"] = True
                payload["request_id"] = request_id
                payload["message"] = (f"{payload.get('user', {}).get('user_id', target_user_id)} is now the tenant of "
                                      f"'{property_item.get('name')}'. Next, set up their tenancy agreement.")
                return JSONResponse(payload)
            return result

        if success:
            # Administrators who manage this property (not every administrator on the platform)
            admins = [u for u in users if u.get("user_category") == "Administrator"
                      and _can_manage_property(u, property_item, users)]
            if not admins:
                admins = [u for u in users if u.get("user_category") == "Super Administrator"]
            
            # Also find the direct admin if the requester is a Sub-Administrator
            if current_user.get("user_category") == "Sub-Administrator":
                created_by = current_user.get("created_by")
                for u in users:
                    if u.get("user_id") == created_by and u.get("user_category") in ["Super Administrator", "Administrator"]:
                        if u not in admins:
                            admins.append(u)
            
            for admin in admins:
                create_notification(
                    admin.get("user_id"),
                    "tenant_request",
                    f"📋 New tenant request from {current_user.get('user_id')} for {target_user_id} - Property: {property_item.get('name')}",
                    {
                        "request_id": request_id,
                        "user_id": target_user_id,
                        "property_id": property_id,
                        "requested_by": current_user.get("user_id"),
                        "property_name": property_item.get("name")
                    }
                )
                
                # Send email to admins
               # In request_tenant_assignment function, update the email sending:

            email_body = f"""
            Hello {admin.get('first_name', 'Admin')},
            
            A new tenant assignment request needs your review.
            
            Details:
            - User: {target_user_id} ({target_user.get('first_name', '')} {target_user.get('last_name', '')})
            - Property: {property_item.get('name')}
            - Building: {property_item.get('building_name', 'Unknown')}
            - Requested by: {current_user.get('user_id')}
            
            Please login to review and approve or reject this request. You will need to set the rental start and end dates.
            
            Regards,
            Xtopus Team
            """
            
            # Add template_params with product_name
            template_params = {
                'seller_email': admin.get("email"),
                'to_name': admin.get('first_name', 'Admin'),
                'name': 'Xtopus Property Management',
                'email': 'geocorpsys@gmail.com',
                'message': email_body,
                'subject': "Xtopus - Tenant Assignment Request",
                'product_name': property_item.get('name')  # ← ADD THIS
            }
            
            send_emailjs_notification(
                admin.get("email"),
                "Xtopus - Tenant Assignment Request",
                email_body,
                template_params
            )
            # Notify the requesting agent/sub-admin
            create_notification(
                current_user.get("user_id"),
                "tenant_request_submitted",
                f"Your tenant request for {target_user_id} has been submitted. Awaiting administrator approval.",
                {
                    "request_id": request_id,
                    "user_id": target_user_id,
                    "property_name": property_item.get("name")
                }
            )
            
            # Notify the user being assigned
            create_notification(
                target_user_id,
                "tenant_request_submitted",
                f"Your tenant request for '{property_item.get('name')}' has been submitted by {current_user.get('user_id')}. Awaiting approval.",
                {
                    "request_id": request_id,
                    "property_name": property_item.get("name"),
                    "requested_by": current_user.get("user_id")
                }
            )
            
            return JSONResponse({
                "success": True,
                "message": f"Tenant request submitted for {target_user_id}. Awaiting Administrator approval.",
                "request_id": request_id
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to submit tenant request"}
            )
            
    except Exception as e:
        logger.error(f"Error requesting tenant assignment: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )



# ============================================
# GET USERS FOR TENANT DROPDOWN (Complete Fix)
# ============================================
@router.get("/get_users_for_tenant")
async def get_users_for_tenant(request: Request):
    """Get regular users (non-tenants) for tenant assignment dropdown"""
    try:
        # Get current user
        current_user = get_current_user(request)
        if not current_user:
            logger.error("No current user found")
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Check if user has permission to assign tenants
        user_category = current_user.get("user_category", "")
        logger.info(f"Current user category: {user_category}")
        
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            logger.warning(f"User {current_user.get('user_id')} does not have permission to assign tenants")
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You do not have permission to assign tenants"}
            )
        
        # Get all users
        all_users = db.get_collection("users")
        logger.info(f"Total users in database: {len(all_users)}")
        
        available_users = []
        
        for user in all_users:
            user_id = user.get("user_id")
            user_cat = user.get("user_category", "User")
            tenant_status = user.get("tenant_status", "")
            
            # Log for debugging
            logger.debug(f"Checking user: {user_id}, category: {user_cat}, tenant_status: {tenant_status}")
            
            # Skip users who are already tenants or have pending requests
            if user_cat == "Tenant" or tenant_status in ["pending", "active", "pending_payment"]:
                logger.debug(f"Skipping {user_id}: Already a tenant or pending")
                continue
            
            # Skip all admin roles: Super Administrator, Administrator, Sub-Administrator, Agent
            if user_cat in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
                logger.debug(f"Skipping {user_id}: Admin role")
                continue
            
            # Skip if user is the current user
            if user_id == current_user.get("user_id"):
                logger.debug(f"Skipping {user_id}: Current user")
                continue
            
            # This is a regular user (category "User") - add to available list
            logger.info(f"Adding regular user: {user_id}")
            available_users.append({
                "user_id": user_id,
                "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user_id,
                "email": user.get("email", "")
            })
        
        logger.info(f"Found {len(available_users)} available regular users")
        
        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "users": available_users,
                "count": len(available_users)
            }
        )
        
    except Exception as e:
        logger.error(f"Error getting users for tenant: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

    
# ============================================
# GET PENDING TENANT REQUESTS (For Admins)
# ============================================
@router.get("/get_tenant_requests")
async def get_tenant_requests(request: Request):
    """Get all pending tenant requests for administrators"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only Administrators can view tenant requests"}
            )
        
        data = db.get_data()
        requests_list = data.get("tenant_requests", [])
        managed = _managed_property_ids(current_user, data)
        
        # Filter pending requests (Administrators: only their own properties)
        pending_requests = [r for r in requests_list if r.get("status") == "pending"
                            and (managed is None or r.get("property_id") in managed)]
        
        # Add user details to each request
        users = db.get_collection("users")
        for req in pending_requests:
            for u in users:
                if u.get("user_id") == req.get("user_id"):
                    req["user_email"] = u.get("email")
                    req["user_full_name"] = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip()
                    break
            
            # Add requester details
            for u in users:
                if u.get("user_id") == req.get("requested_by"):
                    req["requested_by_name"] = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id")
                    req["requested_by_email"] = u.get("email")
                    break
        
        return JSONResponse({
            "success": True,
            "requests": pending_requests,
            "count": len(pending_requests)
        })
        
    except Exception as e:
        logger.error(f"Error getting tenant requests: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# GET ALL BUILDINGS (For Management)
# ============================================
@router.get("/manage_items")
async def manage_items(request: Request, kind: str = "buildings", q: str = "", page: int = 1,
                       per_page: int = 10, status: str = "all", building_id: str = ""):
    """Buildings or properties the signed-in user may edit or delete (their own,
    those created by people below them; everything for the Super Admin), with
    search, filters and pagination. Used by the Buildings & Properties page."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        if current_user.get("user_category") not in ("Super Administrator", "Administrator", "Sub-Administrator", "Agent"):
            return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
        if kind not in ("buildings", "properties"):
            return JSONResponse(status_code=400, content={"success": False, "detail": "kind must be buildings or properties"})
        per_page = max(1, min(int(per_page or 10), 50))
        data = db.get_data()
        users = data.get("users", [])
        names = {u.get("user_id"): (f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id")) for u in users}
        mine = [x for x in data.get(kind, []) if can_modify_item(current_user, x, users)]

        if kind == "properties":
            building_choices = {}
            for prop in mine:
                if prop.get("building_id"):
                    building_choices[prop["building_id"]] = prop.get("building_name") or prop["building_id"]
            if building_id:
                mine = [x for x in mine if x.get("building_id") == building_id]
            if status == "available":
                mine = [x for x in mine if x.get("available", True) and not x.get("occupied_by")]
            elif status == "let":
                mine = [x for x in mine if x.get("occupied_by") or not x.get("available", True)]

        terms = [t for t in (q or "").lower().split() if t]
        if terms:
            def haystack(x):
                fields = ["name", "description", "address", "state", "country", "unit_type", "category",
                          "building_name", "building_address", "building_state", "building_country", "occupied_by"]
                text = " ".join(str(x.get(f) or "") for f in fields)
                text += " " + names.get(x.get("occupied_by"), "") + " " + names.get(x.get("created_by"), "")
                return text.lower()
            mine = [x for x in mine if all(t in haystack(x) for t in terms)]

        mine.sort(key=lambda x: x.get("created_at") or "", reverse=True)
        total = len(mine)
        pages = max(1, -(-total // per_page))
        page = max(1, min(int(page or 1), pages))
        chunk = mine[(page - 1) * per_page: page * per_page]
        if kind == "properties":
            out = [{**x, "occupant_name": names.get(x.get("occupied_by")) if x.get("occupied_by") else None,
                    "created_by_name": x.get("created_by_name") or names.get(x.get("created_by"))} for x in chunk]
        else:
            counts = {}
            for p in data.get("properties", []):
                counts[p.get("building_id")] = counts.get(p.get("building_id"), 0) + 1
            out = [{**x, "property_count": counts.get(x.get("_id"), 0) + (counts.get(x.get("id"), 0) if x.get("id") != x.get("_id") else 0),
                    "created_by_name": x.get("created_by_name") or names.get(x.get("created_by"))} for x in chunk]
        result = {"success": True, "kind": kind, "items": out, "total": total, "page": page, "pages": pages, "per_page": per_page}
        if kind == "properties":
            result["buildings"] = [{"_id": k, "name": v} for k, v in sorted(building_choices.items(), key=lambda kv: (kv[1] or "").lower())]
        return JSONResponse(result)
    except Exception as e:
        logger.error(f"Error listing items to manage: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to load"})


@router.get("/get_all_buildings")
async def get_all_buildings(request: Request):
    """Get all buildings for management"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        buildings = db.get_collection("buildings")
        
        # If Administrator, only show buildings they created
        if category != "Super Administrator":
            # What this user may manage: their own, and their team's below them
            all_users = db.get_collection("users")
            buildings = [b for b in buildings if can_modify_item(current_user, b, all_users)]
        
        return JSONResponse({
            "success": True,
            "buildings": buildings,
            "count": len(buildings)
        })
        
    except Exception as e:
        logger.error(f"Error getting buildings: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET ALL PROPERTIES WITH OCCUPANT NAMES (For Management)
# ============================================
@router.get("/get_all_properties_with_occupants")
async def get_all_properties_with_occupants(request: Request):
    """Get all properties for management with occupant names"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        properties = db.get_collection("properties")
        users = db.get_collection("users")
        
        # Build a lookup dictionary for user names
        user_name_map = {}
        for user in users:
            user_id = user.get("user_id")
            if user_id:
                full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
                user_name_map[user_id] = full_name or user_id
        
        # If Administrator, only show properties they created
        if category != "Super Administrator":
            all_users = db.get_collection("users")
            properties = [p for p in properties if can_modify_item(current_user, p, all_users)]
        
        # Add occupant names to each property
        for prop in properties:
            occupied_by = prop.get("occupied_by")
            if occupied_by and occupied_by in user_name_map:
                prop["occupant_name"] = user_name_map[occupied_by]
            elif occupied_by:
                prop["occupant_name"] = occupied_by  # Fallback to user_id
        
        return JSONResponse({
            "success": True,
            "properties": properties,
            "count": len(properties)
        })
        
    except Exception as e:
        logger.error(f"Error getting properties with occupants: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# CREATE AGENT (Fixed with inherited payment status)
# ============================================
@router.post("/create_agent")
async def create_agent(request: Request):
    """Create an Agent under the current Administrator"""
    try:
        # Get current user
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Check if user is Super Admin or Admin
        category = current_user.get("user_category", "")
        if not holds_permission(current_user, "can_create_agents") or category not in ["Super Administrator", "Administrator", "Sub-Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You don't have permission to create Agents. Ask your Administrator to allow it."}
            )
        
        # Get request data
        data = await request.json()
        user_id = data.get("user_id")
        email = data.get("email")
        first_name = data.get("first_name")
        last_name = data.get("last_name")
        password = data.get("password")
        username = data.get("username", user_id)
        
        # Validate required fields
        if not all([user_id, email, first_name, last_name, password]):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Missing required fields"}
            )
        
        from routers.auth import USER_ID_PATTERN
        if not USER_ID_PATTERN.fullmatch(user_id or ""):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "User ID must be 3-30 letters, numbers, '.', '_' or '-'"}
            )
        if len(password or "") < 8:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Password must be at least 8 characters"}
            )
        
        # Check if user already exists
        existing_users = db.query_collection("users", {"user_id": user_id})
        if existing_users:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": f"User ID '{user_id}' already exists"}
            )
        
        # Check if email already exists
        existing_emails = db.query_collection("users", {"email": email})
        if existing_emails:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": f"Email '{email}' already registered"}
            )
        
        # Hash password
        hashed_password = security.hash_password(password)
        
        # Determine payment status - inherit from creator if paid, else free
        # Agents created by paid users become paid
        creator_payment_status = current_user.get("payment_status", "free")
        payment_status = "paid" if creator_payment_status == "paid" else "free"
        
        # Create Agent user
        new_user = {
            "_id": new_id("agent"),
            "user_id": user_id,
            "username": username,
            "email": email,
            "password": hashed_password,
            "first_name": first_name,
            "last_name": last_name,
            "user_category": "Agent",
            "activity_status": "Active",
            "payment_status": payment_status,
            "created_by": current_user.get("user_id"),
            "created_by_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "profile_photo": None,
            "inherited_paid_status": payment_status == "paid"
        }
        # Commission (% of tenants' rent); only Administrators set it
        from commissions import parse_rate
        rate = parse_rate(data.get("commission_rate")) if current_user.get("user_category") in ("Super Administrator", "Administrator") else 0.0
        if rate is None:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Commission must be a percentage from 0 to 100"})
        new_user["commission_rate"] = rate
        
        success = db.add_to_collection("users", new_user)
        
        if success:
            # Add to creator's agents list
            users = db.get_collection("users")
            for u in users:
                if u.get("user_id") == current_user.get("user_id"):
                    if "agents" not in u:
                        u["agents"] = []
                    if user_id not in u["agents"]:
                        u["agents"].append(user_id)
                    db.update_collection_item("users", u.get("_id"), u)
                    break
            
            return JSONResponse(
                status_code=201,
                content={
                    "success": True,
                    "message": f"Agent '{user_id}' created successfully with {payment_status} status",
                    "user": {
                        "user_id": user_id,
                        "email": email,
                        "first_name": first_name,
                        "last_name": last_name,
                        "user_category": "Agent",
                        "payment_status": payment_status
                    }
                }
            )
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to save user to database"}
            )
            
    except Exception as e:
        logger.error(f"Error creating Agent: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# CREATE SUB-ADMINISTRATOR (with inherited payment status)
# ============================================
@router.post("/create_sub_admin")
async def create_sub_admin(request: Request):
    """Create a Sub-Administrator or Administrator under the current user"""
    try:
        # Get current user
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Check if user is Super Admin or Admin
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only Administrators can create Sub-Administrators"}
            )
        
        # Get request data
        data = await request.json()
        user_id = data.get("user_id")
        email = data.get("email")
        first_name = data.get("first_name")
        last_name = data.get("last_name")
        password = data.get("password")
        username = data.get("username", user_id)
        
        # Determine user category - Super Admin can create Administrators and Sub-Administrators
        # Admin can only create Sub-Administrators
        user_category = data.get("user_category", "Sub-Administrator")
        
        # If current user is Administrator, they can only create Sub-Administrators
        if category == "Administrator":
            user_category = "Sub-Administrator"
        # If current user is Super Administrator and category is not provided, default to Administrator
        elif category == "Super Administrator" and user_category == "Sub-Administrator":
            pass
        
        # Get permissions
        permissions = data.get("permissions", {})
        can_create_agents = permissions.get("can_create_agents", False)
        can_create_buildings = permissions.get("can_create_buildings", False)
        can_create_properties = permissions.get("can_create_properties", False)
        can_manage_tenants = permissions.get("can_manage_tenants", True)
        
        # Validate required fields
        if not all([user_id, email, first_name, last_name, password]):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Missing required fields"}
            )
        
        from routers.auth import USER_ID_PATTERN
        if not USER_ID_PATTERN.fullmatch(user_id or ""):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "User ID must be 3-30 letters, numbers, '.', '_' or '-'"}
            )
        if len(password or "") < 8:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Password must be at least 8 characters"}
            )
        
        # Check if user already exists
        existing_users = db.query_collection("users", {"user_id": user_id})
        if existing_users:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": f"User ID '{user_id}' already exists"}
            )
        
        # Check if email already exists
        existing_emails = db.query_collection("users", {"email": email})
        if existing_emails:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": f"Email '{email}' already registered"}
            )
        
        # Hash password
        hashed_password = security.hash_password(password)
        
        # Determine payment status:
        # - If Super Admin is creating: always "paid" (NEW: Super Admin creates paid accounts)
        # - If Admin is creating: inherit from creator
        creator_payment_status = current_user.get("payment_status", "free")
        
        # An Administrator the Super Admin creates works under the Super Admin
        # (sharing their portfolio and plan) unless made an independent landlord
        independent = (user_category == "Administrator" and current_user.get("user_category") == "Super Administrator"
                       and str(data.get("independent", "")).lower() in ("1", "true", "yes", "on"))
        if independent:
            payment_status = "free"   # their own landlord account, on the free plan
        elif current_user.get("user_category") == "Super Administrator":
            # Super Admin creates paid accounts
            payment_status = "paid"
        else:
            # Admin inherits their payment status
            payment_status = "paid" if creator_payment_status == "paid" else "free"
        
        # Create user with appropriate category
        new_user = {
            "_id": new_id("user"),
            "user_id": user_id,
            "username": username,
            "email": email,
            "password": hashed_password,
            "first_name": first_name,
            "last_name": last_name,
            "user_category": user_category,
            "activity_status": "Active",
            "payment_status": payment_status,
            "created_by": current_user.get("user_id"),
            "created_by_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "profile_photo": None,
            "permissions": {
                "can_create_agents": can_create_agents,
                "can_create_buildings": can_create_buildings,
                "can_create_properties": can_create_properties,
                "can_manage_tenants": can_manage_tenants
            },
            "inherited_paid_status": payment_status == "paid"
        }
        if user_category == "Administrator":
            new_user["independent"] = independent
        else:
            # Commission (% of tenants' rent); only Administrators set it
            from commissions import parse_rate
            rate = parse_rate(data.get("commission_rate")) if current_user.get("user_category") in ("Super Administrator", "Administrator") else 0.0
            if rate is None:
                return JSONResponse(status_code=400, content={"success": False, "detail": "Commission must be a percentage from 0 to 100"})
            new_user["commission_rate"] = rate
        
        success = db.add_to_collection("users", new_user)
        
        if success:
            users = db.get_collection("users")
            for u in users:
                if u.get("user_id") == current_user.get("user_id"):
                    if user_category == "Administrator":
                        if "admins" not in u:
                            u["admins"] = []
                        if user_id not in u["admins"]:
                            u["admins"].append(user_id)
                    else:
                        if "sub_admins" not in u:
                            u["sub_admins"] = []
                        if user_id not in u["sub_admins"]:
                            u["sub_admins"].append(user_id)
                    db.update_collection_item("users", u.get("_id"), u)
                    break
            
            # Create notification for the admin
            create_notification(
                current_user.get("user_id"),
                "user_created",
                f"{user_category} '{user_id}' created successfully with {payment_status} status. Permissions: Agents={can_create_agents}, Buildings={can_create_buildings}, Properties={can_create_properties}"
            )
            
            return JSONResponse(
                status_code=201,
                content={
                    "success": True,
                    "message": f"{user_category} '{user_id}' created successfully with {payment_status} status and configured permissions",
                    "user": {
                        "user_id": user_id,
                        "email": email,
                        "first_name": first_name,
                        "last_name": last_name,
                        "user_category": user_category,
                        "payment_status": payment_status,
                        "permissions": new_user["permissions"]
                    }
                }
            )
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to save user to database"}
            )
            
    except Exception as e:
        logger.error(f"Error creating user: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )    
    
# ============================================
# GET ALL PROPERTIES (For Management)
# ============================================
@router.get("/get_all_properties")
async def get_all_properties(request: Request):
    """Get all properties for management"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        properties = db.get_collection("properties")
        
        # If Administrator, only show properties they created
        if category == "Administrator":
            properties = [p for p in properties if p.get("created_by") == current_user.get("user_id")]
        
        return JSONResponse({
            "success": True,
            "properties": properties,
            "count": len(properties)
        })
        
    except Exception as e:
        logger.error(f"Error getting properties: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# DELETE BUILDING
# ============================================
@router.delete("/delete_building/{building_id}")
async def delete_building(request: Request, building_id: str):
    """Delete a building"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        # Find the building
        buildings = db.get_collection("buildings")
        building = None
        for b in buildings:
            if b.get("_id") == building_id or b.get("id") == building_id:
                building = b
                break
        
        if not building:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Building not found"}
            )
        
        # Check if user has permission to delete this building
        if not can_modify_item(current_user, building, db.get_collection("users")):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only the person who created this building, someone above them, or the Super Administrator can delete it"}
            )
        
        # Check if building has properties
        properties = db.get_collection("properties")
        has_properties = False
        for p in properties:
            if p.get("building_id") == building_id or p.get("building_id") == building.get("id"):
                has_properties = True
                break
        
        if has_properties:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Cannot delete building with existing properties. Delete the properties first."}
            )
        
        # Delete the building
        success = db.delete_collection_item("buildings", building_id)
        
        if success:
            from routers.system import delete_unused_photos
            delete_unused_photos(building.get("photos"), db.get_data())
            return JSONResponse({
                "success": True,
                "message": f"Building '{building.get('name')}' deleted successfully"
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to delete building"}
            )
            
    except Exception as e:
        logger.error(f"Error deleting building: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# DELETE PROPERTY
# ============================================
@router.delete("/delete_property/{property_id}")
async def delete_property(request: Request, property_id: str):
    """Delete a property"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        # Find the property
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
        
        # Check if user has permission to delete this property
        if not can_modify_item(current_user, property_item, db.get_collection("users")):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only the person who created this property, someone above them, or the Super Administrator can delete it"}
            )
        
        # Check if property is occupied
        if property_item.get("occupied_by"):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Cannot delete an occupied property. The tenant must be removed first."}
            )

        data = db.get_data()
        pid_set = {property_id, property_item.get("_id"), property_item.get("id")} - {None}
        # A tenant on the way in (approved, signing or paying) also blocks deletion
        incoming = [u.get("user_id") for u in data.get("users", [])
                    if u.get("user_category") == "Tenant" and u.get("assigned_property_id") in pid_set]
        if incoming:
            return JSONResponse(status_code=400, content={"success": False,
                "detail": f"Cannot delete: {', '.join(incoming)} is assigned to this property. End or move that tenancy first."})
        if any(r.get("status") == "pending" and r.get("property_id") in pid_set for r in data.get("tenant_requests", [])):
            return JSONResponse(status_code=400, content={"success": False,
                "detail": "Cannot delete: a tenant request for this property is waiting for approval. Approve or reject it first."})

        # Tidy up what only made sense with the property
        data["properties"] = [p for p in data.get("properties", []) if p.get("_id") not in pid_set and p.get("id") not in pid_set]
        removed_agreements = [a for a in data.get("agreements", []) if a.get("property_id") in pid_set and a.get("status") == "unassigned"]
        data["agreements"] = [a for a in data.get("agreements", []) if a not in removed_agreements]
        closed_requests = []
        for r in data.get("property_requests", []):
            if r.get("property_id") in pid_set and r.get("status") == "pending":
                r.update({"status": "declined", "reason": "The property was removed", "decided_at": datetime.now().isoformat(),
                          "decided_by": current_user.get("user_id")})
                closed_requests.append(r)
        success = db.update_data(data)
        
        if success:
            for r in closed_requests:
                create_notification(r["user_id"], "property_request_declined",
                                    f"'{property_item.get('name')}' is no longer available, so your request was closed.",
                                    {"property_id": property_id})
            from routers.system import delete_unused_photos
            delete_unused_photos(property_item.get("photos"), data)
            extra = []
            if removed_agreements:
                extra.append(f"{len(removed_agreements)} unassigned agreement{'s' if len(removed_agreements) != 1 else ''} removed")
            if closed_requests:
                extra.append(f"{len(closed_requests)} pending request{'s' if len(closed_requests) != 1 else ''} closed")
            return JSONResponse({
                "success": True,
                "message": f"Property '{property_item.get('name')}' deleted" + (f" ({'; '.join(extra)})" if extra else "")
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to delete property"}
            )
            
    except Exception as e:
        logger.error(f"Error deleting property: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET ADMIN DASHBOARD DATA (For My Team module)
# ============================================
@router.get("/get_admin_dashboard_data")
async def get_admin_dashboard_data(request: Request):
    """Get dashboard data including team members for admins"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator", "Sub-Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        users = db.get_collection("users")
        
        # Get sub-admins created by this user
        sub_admins = []
        for user in users:
            if user.get("user_category") == "Sub-Administrator":
                created_by = user.get("created_by")
                if created_by == current_user.get("user_id"):
                    sub_admins.append({
                        "user_id": user.get("user_id"),
                        "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user.get("user_id"),
                        "email": user.get("email"),
                        "permissions": user.get("permissions", {})
                    })
        
        # Get agents created by this user
        agents = []
        for user in users:
            if user.get("user_category") == "Agent":
                created_by = user.get("created_by")
                if created_by == current_user.get("user_id"):
                    agents.append({
                        "user_id": user.get("user_id"),
                        "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user.get("user_id"),
                        "email": user.get("email")
                    })
        
        # For Super Admin, also get all sub-admins and agents (not just created by them)
        if category == "Super Administrator":
            # Get all sub-admins
            all_sub_admins = []
            for user in users:
                if user.get("user_category") == "Sub-Administrator":
                    all_sub_admins.append({
                        "user_id": user.get("user_id"),
                        "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user.get("user_id"),
                        "email": user.get("email"),
                        "permissions": user.get("permissions", {})
                    })
            sub_admins = all_sub_admins
            
            # Get all agents
            all_agents = []
            for user in users:
                if user.get("user_category") == "Agent":
                    all_agents.append({
                        "user_id": user.get("user_id"),
                        "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user.get("user_id"),
                        "email": user.get("email")
                    })
            agents = all_agents
        
        return JSONResponse({
            "success": True,
            "sub_admins": sub_admins,
            "agents": agents,
            "counts": {
                "sub_admins": len(sub_admins),
                "agents": len(agents)
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting admin dashboard data: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# GET TENANTS UNDER ADMIN (For Tenants Report)
# ============================================
@router.get("/get_tenants_under_admin")
async def get_tenants_under_admin(request: Request):
    """Get all tenants under this admin's management"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator", "Sub-Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        users = db.get_collection("users")
        properties = db.get_collection("properties")
        
        tenants_list = []
        today = datetime.now().date()
        scope_props = scope_staff = None
        
        for user in users:
            # Only include tenants
            # Tenants, active or still awaiting payment / signature
            if user.get("user_category") == "Tenant" and user.get("tenant_status") in ("active", "pending_payment", "pending_agreement"):
                assigned_by = user.get("tenant_assigned_by")
                
                # Tenants of the properties this user manages, or that they or
                # their team assigned (the Super Admin sees all)
                include = False
                if category == "Super Administrator":
                    include = True
                else:
                    if scope_props is None:
                        scope_props = report_property_ids(current_user, db.get_data()) or set()
                        scope_staff = report_staff_ids(current_user, users) or {current_user.get("user_id")}
                    include = user.get("assigned_property_id") in scope_props or assigned_by in scope_staff
                
                if include:
                    rental_end = user.get("rental_end_date")
                    days_remaining = None
                    status = "active" if user.get("tenant_status") == "active" else user.get("tenant_status")
                    
                    if rental_end:
                        try:
                            end_date = datetime.fromisoformat(rental_end).date()
                            days_remaining = (end_date - today).days
                            if status == "active" and days_remaining < 0:
                                status = "overdue"
                            elif status == "active" and days_remaining <= 30:
                                status = "expiring_soon"
                        except:
                            pass
                    
                    # Get property info
                    property_info = None
                    property_id = user.get("assigned_property_id")
                    if property_id:
                        for p in properties:
                            if p.get("_id") == property_id or p.get("id") == property_id:
                                property_info = p
                                break
                    
                    tenants_list.append({
                        "user_id": user.get("user_id"),
                        "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip(),
                        "email": user.get("email"),
                        "phone": user.get("phone", ""),
                        "rental_start_date": user.get("rental_start_date"),
                        "rental_end_date": rental_end,
                        "days_remaining": days_remaining,
                        "status": status,
                        "property_name": property_info.get("name") if property_info else "Unknown",
                        "property_id": property_id,
                        "assigned_by": assigned_by,
                        "payment_status": user.get("payment_status", "pending"),
                        "rent_amount": user.get("rent_amount", 0)
                    })
        
        # Sort tenants by status (overdue first, then expiring soon, then active)
        status_order = {"overdue": 0, "expiring_soon": 1, "active": 2}
        tenants_list.sort(key=lambda x: status_order.get(x.get("status", "active"), 3))
        
        return JSONResponse({
            "success": True,
            "tenants": tenants_list,
            "count": len(tenants_list)
        })
        
    except Exception as e:
        logger.error(f"Error getting tenants under admin: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# APPROVE TENANT REQUEST (With Date Selection)
# ============================================
@router.post("/approve_tenant_request")
async def approve_tenant_request(request: Request):
    """Administrator approves or rejects a tenant request with rental dates"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        body = await request.json()
        return await decide_tenant_request(current_user, body.get("request_id"), body.get("action"),
                                           body.get("rental_start_date"), body.get("rental_end_date"), body)
    except Exception as e:
        logger.error(f"Error approving tenant request: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": str(e)})


async def decide_tenant_request(current_user: dict, request_id, action, rental_start_date, rental_end_date, body=None):
    """Approve or reject a pending tenant request. Used by the Approve / Reject
    buttons, and straight away when an Administrator assigns a tenant to a
    property they manage (implicit approval)."""
    body = body or {}
    try:
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only Administrators can approve tenant requests"}
            )
        
        if not request_id or not action:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Request ID and action are required"}
            )
        
        data = db.get_data()
        
        # Find the request
        request_item = None
        request_index = None
        for i, r in enumerate(data.get("tenant_requests", [])):
            if r.get("id") == request_id:
                request_item = r
                request_index = i
                break
        
        if not request_item:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Request not found"}
            )
        
        if request_item.get("status") != "pending":
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Request is no longer pending"}
            )
        
        target_user_id = request_item.get("user_id")
        requested_by = request_item.get("requested_by")
        property_id = request_item.get("property_id")
        
        # ----- FIX: Get property price from the actual property -----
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
        
        if not _can_manage_property(current_user, property_item, data.get("users", [])):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You can only approve requests for properties you manage"}
            )
        if action == "approve" and not property_item.get("available", True) \
                and property_item.get("occupied_by") not in (None, request_item.get("user_id")):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "This property is already occupied"}
            )
        
        property_price = property_item.get("price", 0)
        property_name = property_item.get("name", "Unknown Property")
        # ------------------------------------------------------------
        
        # Find target user
        target_user = None
        target_index = None
        for i, u in enumerate(data["users"]):
            if u.get("user_id") == target_user_id:
                target_user = u
                target_index = i
                break
        
        if not target_user:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Target user not found"}
            )
        
        if action == "approve":
            # Validate dates for approval
            if not rental_start_date or not rental_end_date:
                return JSONResponse(
                    status_code=400,
                    content={"success": False, "detail": "Rental start date and end date are required for approval"}
                )
            
            try:
                start_date = datetime.fromisoformat(rental_start_date)
                end_date = datetime.fromisoformat(rental_end_date)
                if end_date <= start_date:
                    return JSONResponse(
                        status_code=400,
                        content={"success": False, "detail": "End date must be after start date"}
                    )
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"success": False, "detail": "Invalid date format"}
                )
            
            # Update property availability
            for p in data["properties"]:
                if p.get("_id") == property_id or p.get("id") == property_id:
                    p["available"] = False
                    p["occupied_by"] = target_user_id
                    p["rental_start_date"] = rental_start_date
                    p["rental_end_date"] = rental_end_date
                    p["updated_at"] = datetime.now().isoformat()
                    break
            
            # Update user - Set user_category to "Tenant" and tenant_status to "pending_payment"
            target_user["user_category"] = "Tenant"
            target_user["tenant_status"] = "pending_payment"
            target_user["tenant_activated_by"] = current_user.get("user_id")
            target_user["tenant_activated_at"] = datetime.now().isoformat()
            target_user["activity_status"] = "Active"
            target_user["needs_approval"] = False
            target_user["assigned_property_id"] = property_id
            target_user["assigned_property_name"] = property_name  # Store property name
            target_user["rental_start_date"] = rental_start_date
            target_user["rental_end_date"] = rental_end_date
            target_user["rent_amount"] = property_price  # ----- FIX: Set rent amount from property price -----
            target_user["payment_status"] = "pending"
            target_user["updated_at"] = datetime.now().isoformat()
            
            # Update request status
            request_item["status"] = "approved"
            request_item["approved_by"] = current_user.get("user_id")
            request_item["approved_at"] = datetime.now().isoformat()
            request_item["rental_start_date"] = rental_start_date
            request_item["rental_end_date"] = rental_end_date
            request_item["property_price"] = property_price  # Store price in request too
            
            message = f"Tenant request for {target_user_id} approved by {current_user.get('user_id')}"
            
        elif action == "reject":
            # REVERT USER TO ORDINARY USER - Clean all tenant-related fields
            target_user["user_category"] = "User"
            target_user["tenant_status"] = None
            target_user["tenant_rejected_by"] = current_user.get("user_id")
            target_user["tenant_rejected_at"] = datetime.now().isoformat()
            target_user["needs_approval"] = False
            target_user["updated_at"] = datetime.now().isoformat()
            
            # Remove ALL tenant-related fields
            fields_to_remove = [
                "assigned_property_id", "assigned_building_id", 
                "tenant_assigned_by", "tenant_assigned_at",
                "tenant_activated_by", "tenant_activated_at",
                "rental_start_date", "rental_end_date", "request_id",
                "rent_amount", "assigned_property_name"
            ]
            for field in fields_to_remove:
                if field in target_user:
                    del target_user[field]
            
            # Update request status
            request_item["status"] = "rejected"
            request_item["rejected_by"] = current_user.get("user_id")
            request_item["rejected_at"] = datetime.now().isoformat()
            
            message = f"Tenant request for {target_user_id} rejected by {current_user.get('user_id')}"
        else:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Invalid action. Use 'approve' or 'reject'"}
            )
        
        # Save changes
        data["users"][target_index] = target_user
        data["tenant_requests"][request_index] = request_item
        success = db.update_data(data)
        
        if success:
            # Notify the agent who requested
            if requested_by:
                if action == "approve":
                    create_notification(
                        requested_by,
                        "tenant_request_approved",
                        f"Your tenant request for {target_user_id} was approved by {current_user.get('user_id')}. "
                        f"Next, an administrator sets up the tenancy agreement; the tenant then signs it and pays ₦{float(property_price or 0):,.0f}.",
                        {
                            "request_id": request_id,
                            "user_id": target_user_id,
                            "property_name": property_name,
                            "rent_amount": property_price
                        }
                    )
                else:
                    create_notification(
                        requested_by,
                        "tenant_request_rejected",
                        f"❌ Your tenant request for {target_user_id} has been REJECTED by {current_user.get('user_id')}.",
                        {
                            "request_id": request_id,
                            "user_id": target_user_id
                        }
                    )
            
            # Notify the tenant
            if action == "approve":
                create_notification(
                    target_user_id,
                    "tenant_approved_payment_required",
                    f"You've been approved as the tenant of '{property_name}'. Next: your landlord prepares your tenancy agreement and you'll be notified to sign it. "
                    f"Then pay your rent of ₦{float(property_price or 0):,.0f} on your dashboard. Your tenancy becomes active once both are done.",
                    {
                        "property_id": property_id,
                        "property_name": property_name,
                        "rent_amount": property_price,
                        "rental_start": rental_start_date,
                        "rental_end": rental_end_date,
                        "payment_status": "pending"
                    }
                )
                
                # Send email to tenant
                email_body = f"""
Hello {target_user.get('first_name', 'Tenant')},

Congratulations! You've been approved as the tenant of '{property_name}'.

Rental Details:
- Property: {property_name}
- Rental Period: {rental_start_date} to {rental_end_date}
- Rent: ₦{float(property_price or 0):,.0f}

What happens next:
1. Your landlord prepares your tenancy agreement. You'll get a notification and an email when it's ready.
2. Sign the agreement on your Xtopus dashboard.
3. Pay your rent on your dashboard (card or bank transfer).
Your tenancy becomes active once the agreement is signed and the rent is paid.

Regards,
Xtopus Team
"""
                template_params = {
                    'seller_email': target_user.get("email"),
                    'to_name': target_user.get('first_name', 'Tenant'),
                    'name': 'Xtopus Property Management',
                    'email': 'geocorpsys@gmail.com',
                    'message': email_body,
                    'subject': "Xtopus - You're approved: next, sign your agreement and pay",
                    'product_name': property_name  # ← ADD THIS
                }
                
                send_emailjs_notification(
                    target_user.get("email"),
                    "Xtopus - You're approved: next, sign your agreement and pay",
                    email_body,
                    template_params
                )
            else:
                # Notify the user that their request was rejected
                create_notification(
                    target_user_id,
                    "tenant_rejected",
                    f"❌ Your tenant request has been rejected by {current_user.get('user_id')}. Your account has been reverted to a regular user."
                )
                
                # Send email to the rejected user
                email_body = f"""
Hello {target_user.get('first_name', 'User')},

Your tenant request has been REJECTED by {current_user.get('user_id')}.

Your account has been reverted to a regular user account.

If you have any questions, please contact support.

Regards,
Xtopus Team
"""
                template_params = {
                'seller_email': target_user.get("email"),
                'to_name': target_user.get('first_name', 'User'),
                'name': 'Xtopus Property Management',
                'email': 'geocorpsys@gmail.com',
                'message': email_body,
                'subject': "Xtopus - Tenant Request Rejected",
                'product_name': property_name if property_name else "Property"  # ← ADD THIS
            }
            
            send_emailjs_notification(
                target_user.get("email"),
                "Xtopus - Tenant Request Rejected",
                email_body,
                template_params
            )
            
            # If approved, also notify the property manager (if different from admin)
            if action == "approve":
                # Notify all admins about the approval
                admins = [u for u in data["users"] if u.get("user_category") in ["Super Administrator", "Administrator"]]
                for admin in admins:
                    if admin.get("user_id") != current_user.get("user_id"):
                        create_notification(
                            admin.get("user_id"),
                            "tenant_approved",
                            f"Tenant {target_user_id} was approved by {current_user.get('user_id')} for property '{property_name}'. Payment of ₦{property_price} pending.",
                            {
                                "user_id": target_user_id,
                                "property_name": property_name,
                                "approved_by": current_user.get("user_id"),
                                "rent_amount": property_price
                            }
                        )
            
            # What the approver should do next: attach the tenant to an
            # agreement waiting for one, or create a new agreement
            tenancy = None
            if action == "approve":
                from routers.agreements import tenancy_summary
                tenancy = tenancy_summary(db.get_data(), target_user, property_item)
            return JSONResponse({
                "success": True,
                "message": message,
                "request": request_item,
                "tenancy": tenancy,
                "user": {
                    "user_id": target_user_id,
                    "user_category": target_user.get("user_category"),
                    "tenant_status": target_user.get("tenant_status"),
                    "rent_amount": target_user.get("rent_amount", 0)
                }
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to process tenant request"}
            )
            
    except Exception as e:
        logger.error(f"Error approving tenant request: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
# ============================================
# PAYMENT HELPERS (offline payment notices and admin activation)
# ============================================
def _reference_already_used(data: dict, reference: str) -> bool:
    for p in data.get("payments", []):
        if reference and reference in (p.get("payment_reference"), p.get("reference")):
            return True
    return False


async def _submit_offline_payment_notice(current_user: dict, payment_reference: str) -> JSONResponse:
    """The signed-in user reports a payment made outside Paystack. This only
    records the notice for an administrator to check - it never changes the
    user's plan or tenancy (it used to set payment_status to
    'pending_confirmation', which lifted the free-plan limits)."""
    payment_reference = (payment_reference or "").strip()
    if not payment_reference or len(payment_reference) > 100:
        return JSONResponse(status_code=400, content={"success": False, "detail": "A valid payment reference is required"})

    data = db.get_data()
    users = data.get("users", [])
    user_id = current_user.get("user_id")
    target_user = next((u for u in users if u.get("user_id") == user_id), None)
    if not target_user:
        return JSONResponse(status_code=404, content={"success": False, "detail": "User not found"})

    is_rent = target_user.get("user_category") == "Tenant" and target_user.get("tenant_status") == "pending_payment"
    is_plan = (target_user.get("user_category") in ["Administrator", "Sub-Administrator", "Agent", "User"]
               and target_user.get("payment_status") != "paid" and not is_normal_account(target_user))
    if not (is_rent or is_plan):
        return JSONResponse(status_code=400, content={"success": False, "detail": "There is no payment due on your account"})

    now = datetime.now().isoformat()
    target_user["offline_payment"] = {
        "kind": "rent" if is_rent else "plan_upgrade",
        "reference": payment_reference,
        "amount": target_user.get("rent_amount", 0) if is_rent else None,
        "submitted_at": now,
        "status": "awaiting_verification",
    }
    target_user["offline_payment_reference"] = payment_reference
    target_user["updated_at"] = now
    if not db.update_data(data):
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to submit payment notice"})

    if is_rent:
        property_item = _find_property(data.get("properties", []), target_user.get("assigned_property_id"))
        recipients = {target_user.get("tenant_assigned_by"), target_user.get("tenant_activated_by")}
        if property_item:
            recipients.add(property_item.get("created_by"))
        recipients |= {u.get("user_id") for u in users if u.get("user_category") == "Super Administrator"}
        message = f"💰 {user_id} reports an offline rent payment of ₦{float(target_user.get('rent_amount') or 0):,.0f} (ref: {payment_reference}). Please verify before activating."
        kind = "payment_confirmed_pending"
    else:
        recipients = {u.get("user_id") for u in users if u.get("user_category") == "Super Administrator"}
        message = f"💳 {user_id} reports an offline plan payment (ref: {payment_reference}). Verify it, then use 'Upgrade User' to upgrade the account."
        kind = "plan_payment_reported"
    for rid in recipients:
        if rid and rid != user_id:
            create_notification(rid, kind, message, {"user_id": user_id, "payment_reference": payment_reference})

    create_notification(user_id, "payment_submitted",
                        f"Your payment notice (ref: {payment_reference}) has been submitted. An administrator will verify it.")
    return JSONResponse({"success": True, "message": "Payment notice submitted. An administrator will verify your payment."})


async def _admin_verify_and_activate(current_user: dict, user_id: str, payment_reference: str,
                                     transaction_id: str = None) -> JSONResponse:
    """An administrator confirms a tenant's rent payment.

    - A Paystack reference is re-verified with Paystack (amount, status, owner).
    - Anything else is treated as an offline payment the administrator has
      checked personally; it is recorded as such, and a reference can only be
      used once.
    """
    if current_user.get("user_category") not in ["Super Administrator", "Administrator"]:
        return JSONResponse(status_code=403, content={"success": False, "detail": "Only Administrators can verify and activate"})
    payment_reference = (payment_reference or "").strip()
    if not user_id or not payment_reference:
        return JSONResponse(status_code=400, content={"success": False, "detail": "User ID and payment reference are required"})

    data = db.get_data()
    users = data.get("users", [])
    target_user = next((u for u in users if u.get("user_id") == user_id), None)
    if not target_user:
        return JSONResponse(status_code=404, content={"success": False, "detail": "User not found"})
    if target_user.get("user_category") != "Tenant" or target_user.get("tenant_status") != "pending_payment":
        return JSONResponse(status_code=400, content={"success": False, "detail": "This user has no rent payment awaiting verification"})

    property_id = target_user.get("assigned_property_id")
    property_item = _find_property(data.get("properties", []), property_id)
    if not _can_manage_property(current_user, property_item, users):
        return JSONResponse(status_code=403, content={"success": False, "detail": "You can only verify payments for properties you manage"})

    # A Paystack payment: let the payment module verify and apply it.
    txn = next((t for t in data.get("transactions", []) if t.get("reference") == payment_reference), None)
    if txn:
        if txn.get("user_id") != user_id or txn.get("payment_type") != "rent":
            return JSONResponse(status_code=400, content={"success": False, "detail": "That reference belongs to a different payment"})
        from routers.payments import finalize_transaction
        try:
            await finalize_transaction(payment_reference)
        except ValueError as e:
            return JSONResponse(status_code=400, content={"success": False, "detail": str(e)})
        refreshed = next((u for u in db.get_collection("users") if u.get("user_id") == user_id), {})
        activated = refreshed.get("tenant_status") == "active"
        return JSONResponse({
            "success": True, "activated": activated,
            "message": f"Paystack payment verified for {user_id}." + ("" if activated else " They still need to sign the tenancy agreement."),
        })

    if _reference_already_used(data, payment_reference):
        return JSONResponse(status_code=400, content={"success": False, "detail": "This payment reference has already been used"})

    from routers.payments import tenant_agreement_signed
    agreement_signed = tenant_agreement_signed(data, user_id, property_id)
    now = datetime.now().isoformat()

    target_user["payment_status"] = "paid"
    target_user["payment_reference"] = payment_reference
    target_user["payment_verified_by"] = current_user.get("user_id")
    target_user["payment_verified_at"] = now
    if target_user.get("offline_payment"):
        target_user["offline_payment"]["status"] = "verified"
    if agreement_signed:
        target_user["tenant_status"] = "active"
        target_user["tenant_activated_by"] = current_user.get("user_id")
        target_user["tenant_activated_at"] = now
        # The tenancy runs for the dates on the signed agreement
        from rent import apply_signed_agreement_dates
        apply_signed_agreement_dates(data, target_user, property_id)
    else:
        target_user["tenant_status"] = "pending_agreement"
        target_user["awaiting_agreement_signature"] = True
    target_user["updated_at"] = now

    data.setdefault("payments", []).append({
        "_id": new_id("pay"),
        "user_id": user_id,
        "property_id": property_id,
        "property_name": property_item.get("name") if property_item else None,
        "payment_type": "rent",
        "method": "offline",
        "amount": target_user.get("rent_amount", 0),
        "payment_reference": payment_reference,
        "transaction_id": transaction_id,
        "status": "verified",
        "verified_by": current_user.get("user_id"),
        "verified_at": now,
        "created_at": now,
    })
    if property_item:
        property_item["payment_verified"] = True
        property_item["payment_verified_at"] = now
    # Commission for the Sub-Administrator or Agent who processed this tenant
    from commissions import record_commission
    commission = record_commission(data, target_user, property_id, target_user.get("rent_amount", 0),
                                   payment_reference, "offline (verified by " + str(current_user.get("user_id")) + ")")
    if not db.update_data(data):
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to activate tenant"})
    if commission:
        create_notification(commission["staff_id"], "commission_earned",
            f"💼 You've earned a commission of ₦{commission['amount']:,.2f} ({commission['rate']:g}% of ₦{commission['rent_amount']:,.0f}) "
            f"on {commission['tenant_name']}'s rent for '{commission['property_name']}'. It will be paid by the Administrator.",
            {"commission_id": commission["_id"]})

    property_name = target_user.get("assigned_property_name", "Property")
    if agreement_signed:
        create_notification(user_id, "tenant_activated", "🎉 Your tenancy has been ACTIVATED! Welcome to your new home.",
                            {"property_id": property_id, "rental_start": target_user.get("rental_start_date"),
                             "rental_end": target_user.get("rental_end_date")})
    else:
        create_notification(user_id, "agreement_signature_required",
                            "💰 Your payment has been verified. Please sign your tenancy agreement to complete your assignment.")
    assigned_by = target_user.get("tenant_assigned_by")
    if assigned_by and assigned_by != current_user.get("user_id"):
        create_notification(
            assigned_by,
            "tenant_activated" if agreement_signed else "agreement_signature_pending",
            f"🎉 {user_id} has been fully activated as a tenant by {current_user.get('user_id')}." if agreement_signed
            else f"💰 {user_id}'s payment was verified by {current_user.get('user_id')}, but they still need to sign the tenancy agreement.",
            {"user_id": user_id, "property_name": property_name}
        )

    if agreement_signed:
        email_subject = "Xtopus - Tenancy Activated"
        email_body = f"""
Hello {target_user.get('first_name', 'Tenant')},

🎉 Congratulations! Your tenancy has been ACTIVATED.

Property: {property_name}
Rental Period: {target_user.get('rental_start_date')} to {target_user.get('rental_end_date')}
Rent: ₦{target_user.get('rent_amount', 0)}

Welcome to your new home!

Regards,
Xtopus Team
"""
    else:
        email_subject = "Xtopus - Please Sign Your Tenancy Agreement"
        email_body = f"""
Hello {target_user.get('first_name', 'Tenant')},

💰 Your rent payment has been verified.

Property: {property_name}
Rent: ₦{target_user.get('rent_amount', 0)}

One step remains: please log in and digitally sign your tenancy agreement to
complete your assignment. Your tenancy will not be active until this is done.

Regards,
Xtopus Team
"""
    send_emailjs_notification(target_user.get("email"), email_subject, email_body,
                              {'to_name': target_user.get('first_name', 'Tenant'), 'product_name': property_name})

    return JSONResponse({
        "success": True,
        "activated": agreement_signed,
        "message": (f"Tenant {user_id} activated successfully! Payment verified. Tenancy: {target_user.get('rental_start_date')} to {target_user.get('rental_end_date')} (as signed)." if agreement_signed else
                    f"Payment verified for {user_id}. They still need to sign the tenancy agreement before their tenancy is fully active."),
    })


def _agreement_by_id(data: dict, agreement_id: str):
    for a in data.get("agreements", []):
        if agreement_id and (a.get("_id") == agreement_id or a.get("id") == agreement_id):
            return a
    return None


# ============================================
# CONFIRM PAYMENT MADE (the signed-in user reports an offline payment)
# ============================================
@router.post("/confirm_payment_made")
async def confirm_payment_made(request: Request):
    """The signed-in user reports a payment made outside Paystack. Users can
    only report payments for themselves."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        body = await request.json()
        requested_user = body.get("user_id")
        if requested_user and requested_user != current_user.get("user_id"):
            return JSONResponse(status_code=403, content={"success": False, "detail": "You can only confirm your own payments"})
        return await _submit_offline_payment_notice(current_user, body.get("payment_reference"))
    except Exception as e:
        logger.error(f"Error confirming payment: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to confirm payment"})


# ============================================
# NOTIFY PAYMENT MADE (tenant, keyed by agreement) - called by dashboard.html
# ============================================
@router.post("/notify_payment_made")
async def notify_payment_made(request: Request):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        body = await request.json()
        agreement_id = body.get("agreement_id")
        if agreement_id:
            agreement = _agreement_by_id(db.get_data(), agreement_id)
            if not agreement or agreement.get("tenant_id") != current_user.get("user_id"):
                return JSONResponse(status_code=403, content={"success": False, "detail": "This agreement is not yours"})
        return await _submit_offline_payment_notice(current_user, body.get("payment_reference"))
    except Exception as e:
        logger.error(f"Error in notify_payment_made: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to submit payment notice"})


# ============================================
# RENT PAYMENTS AWAITING VERIFICATION (Admin)
# ============================================
def rent_payments_awaiting(current_user: dict, data: dict) -> list:
    """Tenants on properties this Administrator manages whose rent is not yet
    verified. Reported (offline) payments come first: those are the ones
    waiting on the administrator."""
    if current_user.get("user_category") not in ["Super Administrator", "Administrator"]:
        return []
    users = data.get("users", [])
    properties = data.get("properties", [])
    from routers.payments import tenant_agreement_signed
    rows = []
    for u in users:
        if u.get("user_category") != "Tenant" or u.get("tenant_status") != "pending_payment":
            continue
        property_item = _find_property(properties, u.get("assigned_property_id"))
        if not _can_manage_property(current_user, property_item, users):
            continue
        offline = u.get("offline_payment") or {}
        reported = offline.get("kind") == "rent" and offline.get("status") == "awaiting_verification"
        rows.append({
            "user_id": u.get("user_id"),
            "first_name": u.get("first_name", ""),
            "last_name": u.get("last_name", ""),
            "property_id": u.get("assigned_property_id"),
            "property_name": (property_item or {}).get("name") or u.get("assigned_property_name", ""),
            "rent_amount": u.get("rent_amount", 0),
            "rental_start_date": u.get("rental_start_date", ""),
            "rental_end_date": u.get("rental_end_date", ""),
            "reported": reported,
            "reference": offline.get("reference", "") if reported else "",
            "reported_at": offline.get("submitted_at", "") if reported else "",
            "agreement_signed": bool(tenant_agreement_signed(data, u.get("user_id"), u.get("assigned_property_id"))),
        })
    rows.sort(key=lambda r: (not r["reported"], r["reported_at"] or ""))
    return rows


@router.get("/pending_payments")
async def get_pending_payments(request: Request):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        if current_user.get("user_category") not in ["Super Administrator", "Administrator"]:
            return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
        rows = rent_payments_awaiting(current_user, db.get_data())
        return JSONResponse({"success": True, "payments": rows,
                             "reported": sum(1 for r in rows if r["reported"]), "count": len(rows)})
    except Exception as e:
        logger.error(f"Error listing pending payments: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not load pending payments"})


# ============================================
# VERIFY PAYMENT AND ACTIVATE TENANT (Admin)
# ============================================
@router.post("/verify_payment_and_activate")
async def verify_payment_and_activate(request: Request):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        body = await request.json()
        return await _admin_verify_and_activate(current_user, body.get("user_id"),
                                                body.get("payment_reference"), body.get("transaction_id"))
    except Exception as e:
        logger.error(f"Error verifying payment and activating: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to activate tenant"})


# ============================================
# CONFIRM PAYMENT AND ACTIVATE (Admin, keyed by agreement) - called by dashboard.html
# ============================================
@router.post("/confirm_payment_and_activate")
async def confirm_payment_and_activate(request: Request):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        body = await request.json()
        agreement = _agreement_by_id(db.get_data(), body.get("agreement_id"))
        if not agreement:
            return JSONResponse(status_code=404, content={"success": False, "detail": "Agreement not found"})
        return await _admin_verify_and_activate(current_user, agreement.get("tenant_id"), body.get("payment_reference"))
    except Exception as e:
        logger.error(f"Error in confirm_payment_and_activate: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to activate tenant"})


# ============================================
# DELETE USER - Complete Fix
# ============================================
@router.delete("/delete_user/{user_id}")
async def delete_user(request: Request, user_id: str):
    """Delete a user - only if they were created by the current user or are Super Admin"""
    try:
        # Get current user
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Check if user is Super Admin or Admin
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        # Find the user to delete
        users = db.get_collection("users")
        target_user = None
        target_index = -1
        
        for idx, user in enumerate(users):
            if user.get("user_id") == user_id:
                target_user = user
                target_index = idx
                break
        
        if not target_user:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": f"User '{user_id}' not found"}
            )
        
        # Prevent deleting Super Administrator
        if target_user.get("user_category") == "Super Administrator":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Cannot delete Super Administrator"}
            )
        
        # Prevent deleting own account
        if target_user.get("user_id") == current_user.get("user_id"):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Cannot delete your own account"}
            )
        
        # Administrators: only accounts in their own team; other Administrators
        # and their staff are protected
        if category == "Administrator" and not can_manage_account(current_user, target_user, users):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "This account is protected: it belongs to another Administrator's team"
                         if is_protected_account(current_user, target_user, users) else "You can only delete users you created"}
            )
        
        # Get the user's _id for deletion
        user_id_to_delete = target_user.get("_id") or target_user.get("id")
        
        if not user_id_to_delete:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "User has no valid ID"}
            )
        
        # Free anything the account held (properties, pending requests,
        # unsigned agreements) and delete it, in one save
        data = db.get_data()
        released = release_tenant_everywhere(data, user_id, f"tenant {user_id} deleted by {current_user.get('user_id')}")
        data["users"] = [u for u in data.get("users", []) if (u.get("_id") or u.get("id")) != user_id_to_delete]
        success = db.update_data(data)
        
        if success:
            logger.info(f"User '{user_id}' deleted successfully by {current_user.get('user_id')}; released: {released}")
            message = f"User '{user_id}' deleted successfully"
            if released:
                message += f". Released: {', '.join(released)} (free to let again)."
            return JSONResponse(
                status_code=200,
                content={
                    "success": True,
                    "message": message,
                    "released_properties": released
                }
            )
        else:
            logger.error(f"Failed to delete user '{user_id}'")
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to delete user. Please try again."}
            )
            
    except Exception as e:
        logger.error(f"Error deleting user: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
    
# ============================================
# GET AVAILABLE PROPERTIES (For Dashboard)
# ============================================
@router.get("/get_available")
async def get_available_properties(request: Request):
    """Get all available properties for dashboard display"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        all_properties = db.get_collection("properties")
        available_properties = [p for p in all_properties if p.get("available", True)]
        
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
# GET PROPERTY DETAILS (With agent info)
# ============================================
@router.get("/get_property_details/{property_id}")
async def get_property_details(request: Request, property_id: str):
    """Get detailed information about a property including agent info"""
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
        
        # Get agent info (creator of the property)
        agent_info = {
            "name": "Property Manager",
            "phone": "Not provided",
            "email": "Not provided"
        }
        
        created_by = property_item.get("created_by")
        if created_by:
            users = db.get_collection("users")
            for u in users:
                if u.get("user_id") == created_by:
                    agent_info = {
                        "name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id"),
                        "phone": u.get("phone", "Not provided"),
                        "email": u.get("email", "Not provided")
                    }
                    break
        
        return JSONResponse({
            "success": True,
            "property": property_item,
            "agent_name": agent_info["name"],
            "agent_phone": agent_info["phone"],
            "agent_email": agent_info["email"]
        })
        
    except Exception as e:
        logger.error(f"Error getting property details: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )



# ============================================
# REQUEST PROPERTY (Interest)
# ============================================
@router.post("/request_property")
async def request_property(request: Request):
    """User expresses interest in a property"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        body = await request.json()
        property_id = body.get("property_id")
        
        if not property_id:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Property ID is required"}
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
        
        # Get agent
        created_by = property_item.get("created_by")
        agent_user = None
        users = db.get_collection("users")
        for u in users:
            if u.get("user_id") == created_by:
                agent_user = u
                break
        
        # Notify agent
        if agent_user:
            create_notification(
                agent_user.get("user_id"),
                "property_request",
                f"🏠 {current_user.get('user_id')} has requested information about your property '{property_item.get('name')}'.",
                {
                    "property_id": property_id,
                    "property_name": property_item.get("name"),
                    "requester": current_user.get("user_id")
                }
            )
            
            # Send email to agent
            email_body = f"""
Hello {agent_user.get('first_name', 'Agent')},

{current_user.get('user_id')} has requested information about your property '{property_item.get('name')}'.

Please login to view the details and respond.

Regards,
Xtopus Team
"""
            template_params = {
                'seller_email': agent_user.get("email"),
                'to_name': agent_user.get('first_name', 'Agent'),
                'name': f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
                'email': current_user.get("email", ""),
                'message': email_body,
                'subject': f"Xtopus - Property Request: {property_item.get('name')}",
                'product_name': property_item.get('name')  # ← ADD THIS
            }
            
            send_emailjs_notification(
                agent_user.get("email"),
                f"Xtopus - Property Request: {property_item.get('name')}",
                email_body,
                template_params
            )

        
        return JSONResponse({
            "success": True,
            "message": f"Your request for '{property_item.get('name')}' has been sent to the agent."
        })
        
    except Exception as e:
        logger.error(f"Error requesting property: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )    
    
# ============================================
# GET USERS LIST (With Tenant Status)
# ============================================
@router.post("/set_admin_independence")
async def set_admin_independence(request: Request):
    """Super Admin: make an Administrator an independent landlord, or put them
    back under the Super Admin (sharing the Super Admin's portfolio and plan)."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        if current_user.get("user_category") != "Super Administrator":
            return JSONResponse(status_code=403, content={"success": False, "detail": "Only the Super Administrator can do this"})
        body = await request.json()
        independent = bool(body.get("independent"))
        users = db.get_collection("users")
        target = next((u for u in users if u.get("user_id") == body.get("user_id")), None)
        if not target or target.get("user_category") != "Administrator":
            return JSONResponse(status_code=404, content={"success": False, "detail": "Administrator not found"})
        updates = {"independent": independent, "updated_at": datetime.now().isoformat()}
        if independent:
            # Their own landlord account (a plan they paid for themselves stays)
            if target.get("inherited_paid_status") or target.get("payment_status") != "paid":
                updates.update(payment_status="free", inherited_paid_status=False)
        else:
            updates.update(created_by=current_user.get("user_id"),
                           created_by_name=f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"))
            if target.get("payment_status") != "paid":
                updates.update(payment_status="paid", inherited_paid_status=True)
        if not db.update_collection_item("users", target.get("_id"), updates):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save the change"})
        create_notification(target.get("user_id"), "account_type_changed",
            "You're now an independent Administrator (landlord): you run your own buildings, properties, tenants and team."
            if independent else
            "You now work under the Super Administrator: you also run their buildings, properties and tenants.")
        name = f"{target.get('first_name', '')} {target.get('last_name', '')}".strip() or target.get("user_id")
        return JSONResponse({"success": True, "independent": independent,
            "payment_status": updates.get("payment_status", target.get("payment_status")),
            "message": f"{name} is now {'an independent landlord' if independent else 'under the Super Administrator'}."})
    except Exception as e:
        logger.error(f"Error changing administrator independence: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save the change"})


# ============================================
# COMMISSIONS
# ============================================
@router.post("/set_commission_rate")
async def set_commission_rate(request: Request):
    """Administrators: set a Sub-Administrator's or Agent's commission (% of rent)."""
    from commissions import parse_rate
    current_user = get_current_user(request)
    if not current_user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    if current_user.get("user_category") not in ("Super Administrator", "Administrator"):
        return JSONResponse(status_code=403, content={"success": False, "detail": "Only Administrators can set commissions"})
    body = await request.json()
    data = db.get_data()
    users = data.get("users", [])
    target = next((u for u in users if u.get("user_id") == body.get("user_id")), None)
    if not target or target.get("user_category") not in ("Sub-Administrator", "Agent"):
        return JSONResponse(status_code=404, content={"success": False, "detail": "Commissions apply to Sub-Administrators and Agents"})
    if not can_manage_account(current_user, target, users):
        return JSONResponse(status_code=403, content={"success": False, "detail": "This account belongs to another Administrator's team"})
    rate = parse_rate(body.get("commission_rate"))
    if rate is None:
        return JSONResponse(status_code=400, content={"success": False, "detail": "Commission must be a percentage from 0 to 100"})
    old = float(target.get("commission_rate") or 0)
    target["commission_rate"] = rate
    target["commission_updated_by"] = current_user.get("user_id")
    target["updated_at"] = datetime.now().isoformat()
    if not db.update_data(data):
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save the commission"})
    if rate != old:
        create_notification(target["user_id"], "commission_rate_changed",
            f"Your commission is now {rate:g}% of the rent of tenants you process." if rate else "You no longer earn a commission on tenants you process.")
    return JSONResponse({"success": True, "commission_rate": rate,
                         "message": f"{target['user_id']}'s commission is now {rate:g}%."})


def _commissions_visible(current_user: dict, data: dict) -> list:
    """Super Admin: all. Administrators: commissions on properties they
    manage. Sub-Administrators and Agents: their own."""
    commissions = data.get("commissions", [])
    category = current_user.get("user_category")
    if category == "Super Administrator":
        return list(commissions)
    if category == "Administrator":
        managed = report_property_ids(current_user, data) or set()
        return [c for c in commissions if c.get("property_id") in managed]
    return [c for c in commissions if c.get("staff_id") == current_user.get("user_id")]


@router.get("/commissions")
async def list_commissions(request: Request, status: str = "", staff_id: str = ""):
    current_user = get_current_user(request)
    if not current_user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    if current_user.get("user_category") not in REPORT_CATEGORIES:
        return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
    items = _commissions_visible(current_user, db.get_data())
    staff = sorted({(c.get("staff_id"), c.get("staff_name"), c.get("staff_category")) for c in items}, key=lambda x: (x[1] or "").lower())
    totals = {"unpaid": round(sum(c.get("amount", 0) for c in items if c.get("status") != "paid"), 2),
              "paid": round(sum(c.get("amount", 0) for c in items if c.get("status") == "paid"), 2),
              "unpaid_count": sum(1 for c in items if c.get("status") != "paid")}
    if status in ("paid", "unpaid"):
        items = [c for c in items if (c.get("status") == "paid") == (status == "paid")]
    if staff_id:
        items = [c for c in items if c.get("staff_id") == staff_id]
    items.sort(key=lambda c: (c.get("status") == "paid", c.get("earned_at") or ""), reverse=False)
    items = sorted(items, key=lambda c: c.get("earned_at") or "", reverse=True)
    items.sort(key=lambda c: c.get("status") == "paid")
    return JSONResponse({"success": True, "commissions": items, "totals": totals,
                         "staff": [{"user_id": a, "name": b, "category": c} for a, b, c in staff],
                         "can_pay": current_user.get("user_category") in ("Super Administrator", "Administrator")})


@router.post("/commissions/pay")
async def pay_commissions_endpoint(request: Request):
    """Pay commissions: some (commission_ids), or every unpaid one in view
    (all_unpaid, optionally for one staff_id). Each payment becomes a
    "Commission" expense."""
    from commissions import pay_commissions
    current_user = get_current_user(request)
    if not current_user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    if current_user.get("user_category") not in ("Super Administrator", "Administrator"):
        return JSONResponse(status_code=403, content={"success": False, "detail": "Only Administrators can pay commissions"})
    body = await request.json()
    data = db.get_data()
    visible = {c.get("_id"): c for c in _commissions_visible(current_user, data)}
    if body.get("all_unpaid"):
        chosen = [c for c in visible.values() if c.get("status") != "paid"
                  and (not body.get("staff_id") or c.get("staff_id") == body.get("staff_id"))]
    else:
        ids = [str(i) for i in (body.get("commission_ids") or [])]
        missing = [i for i in ids if i not in visible]
        if missing:
            return JSONResponse(status_code=403, content={"success": False, "detail": "Some of those commissions aren't yours to pay"})
        chosen = [visible[i] for i in ids]
        if any(c.get("status") == "paid" for c in chosen):
            return JSONResponse(status_code=409, content={"success": False, "detail": "Some of those commissions are already paid"})
    if not chosen:
        return JSONResponse(status_code=400, content={"success": False, "detail": "No unpaid commissions to pay"})
    method = str(body.get("method") or "Bank transfer")[:40]
    reference = str(body.get("reference") or "")[:100]
    note = str(body.get("note") or "")[:300]
    paid_on = str(body.get("paid_on") or datetime.now().date().isoformat())[:10]
    try:
        datetime.strptime(paid_on, "%Y-%m-%d")
    except ValueError:
        return JSONResponse(status_code=400, content={"success": False, "detail": "Payment date must be YYYY-MM-DD"})
    expenses = pay_commissions(data, chosen, current_user, method, reference, paid_on, note)
    if not db.update_data(data):
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not record the payment"})
    for e in expenses:
        create_notification(e["staff_id"], "commission_paid",
            f"💰 Commission of ₦{e['amount']:,.2f} paid to you ({len(e['commission_ids'])} tenanc{'y' if len(e['commission_ids']) == 1 else 'ies'}) by "
            f"{current_user.get('user_id')}" + (f", ref {reference}" if reference else "") + ".",
            {"expense_id": e["_id"]})
    total = sum(e["amount"] for e in expenses)
    return JSONResponse({"success": True, "paid": len(chosen), "total": total, "expenses": [e["_id"] for e in expenses],
        "message": f"Paid ₦{total:,.2f} in commission to {len(expenses)} account{'s' if len(expenses) != 1 else ''}. Recorded as expenses."})


@router.get("/reports/commissions")
async def get_commissions_report(request: Request):
    current_user = get_current_user(request)
    if not current_user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    if current_user.get("user_category") not in REPORT_CATEGORIES:
        return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
    items = sorted(_commissions_visible(current_user, db.get_data()), key=lambda c: c.get("earned_at") or "", reverse=True)
    unpaid = sum(c.get("amount", 0) for c in items if c.get("status") != "paid")
    paid = sum(c.get("amount", 0) for c in items if c.get("status") == "paid")
    return JSONResponse({"success": True, "data": items, "count": len(items),
                         "summary": f"{len(items)} commission(s): ₦{paid:,.2f} paid, ₦{unpaid:,.2f} unpaid"})


@router.post("/update_staff_permissions")
async def update_staff_permissions(request: Request):
    """Add or remove permissions on a Sub-Administrator or Agent account."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        body = await request.json()
        data = db.get_data()
        users = data.get("users", [])
        target = next((u for u in users if u.get("user_id") == body.get("user_id")), None)
        if not target:
            return JSONResponse(status_code=404, content={"success": False, "detail": "User not found"})
        if target.get("user_category") not in ("Sub-Administrator", "Agent"):
            return JSONResponse(status_code=400, content={"success": False,
                "detail": "Permissions apply to Sub-Administrator and Agent accounts only"})
        me = next((u for u in users if u.get("user_id") == current_user.get("user_id")), current_user)
        if not can_edit_permissions(me, target, users):
            return JSONResponse(status_code=403, content={"success": False,
                "detail": "Only the account that created this user, their Administrator or the Super Administrator can change these permissions"})

        requested = body.get("permissions") or {}
        old = dict(target.get("permissions") or {})
        new = {}
        for key in PERMISSION_KEYS:
            value = bool(requested.get(key, old.get(key, key == "can_manage_tenants")))
            if key == "can_create_agents" and target.get("user_category") == "Agent":
                value = False  # Agents can't create other users
            # Nobody can hand out a permission they don't hold themselves
            if value and not old.get(key) and not holds_permission(me, key):
                return JSONResponse(status_code=403, content={"success": False,
                    "detail": f"You can't grant '{PERMISSION_LABELS[key]}' because you don't have it yourself"})
            new[key] = value

        target["permissions"] = new
        target["permissions_updated_by"] = me.get("user_id")
        target["permissions_updated_at"] = datetime.now().isoformat()
        target["updated_at"] = target["permissions_updated_at"]
        if not db.update_data(data):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save the permissions"})

        added = [PERMISSION_LABELS[k] for k in PERMISSION_KEYS if new[k] and not old.get(k, k == "can_manage_tenants")]
        removed = [PERMISSION_LABELS[k] for k in PERMISSION_KEYS if not new[k] and old.get(k, k == "can_manage_tenants")]
        if added or removed:
            parts = []
            if added:
                parts.append("you can now " + ", ".join(added))
            if removed:
                parts.append("you can no longer " + ", ".join(removed))
            create_notification(target["user_id"], "permissions_changed",
                                f"{me.get('user_id')} changed your permissions: " + "; ".join(parts) + ". Reload your dashboard to see the change.",
                                {"permissions": new})
        logger.info(f"Permissions of {target['user_id']} changed by {me.get('user_id')}: +{added} -{removed}")
        return JSONResponse({"success": True, "permissions": new,
                             "message": f"Permissions updated for {target['user_id']}" if (added or removed) else "No changes"})
    except Exception as e:
        logger.error(f"Error updating permissions: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to update permissions"})


@router.get("/get_users")
async def get_users_list(request: Request):
    """Get list of all users with full details for management"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        users = db.get_collection("users")
        # Administrators only see the people in their scope (their team, their
        # properties' tenants and applicants); the Super Admin sees everyone
        scope = users_in_scope(current_user, db.get_data())
        
        # Return users with full details (never password hashes)
        user_list = []
        for u in users:
            if scope is not None and u.get("user_id") not in scope:
                continue
            # Determine tenant status display
            tenant_status = u.get("tenant_status")
            tenant_status_display = "N/A"
            
            if u.get("user_category") == "Tenant":
                if tenant_status == "active":
                    tenant_status_display = "✅ Active Tenant"
                elif tenant_status == "pending_payment":
                    tenant_status_display = "⏳ Payment Pending"
                elif tenant_status == "pending":
                    tenant_status_display = "⏳ Pending Approval"
                else:
                    tenant_status_display = "Tenant"
            elif tenant_status == "pending" and u.get("user_category") != "Tenant":
                tenant_status_display = "⏳ Request Pending"
            
            user_list.append({
                "user_id": u.get("user_id", ""),
                "username": u.get("username", ""),
                "first_name": u.get("first_name", ""),
                "last_name": u.get("last_name", ""),
                "email": u.get("email", ""),
                "user_category": u.get("user_category", "User"),
                "activity_status": u.get("activity_status", "Active"),
                "payment_status": u.get("payment_status", "free"),
                "tenant_status": tenant_status,
                "tenant_status_display": tenant_status_display,
                "assigned_property": u.get("assigned_property_name", ""),
                "rental_start_date": u.get("rental_start_date", ""),
                "rental_end_date": u.get("rental_end_date", ""),
                "created_at": u.get("created_at"),
                "last_login": u.get("last_login"),
                "created_by": u.get("created_by", ""),
                "permissions": u.get("permissions") if u.get("user_category") in ("Sub-Administrator", "Agent") else None,
                "can_edit_permissions": can_edit_permissions(current_user, u, users),
                "protected": is_protected_account(current_user, u, users),
                "commission_rate": (float(u.get("commission_rate") or 0) if u.get("user_category") in ("Sub-Administrator", "Agent") else None),
                "can_set_commission": (u.get("user_category") in ("Sub-Administrator", "Agent")
                                       and current_user.get("user_category") in ("Super Administrator", "Administrator")
                                       and can_manage_account(current_user, u, users)),
                "can_manage": can_manage_account(current_user, u, users) and u.get("user_id") != current_user.get("user_id"),
                "admin_mode": (("independent" if u.get("independent") else
                                "super_admin" if house_owner_id(u, users) else "own")
                               if u.get("user_category") == "Administrator" else None),
                "rent_amount": u.get("rent_amount", 0),
                "payment_reference": u.get("offline_payment_reference") or u.get("payment_reference", "")
            })
        
        return JSONResponse({
            "success": True,
            "users": user_list,
            "count": len(user_list)
        })
        
    except Exception as e:
        logger.error(f"Error getting users list: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET USER DETAILS (For management)
# ============================================
@router.get("/get_user_details/{user_id}")
async def get_user_details(request: Request, user_id: str):
    """Get detailed information about a specific user"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        if current_user.get("user_category") not in ["Super Administrator", "Administrator"] \
                and user_id != current_user.get("user_id"):
            return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
        if current_user.get("user_category") == "Administrator" and user_id != current_user.get("user_id"):
            scope = users_in_scope(current_user, db.get_data())
            if user_id not in scope:
                return JSONResponse(status_code=403, content={"success": False, "detail": "That account isn't in your scope"})

        users = db.get_collection("users")
        target_user = None
        for u in users:
            if u.get("user_id") == user_id:
                target_user = u
                break
        
        if not target_user:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "User not found"}
            )
        
        return JSONResponse({
            "success": True,
            "user": public_user(target_user)
        })
        
    except Exception as e:
        logger.error(f"Error getting user details: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET AVAILABLE PROPERTIES
# ============================================
@router.get("/get_available_properties")
async def get_available_properties(request: Request):
    """Get all available properties for dropdown"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        all_properties = db.get_collection("properties")
        available_properties = []
        
        for prop in all_properties:
            if prop.get("available", True):
                available_properties.append({
                    "_id": prop.get("_id"),
                    "id": prop.get("id"),
                    "name": prop.get("name"),
                    "price": prop.get("price"),
                    "building_name": prop.get("building_name", "Unknown Building")
                })
        
        return JSONResponse({
            "success": True,
            "properties": available_properties
        })
        
    except Exception as e:
        logger.error(f"Error getting available properties: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET ALL USERS (For dropdown - keeping original)
# ============================================
@router.get("/get_all_users_for_dropdown")
async def get_all_users_for_dropdown(request: Request):
    """Get all users for dropdown selection (with names)"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        if current_user.get("user_category") not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
        
        all_users = db.get_collection("users")
        user_list = []
        
        for user in all_users:
            # Skip current user
            if user.get("user_id") == current_user.get("user_id"):
                continue
            
            user_list.append({
                "user_id": user.get("user_id"),
                "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user.get("user_id"),
                "email": user.get("email"),
                "category": user.get("user_category", "User")
            })
        
        # Sort by user_id
        user_list.sort(key=lambda x: x["user_id"])
        
        return JSONResponse({
            "success": True,
            "users": user_list
        })
        
    except Exception as e:
        logger.error(f"Error getting all users for dropdown: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET BUILDINGS
# ============================================
@router.get("/get_buildings")
async def get_buildings(request: Request):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        if current_user.get("user_category") not in ["Super Administrator", "Administrator"]:
            return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
        
        buildings = db.get_collection("buildings")
        return JSONResponse({"buildings": buildings})
        
    except Exception as e:
        logger.error(f"Error getting buildings: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET PROPERTIES
# ============================================
@router.get("/get_properties")
async def get_properties(request: Request):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        if current_user.get("user_category") not in ["Super Administrator", "Administrator"]:
            return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
        
        properties = db.get_collection("properties")
        return JSONResponse({"properties": properties})
        
    except Exception as e:
        logger.error(f"Error getting properties: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# MANAGE USER STATUS
# ============================================
@router.post("/manage_user_status")
async def manage_user_status(request: Request):
    """Activate or deactivate a user"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        data = await request.json()
        user_id = data.get("user_id")
        action = data.get("action")
        
        if not user_id or action not in ["activate", "deactivate"]:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Invalid request. Need user_id and action (activate/deactivate)"}
            )
        
        users = db.get_collection("users")
        target_user = None
        
        for user in users:
            if user.get("user_id") == user_id:
                target_user = user
                break
        
        if not target_user:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": f"User '{user_id}' not found"}
            )
        
        # Prevent modifying Super Administrator
        if target_user.get("user_category") == "Super Administrator":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Cannot modify Super Administrator"}
            )
        
        # Administrators: only accounts in their own team (created by them or
        # by someone below them); other Administrators and their staff are protected
        if category == "Administrator" and not can_manage_account(current_user, target_user, users):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "This account is protected: it belongs to another Administrator's team"
                         if is_protected_account(current_user, target_user, users) else "You can only manage users you created"}
            )
        
        new_status = "Active" if action == "activate" else "Inactive"
        target_user["activity_status"] = new_status
        target_user["updated_at"] = datetime.now().isoformat()
        
        success = db.update_collection_item("users", target_user.get("_id"), target_user)
        
        if success:
            return JSONResponse({
                "success": True,
                "message": f"User '{user_id}' {action}d successfully"
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to update user"}
            )
            
    except Exception as e:
        logger.error(f"Error managing user status: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# CREATE BUILDING (Fixed)
# ============================================
@router.post("/create_building")
async def create_building(
    request: Request,
    name: str = Form(None),
    description: str = Form(None),
    address: str = Form(None),
    country: str = Form(None),
    state: str = Form(None),
    unit_type: str = Form(None),
    number_of_units: int = Form(None),
    category: str = Form(None),
    photos: List[UploadFile] = File(None)
):
    try:
        # Get current user from session
        session_token = request.cookies.get("session_token")
        if not session_token:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        current_user_data = security.get_current_user(session_token)
        if not current_user_data:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Invalid session"}
            )
        
        # Get full user from database
        users = db.get_collection("users")
        current_user = None
        for u in users:
            if u.get("user_id") == current_user_data.get("user_id"):
                current_user = u
                break
        
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "User not found"}
            )
        
        # Check if user has permission
        user_category = current_user.get("user_category", "")
        if not has_create_permission(current_user, "buildings"):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You don't have permission to create buildings. Ask your Administrator to allow it."}
            )
        
        # Validate required fields
        if not all([name, description, address, state, unit_type, number_of_units, category]):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "All fields are required"}
            )
        try:
            country, state = validate_location(country, state)
        except ValueError as e:
            return JSONResponse(status_code=400, content={"success": False, "detail": str(e)})
       
        
        # After getting current_user, add this usage check:
        user_id = current_user.get("user_id")
        all_users = db.get_collection("users")
        owner_id = team_owner_id(user_id, all_users)
        owner = next((u for u in all_users if u.get("user_id") == owner_id), current_user)
        payment_status = "paid" if user_category == "Super Administrator" else owner.get("payment_status", "free")
        # Plan limits are the landlord's: count the whole team's buildings
        buildings = db.get_collection("buildings")
        existing_buildings = [b for b in buildings if team_owner_id(b.get("created_by"), all_users) == owner_id]
        
        # Check if free user has reached limit
        if payment_status != "paid" and len(existing_buildings) >= 1:
            return JSONResponse(
                status_code=403,
                content={
                    "success": False, 
                    "detail": "Free plan users can only create 1 building. Please upgrade your plan to create more."
                }
            )
        #End of the usage check
        
        # (The property and tenant limit checks that were pasted here by mistake
        # are removed: they blocked free admins from creating their building.)
        
        # Upload photos
        photo_urls = []
        photos = filter_empty_uploads(photos)  # browsers send an empty part when no photo is chosen
        if photos:
            validate_photos(photos)
            for photo in photos:
                try:
                    url = upload_to_firebase(photo, f"buildings/{datetime.now().strftime('%Y%m')}")
                    photo_urls.append(url)
                except Exception as e:
                    logger.error(f"Failed to upload photo: {e}")
       
        
       
        # Create building
        building_id = new_id("building")
        building = {
            "_id": building_id,
            "id": building_id,
            "name": name,
            "description": description,
            "address": address,
            "country": country,
            "state": state,
            "unit_type": unit_type,
            "number_of_units": int(number_of_units),
            "category": category,
            "created_by": current_user.get("user_id"),
            "created_by_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
            "photos": photo_urls,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat()
        }
        
        success = db.add_to_collection("buildings", building)
        
        if success:
            return JSONResponse({
                "success": True,
                "message": f"Building '{name}' created successfully with {len(photo_urls)} photos",
                "building": building
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to create building"}
            )
            
    except Exception as e:
        logger.error(f"Error creating building: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# ============================================
# GET ADMIN DASHBOARD STATS
# ============================================
@router.get("/get_admin_dashboard_stats")
async def get_admin_dashboard_stats(request: Request):
    """Get dashboard statistics for admin"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        users = db.get_collection("users")
        complaints = db.get_collection("complaints")
        
        # Only people in this administrator's scope
        scope = users_in_scope(current_user, db.get_data())
        if scope is not None:
            users = [u for u in users if u.get("user_id") in scope]

        # Count pending tenants (users with tenant_status='pending')
        pending_tenants = [u for u in users if u.get("tenant_status") == "pending" and u.get("user_category") != "Tenant"]
        
        # Count pending payments (users with tenant_status='pending_payment')
        # Reported rent payments on properties this administrator manages
        pending_payments = [r for r in rent_payments_awaiting(current_user, db.get_data()) if r["reported"]]
        
        # Count tenants who have paid but still need to sign their agreement
        pending_agreements = [u for u in users if u.get("tenant_status") == "pending_agreement" and u.get("user_category") == "Tenant"]
        
        # Count new messages (unread chats)
        chats = db.get_collection("chats")
        new_messages = 0
        for chat in chats:
            if not chat.get("read", False):
                new_messages += 1
        
        # The headline tiles, counted the same way as the dashboard page
        from access import admin_portfolio
        p_buildings, p_properties, p_active = admin_portfolio(current_user, db.get_data())
        return JSONResponse({
            "success": True,
            "stats": {
                "pending_tenants": len(pending_tenants),
                "pending_payments": len(pending_payments),
                "pending_agreements": len(pending_agreements),
                "new_messages": new_messages,
                "properties": len(p_properties),
                "buildings": len(p_buildings),
                "active_tenants": len(p_active),
                "unpaid_commissions": sum(1 for c in _commissions_visible(current_user, db.get_data()) if c.get("status") != "paid"),
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting admin dashboard stats: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
    
    
# ============================================
# CREATE PROPERTY (Fixed)
# ============================================
@router.post("/create_property")
async def create_property(
    request: Request,
    name: str = Form(None),
    description: str = Form(None),
    building_id: str = Form(None),
    price: float = Form(None),
    monthly_price: float = Form(None),
    rent_months: int = Form(None),
    visibility: str = Form("local"),
    photos: List[UploadFile] = File(None)
):
    try:
        # Get current user from session
        session_token = request.cookies.get("session_token")
        if not session_token:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        current_user_data = security.get_current_user(session_token)
        if not current_user_data:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Invalid session"}
            )
        
        # Get full user from database
        users = db.get_collection("users")
        current_user = None
        for u in users:
            if u.get("user_id") == current_user_data.get("user_id"):
                current_user = u
                break
        
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "User not found"}
            )
        
        # Check if user has permission
        user_category = current_user.get("user_category", "")
        if not has_create_permission(current_user, "properties"):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You don't have permission to create properties. Ask your Administrator to allow it."}
            )
        
        # Validate required fields
        # Rent per month x number of months = the rental price (kept in "price")
        rent_fields = {}
        rent_error = apply_rent_terms(rent_fields, monthly_price, rent_months, price) if (price or monthly_price) else "Enter the rent per month"
        if not all([name, description, building_id]) or rent_error:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "All fields are required" if not all([name, description, building_id]) else rent_error}
            )
        
        
        # After getting current_user, add this usage check:
        user_id = current_user.get("user_id")
        all_users = db.get_collection("users")
        owner_id = team_owner_id(user_id, all_users)
        owner = next((u for u in all_users if u.get("user_id") == owner_id), current_user)
        payment_status = "paid" if user_category == "Super Administrator" else owner.get("payment_status", "free")
        properties = db.get_collection("properties")
        existing_properties = [p for p in properties if team_owner_id(p.get("created_by"), all_users) == owner_id]
        
        # Check if free user has reached limit
        if payment_status != "paid" and len(existing_properties) >= 1:
            return JSONResponse(
                status_code=403,
                content={
                    "success": False, 
                    "detail": "Free plan users can only create 1 property. Please upgrade your plan to create more."
                }
            )
        
        
        # Find the building
        buildings = db.get_collection("buildings")
        building = None
        for b in buildings:
            if b.get("_id") == building_id or b.get("id") == building_id:
                building = b
                break
        
        if not building:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Building not found"}
            )
        if not can_use_building(current_user, building, db.get_collection("users")):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You can only add properties to your own team's buildings"}
            )
        
        # Upload photos
        photo_urls = []
        photos = filter_empty_uploads(photos)  # browsers send an empty part when no photo is chosen
        if photos:
            validate_photos(photos)
            for photo in photos:
                try:
                    url = upload_to_firebase(photo, f"properties/{datetime.now().strftime('%Y%m')}")
                    photo_urls.append(url)
                except Exception as e:
                    logger.error(f"Failed to upload photo: {e}")
        
        # Create property
        new_property_id = new_id("property")
        property_data = {
            "_id": new_property_id,
            "id": new_property_id,
            "name": name,
            "description": description,
            "building_id": building_id,
            "building_name": building.get("name"),
            "building_address": building.get("address"),
            "building_state": building.get("state"),
            "building_country": building.get("country") or DEFAULT_COUNTRY,
            **rent_fields,
            "visibility": visibility,
            "photos": photo_urls,
            "available": True,
            "created_by": current_user.get("user_id"),
            "created_by_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat()
        }
        
        success = db.add_to_collection("properties", property_data)
        
        # if success:
        #     return JSONResponse({
        #         "success": True,
        #         "message": f"Property '{name}' created successfully with {len(photo_urls)} photos",
        #         "property": property_data
        #     })
        # In create_property function, after successful creation, modify the return:
        if success:
            # Return property data so the frontend can use it
            return JSONResponse({
                "success": True,
                "message": f"Property '{name}' created successfully with {len(photo_urls)} photos",
                "property": property_data,
                "redirect_to_agreement": True,  # Add this flag
                "property_id": property_data.get("_id") or property_data.get("id"), #New
                "property_name": property_data.get("name") #New
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to create property"}
            )
            
    except Exception as e:
        logger.error(f"Error creating property: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )

# Add this to admin.py after the existing create_property function

# ============================================
# CREATE MULTIPLE PROPERTIES (Batch Creation)
# ============================================
@router.post("/create_multiple_properties")
async def create_multiple_properties(
    request: Request,
    name: str = Form(None),
    description: str = Form(None),
    building_id: str = Form(None),
    price: float = Form(None),
    monthly_price: float = Form(None),
    rent_months: int = Form(None),
    visibility: str = Form("local"),
    count: int = Form(1),
    photos: List[UploadFile] = File(None)
):
    """Create multiple properties with sequential numbering"""
    try:
        # Get current user from session
        session_token = request.cookies.get("session_token")
        if not session_token:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        current_user_data = security.get_current_user(session_token)
        if not current_user_data:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Invalid session"}
            )
        
        # Get full user from database
        users = db.get_collection("users")
        current_user = None
        for u in users:
            if u.get("user_id") == current_user_data.get("user_id"):
                current_user = u
                break
        
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "User not found"}
            )
        
        # Check if user has permission
        user_category = current_user.get("user_category", "")
        if not has_create_permission(current_user, "properties"):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You don't have permission to create properties. Ask your Administrator to allow it."}
            )
        
        # Validate required fields
        # Rent per month x number of months = the rental price (kept in "price")
        rent_fields = {}
        rent_error = apply_rent_terms(rent_fields, monthly_price, rent_months, price) if (price or monthly_price) else "Enter the rent per month"
        if not all([name, description, building_id]) or rent_error:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "All fields are required" if not all([name, description, building_id]) else rent_error}
            )
        
        if count < 1 or count > 20:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Number of properties must be between 1 and 20"}
            )
        
        # Find the building
        buildings = db.get_collection("buildings")
        building = None
        for b in buildings:
            if b.get("_id") == building_id or b.get("id") == building_id:
                building = b
                break
        
        if not building:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Building not found"}
            )
        if not can_use_building(current_user, building, db.get_collection("users")):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You can only add properties to your own team's buildings"}
            )
        
        # Upload photos once (reuse for all properties)
        photo_urls = []
        photos = filter_empty_uploads(photos)  # browsers send an empty part when no photo is chosen
        if photos:
            validate_photos(photos)
            for photo in photos:
                try:
                    url = upload_to_firebase(photo, f"properties/{datetime.now().strftime('%Y%m')}")
                    photo_urls.append(url)
                except Exception as e:
                    logger.error(f"Failed to upload photo: {e}")
        
        # Check usage limits
        user_id = current_user.get("user_id")
        all_users = db.get_collection("users")
        owner_id = team_owner_id(user_id, all_users)
        owner = next((u for u in all_users if u.get("user_id") == owner_id), current_user)
        payment_status = "paid" if user_category == "Super Administrator" else owner.get("payment_status", "free")
        all_properties = db.get_collection("properties")
        existing_properties = [p for p in all_properties if team_owner_id(p.get("created_by"), all_users) == owner_id]
        
        # Check if free user has reached limit
        if payment_status != "paid" and len(existing_properties) + count > 1:
            return JSONResponse(
                status_code=403,
                content={
                    "success": False, 
                    "detail": f"Free plan users can only create 1 property total. You already have {len(existing_properties)}. Please upgrade your plan or reduce the number of properties."
                }
            )
        
        # Check if there are existing properties with similar names to determine starting number
        existing_similar = [p for p in all_properties if p.get("name", "").startswith(name)]
        base_name = name
        created_properties = []
        
        for i in range(count):
            # Generate property name with number
            if count > 1:
                property_name = f"{base_name} - Unit {i + 1}"
            else:
                property_name = base_name
            
            # Create property
            new_property_id = new_id("property")
            property_data = {
                "_id": new_property_id,
                "id": new_property_id,
                "name": property_name,
                "description": description,
                "building_id": building_id,
                "building_name": building.get("name"),
                "building_address": building.get("address"),
                "building_state": building.get("state"),
                "building_country": building.get("country") or DEFAULT_COUNTRY,
            "building_country": building.get("country") or DEFAULT_COUNTRY,
                **rent_fields,
                "visibility": visibility,
                "photos": photo_urls,
                "available": True,
                "created_by": current_user.get("user_id"),
                "created_by_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id"),
                "created_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
                "unit_number": i + 1,
                "parent_name": base_name if count > 1 else None
            }
            
            success = db.add_to_collection("properties", property_data)
            if success:
                created_properties.append(property_data)
        
        if created_properties:
            return JSONResponse({
                "success": True,
                "message": f"Created {len(created_properties)} properties successfully with {len(photo_urls)} photos each",
                "properties": created_properties,
                "count": len(created_properties),
                "redirect_to_agreement": True,  # Add this flag
                "property_id": property_data.get("_id") or property_data.get("id"), #New
                "property_name": property_data.get("name") #New
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to create properties"}
            )
            
    except Exception as e:
        logger.error(f"Error creating multiple properties: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
    
# ============================================
# GET NOTIFICATION COUNTS FOR HEADER BADGE (Role-Based)
# ============================================
@router.get("/get_notification_counts")
async def get_notification_counts(request: Request):
    """Get notification counts for the header badge based on user role"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        user_id = current_user.get("user_id")
        user_category = current_user.get("user_category", "")
        
        # Get all users and data
        users = db.get_collection("users")
        properties = db.get_collection("properties")
        chat_data = db.get_data()
        
        # Initialize counts
        pending_tenants = 0
        pending_payments = 0
        pending_agreements = 0
        unread_messages = 0
        
        # ============================================
        # ROLE-BASED NOTIFICATION COUNTS
        # ============================================
        
        if user_category in ["Super Administrator", "Administrator"]:
            # ADMIN: See all pending tenants and payments
            pending_tenant_ids = set()
            for u in users:
                if u.get("tenant_status") == "pending" and u.get("user_category") != "Tenant":
                    pending_tenant_ids.add(u.get("user_id"))
            pending_tenants = len(pending_tenant_ids)
            
            # Reported rent payments on properties this administrator manages
            pending_payments = sum(1 for r in rent_payments_awaiting(current_user, chat_data) if r["reported"])
            
            pending_agreement_ids = set()
            for u in users:
                if u.get("user_category") == "Tenant" and u.get("tenant_status") == "pending_agreement":
                    pending_agreement_ids.add(u.get("user_id"))
            pending_agreements = len(pending_agreement_ids)
            
        elif user_category == "Sub-Administrator":
            # SUB-ADMIN: See pending tenants they created, and pending payments for their tenants
            # Get all users created by this sub-admin (agents and regular users)
            created_users = []
            for u in users:
                if u.get("created_by") == user_id:
                    created_users.append(u.get("user_id"))
            
            # Pending tenants created by this sub-admin
            pending_tenant_ids = set()
            for u in users:
                if (u.get("tenant_status") == "pending" and 
                    u.get("user_category") != "Tenant" and 
                    u.get("created_by") == user_id):
                    pending_tenant_ids.add(u.get("user_id"))
            pending_tenants = len(pending_tenant_ids)
            
            # Pending payments for tenants assigned by this sub-admin or their agents
            pending_payment_ids = set()
            for u in users:
                if (u.get("user_category") == "Tenant" and 
                    u.get("tenant_status") == "pending_payment"):
                    # Check if assigned by this sub-admin or by an agent they created
                    assigned_by = u.get("tenant_assigned_by")
                    if assigned_by == user_id or assigned_by in created_users:
                        pending_payment_ids.add(u.get("user_id"))
            pending_payments = len(pending_payment_ids)
            
            # Tenants awaiting agreement signature, assigned by this sub-admin or their agents
            pending_agreement_ids = set()
            for u in users:
                if (u.get("user_category") == "Tenant" and 
                    u.get("tenant_status") == "pending_agreement"):
                    assigned_by = u.get("tenant_assigned_by")
                    if assigned_by == user_id or assigned_by in created_users:
                        pending_agreement_ids.add(u.get("user_id"))
            pending_agreements = len(pending_agreement_ids)
            
        elif user_category == "Agent":
            # AGENT: See pending payments for their tenants, and their own messages
            # Pending payments for tenants assigned by this agent
            pending_payment_ids = set()
            for u in users:
                if (u.get("user_category") == "Tenant" and 
                    u.get("tenant_status") == "pending_payment" and
                    u.get("tenant_assigned_by") == user_id):
                    pending_payment_ids.add(u.get("user_id"))
            pending_payments = len(pending_payment_ids)
            
            # Pending agreement signatures for tenants assigned by this agent
            pending_agreement_ids = set()
            for u in users:
                if (u.get("user_category") == "Tenant" and 
                    u.get("tenant_status") == "pending_agreement" and
                    u.get("tenant_assigned_by") == user_id):
                    pending_agreement_ids.add(u.get("user_id"))
            pending_agreements = len(pending_agreement_ids)
        
        # ============================================
        # UNREAD MESSAGES (All Users)
        # ============================================
        chat_messages = chat_data.get("chat_messages", [])
        # Conversations waiting for this user's reply (cleared when they reply)
        waiting = set()
        for n in chat_data.get("notifications", []):
            if (n.get("user_id") == user_id and n.get("type") == "property_message"
                    and not n.get("treated") and not n.get("read")):
                rd = n.get("related_data") or {}
                waiting.add((rd.get("property_id"), rd.get("thread_user") or rd.get("sender")))
        unread_messages = len(waiting)
        
        # ============================================
        # TOTAL NOTIFICATIONS
        # ============================================
        # Role upgrade requests this user is allowed to decide
        role_requests = pending_role_requests_for(user_category, users)

        # "Request property" requests for properties this user looks after
        from routers.properties import is_property_staff as _is_staff
        props_by_id = {p.get("_id") or p.get("id"): p for p in chat_data.get("properties", [])}
        me = next((u for u in users if u.get("user_id") == user_id), current_user)
        property_requests = sum(1 for r in chat_data.get("property_requests", [])
                                if r.get("status") == "pending" and props_by_id.get(r.get("property_id"))
                                and _is_staff(me, props_by_id[r["property_id"]], users))

        # Complaints with news for this user (cleared by replying or confirming)
        complaint_types = ("complaint_assigned", "complaint_message", "complaint_updated",
                           "complaint_completed", "complaint_escalated", "complaint_resolution_confirmed")
        complaint_updates = len({(n.get("related_data") or {}).get("complaint_id")
                                 for n in chat_data.get("notifications", [])
                                 if n.get("user_id") == user_id and n.get("type") in complaint_types
                                 and not n.get("read") and not n.get("treated")
                                 and (n.get("related_data") or {}).get("complaint_id")})

        total_notifications = pending_tenants + pending_payments + pending_agreements + unread_messages + role_requests + property_requests + complaint_updates
        
        return JSONResponse({
            "success": True,
            "counts": {
                "pending_tenants": pending_tenants,
                "pending_payments": pending_payments,
                "pending_agreements": pending_agreements,
                "unread_messages": unread_messages,
                "role_requests": role_requests,
                "property_requests": property_requests,
                "complaint_updates": complaint_updates,
                "total": total_notifications,
                "user_role": user_category  # For debugging
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting notification counts: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )    
# ============================================
# MARK ALL NOTIFICATIONS AS READ (Role-Based)
# ============================================
@router.post("/mark_notifications_read")
async def mark_notifications_read(request: Request):
    """Mark all notifications as read for the current user"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        user_id = current_user.get("user_id")
        data = db.get_data()
        
        # Mark notifications as read
        notifications = data.get("notifications", [])
        updated = False
        for notif in notifications:
            if notif.get("user_id") == user_id and not notif.get("read", False):
                notif["read"] = True
                updated = True
        
        # Also mark chat messages as read for this user
        chat_messages = data.get("chat_messages", [])
        for msg in chat_messages:
            if msg.get("receiver_id") == user_id and not msg.get("read", False):
                msg["read"] = True
                updated = True
        
        if updated:
            db.update_data(data)
        
        return JSONResponse({
            "success": True,
            "message": "All notifications marked as read"
        })
        
    except Exception as e:
        logger.error(f"Error marking notifications as read: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
    
# Add these new endpoints to admin.py after the existing ones

# ============================================
# GET USER PAYMENT STATUS AND USAGE COUNTS
# ============================================
@router.get("/get_user_usage_counts")
async def get_user_usage_counts(request: Request):
    """Get the usage counts for the current user (buildings, properties, tenants created)"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        user_id = current_user.get("user_id")
        payment_status = current_user.get("payment_status", "free")
        
        # Count buildings created by this user
        buildings = db.get_collection("buildings")
        buildings_count = len([b for b in buildings if b.get("created_by") == user_id])
        
        # Count properties created by this user
        properties = db.get_collection("properties")
        properties_count = len([p for p in properties if p.get("created_by") == user_id])
        
        # Count tenants assigned by this user (users with tenant_status and assigned_by this user)
        users = db.get_collection("users")
        tenants_count = len([u for u in users if u.get("tenant_assigned_by") == user_id and u.get("user_category") == "Tenant"])
        
        return JSONResponse({
            "success": True,
            "payment_status": payment_status,
            "usage": {
                "buildings": buildings_count,
                "properties": properties_count,
                "tenants": tenants_count,
                "max_buildings": 1 if payment_status != "paid" else 999,
                "max_properties": 1 if payment_status != "paid" else 999,
                "max_tenants": 1 if payment_status != "paid" else 999,
                "is_free": payment_status != "paid"
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting user usage counts: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# GET USER PAYMENT STATUS (For dashboard display)
# ============================================
# In admin.py, find the get_user_payment_status function and update:

@router.get("/get_user_payment_status")
async def get_user_payment_status(request: Request):
    """Get the current user's payment status and plan information"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        payment_status = current_user.get("payment_status", "free")
        user_category = current_user.get("user_category", "")
        
        # Count usage
        user_id = current_user.get("user_id")
        buildings = db.get_collection("buildings")
        buildings_count = len([b for b in buildings if b.get("created_by") == user_id])
        
        properties = db.get_collection("properties")
        properties_count = len([p for p in properties if p.get("created_by") == user_id])
        
        users = db.get_collection("users")
        tenants_count = len([u for u in users if u.get("tenant_assigned_by") == user_id and u.get("user_category") == "Tenant"])
        
        # Determine if user is on free plan and has reached limits
        is_free = payment_status != "paid"
        
        # For Administrators and Sub-Administrators on free plan, show upgrade option
        # Super Administrators on free plan should also be able to upgrade
        can_upgrade = is_free and user_category in ["Super Administrator", "Administrator", "Sub-Administrator"]
        
        return JSONResponse({
            "success": True,
            "payment_status": payment_status,
            "user_category": user_category,
            "usage": {
                "buildings": buildings_count,
                "properties": properties_count,
                "tenants": tenants_count,
                "max_buildings": 1 if is_free else 999,
                "max_properties": 1 if is_free else 999,
                "max_tenants": 1 if is_free else 999
            },
            "permissions": {
                "can_create_building": not (is_free and buildings_count >= 1),
                "can_create_property": not (is_free and properties_count >= 1),
                "can_assign_tenant": not (is_free and tenants_count >= 1),
                "can_upgrade": can_upgrade
            },
            "is_free": is_free,
            "message": "You are on the Free Plan. You can create 1 building, 1 property, and assign 1 tenant." if is_free else "You are on a Paid Plan with unlimited access."
        })
        
    except Exception as e:
        logger.error(f"Error getting user payment status: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
# In payments.py or in the payments router section:

@router.get("/get_payment_plans")
async def get_payment_plans(request: Request):
    """Get available payment plans for upgrade"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Only show upgrade plans to users on free plan
        payment_status = current_user.get("payment_status", "free")
        user_category = current_user.get("user_category", "")
        
        # Allow Super Administrators, Administrators, and Sub-Administrators to upgrade
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator"]:
            return JSONResponse({
                "success": True,
                "plans": {},
                "current_plan": "free",
                "is_paid": False,
                "message": "Plan upgrades are only available for Administrators and Sub-Administrators."
            })
        
        plans = {
            "free": {
                "name": "Free Plan",
                "price": 0,
                "price_display": "Free",
                "features": [
                    "1 Building",
                    "1 Property",
                    "1 Tenant",
                    "Basic Support"
                ],
                "is_free": True
            },
            "monthly": {
                "name": "Monthly Plan",
                "price": 15000,
                "price_display": "₦15,000/month",
                "features": [
                    "Unlimited Buildings",
                    "Unlimited Properties",
                    "Unlimited Tenants",
                    "Priority Support",
                    "Monthly Billing"
                ],
                "is_free": False
            },
            "annual": {
                "name": "Annual Plan",
                "price": 162000,
                "price_display": "₦162,000/year",
                "features": [
                    "Unlimited Buildings",
                    "Unlimited Properties",
                    "Unlimited Tenants",
                    "Priority Support",
                    "Annual Billing",
                    "2 Months Free"
                ],
                "is_free": False,
                "savings": "Save ₦18,000 (2 months free)"
            }
        }
        
        # Only show plans that the user can purchase
        if payment_status == "paid":
            # Paid users see their current plan only
            current_plan = current_user.get("plan_type", "monthly")
            return JSONResponse({
                "success": True,
                "plans": {
                    current_plan: plans.get(current_plan, plans["monthly"])
                },
                "current_plan": current_plan,
                "is_paid": True
            })
        
        return JSONResponse({
            "success": True,
            "plans": {
                "monthly": plans["monthly"],
                "annual": plans["annual"]
            },
            "current_plan": "free",
            "is_paid": False
        })
        
    except Exception as e:
        logger.error(f"Error getting payment plans: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )    
# ============================================
# UPGRADE USER PLAN (after a Paystack plan payment)
# ============================================
@router.post("/upgrade_user_plan")
async def upgrade_user_plan(request: Request):
    """Upgrade the signed-in user's plan from a Paystack payment reference.
    The reference must be a plan_upgrade transaction this user started; the
    payment is re-verified with Paystack (status, currency, full amount) and
    can only be applied once. Body 'amount' / 'plan_type' are ignored."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})

        body = await request.json()
        reference = (body.get("payment_reference") or "").strip()
        if not reference:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Payment reference is required"})

        txn = next((t for t in db.get_collection("transactions") if t.get("reference") == reference), None)
        if is_normal_account(current_user):
            return JSONResponse(status_code=403, content={"success": False, "detail": NORMAL_ACCOUNT_MESSAGE})
        if not txn or txn.get("user_id") != current_user.get("user_id") or txn.get("payment_type") != "plan_upgrade":
            return JSONResponse(status_code=400, content={"success": False, "detail": "No plan payment with this reference was found on your account"})

        from routers.payments import finalize_transaction
        try:
            outcome = await finalize_transaction(reference)
        except ValueError as e:
            return JSONResponse(status_code=400, content={"success": False, "detail": str(e)})

        if outcome["status"] == "already_processed":
            return JSONResponse({"success": True, "message": "This payment has already been applied to your plan."})
        return JSONResponse({"success": True, "message": "Plan upgraded successfully! You now have unlimited access."})

    except Exception as e:
        logger.error(f"Error upgrading plan: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to upgrade plan"})



# Add these endpoints to admin.py

# ============================================
# BACKUP DATABASE (Super Admin only)
# ============================================
@router.get("/backup_database")
async def backup_database(request: Request):
    """Backup the entire database - Super Admin only"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Only Super Admin can backup
        if current_user.get("user_category") != "Super Administrator":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied. Only Super Administrators can backup the database."}
            )
        
        # Get all data
        data = db.get_data()
        
        # Same file format as the backup taken before a reset (routers/system.py)
        from routers.system import build_backup
        backup_data = build_backup(data, current_user.get("user_id"), reason="manual")
        
        return JSONResponse({
            "success": True,
            "message": "Database backup created successfully",
            "data": backup_data
        })
        
    except Exception as e:
        logger.error(f"Error backing up database: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# RESTORE DATABASE (Super Admin only)
# ============================================
@router.post("/restore_database")
async def restore_database(request: Request):
    """Restore the entire database from backup - Super Admin only"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Only Super Admin can restore
        if current_user.get("user_category") != "Super Administrator":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied. Only Super Administrators can restore the database."}
            )
        
        body = await request.json()
        
        # Validate backup data structure
        if "data" not in body or "backup_info" not in body:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Invalid backup file format"}
            )
        
        backup_data = body.get("data", {})
        
        # Validate that backup contains required collections
        required_collections = ["users", "buildings", "properties"]
        for collection in required_collections:
            if collection not in backup_data:
                return JSONResponse(
                    status_code=400,
                    content={"success": False, "detail": f"Missing required collection: {collection}"}
                )
        
        # Restore the data
        success = db.update_data(backup_data)
        
        if success:
            # Log the restore
            logger.info(f"Database restored by {current_user.get('user_id')} at {datetime.now().isoformat()}")
            
            return JSONResponse({
                "success": True,
                "message": "Database restored successfully"
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to restore database"}
            )
        
    except Exception as e:
        logger.error(f"Error restoring database: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )    
    
# ============================================
# UPDATE BUILDING - SIMPLE FIX
# ============================================
@router.put("/update_building/{building_id}")
async def update_building(
    request: Request,
    building_id: str,
    name: str = Form(None),
    description: str = Form(None),
    address: str = Form(None),
    country: str = Form(None),
    state: str = Form(None),
    unit_type: str = Form(None),
    number_of_units: int = Form(None),
    category: str = Form(None),
    photos: List[UploadFile] = File(None)
):
    """Update an existing building"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # NOTE: renamed from `category` -> `user_category`. The route also has a
        # `category` Form field (the building's rental category), and reusing the
        # same name for the current user's role silently clobbered it, so saved
        # buildings ended up with category="Administrator" instead of the actual
        # value the form submitted.
        user_category = current_user.get("user_category", "")
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        # Get all data
        data = db.get_data()
        buildings = data.get("buildings", [])
        
        # Find the building
        building = None
        building_index = -1
        for idx, b in enumerate(buildings):
            if b.get("_id") == building_id or b.get("id") == building_id:
                building = b
                building_index = idx
                break
        
        if not building:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Building not found"}
            )
        
        # Check if user has permission to edit this building
        if not can_modify_item(current_user, building, db.get_collection("users")):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only the person who created this building, someone above them, or the Super Administrator can edit it"}
            )
        
        # Update fields
        if name is not None:
            building["name"] = name
        if description is not None:
            building["description"] = description
        if address is not None:
            building["address"] = address
        if state is not None or country is not None:
            try:
                building["country"], building["state"] = validate_location(
                    country if country is not None else building.get("country"),
                    state if state is not None else building.get("state"))
            except ValueError as e:
                return JSONResponse(status_code=400, content={"success": False, "detail": str(e)})
        if unit_type is not None:
            building["unit_type"] = unit_type
        if number_of_units is not None:
            building["number_of_units"] = int(number_of_units)
        if category is not None:
            building["category"] = category
        
        # Upload new photos if provided (filter out the empty file part that
        # browsers submit when the file input is left untouched)
        photos = filter_empty_uploads(photos)
        if photos:
            validate_photos(photos)
            photo_urls = []
            for photo in photos:
                try:
                    url = upload_to_firebase(photo, f"buildings/{datetime.now().strftime('%Y%m')}")
                    photo_urls.append(url)
                except Exception as e:
                    logger.error(f"Failed to upload photo: {e}")
            if photo_urls:
                # Keep existing photos and add new ones (limit to MAX_PHOTOS)
                existing_photos = building.get("photos", [])
                all_photos = existing_photos + photo_urls
                building["photos"] = all_photos[:MAX_PHOTOS]
        
        building["updated_at"] = datetime.now().isoformat()
        
        # Update the building in the list
        data["buildings"][building_index] = building

        # Keep the copies on its properties in step (used by search and listings)
        for p in data.get("properties", []):
            if p.get("building_id") in (building.get("_id"), building.get("id")):
                p["building_name"] = building.get("name")
                p["building_address"] = building.get("address")
                p["building_state"] = building.get("state")
                p["building_country"] = building.get("country") or DEFAULT_COUNTRY
        
        # Save the entire data
        success = db.update_data(data)
        
        if success:
            return JSONResponse({
                "success": True,
                "message": f"Building '{building.get('name')}' updated successfully",
                "building": building
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to update building"}
            )
    
    except HTTPException as e:
        # Preserve the intended status code (e.g. 400 from validate_photos)
        # instead of masking it as a 500.
        logger.warning(f"Update building rejected: {e.detail}")
        return JSONResponse(status_code=e.status_code, content={"success": False, "detail": e.detail})
    except Exception as e:
        logger.error(f"Error updating building: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# UPDATE PROPERTY - SIMPLE FIX
# ============================================
@router.put("/update_property/{property_id}")
async def update_property(
    request: Request,
    property_id: str,
    name: str = Form(None),
    description: str = Form(None),
    building_id: str = Form(None),
    price: float = Form(None),
    monthly_price: float = Form(None),
    rent_months: int = Form(None),
    visibility: str = Form(None),
    photos: List[UploadFile] = File(None)
):
    """Update an existing property"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        # Get all data
        data = db.get_data()
        properties = data.get("properties", [])
        
        # Find the property
        property_item = None
        property_index = -1
        for idx, p in enumerate(properties):
            if p.get("_id") == property_id or p.get("id") == property_id:
                property_item = p
                property_index = idx
                break
        
        if not property_item:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Property not found"}
            )
        
        # Check if user has permission to edit this property
        if not can_modify_item(current_user, property_item, db.get_collection("users")):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only the person who created this property, someone above them, or the Super Administrator can edit it"}
            )
        
        # Check if property is occupied
        if property_item.get("occupied_by"):
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Cannot edit an occupied property. The tenant must be removed first."}
            )
        
        # Update fields
        if name is not None:
            property_item["name"] = name
        if description is not None:
            property_item["description"] = description
        if price is not None or monthly_price is not None or rent_months is not None:
            rent_error = apply_rent_terms(property_item, monthly_price, rent_months, price)
            if rent_error:
                return JSONResponse(status_code=400, content={"success": False, "detail": rent_error})
        if visibility is not None:
            property_item["visibility"] = visibility
        
        # Update building reference if changed
        if building_id is not None and building_id != property_item.get("building_id"):
            # Find the new building
            buildings = data.get("buildings", [])
            new_building = None
            for b in buildings:
                if b.get("_id") == building_id or b.get("id") == building_id:
                    new_building = b
                    break
            
            if not new_building:
                return JSONResponse(status_code=404, content={"success": False, "detail": "Building not found"})
            if not can_use_building(current_user, new_building, data.get("users", [])):
                return JSONResponse(status_code=403, content={"success": False,
                    "detail": "You can only move a property to one of your own team's buildings"})
            if new_building:
                property_item["building_id"] = building_id
                property_item["building_name"] = new_building.get("name")
                property_item["building_address"] = new_building.get("address")
                property_item["building_state"] = new_building.get("state")
                property_item["building_country"] = new_building.get("country") or DEFAULT_COUNTRY
        
        # Upload new photos if provided (filter out the empty file part that
        # browsers submit when the file input is left untouched)
        photos = filter_empty_uploads(photos)
        if photos:
            validate_photos(photos)
            photo_urls = []
            for photo in photos:
                try:
                    url = upload_to_firebase(photo, f"properties/{datetime.now().strftime('%Y%m')}")
                    photo_urls.append(url)
                except Exception as e:
                    logger.error(f"Failed to upload photo: {e}")
            if photo_urls:
                # Keep existing photos and add new ones (limit to MAX_PHOTOS)
                existing_photos = property_item.get("photos", [])
                all_photos = existing_photos + photo_urls
                property_item["photos"] = all_photos[:MAX_PHOTOS]
        
        property_item["updated_at"] = datetime.now().isoformat()
        
        # Update the property in the list
        data["properties"][property_index] = property_item
        
        # Save the entire data
        success = db.update_data(data)
        
        if success:
            return JSONResponse({
                "success": True,
                "message": f"Property '{property_item.get('name')}' updated successfully",
                "property": property_item
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to update property"}
            )
            
    except HTTPException as e:
        # Preserve the intended status code (e.g. 400 from validate_photos)
        # instead of masking it as a 500.
        logger.warning(f"Update property rejected: {e.detail}")
        return JSONResponse(status_code=e.status_code, content={"success": False, "detail": e.detail})
    except Exception as e:
        logger.error(f"Error updating property: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
    
# ============================================
# GET BUILDING DETAILS FOR EDIT - FIXED
# ============================================
@router.get("/get_building_details/{building_id}")
async def get_building_details(request: Request, building_id: str):
    """Get building details for editing"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        buildings = db.get_collection("buildings")
        building = None
        for b in buildings:
            if b.get("_id") == building_id or b.get("id") == building_id:
                building = b
                break
        
        if not building:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Building not found"}
            )
        
        # Check permission
        if not can_modify_item(current_user, building, db.get_collection("users")):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only the person who created this building, someone above them, or the Super Administrator can view it"}
            )
        
        return JSONResponse({
            "success": True,
            "building": building
        })
        
    except Exception as e:
        logger.error(f"Error getting building details: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# TENANCY DATES (Administrator)
# ============================================
def _tenancy_context(current_user: dict, data: dict, user_id: str):
    """(tenant, property, error response) for a tenancy this administrator may change."""
    if current_user.get("user_category") not in ["Super Administrator", "Administrator"]:
        return None, None, JSONResponse(status_code=403, content={"success": False, "detail": "Only Administrators can change tenancy dates"})
    users = data.get("users", [])
    tenant = next((u for u in users if u.get("user_id") == user_id), None)
    if not tenant or not tenant.get("assigned_property_id") or (
            tenant.get("user_category") != "Tenant" and tenant.get("tenant_status") not in ("pending_payment", "pending_agreement")):
        return None, None, JSONResponse(status_code=404, content={"success": False, "detail": "No tenancy found for that account"})
    prop = _find_property(data.get("properties", []), tenant.get("assigned_property_id"))
    if not prop or not _can_manage_property(current_user, prop, users):
        return None, None, JSONResponse(status_code=403, content={"success": False, "detail": "You don't manage this tenant's property"})
    return tenant, prop, None


def _tenant_agreements(data: dict, tenant: dict, prop: dict) -> list:
    keys = {prop.get("_id"), prop.get("id")} - {None}
    return [a for a in data.get("agreements", [])
            if a.get("tenant_id") == tenant.get("user_id") and a.get("property_id") in keys
            and a.get("status") not in ("unassigned", "cancelled")]


@router.get("/tenancy/{user_id}")
async def get_tenancy(request: Request, user_id: str):
    current_user = get_current_user(request)
    if not current_user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    data = db.get_data()
    tenant, prop, error = _tenancy_context(current_user, data, user_id)
    if error:
        return error
    agreements = _tenant_agreements(data, tenant, prop)
    signed = [a for a in agreements if a.get("signed")]
    agreement = max(signed, key=lambda a: a.get("signed_at") or "") if signed else (agreements[-1] if agreements else None)
    return JSONResponse({"success": True,
        "tenant_id": user_id,
        "tenant_name": f"{tenant.get('first_name', '')} {tenant.get('last_name', '')}".strip() or user_id,
        "tenant_status": tenant.get("tenant_status"),
        "property_id": prop.get("_id") or prop.get("id"), "property_name": prop.get("name"),
        "start_date": tenant.get("rental_start_date"), "end_date": tenant.get("rental_end_date"),
        "agreement": {"id": agreement.get("_id") or agreement.get("id"), "signed": bool(agreement.get("signed")),
                      "start_date": agreement.get("start_date"), "end_date": agreement.get("end_date")} if agreement else None,
        **rent_terms(prop)})


@router.post("/update_tenancy_dates")
async def update_tenancy_dates(request: Request):
    """Change a tenancy's dates. The property and the tenant's agreements for
    it (signed, or awaiting signature) take the same dates; each change is
    kept in the agreement's history and the tenant is told."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        body = await request.json()
        data = db.get_data()
        tenant, prop, error = _tenancy_context(current_user, data, body.get("user_id"))
        if error:
            return error
        try:
            start = datetime.strptime(str(body.get("start_date"))[:10], "%Y-%m-%d").date()
            end = datetime.strptime(str(body.get("end_date"))[:10], "%Y-%m-%d").date()
        except ValueError:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Enter both dates"})
        if end <= start:
            return JSONResponse(status_code=400, content={"success": False, "detail": "The end date must be after the start date"})
        start_s, end_s = start.isoformat(), end.isoformat()
        old = (tenant.get("rental_start_date"), tenant.get("rental_end_date"))
        if old == (start_s, end_s):
            return JSONResponse({"success": True, "message": "Those are already the tenancy dates.", "unchanged": True})
        now = datetime.now().isoformat()
        tenant["rental_start_date"], tenant["rental_end_date"] = start_s, end_s
        tenant["updated_at"] = now
        if prop.get("occupied_by") in (None, tenant.get("user_id")):
            prop["rental_start_date"], prop["rental_end_date"] = start_s, end_s
        updated = []
        for agreement in _tenant_agreements(data, tenant, prop):
            agreement.setdefault("date_changes", []).append({
                "from": [agreement.get("start_date"), agreement.get("end_date")], "to": [start_s, end_s],
                "changed_by": current_user.get("user_id"), "changed_at": now})
            agreement["start_date"], agreement["end_date"] = start_s, end_s
            agreement["updated_at"] = now
            updated.append("signed agreement" if agreement.get("signed") else "agreement awaiting signature")
        if not db.update_data(data):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save the new dates"})
        period = f"{start.day} {start.strftime('%b %Y')} to {end.day} {end.strftime('%b %Y')}"
        create_notification(tenant.get("user_id"), "tenancy_dates_changed",
            f"📅 Your tenancy for '{prop.get('name')}' now runs {period}"
            + (" and your tenancy agreement has been updated to match." if updated else "."),
            {"property_id": prop.get("_id"), "start_date": start_s, "end_date": end_s})
        return JSONResponse({"success": True, "start_date": start_s, "end_date": end_s, "agreements_updated": len(updated),
            "message": f"Tenancy dates changed to {period}." + (f" Updated the {', '.join(updated)} too." if updated else "")})
    except Exception as e:
        logger.error(f"Error changing tenancy dates: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save the new dates"})


# ============================================
# RELEASING PROPERTIES
# ============================================
def property_occupancy(data: dict, property_item: dict) -> dict:
    """Who holds a property: "vacant" (free to let), "occupied" (a tenant, or
    someone approved / awaiting approval for it, still has it), or
    "orphaned" (marked as let, but no such tenant any more, e.g. after the
    tenant's account was deleted)."""
    pid_keys = {property_item.get("_id"), property_item.get("id")} - {None}
    users = data.get("users", [])
    holder = next((u for u in users if u.get("assigned_property_id") in pid_keys
                   and (u.get("user_category") == "Tenant" or u.get("tenant_status") in ("pending", "pending_payment", "pending_agreement", "active"))), None)
    if holder:
        name = f"{holder.get('first_name', '')} {holder.get('last_name', '')}".strip() or holder.get("user_id")
        return {"state": "occupied", "tenant_id": holder.get("user_id"), "tenant_name": name}
    occupant = property_item.get("occupied_by")
    if occupant or not property_item.get("available", True):
        return {"state": "orphaned", "tenant_id": occupant, "tenant_name": None}
    return {"state": "vacant", "tenant_id": None, "tenant_name": None}


def release_property_record(property_item: dict, reason: str):
    """Make a property free to let again."""
    property_item["available"] = True
    for key in ("occupied_by", "rental_start_date", "rental_end_date"):
        property_item.pop(key, None)
    property_item["released_at"] = datetime.now().isoformat()
    property_item["released_reason"] = reason
    property_item["updated_at"] = datetime.now().isoformat()


def release_tenant_everywhere(data: dict, user_id: str, reason: str) -> list:
    """When a tenant's (or prospective tenant's) account goes: free every
    property they held, cancel their pending assignment requests, and put
    their unsigned agreements back to "unassigned" so the property's
    agreement can go to the next tenant. Signed agreements stay as a record.
    Returns the names of the properties released."""
    user = next((u for u in data.get("users", []) if u.get("user_id") == user_id), None) or {}
    held = {user.get("assigned_property_id")} - {None}
    released = []
    for prop in data.get("properties", []):
        keys = {prop.get("_id"), prop.get("id")} - {None}
        if prop.get("occupied_by") == user_id or (keys & held and prop.get("occupied_by") in (None, user_id) and not prop.get("available", True)):
            release_property_record(prop, reason)
            released.append(prop.get("name") or prop.get("_id"))
    for req in data.get("tenant_requests", []):
        if req.get("user_id") == user_id and req.get("status") == "pending":
            req["status"] = "cancelled"
            req["cancelled_reason"] = reason
    for agreement in data.get("agreements", []):
        if agreement.get("tenant_id") != user_id:
            continue
        if agreement.get("status") == "signed" or agreement.get("signed"):
            agreement["tenant_deleted"] = True
        else:
            agreement.update(status="unassigned", tenant_id=None, tenant_name="",
                             updated_at=datetime.now().isoformat())
    return released


@router.post("/release_property/{property_id}")
async def release_property(request: Request, property_id: str):
    """Free a property that is marked as let but has no tenant any more."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        data = db.get_data()
        users = data.get("users", [])
        property_item = _find_property(data.get("properties", []), property_id)
        if not property_item:
            return JSONResponse(status_code=404, content={"success": False, "detail": "Property not found"})
        if not (can_modify_item(current_user, property_item, users) or _can_manage_property(current_user, property_item, users)):
            return JSONResponse(status_code=403, content={"success": False, "detail": "You can't change this property"})
        occupancy = property_occupancy(data, property_item)
        if occupancy["state"] == "occupied":
            return JSONResponse(status_code=409, content={"success": False,
                "detail": f"{occupancy['tenant_name']} is still the tenant of this property. End or move their tenancy first."})
        if occupancy["state"] == "vacant":
            return JSONResponse({"success": True, "message": "This property is already free to let.", "already_vacant": True})
        release_property_record(property_item, f"released by {current_user.get('user_id')} (no tenant)")
        if not db.update_data(data):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Could not release the property"})
        return JSONResponse({"success": True, "message": f"'{property_item.get('name')}' is free to let again."})
    except Exception as e:
        logger.error(f"Error releasing property: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not release the property"})


# ============================================
# GET PROPERTY DETAILS FOR EDIT - FIXED
# ============================================
@router.get("/property_terms/{property_id}")
async def get_property_terms(request: Request, property_id: str, start: str = None):
    """A property's rent terms (rent per month, number of months, total), and
    the end date for a rental starting on `start`, for the date fields."""
    if not get_current_user(request):
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    property_item = _find_property(db.get_collection("properties"), property_id)
    if not property_item:
        return JSONResponse(status_code=404, content={"success": False, "detail": "Property not found"})
    terms = rent_terms(property_item)
    out = {"success": True, **terms}
    if start:
        try:
            out["end_date"] = rental_end_date(start, terms["rent_months"])
        except ValueError:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Start date must be YYYY-MM-DD"})
    return JSONResponse(out)


@router.get("/get_property_details_for_edit/{property_id}")
async def get_property_details_for_edit(request: Request, property_id: str):
    """Get property details for editing"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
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
        
        # Check permission
        if not can_modify_item(current_user, property_item, db.get_collection("users")):
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only the person who created this property, someone above them, or the Super Administrator can view it"}
            )
        
        return JSONResponse({
            "success": True,
            "property": property_item,
            "terms": rent_terms(property_item),
            "occupancy": property_occupancy(db.get_data(), property_item)
        })
        
    except Exception as e:
        logger.error(f"Error getting property details: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
    
# ============================================
# REPORT ENDPOINTS
# ============================================

@router.get("/reports/complaints")
async def get_complaints_report(request: Request):
    """Get all complaints report"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in REPORT_CATEGORIES:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        complaints = db.get_collection("complaints")
        
        # If Administrator, only show complaints for their properties
        managed = report_property_ids(current_user, db.get_data())
        if managed is not None:
            complaints = [c for c in complaints if c.get("property_id") in managed]
        
        # Sort by created_at descending
        complaints.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        return JSONResponse({
            "success": True,
            "data": complaints,
            "count": len(complaints)
        })
        
    except Exception as e:
        logger.error(f"Error getting complaints report: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


@router.get("/reports/rents_due")
async def get_rents_due_report(request: Request):
    """Get all rents due for the current month"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in REPORT_CATEGORIES:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        today = datetime.now().date()
        current_month = today.month
        current_year = today.year
        
        data = db.get_data()
        users = data.get("users", [])
        properties = data.get("properties", [])
        managed = report_property_ids(current_user, data)
        
        # Build property lookup
        property_map = {}
        for p in properties:
            property_map[p.get("_id")] = p
        
        rents_due = []
        
        for user in users:
            if user.get("user_category") == "Tenant" and user.get("tenant_status") == "active":
                if managed is not None and user.get("assigned_property_id") not in managed:
                    continue
                rental_end = user.get("rental_end_date")
                if rental_end:
                    try:
                        end_date = datetime.fromisoformat(rental_end).date()
                        # Check if rent is due this month (end date is in current month or past)
                        if end_date.month == current_month and end_date.year == current_year:
                            property_id = user.get("assigned_property_id")
                            property_name = property_map.get(property_id, {}).get("name", "Unknown")
                            rents_due.append({
                                "tenant_name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user.get("user_id"),
                                "user_id": user.get("user_id"),
                                "property_name": property_name,
                                "amount": user.get("rent_amount", 0),
                                "due_date": rental_end,
                                "status": "due"
                            })
                    except:
                        pass
        
        return JSONResponse({
            "success": True,
            "data": rents_due,
            "count": len(rents_due),
            "summary": f"{len(rents_due)} rent(s) due this month"
        })
        
    except Exception as e:
        logger.error(f"Error getting rents due report: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


@router.get("/reports/pending_rents")
async def get_pending_rents_report(request: Request):
    """Get all overdue/pending rents"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in REPORT_CATEGORIES:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        today = datetime.now().date()
        
        data = db.get_data()
        users = data.get("users", [])
        properties = data.get("properties", [])
        managed = report_property_ids(current_user, data)
        
        # Build property lookup
        property_map = {}
        for p in properties:
            property_map[p.get("_id")] = p
        
        pending_rents = []
        
        for user in users:
            if user.get("user_category") == "Tenant" and user.get("tenant_status") == "active":
                if managed is not None and user.get("assigned_property_id") not in managed:
                    continue
                rental_end = user.get("rental_end_date")
                if rental_end:
                    try:
                        end_date = datetime.fromisoformat(rental_end).date()
                        # Check if rent is overdue (end date is in the past)
                        if end_date < today:
                            property_id = user.get("assigned_property_id")
                            property_name = property_map.get(property_id, {}).get("name", "Unknown")
                            days_overdue = (today - end_date).days
                            pending_rents.append({
                                "tenant_name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user.get("user_id"),
                                "user_id": user.get("user_id"),
                                "property_name": property_name,
                                "amount": user.get("rent_amount", 0),
                                "due_date": rental_end,
                                "days_overdue": days_overdue,
                                "status": "overdue"
                            })
                    except:
                        pass
        
        # Sort by days overdue (highest first)
        pending_rents.sort(key=lambda x: x.get("days_overdue", 0), reverse=True)
        
        return JSONResponse({
            "success": True,
            "data": pending_rents,
            "count": len(pending_rents),
            "summary": f"{len(pending_rents)} overdue rent(s) totaling ₦{sum(r['amount'] for r in pending_rents):,}"
        })
        
    except Exception as e:
        logger.error(f"Error getting pending rents report: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


@router.get("/reports/paid_rents")
async def get_paid_rents_report(request: Request):
    """Get all paid rents for the current month"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in REPORT_CATEGORIES:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        today = datetime.now().date()
        current_month = today.month
        current_year = today.year
        
        data = db.get_data()
        payments = data.get("payments", [])
        users = data.get("users", [])
        properties = data.get("properties", [])
        managed = report_property_ids(current_user, data)
        
        # Build lookups
        user_map = {}
        for u in users:
            user_map[u.get("user_id")] = u
        
        property_map = {}
        for p in properties:
            property_map[p.get("_id")] = p
        
        paid_rents = []
        
        for payment in payments:
            if payment.get("payment_type") == "plan_upgrade":
                continue  # subscription fees are not rent
            if managed is not None and payment.get("property_id") not in managed:
                continue
            if payment.get("status") == "verified":
                created_at = payment.get("created_at")
                if created_at:
                    try:
                        created_date = datetime.fromisoformat(created_at).date()
                        if created_date.month == current_month and created_date.year == current_year:
                            user_id = payment.get("user_id")
                            property_id = payment.get("property_id")
                            user = user_map.get(user_id, {})
                            property_name = property_map.get(property_id, {}).get("name", "Unknown")
                            paid_rents.append({
                                "tenant_name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or user_id,
                                "user_id": user_id,
                                "property_name": property_name,
                                "amount": payment.get("amount", 0),
                                "payment_reference": payment.get("payment_reference") or payment.get("reference") or "N/A",
                                "paid_date": created_at,
                                "status": "paid"
                            })
                    except:
                        pass
        
        # Sort by paid date descending
        paid_rents.sort(key=lambda x: x.get("paid_date", ""), reverse=True)
        
        total_paid = sum(r['amount'] for r in paid_rents)
        
        return JSONResponse({
            "success": True,
            "data": paid_rents,
            "count": len(paid_rents),
            "summary": f"{len(paid_rents)} rent(s) paid this month totaling ₦{total_paid:,}"
        })
        
    except Exception as e:
        logger.error(f"Error getting paid rents report: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


@router.get("/reports/additional_expenses")
async def get_additional_expenses_report(request: Request):
    """Get all additional expenses"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        # Get expenses from the data store
        data = db.get_data()
        expenses = data.get("expenses", [])
        
        # Administrators: expenses they recorded or for complaints on their properties
        managed = _managed_property_ids(current_user, data)
        if managed is not None:
            complaint_property = {c.get("_id"): c.get("property_id") for c in data.get("complaints", [])}
            expenses = [e for e in expenses if e.get("created_by") == current_user.get("user_id")
                        or complaint_property.get(e.get("complaint_id")) in managed
                        or e.get("property_id") in managed or set(e.get("property_ids") or []) & managed]
        
        # Sort by created_at descending
        expenses.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        total_expenses = sum(e.get("amount", 0) for e in expenses)
        
        return JSONResponse({
            "success": True,
            "data": expenses,
            "count": len(expenses),
            "summary": f"{len(expenses)} expense(s) totaling ₦{total_expenses:,}"
        })
        
    except Exception as e:
        logger.error(f"Error getting additional expenses report: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


@router.get("/reports/pl")
async def get_profit_loss_report(request: Request):
    """Get Profit & Loss report"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        # Get data (Administrators: only their own properties' rent and expenses;
        # the Super Administrator also sees subscription income)
        data = db.get_data()
        managed = _managed_property_ids(current_user, data)
        payments = data.get("payments", [])
        expenses = data.get("expenses", [])
        if managed is not None:
            complaint_property = {c.get("_id"): c.get("property_id") for c in data.get("complaints", [])}
            payments = [p for p in payments if p.get("payment_type") != "plan_upgrade"
                        and p.get("property_id") in managed]
            expenses = [e for e in expenses if e.get("created_by") == current_user.get("user_id")
                        or complaint_property.get(e.get("complaint_id")) in managed
                        or e.get("property_id") in managed or set(e.get("property_ids") or []) & managed]
        
        # Calculate total income (verified payments)
        total_income = sum(p.get("amount", 0) for p in payments if p.get("status") == "verified")
        
        # Calculate total expenses
        total_expenses = sum(e.get("amount", 0) for e in expenses)
        
        # Calculate profit
        profit = total_income - total_expenses
        
        # Build detailed records
        records = []
        
        # Add income records
        for p in payments:
            if p.get("status") == "verified":
                records.append({
                    "category": "Subscription Income" if p.get("payment_type") == "plan_upgrade" else "Rent Income",
                    "description": f"Payment from {p.get('user_id', 'Unknown')}",
                    "amount": p.get("amount", 0),
                    "type": "income",
                    "date": p.get("created_at", "")
                })
        
        # Add expense records
        for e in expenses:
            records.append({
                "category": e.get("category", "Expense"),
                "description": e.get("description", e.get("name", "Unknown expense")),
                "amount": e.get("amount", 0),
                "type": "expense",
                "date": e.get("created_at", "")
            })
        
        # Sort by date descending
        records.sort(key=lambda x: x.get("date", ""), reverse=True)
        
        return JSONResponse({
            "success": True,
            "data": records,
            "count": len(records),
            "summary": f"Total Income: ₦{total_income:,} | Total Expenses: ₦{total_expenses:,} | Profit: ₦{profit:,}",
            "totals": {
                "income": total_income,
                "expenses": total_expenses,
                "profit": profit
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting P&L report: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        ) 
    
# ============================================
# REPORT ENDPOINTS - AGENTS, BUILDINGS, PROPERTIES
# ============================================

@router.post("/reports/export")
async def export_report(request: Request):
    """Export the report the user is looking at as Excel (.xlsx) or PDF. The
    report window sends the table it shows (headers and rows of text)."""
    from fastapi.responses import Response
    from report_export import build_xlsx, build_pdf
    current_user = get_current_user(request)
    if not current_user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    if current_user.get("user_category") not in REPORT_CATEGORIES:
        return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"success": False, "detail": "Nothing to export"})
    fmt = str(body.get("format", "")).lower()
    if fmt not in ("xlsx", "pdf"):
        return JSONResponse(status_code=400, content={"success": False, "detail": "Choose Excel or PDF"})
    clip = lambda v, n=1000: str(v if v is not None else "")[:n]
    headers = [clip(h, 200) for h in (body.get("headers") or [])][:40]
    rows = [[clip(c) for c in (r or [])][:40] for r in (body.get("rows") or [])][:10000]
    title = clip(body.get("title") or "Report", 120)
    summary = clip(body.get("summary") or "", 300)
    if not headers:
        return JSONResponse(status_code=400, content={"success": False, "detail": "Nothing to export"})
    safe = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_").lower() or "report"
    name = f"{safe}_{datetime.now().strftime('%Y-%m-%d')}.{fmt}"
    if fmt == "xlsx":
        content = build_xlsx(title, headers, rows, summary)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        content = build_pdf(title, headers, rows, summary)
        media = "application/pdf"
    return Response(content=content, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/reports/tenants")
async def get_tenants_report(request: Request):
    """All tenants within the user's scope: tenants of properties they manage
    (or that they and their staff created), plus tenants they or their staff
    assigned."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        if current_user.get("user_category") not in REPORT_CATEGORIES:
            return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
        data = db.get_data()
        users = data.get("users", [])
        properties = data.get("properties", [])
        scope = report_property_ids(current_user, data)
        staff = report_staff_ids(current_user, users)
        property_map = {}
        for p in properties:
            for key in (p.get("_id"), p.get("id")):
                if key:
                    property_map[key] = p
        building_names = {b.get("_id"): b.get("name", "") for b in data.get("buildings", [])}
        status_labels = {"active": "Active", "pending_payment": "Awaiting payment",
                         "pending_agreement": "Awaiting signature", "expired": "Expired",
                         "terminated": "Ended", "inactive": "Inactive"}
        rows = []
        for u in users:
            if u.get("user_category") != "Tenant":
                continue
            pid = u.get("assigned_property_id")
            if scope is not None and pid not in scope and u.get("tenant_assigned_by") not in staff:
                continue
            prop = property_map.get(pid, {})
            status = u.get("tenant_status") or "active"
            rows.append({
                "user_id": u.get("user_id"),
                "tenant_name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id"),
                "email": u.get("email", ""),
                "phone": u.get("phone", ""),
                "property_name": prop.get("name") or u.get("assigned_property_name", ""),
                "building_name": prop.get("building_name") or building_names.get(prop.get("building_id"), ""),
                "rent_amount": u.get("rent_amount", 0),
                "rental_start_date": u.get("rental_start_date", ""),
                "rental_end_date": u.get("rental_end_date", ""),
                "status": status,
                "status_label": status_labels.get(status, status.replace("_", " ").title()),
                "payment_status": u.get("payment_status", ""),
                "assigned_by": u.get("tenant_assigned_by", ""),
            })
        order = {"active": 0, "pending_agreement": 1, "pending_payment": 2}
        rows.sort(key=lambda r: (order.get(r["status"], 3), r["tenant_name"].lower()))
        active = sum(1 for r in rows if r["status"] == "active")
        return JSONResponse({
            "success": True, "data": rows, "count": len(rows),
            "summary": f"{active} active, {len(rows) - active} not yet active",
        })
    except Exception as e:
        logger.error(f"Error getting tenants report: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not load the tenants report"})


@router.get("/reports/agents")
async def get_agents_report(request: Request):
    """Get all agents report"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in REPORT_CATEGORIES:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        data = db.get_data()
        users = data.get("users", [])
        properties = data.get("properties", [])
        agents = []
        staff = report_staff_ids(current_user, users)  # the user and those below them
        
        for u in users:
            if u.get("user_category") == "Agent":
                if staff is not None and u.get("user_id") not in staff:
                    continue
                # Get agent's property count
                property_count = len([p for p in properties if p.get("created_by") == u.get("user_id")])
                
                # Get tenant count assigned by this agent
                tenant_count = len([t for t in users if t.get("tenant_assigned_by") == u.get("user_id") and t.get("user_category") == "Tenant"])
                
                agents.append({
                    "user_id": u.get("user_id"),
                    "name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id"),
                    "email": u.get("email", ""),
                    "phone": u.get("phone", "N/A"),
                    "property_count": property_count,
                    "tenant_count": tenant_count,
                    "status": u.get("activity_status", "Active"),
                    "created_at": u.get("created_at", ""),
                    "created_by": u.get("created_by", ""),
                    "created_by_name": u.get("created_by_name", "")
                })
        
        # Sort by created_at descending
        agents.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        total_properties = sum(a['property_count'] for a in agents)
        total_tenants = sum(a['tenant_count'] for a in agents)
        
        return JSONResponse({
            "success": True,
            "data": agents,
            "count": len(agents),
            "summary": f"{len(agents)} agent(s) managing {total_properties} properties and {total_tenants} tenant(s)"
        })
        
    except Exception as e:
        logger.error(f"Error getting agents report: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


@router.get("/reports/buildings")
async def get_buildings_report(request: Request):
    """Get all buildings report"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in REPORT_CATEGORIES:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        buildings = db.get_collection("buildings")
        properties = db.get_collection("properties")
        
        # If Administrator, only show buildings they created
        report_users = db.get_collection("users")
        if category == "Administrator":
            portfolio = landlord_ids(current_user, report_users)
            under_super_admin = bool(house_owner_id(current_user, report_users))
            buildings = [b for b in buildings if team_owner_id(b.get("created_by"), report_users) in portfolio
                         or (under_super_admin and not b.get("created_by"))]
        else:
            staff = report_staff_ids(current_user, report_users)
            if staff is not None:
                buildings = [b for b in buildings if b.get("created_by") in staff]
        
        building_data = []
        for b in buildings:
            # Count properties in this building
            prop_count = len([p for p in properties if p.get("building_id") == b.get("_id") or p.get("building_id") == b.get("id")])
            
            # Count available properties
            available_count = len([p for p in properties if (p.get("building_id") == b.get("_id") or p.get("building_id") == b.get("id")) and p.get("available", True)])
            
            # Count occupied properties
            occupied_count = prop_count - available_count
            
            building_data.append({
                "name": b.get("name", "Unknown"),
                "address": b.get("address", "N/A"),
                "state": b.get("state", "N/A"),
                "country": b.get("country") or DEFAULT_COUNTRY,
                "unit_type": b.get("unit_type", "N/A"),
                "number_of_units": b.get("number_of_units", 0),
                "category": b.get("category", "N/A"),
                "property_count": prop_count,
                "available_count": available_count,
                "occupied_count": occupied_count,
                "created_by": b.get("created_by_name", b.get("created_by", "Unknown")),
                "created_at": b.get("created_at", ""),
                "photos": b.get("photos", [])
            })
        
        # Sort by created_at descending
        building_data.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        total_units = sum(b['number_of_units'] for b in building_data)
        total_properties = sum(b['property_count'] for b in building_data)
        
        return JSONResponse({
            "success": True,
            "data": building_data,
            "count": len(building_data),
            "summary": f"{len(building_data)} building(s) with {total_properties} property(ies) and {total_units} total unit(s)"
        })
        
    except Exception as e:
        logger.error(f"Error getting buildings report: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


@router.get("/reports/properties")
async def get_properties_report(request: Request):
    """Get all properties report"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in REPORT_CATEGORIES:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        properties = db.get_collection("properties")
        users = db.get_collection("users")
        
        # If Administrator, only show properties they created
        scope = report_property_ids(current_user, db.get_data())
        if scope is not None:
            properties = [p for p in properties if (p.get("_id") in scope or p.get("id") in scope)]
        
        # Build user lookup for names
        user_map = {}
        for u in users:
            user_map[u.get("user_id")] = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id")
        
        property_data = []
        for p in properties:
            occupied_by = p.get("occupied_by")
            occupant_name = user_map.get(occupied_by, occupied_by or "Vacant")
            
            property_data.append({
                "name": p.get("name", "Unknown"),
                "description": p.get("description", ""),
                "building_name": p.get("building_name", "Unknown Building"),
                "building_address": p.get("building_address", "N/A"),
                "price": p.get("price", 0),
                "visibility": p.get("visibility", "local"),
                "available": p.get("available", True),
                "occupant": occupant_name,
                "occupied_by": occupied_by,
                "created_by": p.get("created_by_name", p.get("created_by", "Unknown")),
                "created_at": p.get("created_at", ""),
                "photos": p.get("photos", [])
            })
        
        # Sort by created_at descending
        property_data.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        total_properties = len(property_data)
        available_properties = len([p for p in property_data if p.get("available")])
        occupied_properties = total_properties - available_properties
        total_value = sum(p['price'] for p in property_data)
        
        return JSONResponse({
            "success": True,
            "data": property_data,
            "count": total_properties,
            "summary": f"{total_properties} property(ies): {available_properties} available, {occupied_properties} occupied, Total Value: ₦{total_value:,}"
        })
        
    except Exception as e:
        logger.error(f"Error getting properties report: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )    
    
# The old POST /reset_database lived here. It is replaced by the Super Admin
# "Reset application" panel (routers/system.py), which takes a backup first,
# keeps every Super Admin and the settings, and deletes Firebase photos only
# after the data has been saved.

# ============================================
# GET APPROVERS FOR ROLE UPGRADE
# ============================================
APPROVAL_HIERARCHY = {
    "Agent": ["Sub-Administrator", "Administrator", "Super Administrator"],
    "Sub-Administrator": ["Administrator", "Super Administrator"],
    "Administrator": ["Super Administrator"],
}


def is_property_staff_check(user, property_item, users):
    """May this user assign tenants to the property? Its management chain, or
    anyone on the same landlord's team (Sub-Administrators and Agents can
    request assignments for their landlord's properties)."""
    from access import is_property_staff
    if user.get("user_category") == "Super Administrator" or is_property_staff(user, property_item, users):
        return True
    return team_owner_id(user.get("user_id"), users) == team_owner_id(property_item.get("created_by"), users)


def can_approve_role(approver_category: str, requested_role: str) -> bool:
    """True if someone with `approver_category` may decide a request for
    `requested_role` (unknown roles fall back to Super Admin / Administrator)."""
    if requested_role in APPROVAL_HIERARCHY:
        return approver_category in APPROVAL_HIERARCHY[requested_role]
    return approver_category in ("Super Administrator", "Administrator")


def pending_role_requests_for(approver_category: str, users: list) -> int:
    return sum(1 for u in users
               if (u.get("role_upgrade_request") or {}).get("status") == "pending"
               and not is_normal_account(u)
               and can_approve_role(approver_category, u["role_upgrade_request"].get("requested_role", "")))


@router.get("/get_approvers_for_upgrade")
async def get_approvers_for_upgrade(request: Request):
    """Get list of users who can approve role upgrade requests"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Only regular users can request upgrades
        if current_user.get("user_category") != "User":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Only regular users can request role upgrades"}
            )
        if is_normal_account(current_user):
            return JSONResponse(status_code=403, content={"success": False, "detail": NORMAL_ACCOUNT_MESSAGE})
        
        users = db.get_collection("users")
        approvers = []
        
        # Get all users with roles that can approve: Super Admin, Admin, Sub-Admin, Agent
        for u in users:
            user_category = u.get("user_category", "")
            if user_category in ["Super Administrator", "Administrator", "Sub-Administrator"]:
                # Don't include the current user
                if u.get("user_id") == current_user.get("user_id"):
                    continue
                approvers.append({
                    "user_id": u.get("user_id"),
                    "name": f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("user_id"),
                    "user_category": user_category,
                    "can_approve": [role for role in APPROVAL_HIERARCHY if can_approve_role(user_category, role)],
                })
        
        return JSONResponse({
            "success": True,
            "approvers": approvers,
            "count": len(approvers)
        })
        
    except Exception as e:
        logger.error(f"Error getting approvers: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# REQUEST ROLE UPGRADE (with approver selection)
# ============================================
@router.post("/request_role_upgrade")
async def request_role_upgrade(request: Request):
    """Regular user requests to be upgraded to a higher role with approver selection"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Only regular users can request upgrades
        user_category = current_user.get("user_category", "User")
        if user_category != "User":
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Only regular users can request role upgrades"}
            )
        if is_normal_account(current_user):
            return JSONResponse(status_code=403, content={"success": False, "detail": NORMAL_ACCOUNT_MESSAGE})
        
        body = await request.json()
        requested_role = body.get("requested_role")
        approver_id = body.get("approver_id")
        reason = body.get("reason", "")
        
        if not requested_role:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Requested role is required"}
            )
        
        # Valid roles to upgrade to. "Tenant" is not requestable: becoming a
        # tenant must go through the tenant assignment flow (property,
        # approval, payment and a signed agreement).
        valid_roles = ["Agent", "Sub-Administrator", "Administrator"]
        if requested_role not in valid_roles:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": f"Invalid role. Must be one of: {', '.join(valid_roles)}"}
            )
        
        # Verify the approver (optional: without one, any user allowed by the
        # hierarchy can decide - the older dashboard form sends no approver)
        users = db.get_collection("users")
        allowed_approvers = APPROVAL_HIERARCHY.get(requested_role, [])
        if not approver_id:
            approver = {"user_id": None, "first_name": "Any eligible", "last_name": "approver",
                        "user_category": allowed_approvers[-1]}
        else:
            approver = None
            for u in users:
                if u.get("user_id") == approver_id:
                    approver = u
                    break
        
        if not approver:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Selected approver not found"}
            )
        
        approver_category = approver.get("user_category", "")
        
        # Validate that the approver can approve the requested role
        # Tenant requests can be approved by Agent, Sub-Admin, Admin, Super Admin
        # Agent requests can be approved by Sub-Admin, Admin, Super Admin
        # Sub-Admin requests can be approved by Admin, Super Admin
        # Admin requests can only be approved by Super Admin
        approval_hierarchy = APPROVAL_HIERARCHY
        
        allowed_approvers = approval_hierarchy.get(requested_role, [])
        if approver_category not in allowed_approvers:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": f"The selected approver ({approver_category}) cannot approve a {requested_role} request. Please select an appropriate approver."}
            )
        
        # Check if there's already a pending request
        target_user = None
        for u in users:
            if u.get("user_id") == current_user.get("user_id"):
                target_user = u
                break
        
        existing_req = target_user.get("role_upgrade_request") or {}
        if existing_req.get("status") == "pending":
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "You already have a pending role upgrade request"}
            )
        
        # Create the request
        request_id = new_id("upgrade")
        target_user["role_upgrade_request"] = {
            "request_id": request_id,
            "requested_role": requested_role,
            "approver_id": approver_id,
            "approver_name": f"{approver.get('first_name', '')} {approver.get('last_name', '')}".strip() or approver_id,
            "reason": reason,
            "status": "pending",
            "requested_at": datetime.now().isoformat(),
            "requested_by": current_user.get("user_id"),
            "requested_by_name": f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or current_user.get("user_id")
        }
        
        success = db.update_collection_item("users", target_user.get("_id"), target_user)
        
        if success:
            # Notify the approver (or, with none chosen, everyone eligible)
            for eligible in ([] if approver_id else [u for u in users if u.get("user_category") in allowed_approvers]):
                create_notification(eligible.get("user_id"), "role_upgrade_request",
                                    f"{current_user.get('user_id')} has asked to become {'an' if requested_role[0] in 'AEIOU' else 'a'} {requested_role}. Reason: {reason}. Review it under Role requests on your dashboard.",
                                    {"user_id": current_user.get("user_id"), "requested_role": requested_role, "request_id": request_id})
            create_notification(
                approver_id,
                "role_upgrade_request",
                f"{current_user.get('user_id')} has asked to become {'an' if requested_role[0] in 'AEIOU' else 'a'} {requested_role}. Reason: {reason}. Review it under Role requests on your dashboard.",
                {
                    "user_id": current_user.get("user_id"),
                    "requested_role": requested_role,
                    "reason": reason,
                    "request_id": request_id
                }
            )
            
            # Also notify all higher-level admins (when a specific approver was chosen)
            for u in (users if approver_id else []):
                if u.get("user_category") in ["Super Administrator", "Administrator"] and u.get("user_id") != approver_id:
                    create_notification(
                        u.get("user_id"),
                        "role_upgrade_request",
                        f"{current_user.get('user_id')} has asked to become {'an' if requested_role[0] in 'AEIOU' else 'a'} {requested_role} (chosen approver: {target_user['role_upgrade_request']['approver_name']}). See Role requests on your dashboard.",
                        {
                            "user_id": current_user.get("user_id"),
                            "requested_role": requested_role,
                            "reason": reason,
                            "request_id": request_id,
                            "approver_id": approver_id
                        }
                    )
            
            # Notify the user
            create_notification(
                current_user.get("user_id"),
                "role_upgrade_submitted",
                f"Your request to become a {requested_role} has been submitted to {target_user['role_upgrade_request']['approver_name']}. Awaiting approval."
            )
            
            return JSONResponse({
                "success": True,
                "message": f"Your request to become a {requested_role} has been submitted to {target_user['role_upgrade_request']['approver_name']}. Awaiting approval.",
                "request_id": request_id
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to submit request"}
            )
            
    except Exception as e:
        logger.error(f"Error requesting role upgrade: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# CHANGE ACCOUNT TYPE (Super Administrator) - fixes a wrong choice at sign-up
# ============================================
@router.post("/set_account_type")
async def set_account_type(request: Request):
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
        if current_user.get("user_category") != "Super Administrator":
            return JSONResponse(status_code=403, content={"success": False, "detail": "Only a Super Administrator can change account types"})
        body = await request.json()
        account_type = body.get("account_type")
        if account_type not in ACCOUNT_TYPES:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Account type must be 'normal' or 'others'"})
        users = db.get_collection("users")
        target = next((u for u in users if (u.get("user_id") or "").lower() == (body.get("user_id") or "").strip().lower()), None)
        if not target:
            return JSONResponse(status_code=404, content={"success": False, "detail": "User not found"})
        if target.get("user_category") != "User" and account_type == "normal":
            return JSONResponse(status_code=400, content={"success": False,
                "detail": f"{target['user_id']} is a {target.get('user_category')}; only plain user accounts can be made Normal User"})
        updates = {"account_type": account_type, "updated_at": datetime.now().isoformat()}
        if account_type == "normal" and (target.get("role_upgrade_request") or {}).get("status") == "pending":
            req = dict(target["role_upgrade_request"]); req.update({"status": "rejected", "rejection_reason": "Account changed to Normal User"})
            updates["role_upgrade_request"] = req
        if not db.update_collection_item("users", target.get("_id"), updates):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Could not save the change"})
        label = ACCOUNT_TYPES[account_type]
        create_notification(target["user_id"], "account_type_changed",
                            f"Your account type was changed to {label} by the Super Administrator.")
        return JSONResponse({"success": True, "message": f"{target['user_id']} is now a {label} account"})
    except Exception as e:
        logger.error(f"Error changing account type: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Failed to change account type"})


# ============================================
# GET ROLE UPGRADE REQUESTS (For all roles)
# ============================================
@router.get("/get_role_upgrade_requests")
async def get_role_upgrade_requests(request: Request):
    """Get all pending role upgrade requests visible to the user"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        user_category = current_user.get("user_category", "")
        user_id = current_user.get("user_id")
        
        # Only certain roles can view requests
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse({
                "success": True,
                "requests": [],
                "count": 0
            })
        
        users = db.get_collection("users")
        requests = []
        
        for u in users:
            upgrade_req = u.get("role_upgrade_request")
            if upgrade_req and upgrade_req.get("status") == "pending" and not is_normal_account(u):
                requested_role = upgrade_req.get("requested_role", "")
                approver_id = upgrade_req.get("approver_id", "")
                
                # Visible only to roles allowed to approve this request
                is_visible = can_approve_role(user_category, requested_role)
                
                if is_visible:
                    requests.append({
                        "user_id": u.get("user_id"),
                        "first_name": u.get("first_name"),
                        "last_name": u.get("last_name"),
                        "email": u.get("email"),
                        "requested_role": requested_role,
                        "reason": upgrade_req.get("reason", ""),
                        "requested_at": upgrade_req.get("requested_at"),
                        "request_id": upgrade_req.get("request_id"),
                        "approver_id": approver_id,
                        "approver_name": upgrade_req.get("approver_name", ""),
                        "requested_by_name": upgrade_req.get("requested_by_name", "")
                    })
        
        # Sort by requested_at descending
        requests.sort(key=lambda x: x.get("requested_at", ""), reverse=True)
        
        return JSONResponse({
            "success": True,
            "requests": requests,
            "count": len(requests)
        })
        
    except Exception as e:
        logger.error(f"Error getting role upgrade requests: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# PROCESS ROLE UPGRADE (with payment inheritance)
# ============================================
@router.post("/process_role_upgrade")
async def process_role_upgrade(request: Request):
    """Approve or reject a role upgrade request with payment inheritance"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        user_category = current_user.get("user_category", "")
        user_id = current_user.get("user_id")
        
        # Only certain roles can process requests
        if user_category not in ["Super Administrator", "Administrator", "Sub-Administrator", "Agent"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        body = await request.json()
        target_user_id = body.get("user_id")
        action = body.get("action")  # "approve" or "reject"
        requested_role = body.get("requested_role")
        
        if not target_user_id or not action:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "User ID and action are required"}
            )
        
        users = db.get_collection("users")
        target_user = None
        target_index = -1
        
        for idx, u in enumerate(users):
            if u.get("user_id") == target_user_id:
                target_user = u
                target_index = idx
                break
        
        if not target_user:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "User not found"}
            )
        
        upgrade_req = target_user.get("role_upgrade_request")
        if body.get("action") == "approve" and is_normal_account(target_user):
            return JSONResponse(status_code=400, content={"success": False,
                "detail": "This is a Normal User account, which can't take a staff role. The Super Administrator can change its account type first."})
        if not upgrade_req or upgrade_req.get("status") != "pending":
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "No pending upgrade request found for this user"}
            )
        
        # Check if the current user is the approver or has higher authority
        approver_id = upgrade_req.get("approver_id")
        requested_role_from_req = upgrade_req.get("requested_role")
        
        # Only roles allowed by the hierarchy may decide (an Administrator can
        # no longer approve someone to Administrator; being the named approver
        # doesn't bypass the hierarchy either)
        can_process = user_category in APPROVAL_HIERARCHY.get(requested_role_from_req, [])
        if requested_role_from_req not in APPROVAL_HIERARCHY:
            # Old requests for roles that can no longer be granted this way
            # (e.g. "Tenant") can only be rejected, by an administrator.
            if action == "approve":
                return JSONResponse(status_code=400, content={"success": False, "detail": f"'{requested_role_from_req}' can't be granted by role upgrade. Please reject this request."})
            can_process = user_category in ["Super Administrator", "Administrator"]
        
        if not can_process:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "You don't have permission to process this request"}
            )
        
        if action == "approve":
            new_role = requested_role_from_req
            
            # Update the user's role
            target_user["user_category"] = new_role
            target_user["role_upgrade_request"]["status"] = "approved"
            target_user["role_upgrade_request"]["processed_by"] = user_id
            target_user["role_upgrade_request"]["processed_at"] = datetime.now().isoformat()
            target_user["upgraded_by"] = user_id
            target_user["upgraded_at"] = datetime.now().isoformat()
            
            # Administrators approved by the Super Admin work under the Super
            # Admin by default: they also run the Super Admin's buildings,
            # properties and tenants, on the Super Admin's plan. Or they can be
            # approved as an independent landlord: their own portfolio and
            # team, starting on the free plan.
            independent = (new_role == "Administrator" and user_category == "Super Administrator"
                           and bool(body.get("independent")))
            if new_role == "Administrator":
                target_user["independent"] = independent
            if independent:
                approver_payment_status = "free"
                target_user["payment_status"] = "free"
                target_user["inherited_paid_status"] = False
            else:
                # Inherit payment status from the approver (the Super Admin's plan is always full)
                approver_payment_status = "paid" if user_category == "Super Administrator" else current_user.get("payment_status", "free")
                target_user["payment_status"] = approver_payment_status
                target_user["inherited_paid_status"] = approver_payment_status == "paid"
            
            # The approver becomes the new staff member's parent, so the
            # hierarchy (team views, escalation, plan inheritance) works
            target_user["created_by"] = user_id
            target_user["created_by_name"] = f"{current_user.get('first_name', '')} {current_user.get('last_name', '')}".strip() or user_id
            
            # Add to the approver's list of upgraded users
            if "upgraded_users" not in current_user:
                current_user["upgraded_users"] = []
            if target_user_id not in current_user["upgraded_users"]:
                current_user["upgraded_users"].append(target_user_id)
                db.update_collection_item("users", current_user.get("_id"), current_user)
            
            if new_role == "Administrator" and user_category == "Super Administrator":
                message = (f"{target_user_id} is now an independent Administrator (landlord) on the free plan." if independent
                           else f"{target_user_id} is now an Administrator under you, running your buildings, properties and tenants.")
            else:
                message = f"User {target_user_id} has been upgraded to {new_role} by {user_id} with {approver_payment_status} status"
            
            # Notify the user
            create_notification(
                target_user_id,
                "role_upgrade_approved",
                (f"🎉 You're approved as an independent Administrator (landlord). Add your buildings, properties and tenants, and build your own team. You're on the free plan." if independent
                 else f"🎉 Your request to become a {new_role} has been APPROVED by {user_id}! Your account status is now {approver_payment_status}.")
            )
            
            # Send email to the user
            email_body = f"""
Hello {target_user.get('first_name', 'User')},

🎉 Congratulations! Your request to become a {new_role} has been APPROVED.

Your account status: {approver_payment_status}
{'You have full access to all features.' if approver_payment_status == 'paid' else 'You have limited access. Please upgrade to a paid plan for full features.'}

You can now login and access your new role features.

Regards,
Xtopus Team
"""
            template_params = {
                'seller_email': target_user.get("email"),
                'to_name': target_user.get('first_name', 'User'),
                'name': 'Xtopus Property Management',
                'email': 'geocorpsys@gmail.com',
                'message': email_body,
                'subject': f"Xtopus - Role Upgrade Approved: {new_role}",
                'product_name': "Role Upgrade"
            }
            send_emailjs_notification(
                target_user.get("email"),
                f"Xtopus - Role Upgrade Approved: {new_role}",
                email_body,
                template_params
            )
            
        elif action == "reject":
            target_user["role_upgrade_request"]["status"] = "rejected"
            target_user["role_upgrade_request"]["processed_by"] = user_id
            target_user["role_upgrade_request"]["processed_at"] = datetime.now().isoformat()
            target_user["role_upgrade_request"]["rejection_reason"] = body.get("reason", "No reason provided")
            
            message = f"User {target_user_id}'s role upgrade request has been rejected by {user_id}"
            
            # Notify the user
            create_notification(
                target_user_id,
                "role_upgrade_rejected",
                f"❌ Your request to become a {upgrade_req.get('requested_role')} has been REJECTED by {user_id}."
            )
            
            # Send email to the user
            email_body = f"""
Hello {target_user.get('first_name', 'User')},

Your request to become a {upgrade_req.get('requested_role')} has been REJECTED.

Reason: {body.get('reason', 'No reason provided')}

If you have any questions, please contact support.

Regards,
Xtopus Team
"""
            template_params = {
                'seller_email': target_user.get("email"),
                'to_name': target_user.get('first_name', 'User'),
                'name': 'Xtopus Property Management',
                'email': 'geocorpsys@gmail.com',
                'message': email_body,
                'subject': "Xtopus - Role Upgrade Rejected",
                'product_name': "Role Upgrade"
            }
            send_emailjs_notification(
                target_user.get("email"),
                "Xtopus - Role Upgrade Rejected",
                email_body,
                template_params
            )
        else:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "Invalid action. Use 'approve' or 'reject'"}
            )
        
        # Update the user in the database
        data = db.get_data()
        data["users"][target_index] = target_user
        success = db.update_data(data)
        
        if success:
            return JSONResponse({
                "success": True,
                "message": message,
                "user_id": target_user_id,
                "new_role": target_user.get("user_category") if action == "approve" else upgrade_req.get("requested_role"),
                "payment_status": target_user.get("payment_status") if action == "approve" else None
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to process request"}
            )
            
    except Exception as e:
        logger.error(f"Error processing role upgrade: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )  
    
# ============================================
# SUPER ADMIN MANUAL UPGRADE
# ============================================
@router.post("/super_admin_upgrade_user")
async def super_admin_upgrade_user(request: Request):
    """Super Administrator manually upgrades a user to paid status"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Only Super Admin can perform this action
        if current_user.get("user_category") != "Super Administrator":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied. Only Super Administrators can manually upgrade users."}
            )
        
        body = await request.json()
        target_user_id = body.get("user_id")
        
        if not target_user_id:
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": "User ID is required"}
            )
        
        # Find the target user
        users = db.get_collection("users")
        target_user = None
        target_index = -1
        
        for idx, u in enumerate(users):
            if u.get("user_id") == target_user_id:
                target_user = u
                target_index = idx
                break
        
        if not target_user:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "User not found"}
            )
        
        # Prevent modifying Super Admin
        if target_user.get("user_category") == "Super Administrator":
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Cannot modify Super Administrator"}
            )
        
        # Check if already paid
        if is_normal_account(target_user):
            return JSONResponse(status_code=400, content={"success": False,
                "detail": f"{target_user_id} is a Normal User account, which can't have a paid plan. Change its account type to Others first."})
        if target_user.get("payment_status") == "paid":
            return JSONResponse(
                status_code=400,
                content={"success": False, "detail": f"User {target_user_id} is already on a paid plan"}
            )
        
        # Upgrade the user
        target_user["payment_status"] = "paid"
        target_user["upgraded_by"] = current_user.get("user_id")
        target_user["upgraded_at"] = datetime.now().isoformat()
        target_user["manual_upgrade"] = True
        target_user["inherited_paid_status"] = True
        
        # Also upgrade any users created by this user (inheritance)
        upgraded_children = []
        for u in users:
            if u.get("created_by") == target_user_id and u.get("payment_status") != "paid":
                u["payment_status"] = "paid"
                u["inherited_paid_status"] = True
                u["upgraded_by"] = current_user.get("user_id")
                u["upgraded_at"] = datetime.now().isoformat()
                upgraded_children.append(u.get("user_id"))
                # Update the child user in the list
                for idx2, u2 in enumerate(users):
                    if u2.get("user_id") == u.get("user_id"):
                        data = db.get_data()
                        data["users"][idx2] = u
                        db.update_data(data)
                        break
        
        # Save the target user
        data = db.get_data()
        data["users"][target_index] = target_user
        success = db.update_data(data)
        
        if success:
            # Notify the user
            create_notification(
                target_user_id,
                "manual_upgrade",
                f"🎉 Your account has been upgraded to PAID status by Super Administrator {current_user.get('user_id')}!"
            )
            
            # Notify about children upgrades
            if upgraded_children:
                for child_id in upgraded_children:
                    create_notification(
                        child_id,
                        "manual_upgrade",
                        f"🎉 Your account has been upgraded to PAID status by Super Administrator {current_user.get('user_id')} (inherited from {target_user_id})!"
                    )
            
            return JSONResponse({
                "success": True,
                "message": f"User {target_user_id} upgraded to PAID successfully",
                "children_upgraded": upgraded_children,
                "count": len(upgraded_children)
            })
        else:
            return JSONResponse(
                status_code=500,
                content={"success": False, "detail": "Failed to upgrade user"}
            )
            
    except Exception as e:
        logger.error(f"Error upgrading user: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        ) 
    
# ============================================
# GET ADMIN NOTIFICATIONS
# ============================================
@router.get("/get_admin_notifications")
async def get_admin_notifications(request: Request):
    """Get admin notifications for dashboard"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        category = current_user.get("user_category", "")
        if category not in ["Super Administrator", "Administrator"]:
            return JSONResponse(
                status_code=403,
                content={"success": False, "detail": "Access denied"}
            )
        
        users = db.get_collection("users")
        properties = db.get_collection("properties")
        
        # Get expiring and overdue tenants
        today = datetime.now().date()
        expiring_soon = []
        overdue = []
        
        for user in users:
            if user.get("user_category") == "Tenant" and user.get("tenant_status") == "active":
                rental_end = user.get("rental_end_date")
                if rental_end:
                    try:
                        end_date = datetime.fromisoformat(rental_end).date()
                        days_remaining = (end_date - today).days
                        
                        if days_remaining < 0:
                            property_id = user.get("assigned_property_id")
                            property_name = "Unknown"
                            for p in properties:
                                if p.get("_id") == property_id or p.get("id") == property_id:
                                    property_name = p.get("name", "Unknown")
                                    break
                            
                            overdue.append({
                                "message": f"🔴 {user.get('user_id')}'s rent is overdue at {property_name}",
                                "type": "overdue",
                                "created_at": datetime.now().isoformat()
                            })
                        elif days_remaining <= 30:
                            property_id = user.get("assigned_property_id")
                            property_name = "Unknown"
                            for p in properties:
                                if p.get("_id") == property_id or p.get("id") == property_id:
                                    property_name = p.get("name", "Unknown")
                                    break
                            
                            expiring_soon.append({
                                "message": f"🟠 {user.get('user_id')}'s tenancy ends in {days_remaining} days at {property_name}",
                                "type": "expiring",
                                "created_at": datetime.now().isoformat()
                            })
                    except:
                        pass
        
        # Combine notifications
        notifications = overdue + expiring_soon
        notifications = notifications[:10]  # Limit to 10
        
        return JSONResponse({
            "success": True,
            "notifications": notifications,
            "counts": {
                "expiring_soon": len(expiring_soon),
                "overdue": len(overdue)
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting admin notifications: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )   
    
# ============================================
# GET AGREEMENT TEMPLATES
# ============================================
@router.get("/get_agreement_templates")
async def get_agreement_templates(request: Request):
    """Get all agreement templates for reuse"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # Get all agreements
        data = db.get_data()
        agreements = data.get("agreements", [])
        
        # Filter to only show agreements that can be used as templates
        # (signed agreements or templates)
        templates = []
        for agreement in agreements:
            # Check if this agreement can be used as a template
            # You can add a "is_template" field or use existing agreements
            if agreement.get("status") in ["signed", "completed"] or agreement.get("is_template", False):
                templates.append({
                    "id": agreement.get("_id") or agreement.get("id"),
                    "name": agreement.get("name", f"Agreement {agreement.get('_id', '')[:8]}"),
                    "property_name": agreement.get("property_name", ""),
                    "rent_amount": agreement.get("rent_amount", 0),
                    "terms": agreement.get("terms", ""),
                    "start_date": agreement.get("start_date", ""),
                    "end_date": agreement.get("end_date", ""),
                    "created_at": agreement.get("created_at", ""),
                    "created_by": agreement.get("created_by", "")
                })
        
        # Also check if there's a default template
        default_template = data.get("default_agreement_template")
        if default_template and default_template not in [t["id"] for t in templates]:
            templates.append(default_template)
        
        return JSONResponse({
            "success": True,
            "templates": templates,
            "count": len(templates)
        })
        
    except Exception as e:
        logger.error(f"Error getting agreement templates: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# GET AGREEMENT TEMPLATE BY ID - FIXED DATE FORMAT
# ============================================
@router.get("/get_agreement_template/{template_id}")
async def get_agreement_template(request: Request, template_id: str):
    """Get a specific agreement template by ID with properly formatted dates"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        data = db.get_data()
        agreements = data.get("agreements", [])
        
        template = None
        for agreement in agreements:
            if agreement.get("_id") == template_id or agreement.get("id") == template_id:
                template = agreement
                break
        
        if not template:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Template not found"}
            )
        
        # 👇 FIX: Ensure dates are in proper format
        if template.get("start_date"):
            try:
                # If it's already in ISO format, keep it
                if not template["start_date"].match(r'^\d{4}-\d{2}-\d{2}$'):
                    d = datetime.fromisoformat(template["start_date"])
                    template["start_date"] = d.date().isoformat()
            except:
                # If parsing fails, try to get just the date part
                try:
                    d = datetime.strptime(template["start_date"], "%Y-%m-%d")
                    template["start_date"] = d.date().isoformat()
                except:
                    # If all fails, set to empty
                    template["start_date"] = ""
        
        if template.get("end_date"):
            try:
                if not template["end_date"].match(r'^\d{4}-\d{2}-\d{2}$'):
                    d = datetime.fromisoformat(template["end_date"])
                    template["end_date"] = d.date().isoformat()
            except:
                try:
                    d = datetime.strptime(template["end_date"], "%Y-%m-%d")
                    template["end_date"] = d.date().isoformat()
                except:
                    template["end_date"] = ""
        
        return JSONResponse({
            "success": True,
            "template": template
        })
        
    except Exception as e:
        logger.error(f"Error getting agreement template: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )
    