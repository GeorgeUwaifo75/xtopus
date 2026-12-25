"""Super Administrator system tools: back up and reset the application.

The reset gives a clean base for testing. It clears buildings, properties,
tenants, tenant requests, agreements, payments, complaints, chats,
notifications, expenses and every user account except the Super
Administrators (and, if asked, the staff accounts).

Safeguards:
  - Super Administrators only.
  - The caller must re-enter their password and type the word RESET.
  - The client downloads a backup first (GET /backup).
  - Set ALLOW_APP_RESET=false on Render to switch the reset off entirely,
    for example once the system holds real customers.
  - Firebase photos (optional) are deleted only after the reset has been
    saved, and only files in this app's bucket that belonged to removed
    records. Nothing else in the bucket is touched.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import unquote, urlparse
import json
import logging
import os
import threading

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from database import db, new_id, COLLECTIONS
from security import security
from notify import create_notification

router = APIRouter()
logger = logging.getLogger(__name__)

CONFIRM_WORD = "RESET"
STAFF_ROLES = {"Administrator", "Sub-Administrator", "Agent"}
# Top-level lists that hold records rather than settings; cleared on reset.
EXTRA_RECORD_LISTS = {"evictions", "warnings", "property_requests", "commissions"}
# Fields on a kept user account that point at data the reset removes.
TENANCY_FIELDS = [
    "assigned_property_id", "assigned_property_name", "tenant_status",
    "agreement_id", "agreement_status", "rent_amount", "rental_start_date",
    "rental_end_date", "rent_paid_at", "is_tenant", "pending_tenant_request",
    "property_id", "building_id",
]
LABELS = {
    "users": "User accounts", "buildings": "Buildings", "properties": "Properties",
    "tenants": "Tenant records", "tenant_requests": "Tenant requests",
    "agreements": "Agreements", "payments": "Payments", "transactions": "Transactions",
    "complaints": "Complaints", "chats": "Chats", "chat_messages": "Chat messages",
    "notifications": "Notifications", "expenses": "Expenses", "agents": "Agent records",
    "evictions": "Eviction notices", "warnings": "Warning notices",
    "property_requests": "Property requests", "commissions": "Commissions",
}


class ResetRequest(BaseModel):
    password: str
    confirm: str
    keep_staff: bool = False
    delete_photos: bool = False


# ----------------------------------------------------------- Firebase photos
def _firebase_bucket():
    """The app's Firebase Storage bucket, or None if Firebase isn't set up."""
    try:
        import firebase_admin
        from firebase_admin import storage
        firebase_admin.get_app()
        return storage.bucket()
    except Exception:
        return None


def blob_name_from_url(url, bucket_name):
    """Path of a file inside `bucket_name`, from either URL form Firebase
    gives out; None for anything else (other buckets, other sites)."""
    if not url or not isinstance(url, str) or not bucket_name:
        return None
    parsed = urlparse(url)
    path = parsed.path
    if parsed.netloc == "storage.googleapis.com":
        # https://storage.googleapis.com/<bucket>/<path>
        prefix = f"/{bucket_name}/"
        return unquote(path[len(prefix):]) or None if path.startswith(prefix) else None
    if parsed.netloc == "firebasestorage.googleapis.com":
        # https://firebasestorage.googleapis.com/v0/b/<bucket>/o/<encoded path>?alt=media
        prefix = f"/v0/b/{bucket_name}/o/"
        return unquote(path[len(prefix):]) or None if path.startswith(prefix) else None
    if parsed.netloc == f"{bucket_name}.storage.googleapis.com":
        return unquote(path.lstrip("/")) or None
    return None


def _photo_urls(data: dict, users=None) -> set:
    urls = set()
    for key in ("buildings", "properties"):
        for item in data.get(key) or []:
            for url in item.get("photos") or []:
                if isinstance(url, str):
                    urls.add(url)
    for u in (data.get("users") or []) if users is None else users:
        if isinstance(u.get("profile_photo"), str):
            urls.add(u["profile_photo"])
    return urls


def photos_to_delete(old: dict, fresh: dict, bucket_name: str) -> list:
    """Files in our bucket used by removed records and not by anything kept."""
    still_used = _photo_urls(fresh)
    names = set()
    for url in _photo_urls(old) - still_used:
        name = blob_name_from_url(url, bucket_name)
        if name:
            names.add(name)
    return sorted(names)


def delete_unused_photos(urls, data_after: dict) -> int:
    """After a building or property is deleted: remove its photos from this
    app's Firebase bucket, in the background, unless another record still
    uses them. Returns how many were queued."""
    bucket = _firebase_bucket()
    if bucket is None:
        return 0
    still_used = _photo_urls(data_after)
    names = sorted({n for n in (blob_name_from_url(u, bucket.name) for u in (urls or [])
                                if isinstance(u, str) and u not in still_used) if n})
    if not names:
        return 0

    def run():
        for name in names:
            try:
                blob = bucket.blob(name)
                if blob.exists():
                    blob.delete()
            except Exception as e:
                logger.warning(f"Could not delete photo {name}: {e}")
    threading.Thread(target=run, name="delete-photos", daemon=True).start()
    return len(names)


def _delete_photos(bucket, names, user_id):
    counts = {"deleted": 0, "already_gone": 0, "failed": 0}
    lock = threading.Lock()

    def one(name):
        try:
            blob = bucket.blob(name)
            if blob.exists():
                blob.delete()
                result = "deleted"
            else:
                result = "already_gone"
        except Exception as e:
            logger.warning(f"Could not delete photo {name}: {e}")
            result = "failed"
        with lock:
            counts[result] += 1

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(one, names))
    logger.warning(f"Reset photo cleanup: {counts}")
    msg = f"Photo cleanup finished: {counts['deleted']} deleted from Firebase"
    if counts["already_gone"]:
        msg += f", {counts['already_gone']} were already gone"
    if counts["failed"]:
        msg += f", {counts['failed']} could not be deleted (see the server log)"
    create_notification(user_id, "system_reset", msg + ".")
    return counts


BACKUP_FORMAT_VERSION = "1.0.0"


def build_backup(data: dict, created_by: str, reason: str = "manual") -> dict:
    """The backup file format read by the Restore DB File option
    (POST /api/admin/restore_database): {"backup_info": {...}, "data": {...}}.
    The More > Backup DB Files option and the reset's backup both use this,
    so every backup can be restored the same way."""
    return {
        "backup_info": {
            "created_at": datetime.now().isoformat(),
            "created_by": created_by,
            "version": BACKUP_FORMAT_VERSION,
            "reason": reason,
            "total_users": len(data.get("users", [])),
            "total_buildings": len(data.get("buildings", [])),
            "total_properties": len(data.get("properties", [])),
            "total_payments": len(data.get("payments", [])),
        },
        "data": data,
    }


def reset_enabled() -> bool:
    return os.getenv("ALLOW_APP_RESET", "true").strip().lower() not in ("false", "0", "no", "off")


def _require_super_admin(request: Request) -> dict:
    token = request.cookies.get("session_token")
    user = security.get_current_user(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in again")
    if user.get("user_category") != "Super Administrator":
        raise HTTPException(status_code=403, detail="Only a Super Administrator can do this")
    return user


def _kept_user(u: dict, keep_staff: bool) -> bool:
    role = u.get("user_category")
    return role == "Super Administrator" or (keep_staff and role in STAFF_ROLES)


@router.get("/summary")
async def reset_summary(request: Request):
    """What a reset would remove, so the screen can show it before confirming."""
    _require_super_admin(request)
    data = db.get_data()
    counts = []
    for key in list(COLLECTIONS) + sorted(EXTRA_RECORD_LISTS):
        items = data.get(key) or []
        if key == "users":
            supers = sum(1 for u in items if u.get("user_category") == "Super Administrator")
            staff = sum(1 for u in items if u.get("user_category") in STAFF_ROLES)
            counts.append({"key": key, "label": LABELS.get(key, key), "count": len(items) - supers,
                           "staff": staff})
        elif isinstance(items, list):
            counts.append({"key": key, "label": LABELS.get(key, key), "count": len(items)})
    kept = [u.get("user_id") for u in data.get("users", []) if u.get("user_category") == "Super Administrator"]
    bucket = _firebase_bucket()
    photos = None
    if bucket is not None:
        fresh = {"users": [u for u in data.get("users", []) if u.get("user_category") == "Super Administrator"]}
        photos = len(photos_to_delete(data, fresh, bucket.name))
    return {"enabled": reset_enabled(), "confirm_word": CONFIRM_WORD,
            "counts": counts, "super_admins_kept": kept,
            "firebase_configured": bucket is not None, "photos": photos}


@router.get("/backup")
async def download_backup(request: Request):
    """The whole data store as a JSON file. It contains password hashes and
    personal details, so keep it somewhere private."""
    user = _require_super_admin(request)
    data = db.get_data()
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    logger.warning(f"Data backup downloaded by {user.get('user_id')} before a reset")
    return Response(
        content=json.dumps(build_backup(data, user.get("user_id"), reason="before_reset"), indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="xtopus_backup_{stamp}_before_reset.json"',
                 "Cache-Control": "no-store"},
    )


@router.post("/reset")
async def reset_application(request: Request, body: ResetRequest):
    user = _require_super_admin(request)
    if not reset_enabled():
        raise HTTPException(status_code=403,
                            detail="Reset is switched off on this server (ALLOW_APP_RESET=false)")
    if body.confirm.strip() != CONFIRM_WORD:
        raise HTTPException(status_code=400, detail=f'Type {CONFIRM_WORD} to confirm')

    data = db.get_data()
    me = next((u for u in data.get("users", []) if u.get("user_id") == user.get("user_id")), None)
    if not me or not security.verify_password(body.password, me.get("password", "")):
        raise HTTPException(status_code=403, detail="Password is incorrect")

    removed = {}
    fresh = {}
    # Settings stored at the top level (e.g. the default agreement template) are kept.
    for key, value in data.items():
        if key not in COLLECTIONS and key not in EXTRA_RECORD_LISTS:
            fresh[key] = value
    for key in COLLECTIONS:
        fresh[key] = []
        removed[key] = len(data.get(key) or [])
    for key in EXTRA_RECORD_LISTS:
        if key in data:
            fresh[key] = []
            removed[key] = len(data.get(key) or [])

    now = datetime.now().isoformat()
    for u in data.get("users", []):
        if not _kept_user(u, body.keep_staff):
            continue
        kept = {k: v for k, v in u.items() if k not in TENANCY_FIELDS}
        kept["updated_at"] = now
        fresh["users"].append(kept)
    removed["users"] = len(data.get("users", [])) - len(fresh["users"])

    fresh["notifications"].append({
        "_id": new_id("notif"), "user_id": user.get("user_id"), "type": "system_reset",
        "related_data": {},
        "message": f"The application was reset by {user.get('user_id')}. "
                   f"{removed['users']} user accounts and all property data were removed.",
        "read": False, "created_at": now,
    })

    bucket = _firebase_bucket() if body.delete_photos else None
    if body.delete_photos and bucket is None:
        raise HTTPException(status_code=400,
                            detail="Firebase Storage is not set up on this server, so photos can't be deleted. "
                                   "Untick the photo option to reset without it.")
    photo_names = photos_to_delete(data, fresh, bucket.name) if bucket is not None else []

    if not db.replace_all(fresh):
        raise HTTPException(status_code=503,
                            detail="The data store did not accept the reset. Nothing was changed; please try again.")

    logger.warning(f"APPLICATION RESET by {user.get('user_id')} (keep_staff={body.keep_staff}): "
                   + ", ".join(f"{k}={v}" for k, v in removed.items() if v))
    # Only now that the reset is saved: delete the photos in the background,
    # so a large bucket can't time the request out. A notification follows.
    if photo_names:
        threading.Thread(target=_delete_photos, args=(bucket, photo_names, user.get("user_id")),
                         name="reset-photos", daemon=True).start()
    return JSONResponse({"success": True, "removed": removed,
                         "kept_users": [u.get("user_id") for u in fresh["users"]],
                         "photos_queued": len(photo_names)})
