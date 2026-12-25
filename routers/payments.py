# routers/payments.py
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from typing import Optional
from datetime import datetime, timedelta
import logging
import uuid
import os
import requests
import json
import hmac
import hashlib
from urllib.parse import quote, urlparse

router = APIRouter()
logger = logging.getLogger(__name__)

from access import is_normal_account, NORMAL_ACCOUNT_MESSAGE
from database import db, new_id
from security import security
from notify import send_emailjs_notification, create_notification

# ============================================
# ENVIRONMENT VARIABLES (Read from .env or Render environment)
# ============================================
# Paystack Configuration - Read from environment variables
PAYSTACK_SECRET_KEY = os.getenv('PAYSTACK_SECRET_KEY')
PAYSTACK_PUBLIC_KEY = os.getenv('PAYSTACK_PUBLIC_KEY')
PAYSTACK_API_URL = 'https://api.paystack.co'


# Log configuration status
logger.info(f"Paystack Public Key configured: {bool(PAYSTACK_PUBLIC_KEY)}")
logger.info(f"Paystack Secret Key configured: {bool(PAYSTACK_SECRET_KEY)}")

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

def verify_paystack_webhook_signature(body: bytes, signature: str) -> bool:
    """Verify the Paystack webhook signature. Fails closed: without a secret
    key or a signature, the webhook is rejected (it used to be accepted)."""
    if not PAYSTACK_SECRET_KEY or not signature:
        return False
    try:
        computed_signature = hmac.new(
            PAYSTACK_SECRET_KEY.encode('utf-8'), body, hashlib.sha512
        ).hexdigest()
        return hmac.compare_digest(computed_signature, signature)
    except Exception as e:
        logger.error(f"Error verifying webhook signature: {e}")
        return False


# Server-side prices. The amount sent by the browser is ignored.
PLAN_PRICES = {"monthly": 15000, "annual": 162000}
UPGRADE_CATEGORIES = ["Super Administrator", "Administrator", "Sub-Administrator", "User"]  # "User": only "Others" accounts


def find_user(users: list, user_id: str) -> Optional[dict]:
    for u in users:
        if u.get("user_id") == user_id:
            return u
    return None


def tenant_agreement_signed(data: dict, user_id: str, property_id: Optional[str]) -> bool:
    """True if the tenant has a signed agreement for this property (any of
    their agreements, not just the first one found)."""
    for a in data.get("agreements", []):
        if a.get("tenant_id") != user_id or not a.get("signed"):
            continue
        if not property_id or a.get("property_id") == property_id:
            return True
    return False


def paystack_verify(reference: str) -> dict:
    """Ask Paystack for the transaction. Returns its 'data' object, or raises
    ValueError with a user-safe message."""
    if not PAYSTACK_SECRET_KEY:
        raise ValueError("Payment service is not configured")
    response = requests.get(
        f"{PAYSTACK_API_URL}/transaction/verify/{quote(reference, safe='')}",
        headers={"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}"},
        timeout=30,
    )
    if response.status_code != 200:
        raise ValueError("Could not verify the payment with Paystack")
    result = response.json()
    if not result.get("status") or not isinstance(result.get("data"), dict):
        raise ValueError("Payment verification failed")
    return result["data"]


async def finalize_transaction(reference: str) -> dict:
    """Single place where a Paystack payment is accepted.

    Checks, against Paystack itself, that the transaction succeeded, is in
    NGN, and paid at least the amount *we* set when it was initialised for
    *this* reference; then applies it exactly once. The user, payment type,
    plan and property all come from our stored transaction - never from the
    browser or the webhook's metadata.

    Returns {"status": "success" | "already_processed"} or raises ValueError.
    """
    transaction = None
    for t in db.get_collection("transactions"):
        if t.get("reference") == reference:
            transaction = t
            break
    if not transaction:
        raise ValueError("Transaction not found")
    if transaction.get("status") == "success":
        return {"status": "already_processed", "transaction": transaction}

    paid = paystack_verify(reference)
    if paid.get("status") != "success":
        raise ValueError(f"Payment status: {paid.get('status', 'unknown')}")
    if paid.get("reference") != reference:
        raise ValueError("Payment reference mismatch")
    if (paid.get("currency") or "NGN").upper() != "NGN":
        raise ValueError("Unexpected payment currency")
    expected_kobo = int(round(float(transaction.get("amount", 0)) * 100))
    paid_kobo = int(paid.get("amount") or 0)
    if expected_kobo <= 0 or paid_kobo < expected_kobo:
        logger.warning(f"Underpayment on {reference}: paid {paid_kobo} kobo, expected {expected_kobo}")
        raise ValueError("Amount paid does not match the amount due")

    # Re-read and mark as processed before applying, so a webhook and a
    # verify call arriving together don't both apply it.
    data = db.get_data()
    for t in data.get("transactions", []):
        if t.get("reference") == reference:
            if t.get("status") == "success":
                return {"status": "already_processed", "transaction": t}
            t["status"] = "success"
            t["payment_data"] = {
                "id": paid.get("id"), "amount": paid_kobo, "currency": paid.get("currency"),
                "channel": paid.get("channel"), "paid_at": paid.get("paid_at"),
            }
            t["updated_at"] = datetime.now().isoformat()
            transaction = t
            break
    if not db.update_data(data):
        raise ValueError("Could not record the payment. Please contact support with your reference.")

    amount = paid_kobo / 100
    metadata = transaction.get("metadata", {})
    if transaction.get("payment_type") == "plan_upgrade":
        await process_plan_upgrade(transaction.get("user_id"), reference, amount,
                                   transaction.get("payment_plan", "monthly"))
    elif transaction.get("payment_type") == "rent":
        await process_rent_payment(transaction.get("user_id"), reference, amount, metadata)
    return {"status": "success", "transaction": transaction}


