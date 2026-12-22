"""Shared ownership rules: who may act on which property."""
from typing import Optional

ADMIN_ROLES = ["Super Administrator", "Administrator"]

# Account type chosen at sign-up.
#   normal - someone looking for a home. They can become a Tenant (through the
#            tenant assignment steps) but cannot request a staff role or pay
#            for a plan.
#   others - landlords, managers and staff: may request a role and pay for a plan.
# Accounts created before this setting existed count as "others".
ACCOUNT_TYPES = {"normal": "Normal User", "others": "Others"}
NORMAL_ACCOUNT_MESSAGE = ("Normal User accounts can rent a home but can't request a staff role or a paid plan. "
                          "Contact the Super Administrator if you signed up with the wrong account type.")


def is_normal_account(user: Optional[dict]) -> bool:
    return (user or {}).get("account_type") == "normal"


def parse_account_type(value) -> Optional[str]:
    """'normal' / 'others' from a form value (also accepts the labels)."""
    v = (value or "").strip().lower()
    if v in ("", "normal", "normal user", "normal_user"):
        return "normal"
    if v in ("others", "other"):
        return "others"
    return None


def find_property(properties: list, property_id: str) -> Optional[dict]:
    for p in properties:
        if property_id and (p.get("_id") == property_id or p.get("id") == property_id):
            return p
    return None


STAFF_ROLES = ("Sub-Administrator", "Agent")


def team_owner_id(user_id: Optional[str], users: list) -> Optional[str]:
    """The landlord (Administrator, or Super Administrator) whose team a user
    belongs to: themselves for an Administrator, their creator for staff."""
    seen = set()
    while user_id and user_id not in seen:
        seen.add(user_id)
        u = next((x for x in users if x.get("user_id") == user_id), None)
        if not u:
            return user_id
        if u.get("user_category") in ("Administrator", "Super Administrator"):
            return user_id
        if u.get("user_category") not in STAFF_ROLES or not u.get("created_by"):
            return user_id
        user_id = u.get("created_by")
    return user_id


def has_create_permission(user: dict, what: str) -> bool:
    """what: 'buildings' or 'properties'. Administrators always; Sub-Administrators
    and Agents when their account was given that permission."""
    category = (user or {}).get("user_category")
    if category in ("Super Administrator", "Administrator"):
        return True
    if category in STAFF_ROLES:
        return bool(((user or {}).get("permissions") or {}).get(f"can_create_{what}"))
    return False


def superiors_of(user_id: Optional[str], users: list) -> list:
    """The chain of accounts above a user: who created them, who created that
    account, and so on (stops at the top or on a loop)."""
    chain, seen = [], set()
    u = next((x for x in users if x.get("user_id") == user_id), None)
    while u and u.get("created_by") and u.get("created_by") not in seen:
        seen.add(u["created_by"])
        chain.append(u["created_by"])
        u = next((x for x in users if x.get("user_id") == u["created_by"]), None)
    return chain


def can_modify_item(actor: dict, item: dict, users: list) -> bool:
    """Edit / delete a building or property: its creator, any account above
    the creator (their Sub-Administrator, their Administrator), or the Super
    Administrator."""
    if not actor or not item:
        return False
    if actor.get("user_category") == "Super Administrator":
        return True
    creator = item.get("created_by")
    if not creator:
        return False
    if creator == actor.get("user_id"):
        return True
    return actor.get("user_id") in superiors_of(creator, users)


PERMISSION_KEYS = ("can_create_buildings", "can_create_properties", "can_create_agents", "can_manage_tenants")
PERMISSION_LABELS = {
    "can_create_buildings": "create buildings",
    "can_create_properties": "create properties",
    "can_create_agents": "create agents",
    "can_manage_tenants": "manage tenants",
}


def holds_permission(user: dict, key: str) -> bool:
    if (user or {}).get("user_category") in ("Super Administrator", "Administrator"):
        return True
    default = key == "can_manage_tenants"
    return bool(((user or {}).get("permissions") or {}).get(key, default))


def can_edit_permissions(actor: dict, target: dict, users: list) -> bool:
    """Staff permissions can be changed by the account that created the staff
    member, by the landlord whose team they belong to, and by the Super Admin."""
    if not actor or not target or target.get("user_category") not in STAFF_ROLES:
        return False
    if actor.get("user_id") == target.get("user_id"):
        return False
    if actor.get("user_category") == "Super Administrator":
        return True
    if target.get("created_by") == actor.get("user_id"):
        return True
    return (actor.get("user_category") == "Administrator"
            and team_owner_id(target.get("user_id"), users) == actor.get("user_id"))


