// "Request property" requests waiting for the property's staff.
// Used on both dashboards; needs a #propertyRequestsContainer element.

function _prWhen(iso) {
    const d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleString('en-NG', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

async function loadPropertyRequests() {
    const box = document.getElementById('propertyRequestsContainer');
    if (!box) return;
    try {
        const data = await fetch('/api/properties/property_requests').then(r => r.json());
        const list = (data.success && data.requests) || [];
        if (typeof setNavCount === 'function') setNavCount('navCountPropRequests', list.length);
        if (!list.length) { box.innerHTML = '<p class="muted">No property requests waiting.</p>'; return; }
        box.innerHTML = '<ul class="attention-list">' + list.map(r => `
            <li class="attention-item" id="propreq-${esc(r._id)}">
                <span class="attention-icon"><i class="fas fa-house-user" aria-hidden="true"></i></span>
                <div class="attention-body">
                    <p class="attention-title">${esc(r.user_name)} wants ${esc(r.property_name)}</p>
                    <p class="attention-meta">${esc(r.user_email || '')} · ${esc(_prWhen(r.created_at))}${r.message ? ' · “' + esc(r.message) + '”' : ''}${r.property_available ? '' : ' · <strong>property already let</strong>'}</p>
                </div>
                <div class="row" style="gap:0.5rem;">
                    ${r.property_available ? `<button type="button" class="btn btn-primary btn-sm" onclick="assignFromRequest('${escJs(r.user_id)}', '${escJs(r.property_id)}')">Assign as tenant</button>` : ''}
                    <button type="button" class="btn btn-secondary btn-sm" onclick="openConversation('${escJs(r.property_id)}', '${escJs(r.user_id)}')">Reply</button>
                    <button type="button" class="btn btn-ghost btn-sm" onclick="declinePropertyRequest(this, '${escJs(r._id)}')">Decline</button>
                </div>
            </li>`).join('') + '</ul>';
    } catch (e) {
        box.innerHTML = `<div class="alert alert-danger">Could not load property requests: ${esc(e.message)}</div>`;
    }
}

// Fill the existing assign form (admin: "Assign a tenant"; staff: "Request Tenant Assignment")
async function assignFromRequest(userId, propertyId) {
    const userSel = document.getElementById('assignTenantUserId') || document.getElementById('selectUserId');
    const propSel = document.getElementById('assignPropertyId') || document.getElementById('selectPropertyId');
    if (!userSel || !propSel) { showToast('The assign form is not available on this page', 'error'); return; }
    const pick = async (sel, value) => {
        for (let i = 0; i < 30 && ![...sel.options].some(o => o.value === value); i++) await new Promise(r => setTimeout(r, 100));
        if (![...sel.options].some(o => o.value === value)) sel.add(new Option(value, value));
        sel.value = value;
        sel.dispatchEvent(new Event('change', { bubbles: true }));
    };
    await pick(userSel, userId);
    await pick(propSel, propertyId);
    const section = userSel.closest('section, .card, div[style*="background"]') || userSel;
    section.scrollIntoView({ behavior: 'smooth', block: 'start' });
    const start = document.getElementById('rentalStartDate') || document.getElementById('requestRentalStart');
    if (start) setTimeout(() => start.focus(), 500);
    showToast('Set the rental dates, then assign. The request closes automatically.', 'info');
}

async function declinePropertyRequest(button, requestId) {
    const reason = prompt('Decline this request? You can add a short reason for the person (optional):', '');
    if (reason === null) return;
    showButtonSpinner(button);
    try {
        const res = await fetch('/api/properties/decline_property_request', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ request_id: requestId, reason })
        });
        const data = await res.json();
        if (!data.success) throw new Error(data.detail || 'Could not decline');
        showToast(data.message, 'success');
        loadPropertyRequests();
        if (typeof updateNotificationBadge === 'function') updateNotificationBadge();
        if (typeof loadDashboardStats === 'function') loadDashboardStats();
    } catch (e) {
        showToast(e.message, 'error');
        hideButtonSpinner(button);
    }
}

document.addEventListener('DOMContentLoaded', loadPropertyRequests);