def _absolute_callback(request: Request, callback_url: Optional[str]) -> Optional[str]:
    """Only allow redirects back to this site (no open redirect via Paystack)."""
    if not callback_url:
        return None
    base = str(request.base_url).rstrip("/")
    parsed = urlparse(callback_url)
    if parsed.scheme or parsed.netloc:
        if f"{parsed.scheme}://{parsed.netloc}" != base:
            return f"{base}/dashboard"
        return callback_url
    if callback_url.startswith("/"):
        return base + callback_url
    return f"{base}/dashboard"


# ============================================
# PAYMENT ENDPOINTS
# ============================================

# ============================================
# INITIALIZE PAYMENT (Paystack)
# ============================================
@router.post("/initialize_payment")
async def initialize_payment(request: Request):
    """
    Initialize a Paystack payment for the signed-in user.
    - 'plan_upgrade': amount comes from PLAN_PRICES
    - 'rent': amount and property come from the tenant's approved tenancy
    Any amount / user_id / property_id / email in the request body is ignored.
    """
    try:
        if not PAYSTACK_SECRET_KEY or not PAYSTACK_PUBLIC_KEY:
            logger.error("Paystack credentials not configured")
            return JSONResponse(status_code=503, content={"success": False, "detail": "Payment service is not configured. Please contact support."})

        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})

        body = await request.json()
        payment_type = body.get("payment_type")
        payment_plan = body.get("payment_plan", "monthly")
        user_id = current_user.get("user_id")
        email = current_user.get("email")
        metadata = {"payment_type": payment_type, "user_id": user_id, "customer_email": email}

        if payment_type == "plan_upgrade":
            if is_normal_account(current_user):
                return JSONResponse(status_code=403, content={"success": False, "detail": NORMAL_ACCOUNT_MESSAGE})
            if current_user.get("user_category") not in UPGRADE_CATEGORIES:
                return JSONResponse(status_code=403, content={"success": False, "detail": "Plan upgrades are only available for Administrators and Sub-Administrators."})
            if payment_plan not in PLAN_PRICES:
                return JSONResponse(status_code=400, content={"success": False, "detail": "Invalid payment plan"})
            if current_user.get("payment_status") == "paid":
                return JSONResponse(status_code=400, content={"success": False, "detail": "You are already on a paid plan"})
            amount = float(PLAN_PRICES[payment_plan])
            metadata["payment_plan"] = payment_plan

        elif payment_type == "rent":
            if current_user.get("user_category") != "Tenant" or current_user.get("tenant_status") != "pending_payment":
                return JSONResponse(status_code=400, content={"success": False, "detail": "There is no rent payment due on your account"})
            amount = float(current_user.get("rent_amount") or 0)
            property_id = current_user.get("assigned_property_id")
            if amount <= 0 or not property_id:
                return JSONResponse(status_code=400, content={"success": False, "detail": "Your rent amount has not been set. Please contact your administrator."})
            metadata["property_id"] = property_id
            payment_plan = None

        else:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Invalid payment_type. Must be 'plan_upgrade' or 'rent'"})

        if not email:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Your account has no email address"})

        reference = f"XTOPUS-{payment_type.upper()}-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:12]}"
        paystack_data = {
            "email": email,
            "amount": int(round(amount * 100)),  # kobo
            "currency": "NGN",
            "reference": reference,
            "metadata": metadata,
            "channels": ["card", "bank_transfer", "ussd", "qr", "mobile_money", "bank"],
        }
        callback = _absolute_callback(request, body.get("callback_url"))
        if callback:
            paystack_data["callback_url"] = callback

        logger.info(f"Initializing {payment_type} payment: {reference} - NGN {amount}")
        response = requests.post(
            f"{PAYSTACK_API_URL}/transaction/initialize",
            json=paystack_data,
            headers={"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}", "Content-Type": "application/json"},
            timeout=30,
        )

        if response.status_code != 200:
            logger.error(f"Paystack API error: HTTP {response.status_code}")
            return JSONResponse(status_code=502, content={"success": False, "detail": "Payment initialization failed. Please try again."})
        result = response.json()
        if not result.get("status"):
            return JSONResponse(status_code=400, content={"success": False, "detail": f"Paystack error: {result.get('message')}"})

        transaction = {
            "_id": new_id("txn"),
            "reference": reference,
            "user_id": user_id,
            "amount": amount,
            "payment_type": payment_type,
            "payment_plan": payment_plan,
            "status": "pending",
            "metadata": metadata,
            "authorization_url": result["data"]["authorization_url"],
            "access_code": result["data"]["access_code"],
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }
        if not db.add_to_collection("transactions", transaction):
            return JSONResponse(status_code=500, content={"success": False, "detail": "Could not record the payment. Please try again."})

        return JSONResponse({
            "success": True,
            "message": "Payment initialized successfully",
            "data": {
                "authorization_url": result["data"]["authorization_url"],
                "reference": reference,
                "access_code": result["data"]["access_code"],
                "amount": amount,
                "email": email,
            },
        })

    except Exception as e:
        logger.error(f"Error initializing payment: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Payment initialization failed. Please try again."})


