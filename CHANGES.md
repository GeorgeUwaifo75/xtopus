# Xtopus security and bug fixes

## Files

Replace these with the versions in this package (same paths):

- `app/database.py`, `app/security.py`, `app/main.py`
- `app/routers/admin.py`, `agreements.py`, `auth.py`, `chat.py`, `complaints.py`, `payments.py`, `properties.py`
- `templates/base.html`, `index.html`, `dashboard.html`, `admin.html`
- `static/js/main.js`

New files: `app/notify.py` (shared email + notifications), `app/access.py` (shared ownership rules), `.env.example`.

`app/routers/users.py`, `agents.py`, `tenants.py` and `buildings.py` are no longer mounted. You can delete them.

## Before deploying

1. Set the environment variables in `.env.example` on Render. **`JSONBIN_API_ENDPOINT`, `JSONBIN_API_KEY` and `JSONBIN_BIN_ID` are now required**: their values were hard-coded before, so the app won't start without them.
2. Rotate the credentials that were in the code (they remain in git history and Render logs):
   - **JSONBin API key**: create a new key, set it on Render, revoke the old one.
   - **EmailJS private key**: regenerate in the EmailJS dashboard.
   - **Super Admin password**: generate a new hash and put it in the Super Admin's `password` field in JSONBin:
     `python -c "from passlib.hash import bcrypt; print(bcrypt.using(rounds=12).hash('YOUR-NEW-PASSWORD'))"`
3. In the Paystack dashboard, make sure the webhook URL is `https://<your-domain>/api/payments/webhook`. Unsigned webhooks are now rejected.
4. Run with one worker (e.g. `uvicorn app.main:app --workers 1`). See "Still to do".

## What changed

### 1. Data loss
- `get_data()` raises an error when the store can't be read, instead of returning empty data that the next write saved over everything. Reads and writes retry with backoff, which covers slow JSONBinBro cold starts.
- Writes are refused if the `users` collection would be empty (there is always a Super Admin).
- The JSONBin key is no longer written to the logs.
- The escalation checker starts once at startup and runs in one process only. It checks every 10 minutes instead of every minute.

### 2. Auth
- `SECRET_KEY` is required (minimum 32 characters, no placeholder fallback).
- `get_current_user()` loads the user from the database on every request. Plan, names and `created_by` now work. Deactivated or deleted users are locked out immediately, and role changes apply without logging in again.
- No hard-coded secrets remain. The four copies of the EmailJS sender are now one, in `notify.py`.
- Login and signup errors no longer expose internal error text.

### 3. Payments
- The amount, user, property and email come from the server, never the browser: the plan price, or the tenant's approved rent.
- Every Paystack payment is re-verified with Paystack (status, NGN, full amount, reference) in one function, `finalize_transaction`, and applied only once.
- Webhooks without a valid signature are rejected.
- Plan upgrades need a real plan payment made by that same user. Fake references fail.
- "I've made payment (offline)" only records a notice for an admin to check. Before, it changed the user's plan status, which removed the free-plan limits.
- Admin activation checks that the admin manages the property, re-verifies Paystack references, and lets an offline reference be used only once.
- Free-plan limits now check `!= "paid"` instead of `== "free"`.

### 4. Access control and XSS
- Password hashes are never returned. User details are visible only to admins or the user themselves. User lists are admin-only.
- Administrators only see and act on their own properties: tenant requests and approvals, agreements, warnings and evictions, payments, complaints, and reports (rents, P&L, expenses, agents).
- Tenants can only assign complaints to staff who manage their property.
- Chat: prospects see only their own conversation. Property staff see all of them.
- Role upgrades: "Tenant" can't be requested (tenancy must go through assignment, payment and agreement). Approval follows the hierarchy strictly, so an Administrator can't create other Administrators.
- All user text inserted into pages is escaped (`esc()` / `escJs()` in `base.html`). User IDs are limited to letters, numbers and `. _ -`.
- CORS is no longer open to every site. Use `CORS_ORIGINS` if you need cross-site access.

### 5. Broken features
- Duplicate role-upgrade routes removed. The newer versions (approver selection, Sub-Admin approval, plan inheritance) now run.
- "Escalate to Admin" in chat works. It notifies the property's own admin chain, not every admin.
- Chat messages set `receiver_id`, so unread counts work, and staff replies reach the prospect.
- Added the missing `/api/admin/notify_payment_made` and `/api/admin/confirm_payment_and_activate`.
- All IDs are unique (UUID-based).
- Agreement, warning and eviction emails use the correct EmailJS fields.
- `create_building` no longer runs the property and tenant limit checks.
- `request_property` no longer crashes when the property's creator was deleted.
- Pending tenants appear in the agreement, warning and eviction forms. The agreement's rent becomes the amount the tenant pays.

## Still to do (not changed here)
- **Concurrent writes.** Every write replaces the whole JSON document, so two requests at the same moment can still overwrite each other. Run one worker. A real database (or per-collection bins) is the lasting fix.
- Deleting a user who occupies a property doesn't free the property.
- `plan_expiry` is stored but not enforced.
- The pages for `login.html`, `signup.html` and `complaints.html` weren't provided, so they weren't reviewed or escaped.
