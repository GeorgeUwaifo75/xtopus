"""Shared ownership rules: who may act on which property."""
from typing import Optional

ADMIN_ROLES = ["Super Administrator", "Administrator"]


def find_property(properties: list, property_id: str) -> Optional[dict]:
    for p in properties:
        if property_id and (p.get("_id") == property_id or p.get("id") == property_id):
            return p
    return None


def can_manage_property(current_user: dict, property_item: dict, users: list) -> bool:
    """Super Admin: any property. Administrator: properties they created, or
    created by an Agent / Sub-Admin they created."""
    if not property_item or not current_user:
        return False
    category = current_user.get("user_category")
    if category == "Super Administrator":
        return True
    if category != "Administrator":
        return False
    uid = current_user.get("user_id")
    creator = property_item.get("created_by")
    if creator == uid:
        return True
    creator_user = next((u for u in users if u.get("user_id") == creator), None)
    return bool(creator_user and creator_user.get("created_by") == uid)


def is_property_staff(current_user: dict, property_item: dict, users: list) -> bool:
    """Anyone on the property's management chain: its creator, the creator's
    parent, a managing Administrator, or the Super Administrator."""
    if not property_item or not current_user:
        return False
    uid = current_user.get("user_id")
    creator = property_item.get("created_by")
    if uid == creator or can_manage_property(current_user, property_item, users):
        return True
    creator_user = next((u for u in users if u.get("user_id") == creator), None)
    return bool(creator_user and creator_user.get("created_by") == uid)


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