# ============================================
# PAYSTACK WEBHOOK
# ============================================
@router.post("/webhook")
async def paystack_webhook(request: Request):
    """Paystack webhook. Signature is mandatory; the payment itself is then
    re-checked with Paystack's API before anything is applied."""
    try:
        body = await request.body()
        signature = request.headers.get("x-paystack-signature")
        if not verify_paystack_webhook_signature(body, signature):
            logger.warning("Rejected webhook with missing/invalid signature")
            return JSONResponse(status_code=401, content={"success": False, "detail": "Invalid signature"})

        try:
            event = json.loads(body)
        except json.JSONDecodeError:
            return JSONResponse(status_code=400, content={"success": False, "detail": "Invalid JSON"})

        if event.get("event") == "charge.success":
            reference = (event.get("data") or {}).get("reference")
            if reference:
                try:
                    outcome = await finalize_transaction(reference)
                    logger.info(f"Webhook {reference}: {outcome['status']}")
                except ValueError as e:
                    # Acknowledge so Paystack stops retrying; nothing was applied.
                    logger.warning(f"Webhook {reference} not applied: {e}")

        return JSONResponse(status_code=200, content={"success": True})

    except Exception as e:
        logger.error(f"Error processing webhook: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Webhook processing failed"})


# ============================================
# VERIFY PAYMENT (after Paystack redirect / popup)
# ============================================
@router.get("/verify_payment/{reference}")
async def verify_payment(request: Request, reference: str):
    """Verify a payment by reference. Only the payer or an Administrator."""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(status_code=401, content={"success": False, "detail": "Not authenticated"})

        transaction = None
        for t in db.get_collection("transactions"):
            if t.get("reference") == reference:
                transaction = t
                break
        if not transaction:
            return JSONResponse(status_code=404, content={"success": False, "detail": "Transaction not found"})

        is_admin = current_user.get("user_category") in ["Super Administrator", "Administrator"]
        if transaction.get("user_id") != current_user.get("user_id") and not is_admin:
            return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})

        try:
            await finalize_transaction(reference)
        except ValueError as e:
            return JSONResponse(status_code=400, content={"success": False, "detail": str(e)})

        return JSONResponse({"success": True, "status": "success", "message": "Payment verified successfully"})

    except Exception as e:
        logger.error(f"Error verifying payment: {e}")
        return JSONResponse(status_code=500, content={"success": False, "detail": "Payment verification failed"})


