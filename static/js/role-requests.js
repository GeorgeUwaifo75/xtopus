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
                    <button type="button" class="btn btn-success btn-sm" onclick="approveRoleRequest(this, '${escJs(req.user_id)}', '${escJs(req.requested_role)}')">Approve</button>
                    <button type="button" class="btn btn-secondary btn-sm" onclick="processRoleUpgradeWithReason(this, '${escJs(req.user_id)}')">Reject</button>
                </div>
            </li>`).join('') + '</ul>';
    } catch (error) {
        container.innerHTML = `<div class="alert alert-danger">Could not load role requests: ${esc(error.message)}</div>`;
    }
}

// An in-page window for approving or rejecting (browser confirm/prompt boxes
// can be silenced, which left the buttons doing nothing).
function _roleDialog(title, inner, submitLabel, submitClass, onSubmit) {
    document.getElementById('roleDecisionDialog')?.remove();
    const overlay = document.createElement('div');
    overlay.id = 'roleDecisionDialog';
    overlay.className = 'xt-modal-overlay';
    overlay.innerHTML = `
        <div class="xt-modal" role="dialog" aria-modal="true" aria-labelledby="roleDecisionTitle" style="max-width:500px;">
            <h3 id="roleDecisionTitle" style="margin:0 0 0.75rem;">${title}</h3>
            <form id="roleDecisionForm" class="stack">
                ${inner}
                <div id="roleDecisionResult"></div>
                <div class="row" style="gap:0.5rem;">
                    <button type="submit" class="btn ${submitClass}" style="flex:1;">${submitLabel}</button>
                    <button type="button" class="btn btn-ghost" data-close>Cancel</button>
                </div>
            </form>
        </div>`;
    document.body.appendChild(overlay);
    const close = () => overlay.remove();
    overlay.addEventListener('click', e => { if (e.target === overlay || e.target.closest('[data-close]')) close(); });
    const form = overlay.querySelector('#roleDecisionForm');
    form.addEventListener('submit', async e => {
        e.preventDefault();
        const btn = form.querySelector('button[type=submit]');
        showButtonSpinner(btn);
        const error = await onSubmit(form);
        if (error) {
            overlay.querySelector('#roleDecisionResult').innerHTML = `<div class="alert alert-danger">${esc(error)}</div>`;
            hideButtonSpinner(btn);
        } else close();
    });
    (form.querySelector('textarea, input[type=radio]:checked') || form.querySelector('button[type=submit]')).focus();
}

function processRoleUpgradeWithReason(button, userId) {
    _roleDialog(`Reject ${esc(userId)}'s request`,
        `<label for="roleRejectReason">Why are you rejecting it? They will see this.</label>
         <textarea id="roleRejectReason" name="reason" rows="3" required maxlength="500"></textarea>`,
        'Reject request', 'btn-danger',
        form => processRoleUpgrade(null, userId, 'reject', null, form.reason.value.trim()));
}

function approveRoleRequest(button, userId, requestedRole) {
    const asSuperAdmin = (window.XT || {}).userCategory === 'Super Administrator';
    const landlordChoice = requestedRole === 'Administrator' && asSuperAdmin ? `
        <fieldset class="role-mode" style="border:0; padding:0; margin:0; display:grid; gap:0.5rem;">
            <legend style="font-weight:600; margin-bottom:0.35rem;">How will they work?</legend>
            <label class="choice-card"><input type="radio" name="mode" value="super_admin" checked>
                <span><strong>Under you</strong> (default)<br><small class="muted">Runs your buildings, properties and existing tenants, on your plan.</small></span></label>
            <label class="choice-card"><input type="radio" name="mode" value="independent">
                <span><strong>Independent landlord</strong><br><small class="muted">Their own buildings, properties, tenants and team, starting on the free plan.</small></span></label>
        </fieldset>` : `<p class="muted" style="margin:0;">They'll join your team as ${requestedRole === 'Administrator' || requestedRole === 'Agent' ? 'an' : 'a'} ${esc(requestedRole)}.</p>`;
    _roleDialog(`Approve ${esc(userId)} as ${esc(requestedRole)}`, landlordChoice, 'Approve', 'btn-success',
        form => processRoleUpgrade(null, userId, 'approve', requestedRole, null,
                                   !!(form.mode && form.mode.value === 'independent')));
}

// Returns an error message, or nothing on success
async function processRoleUpgrade(button, userId, action, requestedRole, reason, independent) {
    const resultDiv = document.getElementById('roleUpgradeActionResult');
    if (button) showButtonSpinner(button);
    try {
        const body = { user_id: userId, action: action };
        if (action === 'approve') { body.requested_role = requestedRole; body.independent = !!independent; }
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
        } else {
            const msg = data.detail || 'Could not process the request';
            if (resultDiv) resultDiv.innerHTML = `<div class="alert alert-danger">${esc(msg)}</div>`;
            return msg;
        }
    } catch (error) {
        if (resultDiv) resultDiv.innerHTML = `<div class="alert alert-danger">${esc(error.message)}</div>`;
        return error.message;
    } finally {
        if (button) hideButtonSpinner(button);
    }
}

document.addEventListener('DOMContentLoaded', loadRoleUpgradeRequests);
