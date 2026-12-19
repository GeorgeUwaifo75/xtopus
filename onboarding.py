"""
Getting-started guide shown to people the first time they sign in.

Each kind of account gets its own short checklist of next steps. Steps tick
themselves off from what the person has actually done (a building added, an
agreement signed); the rest can be ticked by hand. The guide stays until the
person dismisses it, and can be reopened from the Help link.

State lives on the user record:
    "onboarding": {"status": "active" | "dismissed",
                   "ticked": [step keys], "started_at": iso}
"""
import logging
from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from database import db
from security import security
from access import (has_create_permission, holds_permission, is_normal_account,
                    report_property_ids, report_staff_ids)

logger = logging.getLogger(__name__)
router = APIRouter()


def start_for_first_sign_in(user: dict) -> dict:
    """Fields to save on sign-in: starts the guide for someone who has never
    signed in before (accounts that existed earlier are left alone)."""
    if user.get("last_login") or user.get("onboarding"):
        return {}
    return {"onboarding": {"status": "active", "ticked": [], "started_at": datetime.now().isoformat()}}


def _step(key, title, text, label, kind, target, done=False, optional=False, tab=None):
    return {"key": key, "title": title, "text": text, "label": label,
            "action": {"kind": kind, "target": target, **({"tab": tab} if tab else {})},
            "done": bool(done), "optional": optional}


def steps_for(user: dict, data: dict) -> list:
    category = user.get("user_category", "User")
    uid = user.get("user_id")
    users = data.get("users", [])
    buildings = data.get("buildings", [])
    properties = data.get("properties", [])
    agreements = data.get("agreements", [])
    steps = []

    if category == "Super Administrator":
        steps += [
            _step("sa_admin", "Create an Administrator account",
                  "Landlords and property companies run their own teams under an Administrator account.",
                  "Create account", "module", "userRolesModule",
                  done=any(u.get("user_category") == "Administrator" for u in users)),
            _step("sa_requests", "Review requests",
                  "People who signed up as staff or landlords ask for their role here.",
                  "Open requests", "section", "roleRequests"),
            _step("sa_items", "Look over buildings and properties",
                  "Every building and property on Xtopus, with search and filters.",
                  "Open the list", "link", "/buildings-properties"),
            _step("sa_reports", "Explore the Reports menu",
                  "Tenants, rents, complaints, expenses and profit and loss, across all teams.",
                  "Open Reports", "menu", "reportsDropdown"),
        ]

    elif category == "Administrator":
        staff = report_staff_ids(user, users) or set()
        scope = report_property_ids(user, data) or set()
        has_building = any(b.get("created_by") in staff for b in buildings)
        has_property = any(p.get("created_by") in staff for p in properties)
        steps += [
            _step("adm_building", "Add your first building",
                  "Start with the building: its address, state and how many units it has.",
                  "Add building", "module", "buildingPropertyModule", done=has_building, tab="tabBuilding"),
            _step("adm_property", "Add a property in it",
                  "Each flat, shop or unit you rent out, with its yearly rent and photos.",
                  "Add property", "module", "buildingPropertyModule", done=has_property, tab="tabProperty"),
            _step("adm_tenant", "Assign a tenant",
                  "Pick someone who has signed up and give them the property, with the rental dates.",
                  "Assign a tenant", "section", "assignTenant",
                  done=any(u.get("user_category") == "Tenant" and u.get("assigned_property_id") in scope for u in users)),
            _step("adm_agreement", "Set up the tenancy agreement",
                  "The tenant signs it online, then pays the rent to activate the tenancy.",
                  "Agreements", "module", "agreementsModule",
                  done=any(a.get("property_id") in scope for a in agreements)),
            _step("adm_staff", "Add your team",
                  "Sub-Administrators and Agents can add properties and look after tenants for you.",
                  "Add staff", "module", "userRolesModule", done=len(staff) > 1, optional=True),
        ]

    elif category in ("Sub-Administrator", "Agent"):
        mine = report_staff_ids(user, users) or {uid}
        if has_create_permission(user, "buildings"):
            steps.append(_step("st_building", "Add a building",
                               "You can add buildings for your team.",
                               "Add building", "section", "buildingPropertyModule",
                               done=any(b.get("created_by") in mine for b in buildings), tab="tabBuilding"))
        if has_create_permission(user, "properties"):
            steps.append(_step("st_property", "Add a property",
                               "List a flat, shop or unit in one of your team's buildings.",
                               "Add property", "section", "buildingPropertyModule",
                               done=any(p.get("created_by") in mine for p in properties), tab="tabProperty"))
        if category == "Sub-Administrator" and holds_permission(user, "can_create_agents"):
            steps.append(_step("st_agent", "Create an agent",
                               "Agents help you show properties and look after tenants.",
                               "Create agent", "section", "staffCreateAgent",
                               done=len(mine) > 1, optional=True))
        steps += [
            _step("st_assign", "Request a tenant assignment",
                  "Suggest someone for a property; your Administrator approves it.",
                  "Request assignment", "section", "requestAssignment",
                  done=any(r.get("requested_by") == uid for r in data.get("tenant_requests", []))),
            _step("st_requests", "Answer property requests",
                  "People interested in your properties show up here.",
                  "Open requests", "section", "propertyRequests"),
            _step("st_reports", "Check your reports",
                  "Tenants, rents and complaints for the properties you look after.",
                  "Open Reports", "menu", "reportsDropdown"),
        ]

    elif category == "Tenant":
        signed = any(a.get("tenant_id") == uid and a.get("signed") for a in agreements)
        paid = user.get("payment_status") == "paid" or user.get("tenant_status") == "active"
        steps += [
            _step("tn_sign", "Sign your tenancy agreement",
                  "Read it through and sign online once your landlord has prepared it.",
                  "Open agreement", "section", "agreementCard", done=signed),
            _step("tn_pay", "Pay your rent",
                  "Pay with Paystack, or report a bank transfer for your landlord to confirm.",
                  "Pay rent", "section", "agreementCard", done=paid),
            _step("tn_complaints", "Know where to report a problem",
                  "Once your tenancy is active, report repairs and issues from Coy Info → Make Complaint.",
                  "Complaints", "link", "/complaints"),
        ]

    else:  # User
        requested = any(r.get("user_id") == uid for r in data.get("property_requests", []))
        steps += [
            _step("us_browse", "Browse available properties",
                  "Look through the flats and units that are free to rent.",
                  "Browse", "section", "propertiesContainer", done=requested),
            _step("us_request", "Request a property you like",
                  "Open a property and choose Request; its landlord or agent gets back to you.",
                  "Find a property", "section", "propertiesContainer", done=requested),
        ]
        if not is_normal_account(user):
            steps.append(_step("us_role", "Ask for your staff or landlord role",
                               "You signed up as staff or a landlord: send a request and it will be reviewed.",
                               "Request role", "section", "roleUpgradeCard",
                               done=bool(user.get("role_upgrade_request"))))
        steps.append(_step("us_notify", "Keep an eye on notifications",
                           "The bell at the top tells you when someone replies or something needs you.",
                           "Got it", "tick", ""))
    return steps


