from fastapi import FastAPI, Request, Depends
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
import hashlib
import os
from pathlib import Path
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Get the base directory
BASE_DIR = Path(__file__).parent.parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

# Import routers (the empty placeholder routers users/agents/tenants/buildings
# were unauthenticated stubs and are no longer mounted)
from routers import (
    auth, agreements, chat, complaints, payments, properties, admin, system
)
from routers.complaints import start_escalation_checker
import onboarding

# Import database
from database import db, DatabaseError

# Create FastAPI app
app = FastAPI(title="Xtopus Property Management API", version="1.0.0")

# CORS: the frontend is served by this same app, so cross-origin access is
# only opened for origins listed in CORS_ORIGINS (comma-separated). A wildcard
# together with credentials let any website make logged-in requests.
_cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.on_event("startup")
async def _start_background_jobs():
    # Started once per process here (not at import time); the checker itself
    # takes a lock so only one process runs it.
    start_escalation_checker()


@app.on_event("shutdown")
async def _save_pending_changes():
    # Render sends SIGTERM on deploys and when an idle instance sleeps:
    # make sure changes held in memory reach JSONBin first.
    db.flush(timeout=25)


@app.exception_handler(DatabaseError)
async def _database_error_handler(request: Request, exc: DatabaseError):
    logger.error(f"Database unavailable on {request.url.path}: {exc}")
    message = "The service is temporarily unavailable. Please try again in a minute."
    if request.url.path.startswith("/api/"):
        return JSONResponse(status_code=503, content={"success": False, "detail": message})
    return HTMLResponse(status_code=503, content=f"<h1>Service unavailable</h1><p>{message}</p>")

# Mount static files
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
else:
    logger.warning(f"Static directory not found: {STATIC_DIR}")

# Templates
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _asset_version() -> str:
    """Fingerprint of everything in /static. Pages link to /static/...?v=<this>,
    so browsers can cache the files for a year and still get new versions
    as soon as a deploy changes them."""
    digest = hashlib.sha1()
    if STATIC_DIR.exists():
        for path in sorted(STATIC_DIR.rglob("*")):
            if path.is_file():
                digest.update(path.name.encode())
                digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


templates.env.globals["asset_v"] = _asset_version()


def _nicedate(value, with_time=False):
    """'2026-12-08T20:32:59.17' -> '8 Dec 2026' (or '8 Dec 2026, 20:32')."""
    if not value:
        return "—"
    try:
        from datetime import datetime as _dt
        d = _dt.fromisoformat(str(value).replace("Z", ""))
        text = f"{d.day} {d.strftime('%b %Y')}"
        return f"{text}, {d.strftime('%H:%M')}" if with_time else text
    except (ValueError, TypeError):
        return str(value)


def _naira(value):
    """250000.0 -> '₦250,000'; keeps kobo only when there are any."""
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        return "₦0"
    return f"₦{amount:,.0f}" if amount == int(amount) else f"₦{amount:,.2f}"


def _days_until(value):
    try:
        from datetime import date as _date, datetime as _dt
        return (_dt.fromisoformat(str(value)[:10]).date() - _date.today()).days
    except (ValueError, TypeError):
        return None


from access import team_owner_id, has_create_permission, landlord_ids, house_owner_id
from regions import COUNTRIES as _COUNTRIES, DEFAULT_COUNTRY as _DEFAULT_COUNTRY
templates.env.globals["COUNTRIES"] = _COUNTRIES
templates.env.tests["startingwith"] = lambda value, prefix: str(value).startswith(prefix)
templates.env.globals["DEFAULT_COUNTRY"] = _DEFAULT_COUNTRY
templates.env.filters["nicedate"] = _nicedate
templates.env.filters["naira"] = _naira
templates.env.filters["days_until"] = _days_until