# ============================================
# PROCESS PLAN UPGRADE
# ============================================
async def process_plan_upgrade(user_id: str, reference: str, amount: float, payment_plan: str = "monthly"):
    """Apply a verified plan upgrade payment (called only by finalize_transaction)."""
    try:
        data = db.get_data()
        target_user = find_user(data.get("users", []), user_id)
        if not target_user:
            logger.error(f"User not found for plan upgrade: {user_id}")
            return

        now = datetime.now()
        target_user["payment_status"] = "paid"
        target_user["plan_type"] = payment_plan
        target_user["plan_upgraded_at"] = now.isoformat()
        target_user["payment_reference"] = reference
        target_user["upgrade_amount"] = amount
        target_user["plan_expiry"] = (now + timedelta(days=30 if payment_plan == "monthly" else 365)).isoformat()
        target_user["updated_at"] = now.isoformat()

        data.setdefault("payments", []).append({
            "_id": new_id("pay"),
            "user_id": user_id,
            "payment_type": "plan_upgrade",
            "payment_plan": payment_plan,
            "amount": amount,
            "reference": reference,
            "payment_reference": reference,
            "status": "verified",
            "created_at": now.isoformat(),
        })
        db.update_data(data)

        create_notification(
            user_id, "plan_upgraded",
            f"🎉 Your plan has been upgraded to PAID ({payment_plan})! You now have unlimited access until {target_user.get('plan_expiry')}."
        )
        email_body = f"""
Hello {target_user.get('first_name', 'User')},

🎉 Congratulations! Your Xtopus plan has been upgraded to PAID ({payment_plan}).

Amount Paid: ₦{amount:,.2f}
Reference: {reference}
Expiry Date: {target_user.get('plan_expiry')}

You now have unlimited access to all features:
- Unlimited buildings
- Unlimited properties
- Unlimited tenant assignments
- Priority support

Thank you for upgrading!

Regards,
Xtopus Team
"""
        send_emailjs_notification(
            target_user.get("email"), "Xtopus - Plan Upgrade Confirmed", email_body,
            {'to_name': target_user.get('first_name', 'User'), 'product_name': "Xtopus Premium Plan"}
        )
        logger.info(f"Plan upgraded for {user_id} - {payment_plan} plan")

    except Exception as e:
        logger.error(f"Error processing plan upgrade: {e}")


# ============================================
# PROCESS RENT PAYMENT
# ============================================
async def process_rent_payment(user_id: str, reference: str, amount: float, metadata: dict):
    """Apply a verified rent payment (called only by finalize_transaction)."""
    try:
        data = db.get_data()
        target_user = find_user(data.get("users", []), user_id)
        if not target_user:
            logger.error(f"User not found for rent payment: {user_id}")
            return

        property_id = metadata.get("property_id")
        property_item = None
        for p in data.get("properties", []):
            if p.get("_id") == property_id or p.get("id") == property_id:
                property_item = p
                break
        property_name = property_item.get("name", "Unknown Property") if property_item else "Unknown Property"
        now = datetime.now().isoformat()

        target_user["payment_status"] = "paid"
        target_user["payment_reference"] = reference
        target_user["rent_paid_at"] = now
        target_user["rent_amount_paid"] = amount
        target_user["rent_paid_through"] = "Paystack"
        target_user["updated_at"] = now

        # Active only once BOTH rent is paid AND the agreement is signed.
        agreement_signed = tenant_agreement_signed(data, user_id, property_id)
        if target_user.get("tenant_status") == "pending_payment":
            if agreement_signed:
                target_user["tenant_status"] = "active"
                target_user["tenant_activated_by"] = "System (Payment)"
                target_user["tenant_activated_at"] = now
                # The tenancy runs for the dates on the signed agreement
                from rent import apply_signed_agreement_dates
                apply_signed_agreement_dates(data, target_user, property_id)
            else:
                target_user["tenant_status"] = "pending_agreement"
                target_user["awaiting_agreement_signature"] = True

        data.setdefault("payments", []).append({
            "_id": new_id("pay"),
            "user_id": user_id,
            "property_id": property_id,
            "property_name": property_name,
            "payment_type": "rent",
            "amount": amount,
            "reference": reference,
            "payment_reference": reference,
            "status": "verified",
            "created_at": now,
        })
        if property_item:
            property_item["payment_verified"] = True
            property_item["payment_verified_at"] = now
            property_item["payment_reference"] = reference
        # Commission for the Sub-Administrator or Agent who processed this tenant
        from commissions import record_commission
        commission = record_commission(data, target_user, property_id, amount, reference, "Paystack")
        db.update_data(data)
        if commission:
            create_notification(commission["staff_id"], "commission_earned",
                f"💼 You've earned a commission of ₦{commission['amount']:,.2f} ({commission['rate']:g}% of ₦{commission['rent_amount']:,.0f}) "
                f"on {commission['tenant_name']}'s rent for '{commission['property_name']}'. It will be paid by the Administrator.",
                {"commission_id": commission["_id"]})

        if not agreement_signed:
            create_notification(
                user_id, "agreement_signature_required",
                f"📝 Your rent payment for '{property_name}' has been confirmed. Please sign your tenancy agreement to complete your assignment."
            )
        create_notification(
            user_id, "rent_payment_confirmed",
            f"💰 Your rent payment of ₦{amount:,.2f} has been confirmed. Reference: {reference}"
        )
        assigned_by = target_user.get("tenant_assigned_by")
        if assigned_by:
            create_notification(
                assigned_by, "rent_payment_received",
                f"💰 Rent payment of ₦{amount:,.2f} received from {user_id} for {property_name}. Reference: {reference}"
                + ("" if agreement_signed else " The tenancy agreement is not yet signed."),
                {"user_id": user_id, "property_name": property_name, "amount": amount, "reference": reference}
            )

        email_body = f"""
Hello {target_user.get('first_name', 'Tenant')},

💰 Your rent payment has been confirmed!

Property: {property_name}
Amount Paid: ₦{amount:,.2f}
Reference: {reference}
Payment Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}

{f"Your tenancy is now active: {target_user.get('rental_start_date')} to {target_user.get('rental_end_date')}, as in your signed agreement." if agreement_signed else "Please log in and sign your tenancy agreement to activate your tenancy."}

Thank you for your payment!

Regards,
Xtopus Team
"""
        send_emailjs_notification(
            target_user.get("email"), "Xtopus - Rent Payment Confirmed", email_body,
            {'to_name': target_user.get('first_name', 'Tenant'), 'product_name': property_name}
        )
        logger.info(f"Rent payment processed for {user_id} - NGN {amount}")

    except Exception as e:
        logger.error(f"Error processing rent payment: {e}")


