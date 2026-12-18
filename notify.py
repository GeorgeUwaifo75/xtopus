"""Shared email + in-app notification helpers.

These used to be copied into admin.py, chat.py, properties.py, payments.py,
complaints.py and agreements.py, each with hard-coded EmailJS keys, and the
agreements.py copy sent the wrong fields (so agreement emails never arrived).
"""
import os
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Optional

import requests

from database import db, new_id

logger = logging.getLogger(__name__)

# No fallbacks: set these in the environment.
EMAILJS_SERVICE_ID = os.getenv('EMAILJS_SERVICE_ID')
EMAILJS_TEMPLATE_ID = os.getenv('EMAILJS_TEMPLATE_ID')
EMAILJS_PUBLIC_KEY = os.getenv('EMAILJS_PUBLIC_KEY')
EMAILJS_PRIVATE_KEY = os.getenv('EMAILJS_PRIVATE_KEY')  # optional; sent as accessToken
EMAILJS_API_URL = 'https://api.emailjs.com/api/v1.0/email/send'
SUPPORT_EMAIL = os.getenv('SUPPORT_EMAIL', 'geocorpsys@gmail.com')

if not all([EMAILJS_SERVICE_ID, EMAILJS_TEMPLATE_ID, EMAILJS_PUBLIC_KEY]):
    logger.warning("EmailJS is not configured; emails will not be sent")


# Emails are sent from a small background pool so a slow EmailJS response
# (up to 30 s) no longer holds up the page that triggered it.
_email_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="email")


def send_emailjs_notification(to_email: str, subject: str, body: str,
                              template_params: Optional[dict] = None, wait: bool = False) -> bool:
    """Queue an email (returns True if queued). With wait=True, send it now
    and return whether EmailJS accepted it. Never raises."""
    if not all([EMAILJS_SERVICE_ID, EMAILJS_TEMPLATE_ID, EMAILJS_PUBLIC_KEY]) or not to_email:
        return False
    if wait:
        return _send_email_now(to_email, subject, body, template_params)
    try:
        _email_pool.submit(_send_email_now, to_email, subject, body, dict(template_params or {}))
        return True
    except RuntimeError:          # pool shut down (process exiting)
        return _send_email_now(to_email, subject, body, template_params)


def _send_email_now(to_email: str, subject: str, body: str,
                    template_params: Optional[dict] = None) -> bool:
    """Send an email through the EmailJS template (fields: seller_email,
    to_name, name, email, message, subject, product_name). Never raises."""
    try:
        if not all([EMAILJS_SERVICE_ID, EMAILJS_TEMPLATE_ID, EMAILJS_PUBLIC_KEY]):
            return False
        if not to_email:
            return False

        params = {
            'service_id': EMAILJS_SERVICE_ID,
            'template_id': EMAILJS_TEMPLATE_ID,
            'user_id': EMAILJS_PUBLIC_KEY,
            'template_params': {
                'seller_email': to_email,
                'to_name': 'User',
                'name': 'Xtopus Property Management',
                'email': SUPPORT_EMAIL,
                'message': body,
                'subject': subject,
                'product_name': 'Xtopus',
            },
        }
        if EMAILJS_PRIVATE_KEY:
            params['accessToken'] = EMAILJS_PRIVATE_KEY
        if template_params:
            params['template_params'].update(template_params)
            # Recipient always wins over anything in template_params
            params['template_params']['seller_email'] = to_email

        response = requests.post(EMAILJS_API_URL, json=params,
                                 headers={'Content-Type': 'application/json'}, timeout=30)
        if response.status_code == 200:
            logger.info("Email sent")
            return True
        logger.error(f"EmailJS error: HTTP {response.status_code}")
        return False
    except Exception as e:
        logger.error(f"EmailJS exception: {e}")
        return False


def create_notification(user_id: str, notification_type: str, message: str,
                        related_data: Optional[dict] = None) -> bool:
    """Add an in-app notification. Never breaks the calling request: if the
    data store is unavailable the notification is skipped and logged."""
    if not user_id:
        return False
    try:
        data = db.get_data()
        data.setdefault("notifications", []).append({
            "_id": new_id("notif"),
            "user_id": user_id,
            "type": notification_type,
            "message": message,
            "related_data": related_data or {},
            "read": False,
            "created_at": datetime.now().isoformat(),
        })
        saved = db.update_data(data)
        if saved:
            # Tell the user's open pages straight away
            try:
                from live import publish
                note = data["notifications"][-1]
                publish(user_id, {"event": "notification", "type": notification_type, "message": message,
                                  "related_data": related_data or {}, "created_at": note["created_at"], "_id": note["_id"]})
            except Exception as e:
                logger.debug(f"Live update skipped: {e}")
        return saved
    except Exception as e:
        logger.error(f"Could not create notification for {user_id}: {e}")
        return False
