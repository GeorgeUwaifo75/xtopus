// Role upgrade requests: list, approve and reject.
// Used on both dashboards (Super Admin / Administrator, and Sub-Admin / Agent).
// Needs a #roleUpgradeRequestsContainer and a #roleUpgradeActionResult element.

const ROLE_APPROVED_BY = {
    'Agent': 'a Sub-Administrator, an Administrator or a Super Administrator',
    'Sub-Administrator': 'an Administrator or a Super Administrator',
    'Administrator': 'a Super Administrator',
};

function _shortDate(iso) {
    const d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleString('en-NG', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

async function loadRoleUpgradeRequests() {
    const container = document.getElementById('roleUpgradeRequestsContainer');
    if (!container) return;
    container.innerHTML = '<p class="muted"><span class="spinner-mini"></span> Loading requests…</p>';
    try {
        const data = await fetch('/api/admin/get_role_upgrade_requests').then(r => r.json());
        const requests = (data.success && data.requests) || [];
        if (typeof setNavCount === 'function') setNavCount('navCountRoles', requests.length);
        if (!requests.length) {
            container.innerHTML = '<p class="muted">No role requests waiting for you.</p>';
            return;
        }
        container.innerHTML = '<ul class="attention-list">' + requests.map(req => `
            <li class="attention-item">
                <span class="attention-icon"><i class="fas fa-user-shield" aria-hidden="true"></i></span>
                <div class="attention-body">
                    <p class="attention-title">${esc(req.first_name || '')} ${esc(req.last_name || '')} (${esc(req.user_id)}) wants to become ${req.requested_role === 'Administrator' || req.requested_role === 'Agent' ? 'an' : 'a'} ${esc(req.requested_role)}</p>
                    <p class="attention-meta">“${esc(req.reason || 'No reason given')}” · ${esc(req.email || '')} · ${esc(_shortDate(req.requested_at))}${req.approver_id ? ' · sent to ' + esc(req.approver_name) : ''}</p>
                </div>
                <div class="row" style="gap:0.5rem;">
                    <button type="button" class="btn btn-success btn-sm" onclick="processRoleUpgrade(this, '${escJs(req.user_id)}', 'approve', '${escJs(req.requested_role)}')">Approve</button>
                    <button type="button" class="btn btn-secondary btn-sm" onclick="processRoleUpgradeWithReason(this, '${escJs(req.user_id)}')">Reject</button>
                </div>
            </li>`).join('') + '</ul>';
    } catch (error) {
        container.innerHTML = `<div class="alert alert-danger">Could not load role requests: ${esc(error.message)}</div>`;
    }
}

async function processRoleUpgradeWithReason(button, userId) {
    const reason = prompt('Why are you rejecting this request? The user will see this.');
    if (reason === null) return;
    if (!reason.trim()) { alert('Please give a reason.'); return; }
    await processRoleUpgrade(button, userId, 'reject', null, reason.trim());
}

async function processRoleUpgrade(button, userId, action, requestedRole, reason) {
    if (action === 'approve' && !confirm(`Approve ${userId} as ${requestedRole}?`)) return;
    const resultDiv = document.getElementById('roleUpgradeActionResult');
    if (button) showButtonSpinner(button);
    try {
        const body = { user_id: userId, action: action };
        if (action === 'approve') body.requested_role = requestedRole;
        else body.reason = reason || 'No reason given';
        const response = await fetch('/api/admin/process_role_upgrade', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        const data = await response.json();
        if (data.success) {
            if (resultDiv) resultDiv.innerHTML = `<div class="alert alert-success">${esc(data.message)}</div>`;
            showToast(data.message, 'success');
            loadRoleUpgradeRequests();
            if (typeof updateNotificationBadge === 'function') updateNotificationBadge();
            if (typeof loadDashboardStats === 'function') loadDashboardStats();
        } else if (resultDiv) {
            resultDiv.innerHTML = `<div class="alert alert-danger">${esc(data.detail || 'Could not process the request')}</div>`;
        }
    } catch (error) {
        if (resultDiv) resultDiv.innerHTML = `<div class="alert alert-danger">${esc(error.message)}</div>`;
    } finally {
        if (button) hideButtonSpinner(button);
    }
}

document.addEventListener('DOMContentLoaded', loadRoleUpgradeRequests);
