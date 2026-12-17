// Complaints page: tenants report problems and follow them; staff manage
// them. Each complaint has a conversation (complaint-window.js, loaded by
// base.html) that both sides can read and reply to.

const COMPLAINT_STATUS = {
    unattended: ['Unattended', 'badge-danger'],
    contacted: ['Contacted tenant', 'badge-warning'],
    in_progress: ['In progress', 'badge-warning'],
    completed: ['Completed', 'badge-accent'],
    resolved: ['Resolved', 'badge-success'],
    not_resolved: ['Not resolved', 'badge-danger'],
};
const COMPLAINT_PRIORITY = {
    low: ['Low', 'badge-accent'], medium: ['Medium', 'badge-accent'],
    high: ['High', 'badge-warning'], emergency: ['Emergency', 'badge-danger'],
};

function _cBadge(map, key) {
    const [label, cls] = map[key] || [key || '—', 'badge-accent'];
    return `<span class="badge ${cls}">${esc(label)}</span>`;
}
function _cDate(iso) {
    const d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleString('en-NG', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}
function _cShort(text, n) {
    text = String(text || '');
    return text.length > n ? text.slice(0, n) + '…' : text;
}
function _cMoney(n) { return '₦' + Number(n || 0).toLocaleString('en-NG'); }
function _cCount(c) {
    const n = (c.messages || []).length;
    return n ? `${n} message${n === 1 ? '' : 's'}` : 'no replies yet';
}
function _cRefreshAfterWindow() {
    // Reload the lists when a conversation window closes
    const obs = new MutationObserver(() => {
        if (!document.getElementById('complaintWindow')) {
            obs.disconnect();
            loadTenantComplaints();
            loadAdminComplaints();
        }
    });
    obs.observe(document.body, { childList: true });
}
function openComplaintHere(id) {
    openComplaint(id);
    _cRefreshAfterWindow();
}

// ============================================
// TENANT
// ============================================
async function loadComplaintAssignees() {
    const select = document.getElementById('complaintAssignee');
    if (!select) return;
    try {
        const data = await fetch('/api/complaints/get_assignees').then(r => r.json());
        const people = (data.success && data.assignees) || [];
        select.innerHTML = people.length
            ? '<option value="">Choose a person</option>' + people.map(p => `<option value="${esc(p.user_id)}">${esc(p.name)} (${esc(p.user_category)})</option>`).join('')
            : '<option value="">No one is available yet</option>';
        if (people.length === 1) select.value = people[0].user_id;
    } catch (e) {
        select.innerHTML = '<option value="">Could not load the list</option>';
    }
}

document.getElementById('makeComplaintForm')?.addEventListener('submit', async function (e) {
    e.preventDefault();
    const subject = document.getElementById('complaintSubject').value.trim();
    const description = document.getElementById('complaintDescription').value.trim();
    const assignee = document.getElementById('complaintAssignee').value;
    const priority = document.getElementById('complaintPriority').value;
    const resultDiv = document.getElementById('complaintSubmitResult');
    if (!subject || !description || !assignee) {
        showToast('Please fill in the subject, the description and who to send it to', 'error');
        return;
    }
    const button = this.querySelector('button[type="submit"]');
    showButtonSpinner(button);
    resultDiv.innerHTML = '';
    try {
        const res = await fetch('/api/complaints/create', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ subject, description, assignee_id: assignee, priority })
        });
        const data = await res.json();
        if (!data.success) throw new Error(data.detail || 'Could not submit the complaint');
        this.reset();
        loadComplaintAssignees();
        resultDiv.innerHTML = `<div class="alert alert-success">Complaint sent. You'll be notified when someone replies; you can follow it in My complaints.</div>`;
        showToast('Complaint submitted', 'success');
        loadTenantComplaints();
    } catch (err) {
        resultDiv.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    } finally {
        hideButtonSpinner(button);
    }
});

