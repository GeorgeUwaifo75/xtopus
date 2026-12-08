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
