import requests
from typing import Dict, Any, List, Optional
from datetime import datetime
import os
import uuid
import json
import threading
from dotenv import load_dotenv
import logging
import time

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Every collection the app uses. Missing ones are added as empty lists.
COLLECTIONS = [
    "users", "buildings", "properties", "tenants", "payments", "complaints",
    "chats", "agreements", "agents", "notifications", "tenant_requests",
    "expenses", "chat_messages", "transactions",
]


class DatabaseError(Exception):
    """Raised when the data store cannot be read or written.

    Callers must let this propagate (or return an error) instead of carrying
    on: carrying on with empty data and writing it back is what used to wipe
    the whole database after a single failed read.
    """


def new_id(prefix: str) -> str:
    """Collision-free ID (timestamp-based IDs collided within the same second)."""
    return f"{prefix}_{uuid.uuid4().hex}"


class Database:
    def __init__(self):
        # No fallbacks: credentials must come from the environment.
        self.api_endpoint = os.getenv('JSONBIN_API_ENDPOINT', '').rstrip('/')
        self.api_key = os.getenv('JSONBIN_API_KEY')
        self.bin_id = os.getenv('JSONBIN_BIN_ID')
        missing = [name for name, value in (
            ('JSONBIN_API_ENDPOINT', self.api_endpoint),
            ('JSONBIN_API_KEY', self.api_key),
            ('JSONBIN_BIN_ID', self.bin_id),
        ) if not value]
        if missing:
            raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")

        self.max_attempts = int(os.getenv('JSONBIN_MAX_ATTEMPTS', '3'))
        self.timeout = int(os.getenv('JSONBIN_TIMEOUT', '45'))
        self._initialized = False

        # --- In-memory cache -------------------------------------------------
        # Every read used to download the whole document from JSONBin (a
        # dashboard did this 9+ times). Now the document is kept in memory:
        #  - reads come from memory; it is re-downloaded only after
        #    DB_CACHE_TTL_SECONDS, to pick up edits made directly in JSONBin
        #  - writes update memory at once and are sent to JSONBin by a
        #    background thread (DB_WRITE_MODE=background, the default), which
        #    retries until it succeeds; DB_WRITE_MODE=sync waits for JSONBin.
        # Run a single worker process: with several, each has its own copy.
        # Set DB_CACHE_TTL_SECONDS=0 (and DB_WRITE_MODE=sync) to turn caching off.
        self.cache_ttl = float(os.getenv('DB_CACHE_TTL_SECONDS', '60'))
        self.write_mode = os.getenv('DB_WRITE_MODE', 'background').lower()
        self._lock = threading.RLock()
        # Serialises uploads to JSONBin so a background save that started
        # earlier can never land after (and undo) a newer full replacement.
        self._io_lock = threading.Lock()
        self._snapshot: Optional[str] = None     # JSON text of the cached document
        self._loaded_at = 0.0
        self._version = 0                        # bumped on every local write
        self._saved_version = 0                  # last version confirmed by JSONBin
        self._wake = threading.Event()
        self._flusher: Optional[threading.Thread] = None
        self._stop = False

    def _get_headers(self):
        return {'Content-Type': 'application/json'}

    def _url(self) -> str:
        return f"{self.api_endpoint}/bins/{self.bin_id}"

    def _params(self) -> Dict[str, str]:
        # Sent as a query parameter (JSONBinBro's scheme). Never log the full URL.
        return {'api_key': self.api_key}

    def _request(self, method: str, **kwargs) -> requests.Response:
        """HTTP call with retries, for slow cold starts of the storage host."""
        last_error = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = requests.request(
                    method, self._url(), params=self._params(),
                    headers=self._get_headers(), timeout=self.timeout, **kwargs
                )
                if response.status_code >= 500:
                    last_error = f"HTTP {response.status_code}"
                else:
                    return response
            except requests.RequestException as e:
                last_error = type(e).__name__
            if attempt < self.max_attempts:
                time.sleep(2 * attempt)
        raise DatabaseError(f"Data store unreachable after {self.max_attempts} attempts ({last_error})")

    # ------------------------------------------------------------------ reads
    def _fetch_remote(self) -> Dict[str, Any]:
        """Download the document. Raises DatabaseError on any failure - never
        returns a made-up empty structure for a failed read."""
        response = self._request('GET')

        if response.status_code != 200:
            logger.error(f"Data store read failed: HTTP {response.status_code}")
            raise DatabaseError(f"Data store read failed (HTTP {response.status_code})")

        try:
            result = response.json()
        except ValueError:
            raise DatabaseError("Data store returned invalid JSON")

        if not isinstance(result, dict) or 'data' not in result:
            raise DatabaseError("Data store response has no 'data' field")

        data = result.get('data')
        if data is None or data == {}:
            # A genuinely empty bin (first run). Initialise it once.
            logger.warning("Data store is empty - initialising collections")
            data = self._get_empty_data_structure()
            if not self._put(data, allow_empty_users=True):
                raise DatabaseError("Could not initialise the data store")
            return data

        if not isinstance(data, dict):
            raise DatabaseError("Data store 'data' field is not an object")

        for col in COLLECTIONS:
            data.setdefault(col, [])
        return data

    def _has_unsaved(self) -> bool:
        return self._version != self._saved_version

    def get_data(self) -> Dict[str, Any]:
        """The whole document, as a fresh copy the caller may change freely."""
        with self._lock:
            fresh = self._snapshot is not None and (
                self._has_unsaved() or time.monotonic() - self._loaded_at < self.cache_ttl)
            if fresh:
                return json.loads(self._snapshot)

            data = self._fetch_remote()
            # Don't replace local changes that haven't reached JSONBin yet
            if not self._has_unsaved():
                self._snapshot = json.dumps(data)
                self._loaded_at = time.monotonic()
                return data
            return json.loads(self._snapshot)

    def invalidate(self):
        """Drop the cached copy (if fully saved) so the next read re-downloads."""
        with self._lock:
            if not self._has_unsaved():
                self._snapshot = None

    def _get_empty_data_structure(self) -> Dict[str, Any]:
        return {col: [] for col in COLLECTIONS}

    # ----------------------------------------------------------------- writes
    def _validate(self, data: Dict[str, Any], allow_empty_users: bool = False):
        for col in COLLECTIONS:
            data.setdefault(col, [])
        # Safety net: there is always at least the Super Administrator. A write
        # with no users can only come from a bug or a bad read, so refuse it.
        if not allow_empty_users and not data.get("users"):
            logger.error("Refusing to write data with an empty users collection")
            raise DatabaseError("Refusing to overwrite the data store with no users")

    def _put(self, data: Dict[str, Any], allow_empty_users: bool = False) -> bool:
        """Send the document to JSONBin now. True only if JSONBin confirmed it."""
        self._validate(data, allow_empty_users)
        response = self._request('PUT', json={"data": data})
        if response.status_code != 200:
            logger.error(f"Data store write failed: HTTP {response.status_code}")
            return False
        try:
            result = response.json()
        except ValueError:
            return False
        if result.get('data') is None:
            logger.error("Data store write was not confirmed")
            return False
        return True

    def update_data(self, data: Dict[str, Any]) -> bool:
        """Replace the whole document.

        Background mode: memory is updated at once and JSONBin is updated by
        the flusher thread (returns True). Sync mode: waits for JSONBin and
        returns False if it rejected the write. Raises DatabaseError if the
        data is unsafe to write (e.g. no users)."""
        self._validate(data)
        text = json.dumps(data)

        if self.write_mode != 'background':
            ok = self._put(json.loads(text))
            with self._lock:
                if ok:
                    self._snapshot = text
                    self._loaded_at = time.monotonic()
                else:
                    self._snapshot = None    # re-read the truth next time
            return ok

        with self._lock:
            self._snapshot = text
            self._loaded_at = time.monotonic()
            self._version += 1
        self._ensure_flusher()
        self._wake.set()
        return True

    # --------------------------------------------------------- background flush
    def _ensure_flusher(self):
        with self._lock:
            if self._flusher is None or not self._flusher.is_alive():
                self._stop = False
                self._flusher = threading.Thread(target=self._flush_loop, name="db-flusher", daemon=True)
                self._flusher.start()

    def _flush_once(self) -> str:
        """Send the latest snapshot if it has unsaved changes; quick
        successive writes go out as one. Returns 'done', 'more' (newer changes
        arrived meanwhile) or 'failed'."""
        with self._io_lock:
            with self._lock:
                if not self._has_unsaved():
                    return 'done'
                text, version = self._snapshot, self._version
            try:
                ok = self._put(json.loads(text))
            except DatabaseError as e:
                logger.error(f"Background save failed: {e}")
                ok = False
            if not ok:
                return 'failed'
            with self._lock:
                self._saved_version = max(self._saved_version, version)
                return 'more' if self._has_unsaved() else 'done'

    def _flush_loop(self):
        delay = 2
        while not self._stop:
            self._wake.wait(timeout=30)
            self._wake.clear()
            while not self._stop:
                outcome = self._flush_once()
                if outcome == 'done':
                    delay = 2
                    break
                if outcome == 'failed':        # JSONBin unavailable: back off and retry
                    time.sleep(delay)
                    delay = min(delay * 2, 60)

    def flush(self, timeout: float = 30) -> bool:
        """Block until every change has reached JSONBin (used at shutdown).
        Returns False if changes are still unsaved after `timeout` seconds."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            outcome = self._flush_once()
            if outcome == 'done':
                return True
            if outcome == 'failed':
                time.sleep(1)
        logger.error("Unsaved changes remain after flush timeout")
        return False

    def replace_all(self, data: Dict[str, Any]) -> bool:
        """Replace the whole document and wait until JSONBin has confirmed it
        (used by the Super Admin reset). Any changes still waiting to be saved
        are discarded, since the new document replaces them. Returns False,
        leaving the current data in place, if JSONBin did not accept it."""
        self._validate(data)
        text = json.dumps(data)
        with self._io_lock:
            if not self._put(json.loads(text)):
                return False
            with self._lock:
                self._snapshot = text
                self._loaded_at = time.monotonic()
                self._version += 1
                self._saved_version = self._version
        return True

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "cached": self._snapshot is not None,
                "cache_age_seconds": round(time.monotonic() - self._loaded_at, 1) if self._snapshot else None,
                "unsaved_changes": self._has_unsaved(),
            }

    def get_collection(self, collection_name: str) -> List[Dict[str, Any]]:
        return self.get_data().get(collection_name, [])

    def add_to_collection(self, collection_name: str, item: Dict[str, Any]) -> bool:
        data = self.get_data()
        data.setdefault(collection_name, [])
        if '_id' not in item:
            item['_id'] = new_id(collection_name)
        now = datetime.now().isoformat()
        item.setdefault('created_at', now)
        item.setdefault('updated_at', now)
        data[collection_name].append(item)
        return self.update_data(data)

    def update_collection_item(self, collection_name: str, item_id: str, updates: Dict[str, Any]) -> bool:
        if not item_id:
            return False
        data = self.get_data()
        collection = data.get(collection_name, [])
        for idx, item in enumerate(collection):
            if item.get('_id') == item_id or item.get('id') == item_id:
                updates['updated_at'] = datetime.now().isoformat()
                collection[idx].update(updates)
                return self.update_data(data)
        return False

    def delete_collection_item(self, collection_name: str, item_id: str) -> bool:
        if not item_id:
            return False
        data = self.get_data()
        collection = data.get(collection_name, [])
        data[collection_name] = [
            item for item in collection
            if item.get('_id') != item_id and item.get('id') != item_id
        ]
        return self.update_data(data)

    def query_collection(self, collection_name: str, query: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Items whose fields all equal the query. Items missing a queried
        field do not match (they used to)."""
        return [
            item for item in self.get_collection(collection_name)
            if all(key in item and item[key] == value for key, value in query.items())
        ]

    def find_one(self, collection_name: str, query: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        results = self.query_collection(collection_name, query)
        return results[0] if results else None

    def init_super_admin(self):
        """Create the Super Admin only if none exists. The initial password
        comes from SUPER_ADMIN_PASSWORD; an existing account is never touched."""
        if self._initialized:
            return
        from security import security

        data = self.get_data()
        users = data.get("users", [])
        if any(u.get("user_category") == "Super Administrator" for u in users):
            self._initialized = True
            return

        password = os.getenv('SUPER_ADMIN_PASSWORD')
        if not password:
            logger.error("No Super Administrator exists and SUPER_ADMIN_PASSWORD is not set - "
                         "set it to create the first Super Admin account")
            return

        now = datetime.now().isoformat()
        data["users"].append({
            "_id": "super_admin_001",
            "id": "super_admin_001",
            "user_id": os.getenv('SUPER_ADMIN_USER_ID', 'SuperAdmin01'),
            "username": "Super Administrator",
            "email": os.getenv('SUPER_ADMIN_EMAIL', 'superadmin@xtopus.com'),
            "password": security.hash_password(password),
            "first_name": "Super",
            "last_name": "Admin",
            "user_category": "Super Administrator",
            "activity_status": "Active",
            "payment_status": "paid",
            "profile_photo": None,
            "created_at": now,
            "updated_at": now,
        })
        if self.update_data(data):
            logger.info("Super Admin user created")
            self._initialized = True


db = Database()

try:
    db.init_super_admin()
except Exception as e:
    # Don't crash startup if the store is briefly unreachable; it will be
    # retried on the next deploy. Never fall back to writing empty data.
    logger.error(f"Super Admin initialisation skipped: {e}")