def guide_for(user: dict, data: dict) -> dict:
    state = user.get("onboarding") or {}
    ticked = set(state.get("ticked") or [])
    steps = steps_for(user, data)
    for s in steps:
        if s["key"] in ticked:
            s["done"] = True
    required = [s for s in steps if not s["optional"]]
    return {
        "show": state.get("status") == "active",
        "steps": steps,
        "done": sum(1 for s in steps if s["done"]),
        "total": len(steps),
        "all_done": all(s["done"] for s in required),
    }


def _save_state(user: dict, state: dict):
    db.update_collection_item("users", user.get("_id") or user.get("id"), {"onboarding": state})


def _me(request: Request):
    token = request.cookies.get("session_token")
    current = security.get_current_user(token) if token else None
    if not current:
        return None
    return next((u for u in db.get_collection("users") if u.get("user_id") == current.get("user_id")), None)


@router.get("")
async def get_guide(request: Request):
    user = _me(request)
    if not user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    try:
        return JSONResponse({"success": True, **guide_for(user, db.get_data())})
    except Exception as e:
        logger.error(f"Onboarding guide failed: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Could not load the guide"})


@router.post("/dismiss")
async def dismiss_guide(request: Request):
    user = _me(request)
    if not user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    state = dict(user.get("onboarding") or {})
    state.update(status="dismissed", dismissed_at=datetime.now().isoformat())
    _save_state(user, state)
    return JSONResponse({"success": True})


@router.post("/reopen")
async def reopen_guide(request: Request):
    user = _me(request)
    if not user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    state = dict(user.get("onboarding") or {})
    state.setdefault("ticked", [])
    state.setdefault("started_at", datetime.now().isoformat())
    state["status"] = "active"
    _save_state(user, state)
    user["onboarding"] = state
    return JSONResponse({"success": True, **guide_for(user, db.get_data())})


@router.post("/tick")
async def tick_step(request: Request):
    user = _me(request)
    if not user:
        return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})
    body = await request.json()
    key = str(body.get("key") or "")
    valid = {s["key"] for s in steps_for(user, db.get_data())}
    if key not in valid:
        return JSONResponse(status_code=400, content={"success": False, "detail": "Unknown step"})
    state = dict(user.get("onboarding") or {"status": "active"})
    ticked = set(state.get("ticked") or [])
    if body.get("done", True):
        ticked.add(key)
    else:
        ticked.discard(key)
    state["ticked"] = sorted(ticked)
    _save_state(user, state)
    user["onboarding"] = state
    return JSONResponse({"success": True, **guide_for(user, db.get_data())})