async function loadTenantComplaints() {
    const box = document.getElementById('tenantComplaintsList');
    if (!box) return;
    try {
        const data = await fetch('/api/complaints/my').then(r => r.json());
        if (!data.success) throw new Error(data.detail || 'Could not load your complaints');
        const list = (data.complaints || []).slice().sort((a, b) => (b.updated_at || b.created_at || '').localeCompare(a.updated_at || a.created_at || ''));
        if (!list.length) {
            box.innerHTML = '<div class="empty-state"><p>You haven\'t reported any problems.</p></div>';
            return;
        }
        box.innerHTML = '<ul class="complaint-list">' + list.map(c => {
            const awaiting = c.status === 'completed' && (c.resolved === null || c.resolved === undefined);
            return `
            <li class="complaint-item">
                <div class="complaint-head">
                    <strong>${esc(c.subject)}</strong>
                    <span class="row" style="gap:0.35rem;">${_cBadge(COMPLAINT_STATUS, c.status)} ${_cBadge(COMPLAINT_PRIORITY, c.priority)}</span>
                </div>
                <p class="complaint-text">${esc(_cShort(c.description, 140))}</p>
                <p class="complaint-meta">To ${esc(c.assignee_name || c.assignee_id)} · sent ${esc(_cDate(c.created_at))} · ${esc(_cCount(c))}${c.cost > 0 ? ' · cost ' + esc(_cMoney(c.cost)) : ''}</p>
                ${c.escalated ? `<div class="alert alert-warning" style="margin:0.5rem 0 0;">Escalated to a higher level (level ${esc(c.escalation_level || 0)}) because it wasn't attended to in time.</div>` : ''}
                ${awaiting ? `<div class="alert alert-info" style="margin:0.5rem 0 0;">Marked as completed. Please confirm whether the problem is fixed.</div>` : ''}
                <div class="row" style="gap:0.5rem; margin-top:0.6rem;">
                    <button type="button" class="btn btn-primary btn-sm" onclick="openComplaintHere('${escJs(c._id)}')"><i class="fas fa-comments" aria-hidden="true"></i>Conversation</button>
                    ${awaiting ? `<button type="button" class="btn btn-success btn-sm" onclick="openComplaintHere('${escJs(c._id)}')">Confirm resolution</button>` : ''}
                </div>
            </li>`;
        }).join('') + '</ul>';
    } catch (err) {
        box.innerHTML = `<div class="alert alert-danger">${esc(err.message)} <button type="button" class="btn btn-ghost btn-sm" onclick="loadTenantComplaints()">Retry</button></div>`;
    }
}

// ============================================
// STAFF
// ============================================
async function loadAdminComplaints() {
    const box = document.getElementById('adminComplaintsList');
    if (!box) return;
    const params = new URLSearchParams();
    const status = document.getElementById('complaintStatusFilter')?.value || 'all';
    const priority = document.getElementById('complaintPriorityFilter')?.value || 'all';
    if (status !== 'all') params.append('status', status);
    if (priority !== 'all') params.append('priority', priority);
    loadComplaintStats();
    try {
        const data = await fetch('/api/complaints/assigned' + (params.toString() ? '?' + params : '')).then(r => r.json());
        if (!data.success) throw new Error(data.detail || 'Could not load complaints');
        const list = data.complaints || [];
        if (!list.length) {
            box.innerHTML = '<div class="empty-state"><p>No complaints match these filters.</p></div>';
            return;
        }
        box.innerHTML = '<ul class="complaint-list">' + list.map(c => {
            const res = c.resolved === true ? 'Tenant confirmed resolved'
                : c.resolved === false ? 'Tenant says not resolved'
                : c.status === 'completed' ? 'Waiting for the tenant to confirm' : '';
            return `
            <li class="complaint-item${c.escalated ? ' escalated' : ''}">
                <div class="complaint-head">
                    <strong>${esc(c.subject)}</strong>
                    <span class="row" style="gap:0.35rem;">${_cBadge(COMPLAINT_STATUS, c.status)} ${_cBadge(COMPLAINT_PRIORITY, c.priority)}${c.escalated ? ` <span class="badge badge-danger">Escalated (level ${esc(c.escalation_level || 0)})</span>` : ''}</span>
                </div>
                <p class="complaint-text">${esc(_cShort(c.description, 160))}</p>
                <p class="complaint-meta">From ${esc(c.tenant_name || c.tenant_id)}${c.property_name ? ' · ' + esc(c.property_name) : ''} · assigned to ${esc(c.assignee_name || c.assignee_id)} · sent ${esc(_cDate(c.created_at))} · ${esc(_cCount(c))}${c.cost > 0 ? ' · cost ' + esc(_cMoney(c.cost)) : ''}${res ? ' · ' + esc(res) : ''}</p>
                ${c.escalation_reason ? `<p class="complaint-meta" style="color:var(--danger);">Escalation reason: ${esc(c.escalation_reason)}</p>` : ''}
                <div class="row" style="gap:0.5rem; margin-top:0.6rem;">
                    <button type="button" class="btn btn-primary btn-sm" onclick="openComplaintHere('${escJs(c._id)}')"><i class="fas fa-comments" aria-hidden="true"></i>Conversation</button>
                    <button type="button" class="btn btn-secondary btn-sm" onclick="showComplaintDetail('${escJs(c._id)}')">Update status</button>
                </div>
            </li>`;
        }).join('') + '</ul>';
    } catch (err) {
        box.innerHTML = `<div class="alert alert-danger">${esc(err.message)} <button type="button" class="btn btn-ghost btn-sm" onclick="loadAdminComplaints()">Retry</button></div>`;
    }
}

async function loadComplaintStats() {
    try {
        const data = await fetch('/api/complaints/stats').then(r => r.json());
        if (!data.success) return;
        const s = data.stats || {};
        const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v || 0; };
        set('statTotal', s.total);
        set('statUnattended', s.unattended);
        set('statInProgress', (s.contacted || 0) + (s.in_progress || 0));
        set('statResolved', s.resolved);
        set('statEscalated', s.escalated);
    } catch (e) { /* the numbers simply stay as they are */ }
}

function closeComplaintDetail() {
    document.getElementById('complaintDetailModal').style.display = 'none';
}

async function showComplaintDetail(complaintId) {
    const modal = document.getElementById('complaintDetailModal');
    const content = document.getElementById('complaintDetailContent');
    modal.style.display = 'flex';
    content.innerHTML = '<p class="muted"><span class="spinner-mini"></span> Loading complaint…</p>';
    try {
        const [detail, convo] = await Promise.all([
            fetch(`/api/complaints/${encodeURIComponent(complaintId)}`).then(r => r.json()),
            fetch(`/api/complaints/${encodeURIComponent(complaintId)}/messages`).then(r => r.json()),
        ]);
        if (!detail.success) throw new Error(detail.detail || 'Complaint not found');
        const c = detail.complaint;
        const messages = (convo.success && convo.messages) || [];
        const res = c.resolved === true ? 'Tenant confirmed resolved'
            : c.resolved === false ? 'Tenant says not resolved'
            : c.status === 'completed' ? 'Waiting for the tenant to confirm' : '—';
        const opt = (v, label) => `<option value="${v}"${c.status === v ? ' selected' : ''}>${label}</option>`;
        content.innerHTML = `
            <div class="card-header" style="margin-bottom:0.25rem;">
                <h3 style="margin:0;">${esc(c.subject)}</h3>
                <button type="button" class="btn btn-ghost btn-sm" onclick="closeComplaintDetail()">Close</button>
            </div>
            <p class="muted" style="margin:0 0 0.75rem;">${_cBadge(COMPLAINT_STATUS, c.status)} ${_cBadge(COMPLAINT_PRIORITY, c.priority)} · from ${esc(c.tenant_name || c.tenant_id)} · assigned to ${esc(c.assignee_name || c.assignee_id)}</p>
            <dl class="complaint-facts">
                <div><dt>Sent</dt><dd>${esc(_cDate(c.created_at))}</dd></div>
                <div><dt>Last update</dt><dd>${esc(_cDate(c.updated_at)) || '—'}</dd></div>
                <div><dt>Cost</dt><dd>${esc(_cMoney(c.cost))}</dd></div>
                <div><dt>Resolution</dt><dd>${esc(res)}</dd></div>
            </dl>
            ${c.escalated ? `<div class="alert alert-warning">Escalated (level ${esc(c.escalation_level || 0)})${c.escalation_reason ? ': ' + esc(c.escalation_reason) : ''}${c.escalated_at ? ' · ' + esc(_cDate(c.escalated_at)) : ''}</div>` : ''}

            <h4 style="margin:1rem 0 0.5rem;">Conversation</h4>
            <div class="chat-messages" style="height:auto; max-height:260px;">
                ${messages.map(m => `
                    <div class="chat-bubble ${m.mine ? 'mine' : 'theirs'}">
                        <div class="chat-meta">${esc(m.mine ? 'You' : (m.sender_name || m.sender_id))}${m.kind === 'complaint' ? ' · complaint' : ''} · ${esc(_cDate(m.created_at))}</div>
                        <div class="chat-text">${esc(m.message)}</div>
                    </div>`).join('')}
            </div>
            <button type="button" class="btn btn-ghost btn-sm" style="margin-top:0.5rem;" onclick="closeComplaintDetail(); openComplaintHere('${escJs(complaintId)}')"><i class="fas fa-comments" aria-hidden="true"></i>Reply in the conversation</button>

            <h4 style="margin:1.25rem 0 0.5rem;">Update</h4>
            <form id="updateComplaintForm" class="stack">
                <div>
                    <label for="updateStatus">Status</label>
                    <select id="updateStatus" class="form-control">
                        ${opt('unattended', 'Unattended')}${opt('contacted', 'Contacted tenant')}${opt('in_progress', 'In progress')}${opt('completed', 'Completed')}
                    </select>
                    <small class="muted">“Completed” asks the tenant to confirm the problem is fixed.</small>
                </div>
                <div>
                    <label for="updateCost">Cost (₦)</label>
                    <input type="number" id="updateCost" class="form-control" value="${esc(c.cost || 0)}" min="0" step="100">
                    <small class="muted">Leave at 0 if there was no cost. A cost is recorded as an expense when the complaint is completed.</small>
                </div>
                <div>
                    <label for="updateComment">Message to the tenant (optional)</label>
                    <textarea id="updateComment" class="form-control" rows="3" placeholder="For example: The plumber will come on Friday morning."></textarea>
                    <small class="muted">Added to the conversation; the tenant is notified and can reply.</small>
                </div>
                <div><button type="submit" class="btn btn-primary">Save update</button></div>
            </form>
            <div id="updateComplaintResult" style="margin-top:0.5rem;"></div>`;
        document.getElementById('updateComplaintForm').addEventListener('submit', async function (e) {
            e.preventDefault();
            await updateComplaint(complaintId);
        });
    } catch (err) {
        content.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>
            <button type="button" class="btn btn-secondary" onclick="closeComplaintDetail()">Close</button>`;
    }
}

async function updateComplaint(complaintId) {
    const status = document.getElementById('updateStatus').value;
    const cost = parseFloat(document.getElementById('updateCost').value) || 0;
    const comment = document.getElementById('updateComment').value.trim();
    const button = document.querySelector('#updateComplaintForm button[type="submit"]');
    const resultDiv = document.getElementById('updateComplaintResult');
    showButtonSpinner(button);
    try {
        const body = { status, cost };
        if (comment) body.admin_comment = comment;
        const res = await fetch(`/api/complaints/${encodeURIComponent(complaintId)}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        const data = await res.json();
        if (!data.success) throw new Error(data.detail || 'Could not update the complaint');
        showToast(comment ? 'Update saved and sent to the tenant' : 'Update saved', 'success');
        showComplaintDetail(complaintId);
        loadAdminComplaints();
        if (typeof updateNotificationBadge === 'function') updateNotificationBadge();
    } catch (err) {
        resultDiv.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
        hideButtonSpinner(button);
    }
}

// ============================================
// START
// ============================================
document.addEventListener('DOMContentLoaded', function () {
    const page = document.getElementById('complaintsPage');
    if (!page) return;
    const category = page.dataset.category, status = page.dataset.tenantStatus;
    if (category === 'Tenant' && status === 'active') {
        loadComplaintAssignees();
        loadTenantComplaints();
    } else if (['Super Administrator', 'Administrator', 'Sub-Administrator', 'Agent'].includes(category)) {
        loadAdminComplaints();
    }
    // Opened from a link such as /complaints#c=<id>
    const m = /#c=([\w.-]+)/.exec(location.hash);
    if (m) openComplaintHere(m[1]);
});
document.getElementById('complaintDetailModal')?.addEventListener('click', function (e) {
    if (e.target === this) closeComplaintDetail();
});
document.addEventListener('keydown', e => {
    const m = document.getElementById('complaintDetailModal');
    if (e.key === 'Escape' && m && m.style.display === 'flex' && !document.getElementById('complaintWindow')) closeComplaintDetail();
});