# ============================================
# GET PAYMENT HISTORY
# ============================================
@router.get("/get_payment_history")
async def get_payment_history(request: Request, user_id: Optional[str] = None):
    """Get payment history for a user"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        # If no user_id provided, get current user's history
        if not user_id:
            user_id = current_user.get("user_id")
        else:
            # Check if user has permission to view other's history
            category = current_user.get("user_category", "")
            if category not in ["Super Administrator", "Administrator"]:
                if user_id != current_user.get("user_id"):
                    return JSONResponse(
                        status_code=403,
                        content={"success": False, "detail": "Access denied"}
                    )
        
        payments = db.get_collection("payments")
        user_payments = [p for p in payments if p.get("user_id") == user_id]
        
        # Sort by created_at descending
        user_payments.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        return JSONResponse({
            "success": True,
            "payments": user_payments,
            "count": len(user_payments)
        })
        
    except Exception as e:
        logger.error(f"Error getting payment history: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# GET PAYMENT PLANS
# ============================================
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
                "message": "Plan upgrades are only available for Administrators."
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
        if payment_status != "free":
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
# GET PAYMENT PUBLIC KEY
# ============================================
@router.get("/get_paystack_public_key")
async def get_paystack_public_key(request: Request):
    """Get the Paystack public key for the frontend"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        if not PAYSTACK_PUBLIC_KEY:
            return JSONResponse(
                status_code=503,
                content={"success": False, "detail": "Payment service is not configured"}
            )
        
        return JSONResponse({
            "success": True,
            "public_key": PAYSTACK_PUBLIC_KEY
        })
        
    except Exception as e:
        logger.error(f"Error getting Paystack public key: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )


# ============================================
# GET TRANSACTION STATUS
# ============================================
@router.get("/get_transaction_status/{reference}")
async def get_transaction_status(request: Request, reference: str):
    """Get the status of a transaction"""
    try:
        current_user = get_current_user(request)
        if not current_user:
            return JSONResponse(
                status_code=401,
                content={"success": False, "detail": "Not authenticated"}
            )
        
        transactions = db.get_collection("transactions")
        transaction = None
        for t in transactions:
            if t.get("reference") == reference:
                transaction = t
                break
        
        if not transaction:
            return JSONResponse(
                status_code=404,
                content={"success": False, "detail": "Transaction not found"}
            )
        
        is_admin = current_user.get("user_category") in ["Super Administrator", "Administrator"]
        if transaction.get("user_id") != current_user.get("user_id") and not is_admin:
            return JSONResponse(status_code=403, content={"success": False, "detail": "Access denied"})
        
        return JSONResponse({
            "success": True,
            "transaction": {
                "reference": transaction.get("reference"),
                "status": transaction.get("status"),
                "amount": transaction.get("amount"),
                "payment_type": transaction.get("payment_type"),
                "created_at": transaction.get("created_at")
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting transaction status: {e}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "detail": str(e)}
        )