def house_owner_id(user: dict, users: list) -> Optional[str]:
    """For an Administrator who works under the Super Administrator (the
    default when the Super Admin approves or creates one): that Super Admin's
    user_id. Such Administrators also run the Super Admin's own buildings,
    properties and tenants. Independent Administrators (independent=True)
    run only their own team, so this returns None for them."""
    if not user or user.get("user_category") != "Administrator" or user.get("independent"):
        return None
    parent = next((u for u in users if u.get("user_id") == user.get("created_by")), None)
    if parent and parent.get("user_category") == "Super Administrator":
        return parent.get("user_id")
    if not parent:
        # Older accounts with no (or an unknown) creator: under the Super Admin,
        # which is the default
        sa = next((u for u in users if u.get("user_category") == "Super Administrator"), None)
        return sa.get("user_id") if sa else None
    return None


def landlord_ids(user: dict, users: list) -> set:
    """The landlords (team owners) whose portfolio this user works on: their
    own team, plus the Super Admin's for an Administrator under the Super Admin."""
    ids = {team_owner_id(user.get("user_id"), users)}
    house = house_owner_id(user, users)
    if house:
        ids.add(house)
    return ids


def can_use_building(user: dict, building: dict, users: list) -> bool:
    """May this user add properties to the building? Super Admin: any. Others:
    buildings belonging to their own landlord's team."""
    if not user or not building:
        return False
    if user.get("user_category") == "Super Administrator":
        return True
    creator = building.get("created_by")
    if not creator:   # older buildings with no creator are the Super Admin's
        return bool(house_owner_id(user, users))
    return team_owner_id(creator, users) in landlord_ids(user, users)


def can_manage_property(current_user: dict, property_item: dict, users: list) -> bool:
    """Super Admin: any property. Administrator: properties they created, or
    created by anyone below them (their Sub-Admins, and those Sub-Admins'
    Agents)."""
    if not property_item or not current_user:
        return False
    category = current_user.get("user_category")
    if category == "Super Administrator":
        return True
    if category != "Administrator":
        return False
    uid = current_user.get("user_id")
    creator = property_item.get("created_by")
    if creator == uid or uid in superiors_of(creator, users):
        return True
    # An Administrator under the Super Admin also manages the Super Admin's
    # own properties (created by the Super Admin or the Super Admin's staff,
    # and older properties with no recorded creator)
    house = house_owner_id(current_user, users)
    return bool(house) and (not creator or team_owner_id(creator, users) == house)


def is_property_staff(current_user: dict, property_item: dict, users: list) -> bool:
    """Anyone on the property's management chain: its creator, the creator's
    parent, a managing Administrator, or the Super Administrator."""
    if not property_item or not current_user:
        return False
    uid = current_user.get("user_id")
    creator = property_item.get("created_by")
    if uid == creator or can_manage_property(current_user, property_item, users):
        return True
    return uid in superiors_of(creator, users)


def managed_property_ids(current_user: dict, data: dict):
    """Property IDs this user manages, or None for the Super Administrator (all)."""
    if current_user.get("user_category") == "Super Administrator":
        return None
    users = data.get("users", [])
    ids = set()
    for p in data.get("properties", []):
        if can_manage_property(current_user, p, users):
            ids.update(x for x in (p.get("_id"), p.get("id")) if x)
    return ids


REPORT_CATEGORIES = ("Super Administrator", "Administrator", "Sub-Administrator", "Agent")


def report_staff_ids(current_user: dict, users: list) -> Optional[set]:
    """The user and everyone below them (None for the Super Administrator: all)."""
    if current_user.get("user_category") == "Super Administrator":
        return None
    uid = current_user.get("user_id")
    return {uid} | {u.get("user_id") for u in users if uid in superiors_of(u.get("user_id"), users)}


def report_property_ids(current_user: dict, data: dict) -> Optional[set]:
    """Properties a user's reports cover, or None for the Super Administrator
    (all). Administrators: properties they manage. Sub-Administrators and
    Agents: properties they created, or created by someone below them."""
    category = current_user.get("user_category")
    if category == "Super Administrator":
        return None
    if category == "Administrator":
        return managed_property_ids(current_user, data)
    staff = report_staff_ids(current_user, data.get("users", []))
    ids = set()
    for p in data.get("properties", []):
        if p.get("created_by") in staff:
            ids.update(x for x in (p.get("_id"), p.get("id")) if x)
    return ids


