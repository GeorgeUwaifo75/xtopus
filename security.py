from passlib.context import CryptContext
from jose import JWTError, jwt
from datetime import datetime, timedelta
from typing import Optional
import os
import logging
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
    bcrypt__rounds=12,
)

_PLACEHOLDER_KEYS = {"your-secret-key-change-in-production", "changeme", "secret"}

# Fields that must never leave the server in an API response.
SENSITIVE_USER_FIELDS = {"password", "backup_data"}


def public_user(user: dict) -> dict:
    """Copy of a user record without the password hash and other secrets."""
    return {k: v for k, v in (user or {}).items() if k not in SENSITIVE_USER_FIELDS}


def _bcrypt_safe(password: str) -> str:
    """bcrypt only uses the first 72 *bytes*; cut on a byte boundary without
    splitting a multi-byte character."""
    encoded = (password or "").encode("utf-8")
    if len(encoded) <= 72:
        return password
    return encoded[:72].decode("utf-8", errors="ignore")


class Security:
    def __init__(self):
        self.secret_key = os.getenv('SECRET_KEY')
        if not self.secret_key or self.secret_key in _PLACEHOLDER_KEYS or len(self.secret_key) < 32:
            # Refuse to start: with a known key anyone can sign their own
            # Super Administrator token.
            raise RuntimeError("SECRET_KEY must be set to a random value of at least 32 characters")
        self.algorithm = "HS256"
        self.access_token_expire_minutes = 60 * 24 * 7  # 7 days

    def hash_password(self, password: str) -> str:
        return pwd_context.hash(_bcrypt_safe(password))

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        if not plain_password or not hashed_password:
            return False
        try:
            return pwd_context.verify(_bcrypt_safe(plain_password), hashed_password)
        except ValueError:
            return False

    def create_access_token(self, data: dict) -> str:
        to_encode = data.copy()
        to_encode["exp"] = datetime.utcnow() + timedelta(minutes=self.access_token_expire_minutes)
        return jwt.encode(to_encode, self.secret_key, algorithm=self.algorithm)

    def decode_token(self, token: str) -> Optional[dict]:
        try:
            return jwt.decode(token, self.secret_key, algorithms=[self.algorithm])
        except JWTError:
            return None

    def get_current_user(self, token: str) -> Optional[dict]:
        """Return the signed-in user's *current* database record (without the
        password hash), or None.

        The token only proves who the user is. Role, plan, names and
        relationships come from the database on every request, so a deleted,
        deactivated or demoted user loses access immediately, and fields like
        payment_status / first_name / created_by are actually present.
        """
        payload = self.decode_token(token) if token else None
        if not payload or not payload.get("sub"):
            return None

        from database import db  # local import: database imports security too
        user_id = payload["sub"]
        for u in db.get_collection("users"):
            if u.get("user_id") == user_id:
                if u.get("activity_status") == "Inactive":
                    return None
                return public_user(u)
        return None


security = Security()
