// Complaint conversation: the tenant and the staff looking after a
// complaint write to each other here. Replying clears that complaint's
// notifications for you. openComplaint(id) works on every page.
(function () {
    let currentId = null;
    const STATUS = {
        unattended: ['Unattended', 'badge-danger'], contacted: ['Contacted', 'badge-warning'],
        in_progress: ['In progress', 'badge-warning'], completed: ['Completed: awaiting confirmation', 'badge-accent'],
        resolved: ['Resolved', 'badge-success'], not_resolved: ['Not resolved', 'badge-danger'],
    };
    const when = iso => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString('en-NG', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };

    function close() { document.getElementById('complaintWindow')?.remove(); currentId = null; }

    function render(data) {
        const c = data.complaint;
        const [label, cls] = STATUS[c.status] || [c.status, 'badge-accent'];
        document.getElementById('cwTitle').textContent = c.subject || 'Complaint';
        document.getElementById('cwMeta').innerHTML =
            `<span class="badge ${cls}">${esc(label)}</span> ${c.property_name ? '· ' + esc(c.property_name) : ''} · ${data.is_tenant ? 'with ' + esc(c.assignee_name || 'the property team') : 'from ' + esc(c.tenant_name || 'the tenant')}${c.cost > 0 ? ' · cost ₦' + esc(Number(c.cost).toLocaleString('en-NG')) : ''}`;
        const box = document.getElementById('cwMessages');
        box.innerHTML = data.messages.map(m => `
            <div class="chat-bubble ${m.mine ? 'mine' : 'theirs'}">
                <div class="chat-meta">${esc(m.mine ? 'You' : (m.sender_name || m.sender_id))}${m.kind === 'complaint' ? ' · complaint' : (m.role === 'staff' && !m.mine ? ' · staff' : '')} · ${esc(when(m.created_at))}</div>
                <div class="chat-text">${esc(m.message)}</div>
            </div>`).join('');
        box.scrollTop = box.scrollHeight;
        document.getElementById('cwConfirm').hidden = !data.can_confirm;
    }

    async function load() {
        const res = await fetch(`/api/complaints/${encodeURIComponent(currentId)}/messages`);
        const data = await res.json();
        if (!data.success) throw new Error(data.detail || 'Could not open the complaint');
        render(data);
    }

    function cleared() {
        document.querySelectorAll(`[data-complaint-key="${CSS.escape(currentId)}"]`).forEach(el => el.remove());
        if (typeof updateNotificationBadge === 'function') updateNotificationBadge();
    }

    async function send(e) {
        e.preventDefault();
        const input = document.getElementById('cwReply'), button = document.getElementById('cwSend');
        const text = input.value.trim();
        if (!text) return;
        button.disabled = true;
        try {
            const res = await fetch(`/api/complaints/${encodeURIComponent(currentId)}/messages`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message: text })
            });
            const data = await res.json();
            if (!data.success) throw new Error(data.detail || 'Message not sent');
            input.value = '';
            await load();
            cleared();
            if (typeof showToast === 'function') showToast('Message sent', 'success');
        } catch (err) {
            if (typeof showToast === 'function') showToast(err.message, 'error');
        } finally { button.disabled = false; input.focus(); }
    }

    async function confirm(resolved) {
        try {
            const res = await fetch('/api/complaints/confirm_resolution', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ complaint_id: currentId, resolved })
            });
            const data = await res.json();
            if (!data.success) throw new Error(data.detail || 'Could not save');
            await load();
            cleared();
            if (typeof showToast === 'function') showToast(resolved ? 'Thanks, marked as resolved' : 'Sent back as not resolved', 'success');
        } catch (err) { if (typeof showToast === 'function') showToast(err.message, 'error'); }
    }

    window.openComplaint = async function (complaintId) {
        close();
        currentId = complaintId;
        document.getElementById('notificationDropdown')?.classList.remove('show');
        const overlay = document.createElement('div');
        overlay.id = 'complaintWindow';
        overlay.className = 'xt-modal-overlay';
        overlay.innerHTML = `
            <div class="xt-modal chat-modal" role="dialog" aria-modal="true" aria-labelledby="cwTitle">
                <div class="card-header" style="margin-bottom:0.25rem;">
                    <h3 id="cwTitle" style="margin:0;">Complaint</h3>
                    <button type="button" class="btn btn-ghost btn-sm" id="cwClose" aria-label="Close">Close</button>
                </div>
                <p class="muted" id="cwMeta" style="margin:0 0 0.75rem;"></p>
                <div id="cwMessages" class="chat-messages"><p class="muted"><span class="spinner-mini"></span> Loading…</p></div>
                <div id="cwConfirm" class="alert alert-info" style="margin-top:0.75rem;" hidden>
                    Marked as completed. Is the problem fixed?
                    <div class="row" style="gap:0.5rem; margin-top:0.5rem;">
                        <button type="button" class="btn btn-success btn-sm" id="cwYes">Yes, resolved</button>
                        <button type="button" class="btn btn-secondary btn-sm" id="cwNo">No, not resolved</button>
                    </div>
                </div>
                <form id="cwForm" class="chat-form">
                    <textarea id="cwReply" class="form-control" rows="2" maxlength="2000" placeholder="Write a message…" required></textarea>
                    <button type="submit" class="btn btn-primary" id="cwSend">Send</button>
                </form>
            </div>`;
        document.body.appendChild(overlay);
        overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
        document.getElementById('cwClose').addEventListener('click', close);
        document.getElementById('cwForm').addEventListener('submit', send);
        document.getElementById('cwYes').addEventListener('click', () => confirm(true));
        document.getElementById('cwNo').addEventListener('click', () => confirm(false));
        document.getElementById('cwReply').addEventListener('keydown', e => {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) document.getElementById('cwForm').requestSubmit();
        });
        try { await load(); document.getElementById('cwReply').focus(); }
        catch (err) { document.getElementById('cwMessages').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`; }
    };

    document.addEventListener('keydown', e => { if (e.key === 'Escape' && currentId) close(); });

    // News on the open complaint shows up straight away
    document.addEventListener('xt:notification', e => {
        const rd = (e.detail || {}).related_data || {};
        if (currentId && rd.complaint_id === currentId) load().catch(() => {});
    });
})();