def users_in_scope(current_user: dict, data: dict) -> Optional[set]:
    """The accounts an Administrator may see in Manage Users (None for the
    Super Administrator: everyone). An Administrator under the Super Admin
    sees the Super Admin's organisation (see organisation_users). An
    independent Administrator sees:
      - themselves and their own team (staff they created, and those staff's staff)
      - tenants of properties they manage (for an Administrator under the
        Super Admin, that includes the Super Admin's properties), or that
        they or their team assigned
      - people with an assignment request or a property request on those properties
    Other landlords' tenants and teams, and unrelated sign-ups, are left out."""
    if current_user.get("user_category") == "Super Administrator":
        return None
    users = data.get("users", [])
    if house_owner_id(current_user, users):
        return organisation_users(current_user, data)
    ids = set(report_staff_ids(current_user, users) or {current_user.get("user_id")})
    properties = report_property_ids(current_user, data) or set()
    for u in users:
        if u.get("user_category") == "Tenant" and (
                u.get("assigned_property_id") in properties or u.get("tenant_assigned_by") in ids):
            ids.add(u.get("user_id"))
    for r in data.get("tenant_requests", []):
        if r.get("property_id") in properties and r.get("status") == "pending":
            ids.add(r.get("user_id"))
    for r in data.get("property_requests", []):
        if r.get("property_id") in properties and r.get("status", "pending") == "pending":
            ids.add(r.get("user_id"))
    ids.discard(None)
    return ids


def independent_landlord_users(data: dict) -> set:
    """Accounts that belong to independent landlords: the independent
    Administrators, their staff, and their tenants."""
    users = data.get("users", [])
    owned = set()
    for admin in users:
        if admin.get("user_category") == "Administrator" and admin.get("independent"):
            staff = report_staff_ids(admin, users) or set()
            owned |= staff
            props = managed_property_ids(admin, data) or set()
            for u in users:
                if u.get("user_category") == "Tenant" and (
                        u.get("assigned_property_id") in props or u.get("tenant_assigned_by") in staff):
                    owned.add(u.get("user_id"))
    owned.discard(None)
    return owned


def organisation_users(current_user: dict, data: dict) -> set:
    """What an Administrator under the Super Admin sees in Manage Users: the
    Super Admin's whole organisation (its tenants, sign-ups, other
    Administrators and staff), except the Super Admin account itself and
    everything belonging to independent landlords."""
    users = data.get("users", [])
    hidden = independent_landlord_users(data)
    hidden.discard(current_user.get("user_id"))
    return {u.get("user_id") for u in users
            if u.get("user_id") and u.get("user_category") != "Super Administrator"
            and u.get("user_id") not in hidden}


STAFF_AND_ADMIN = ("Super Administrator", "Administrator", "Sub-Administrator", "Agent")


def can_manage_account(actor: dict, target: dict, users: list) -> bool:
    """May the actor activate, deactivate or delete the target account? The
    Super Admin: anyone but a Super Admin. Others: accounts in their own team
    (created by them, or by someone below them)."""
    if not actor or not target:
        return False
    if target.get("user_category") == "Super Administrator":
        return False
    if actor.get("user_category") == "Super Administrator":
        return True
    return actor.get("user_id") in superiors_of(target.get("user_id"), users)


def is_protected_account(actor: dict, target: dict, users: list) -> bool:
    """Shown as "Protected" in Manage Users: the Super Admin, other
    Administrators, and Sub-Administrators and Agents belonging to another
    Administrator's team. (Your own account and team are not protected.)"""
    if not target or target.get("user_id") == (actor or {}).get("user_id"):
        return False
    if target.get("user_category") not in STAFF_AND_ADMIN:
        return False
    return not can_manage_account(actor, target, users)


def admin_portfolio(user: dict, data: dict):
    """The buildings and properties on an administrator's dashboard, and the
    active tenants of those properties. The Super Admin: everything. An
    Administrator: their team's buildings (plus the Super Admin's own, and
    older ones with no creator, for an Administrator under the Super Admin)
    and the properties in them. Returns (buildings, properties, active_tenants)."""
    buildings = data.get("buildings", [])
    properties = data.get("properties", [])
    users = data.get("users", [])
    if user.get("user_category") != "Super Administrator":
        portfolio = landlord_ids(user, users)
        under_super_admin = bool(house_owner_id(user, users))
        buildings = [b for b in buildings
                     if team_owner_id(b.get("created_by"), users) in portfolio
                     or (under_super_admin and not b.get("created_by"))]
        building_ids = {b.get("_id") for b in buildings}
        properties = [p for p in properties if p.get("building_id") in building_ids]
    property_ids = {x for p in properties for x in (p.get("_id"), p.get("id")) if x}
    active = [u for u in users if u.get("user_category") == "Tenant" and u.get("tenant_status") == "active"
              and (user.get("user_category") == "Super Administrator" or u.get("assigned_property_id") in property_ids)]
    return buildings, properties, active