# Compress responses: the dashboard HTML/JSON shrinks by ~85%.
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def _cache_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/"):
        if request.query_params.get("v"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "public, max-age=3600"
    elif response.headers.get("content-type", "").startswith("text/html"):
        # Pages contain personal data: never let shared caches store them
        response.headers.setdefault("Cache-Control", "private, no-store")
    return response

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(admin.router, prefix="/api/admin", tags=["Admin"])
app.include_router(system.router, prefix="/api/admin/system", tags=["System"])
app.include_router(agreements.router, prefix="/api/agreements", tags=["Agreements"])
app.include_router(chat.router, prefix="/api/chat", tags=["Chat"])
app.include_router(complaints.router, prefix="/api/complaints", tags=["Complaints"])
app.include_router(payments.router, prefix="/api/payments", tags=["Payments"])
app.include_router(properties.router, prefix="/api/properties", tags=["Properties"])
app.include_router(onboarding.router, prefix="/api/onboarding", tags=["Onboarding"])

# Page routes
# Update the home() function in main.py

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Home page - Only show available properties"""
    try:
        # Get all properties
        all_properties = db.get_collection("properties")
        # Filter only available properties
        available_properties = [p for p in all_properties if p.get("available", True)]
        # Limit to 12 properties for display
        properties = available_properties[:12]
        logger.info(f"Showing {len(properties)} available properties out of {len(all_properties)} total")
    except Exception as e:
        logger.error(f"Error fetching properties: {e}")
        properties = []
    
    # Get session token for template
    session_token = request.cookies.get("session_token")
    
    # Get user data if logged in
    user = None
    if session_token:
        from security import security
        user_data = security.get_current_user(session_token)
        if user_data:
            # Get full user data from database
            users = db.get_collection("users")
            for u in users:
                if u.get("user_id") == user_data.get("user_id"):
                    user = u
                    break
    
    return templates.TemplateResponse("index.html", {
        "request": request,
        "properties": properties,
        "mission": "Managing properties can be refreshing and relaxing again.",
        "session_token": session_token,
        "user": user  # <-- Add this line
    })

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """Login page"""
    # Check if already logged in
    token = request.cookies.get("session_token")
    if token:
        from security import security
        user = security.get_current_user(token)
        if user:
            return RedirectResponse(url="/dashboard", status_code=303)
    
    # Get messages from query params
    success = request.query_params.get("success", "")
    error = request.query_params.get("error", "")
    
    return templates.TemplateResponse("login.html", {
        "request": request,
        "success": success,
        "error": error
    })

@app.get("/signup", response_class=HTMLResponse)
async def signup_page(request: Request):
    """Signup page"""
    token = request.cookies.get("session_token")
    if token:
        from security import security
        user = security.get_current_user(token)
        if user:
            return RedirectResponse(url="/dashboard", status_code=303)
    
    return templates.TemplateResponse("signup.html", {"request": request})

# Replace the dashboard() function in main.py with this corrected version:

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    """Dashboard page - redirects based on user role"""
    token = request.cookies.get("session_token")
    if not token:
        return RedirectResponse(url="/login", status_code=303)
    
    from security import security
    user_data = security.get_current_user(token)
    if not user_data:
        return RedirectResponse(url="/login", status_code=303)
    
    # Get full user data
    users = db.get_collection("users")
    user = None
    for u in users:
        if u.get("user_id") == user_data.get("user_id"):
            user = u
            break
    
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    
    # --- FIX: Define user_category HERE before using it ---
    user_category = user.get("user_category", "User")
    
    # Get data for dashboard
    buildings = db.get_collection("buildings")
    all_properties = db.get_collection("properties")
    # Filter only available properties for display
    available_properties = [p for p in all_properties if p.get("available", True)]
    tenants = db.get_collection("users")
    complaints = db.get_collection("complaints")
    payments = db.get_collection("payments")
    chats = db.get_collection("chats")
    
    # Check for pending tenant requests (for admins)
    pending_tenants = []
    if user_category in ["Super Administrator", "Administrator"]:
        for u in tenants:
            if u.get("user_category") == "Tenant" and u.get("tenant_status") == "pending":
                pending_tenants.append(u)
    
    # Get notifications for the user
    notifications_data = db.get_data()
    notifications = notifications_data.get("notifications", [])
    user_notifications = [n for n in notifications if n.get("user_id") == user.get("user_id") and not n.get("read", False)]
    user_notifications = user_notifications[-5:]  # Get the 5 most recent
    
    # Initialize template and context
    dashboard_template = "dashboard.html"
    context = {
        "request": request,
        "user": user,
        "user_email": user.get("email"),
        "session_token": token,
        "notifications": user_notifications,
    }
    
    # Tenants who can receive agreements, warnings and eviction notices:
    # pending ones too, since the agreement must exist before rent is paid
    document_tenants = [t for t in tenants if t.get("user_category") == "Tenant"
                        and t.get("tenant_status") in ["pending_payment", "pending_agreement", "active"]]
    
    # Filter data based on user role
    if user_category == "Super Administrator":
        dashboard_template = "admin.html"
        context.update({
            "buildings": buildings,
            "properties": all_properties,
            "tenants": [t for t in tenants if t.get("user_category") == "Tenant" and t.get("tenant_status") == "active"],
            "pending_tenants": pending_tenants,
            "pending_payments": [p for p in payments if p.get("status") == "pending"],
            "escalated_complaints": [c for c in complaints if c.get("escalated") == True],
            "pending_chats": len([c for c in chats if not c.get("read", False)]),
            "admins": [u for u in tenants if u.get("user_category") == "Administrator"],
            "agents": [u for u in tenants if u.get("user_category") == "Agent"],
            "sub_admins": [u for u in tenants if u.get("user_category") == "Sub-Administrator"],
            "document_tenants": document_tenants
        })
        
    elif user_category == "Administrator":
        user_id = user.get("user_id")
        # The landlord's team: buildings they or their own staff created
        all_users = db.get_collection("users")
        # (an Administrator under the Super Admin also runs the Super Admin's own)
        portfolio = landlord_ids(user, all_users)
        under_super_admin = bool(house_owner_id(user, all_users))
        admin_buildings = [b for b in buildings
                           if team_owner_id(b.get("created_by"), all_users) in portfolio
                           or (under_super_admin and not b.get("created_by"))]
        building_ids = [b.get("_id") for b in admin_buildings]
        admin_properties = [p for p in all_properties if p.get("building_id") in building_ids]
        
        admin_property_ids = {x for p in admin_properties for x in (p.get("_id"), p.get("id")) if x}
        dashboard_template = "admin.html"
        context.update({
            "document_tenants": [t for t in document_tenants if t.get("assigned_property_id") in admin_property_ids],
            "buildings": admin_buildings,
            "properties": admin_properties,
            "tenants": [t for t in tenants if t.get("user_category") == "Tenant" and t.get("tenant_status") == "active"
                        and t.get("assigned_property_id") in admin_property_ids],
            "pending_tenants": pending_tenants,
            "is_independent": bool(user.get("independent")),
        })
        
    elif user_category == "Sub-Administrator":
        # Get permissions for this sub-admin
        permissions = user.get("permissions", {})
        can_create_agents = permissions.get("can_create_agents", False)
        can_create_buildings = permissions.get("can_create_buildings", False)
        can_create_properties = permissions.get("can_create_properties", False)
        can_manage_tenants = permissions.get("can_manage_tenants", True)
        
        # Also check if the sub-admin can assign tenants
        can_assign_tenant = True  # Sub-admins can always assign tenants
        
        # Get all available properties for display
        available_properties = [p for p in all_properties if p.get("available", True)]
        
        team_users = db.get_collection("users")
        owner_id = team_owner_id(user.get("user_id"), team_users)
        dashboard_template = "dashboard.html"
        context.update({
            "can_create_buildings": has_create_permission(user, "buildings"),
            "can_create_properties": has_create_permission(user, "properties"),
            "manages_items": any(x.get("created_by") == user.get("user_id") for x in list(buildings) + list(all_properties)),
            "buildings": [b for b in buildings if team_owner_id(b.get("created_by"), team_users) == owner_id],
            "properties": all_properties,
            "all_properties": available_properties,  # Use available properties for display
            "can_assign_tenant": can_assign_tenant,
            "show_available_properties": True,  # Sub-admins can see available properties
            # Add permissions to context
            "permissions": {
                "can_create_agents": can_create_agents,
                "can_create_buildings": can_create_buildings,
                "can_create_properties": can_create_properties,
                "can_manage_tenants": can_manage_tenants
            }
        })
        
    elif user_category == "Agent":
        user_id = user.get("user_id")
        agent_properties = [p for p in all_properties if p.get("created_by") == user_id]
        team_users = db.get_collection("users")
        owner_id = team_owner_id(user_id, team_users)
        
        dashboard_template = "dashboard.html"
        context.update({
            "can_create_buildings": has_create_permission(user, "buildings"),
            "can_create_properties": has_create_permission(user, "properties"),
            "manages_items": any(x.get("created_by") == user.get("user_id") for x in list(buildings) + list(all_properties)),
            "buildings": [b for b in buildings if team_owner_id(b.get("created_by"), team_users) == owner_id],
            "properties": agent_properties,
            "all_properties": available_properties,
            "can_assign_tenant": True,
            "show_available_properties": True  # Agents can see available properties
        })
    
    else:  # Tenant or regular user
        user_id = user.get("user_id")
        tenant_properties = [p for p in all_properties if p.get("occupied_by") == user_id]
        
        # Check if user is a pending tenant
        is_pending_tenant = user.get("tenant_status") == "pending"
        
        # ----- FIX: Define assigned_property_name -----
        assigned_property_name = user.get("assigned_property_name", "")
        if not assigned_property_name and user.get("assigned_property_id"):
            # Try to get property name from properties list
            for p in all_properties:
                if p.get("_id") == user.get("assigned_property_id") or p.get("id") == user.get("assigned_property_id"):
                    assigned_property_name = p.get("name", "")
                    break
        # ----------------------------------------------
        
        # Determine if user is a tenant (active or pending)
        is_tenant = user.get("user_category") == "Tenant"
        is_active_tenant = is_tenant and user.get("tenant_status") == "active"
        
        # Tenants should NOT see available properties
        # Regular users and pending tenants can see available properties
        show_available_properties = not is_tenant  # Hide for all tenants (active or pending)
        
        # Regular users (User category) should see available properties
        if user_category == "User":
            show_available_properties = True
        
        dashboard_template = "dashboard.html"
        context.update({
            "properties": tenant_properties,
            "is_pending_tenant": is_pending_tenant,
            "all_properties": available_properties[:10] if show_available_properties else [],
            "assigned_property_name": assigned_property_name,
            "show_available_properties": show_available_properties,  # Flag for template
            "is_tenant": is_tenant,
            "is_active_tenant": is_active_tenant,
            "can_assign_tenant": False  # Regular users can't assign tenants
        })
    
    return templates.TemplateResponse(dashboard_template, context)

@app.get("/api/live/stream")
async def live_stream(request: Request):
    """Server-Sent Events: new notifications for the signed-in user, as they happen."""
    from security import security
    from fastapi.responses import StreamingResponse
    import live
    token = request.cookies.get("session_token")
    user = security.get_current_user(token) if token else None
    if not user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    return StreamingResponse(
        live.stream(request, user.get("user_id")),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",      # don't let proxies hold events back
            "Content-Encoding": "identity",  # keeps GZipMiddleware from buffering the stream
            "Connection": "keep-alive",
        },
    )


@app.get("/buildings-properties", response_class=HTMLResponse)
async def buildings_properties_page(request: Request):
    """Buildings & Properties: edit or delete what you created, or what people
    below you created (opened from the Coy Info menu)."""
    token = request.cookies.get("session_token")
    if not token:
        return RedirectResponse(url="/login", status_code=303)
    from security import security
    user_data = security.get_current_user(token)
    if not user_data:
        return RedirectResponse(url="/login", status_code=303)
    user = next((u for u in db.get_collection("users") if u.get("user_id") == user_data.get("user_id")), None)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    if user.get("user_category") not in ("Super Administrator", "Administrator", "Sub-Administrator", "Agent"):
        return RedirectResponse(url="/dashboard", status_code=303)
    return templates.TemplateResponse("manage_items.html", {
        "request": request,
        "user": user,
        "session_token": token,
    })


@app.get("/complaints", response_class=HTMLResponse)
async def complaints_page(request: Request):
    """Complaints management page for tenants and admins"""
    token = request.cookies.get("session_token")
    if not token:
        return RedirectResponse(url="/login", status_code=303)
    
    from security import security
    user_data = security.get_current_user(token)
    if not user_data:
        return RedirectResponse(url="/login", status_code=303)
    
    # Get full user data
    users = db.get_collection("users")
    user = None
    for u in users:
        if u.get("user_id") == user_data.get("user_id"):
            user = u
            break
    
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    
    return templates.TemplateResponse("complaints.html", {
        "request": request,
        "user": user,
        "session_token": token
    })

@app.get("/logout")
async def logout():
    """Logout and redirect to home"""
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie("session_token", path="/")
    return response

# Health check endpoint
@app.get("/health")
async def health_check():
    """Health check endpoint"""
    try:
        db.get_data()
        state = db.status()
        return {"status": "healthy", "unsaved_changes": state["unsaved_changes"]}
    except Exception:
        # No record counts or error text on a public endpoint
        return JSONResponse(status_code=503, content={"status": "unhealthy"})

# Run the app
# if __name__ == "__main__":
#     import uvicorn
#     port = int(os.environ.get("PORT", 8000))
#     host = os.environ.get("HOST", "0.0.0.0")
#     logger.info(f"Starting Xtopus server at http://{host}:{port}")
#     uvicorn.run(app, host=host, port=port)
    
if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    
    # For production, use these settings
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        # One worker: every write replaces the whole data document, so two
        # processes writing at once can overwrite each other's changes.
        workers=1,
        log_level="info"
    )