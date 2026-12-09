# Xtopus design-system pass

## What changed
- **static/css/style.css** - rewritten around shared tokens (colours, type, radius, spacing) and components: cards, KPIs, attention list, app sidebar, buttons, badges, forms, tables, hero, pricing and tenant home. Old variable names still work as aliases.
- **base.html** - new logo mark, Space Grotesk headings, cleaner logged-out nav ("List your property" call to action) and footer.
- **index.html** - new hero, search/filter bar (state, max rent, keyword), property cards, features and pricing sections.
- **admin.html** (landlord / admin) - sidebar app shell, four key numbers, a "Needs your attention" queue, and the existing modules opened from the sidebar. Every element ID the JavaScript uses is unchanged.
- **dashboard.html** (tenant / user / staff) - tenants now see their home, rent (formatted naira) with Pay buttons, quick actions and a "Recent updates" timeline with readable dates. "About Xtopus" now shows only to plain users.
- **app/main.py** - adds three Jinja filters: `nicedate`, `naira` and `days_until`.
- All templates and page JS/CSS were re-themed to the shared tokens, with gradients removed and emoji taken out of headings.

## Deploy
Copy the files over the repo (same layout). No new environment variables. Hard-refresh once. The `?v=` fingerprint changes automatically.

## Not done yet
- login.html, signup.html and complaints.html were never shared, so they still use the old look. The tokens will apply, but not the layout.
- Emoji still appear inside some JavaScript toasts and notification messages.

# Reset application (Super Administrator)
Sidebar > System > **Reset application**. It clears buildings, properties, tenants, tenant requests, agreements, payments, transactions, complaints, chats, notifications, expenses and eviction/warning notices, and deletes every user except the Super Administrators. A checkbox can keep the staff accounts as well.
- To confirm, you re-enter your password and type RESET. A JSON backup of all data downloads first (on by default), named `xtopus_backup_<date>_<time>_before_reset.json`. It has the same format as More > Backup DB Files (`backup_info` + `data`), so More > Restore DB Files can load it directly. Both backups are built by `build_backup()` in `routers/system.py`.
- The reset is saved to JSONBin immediately, not in the background. If JSONBin refuses it, nothing is changed.
- Kept: Super Admin accounts and passwords, and top-level settings such as the default agreement template.
- Optional **Also delete the photos from Firebase Storage**: deletes the building and property photos and the profile photos of removed users, only in this app's bucket, only after the reset is saved, in the background, with a notification of the result when done. Other files in the bucket are never touched.
- The old "Reset DB" item in the More menu now opens this panel; the old `POST /api/admin/reset_database` endpoint was removed.
- Removed users are signed out at once.
- Set `ALLOW_APP_RESET=false` on Render to switch it off once real customers are on the system.
- Files: `routers/system.py` (new), `routers/admin.py`, `app/main.py`, `database.py` (`replace_all`), `templates/admin.html`, `static/js/page-admin2.js`, `static/js/page-base.js`, `static/css/style.css`.
