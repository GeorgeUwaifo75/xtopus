// Chat window: opens one conversation (an enquirer and a property's staff)
// from a notification, shows the history and sends a reply. Replying marks
// the conversation's notifications as treated on the server, so the item
// leaves the bell and the dashboard lists.
(function () {
    let current = null;   // { propertyId, withUser }

    function when(iso) {
        const d = new Date(iso);
        return isNaN(d) ? '' : d.toLocaleString('en-NG', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
    }

    function close() {
        document.getElementById('chatWindow')?.remove();
        current = null;
    }

    function render(data) {
        const box = document.getElementById('chatMessages');
        if (!box) return;
        box.innerHTML = data.messages.length ? data.messages.map(m => `
            <div class="chat-bubble ${m.mine ? 'mine' : 'theirs'}">
                <div class="chat-meta">${esc(m.mine ? 'You' : (m.sender_name || m.sender_id))} · ${esc(when(m.created_at))}</div>
                <div class="chat-text">${esc(m.message)}</div>
            </div>`).join('') : '<p class="muted">No messages yet.</p>';
        box.scrollTop = box.scrollHeight;
    }

    async function load() {
        if (!current) return;
        const q = current.withUser ? `?with_user=${encodeURIComponent(current.withUser)}` : '';
        const res = await fetch(`/api/properties/get_conversation/${encodeURIComponent(current.propertyId)}${q}`);
        const data = await res.json();
        if (!data.success) throw new Error(data.detail || 'Could not open the conversation');
        document.getElementById('chatTitle').textContent =
            data.is_staff ? `${data.with_name} · ${data.property_name}` : `${data.property_name}`;
        document.getElementById('chatSubtitle').textContent =
            data.is_staff ? 'Your reply goes to this person only.' : 'Your reply goes to the property team.';
        current.withUser = data.thread_user;
        current.isStaff = data.is_staff;
        render(data);
    }

    async function send(e) {
        e.preventDefault();
        const input = document.getElementById('chatReply');
        const button = document.getElementById('chatSend');
        const text = input.value.trim();
        if (!text || !current) return;
        button.disabled = true;
        try {
            const body = { property_id: current.propertyId, message: text };
            if (current.isStaff) body.to_user_id = current.withUser;
            const res = await fetch('/api/properties/send_property_message', {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
            });
            const data = await res.json();
            if (!data.success) throw new Error(data.detail || 'Message not sent');
            input.value = '';
            await load();
            if (typeof showToast === 'function') showToast('Reply sent', 'success');
            // The conversation is treated now: drop it from the bell and the lists
            document.querySelectorAll(`[data-chat-key="${CSS.escape(current.propertyId + '|' + current.withUser)}"]`).forEach(el => el.remove());
            if (typeof updateNotificationBadge === 'function') updateNotificationBadge();
        } catch (err) {
            if (typeof showToast === 'function') showToast(err.message, 'error');
        } finally {
            button.disabled = false;
            input.focus();
        }
    }

    window.openConversation = async function (propertyId, withUser) {
        close();
        current = { propertyId, withUser: withUser || null };
        const overlay = document.createElement('div');
        overlay.id = 'chatWindow';
        overlay.className = 'xt-modal-overlay';
        overlay.innerHTML = `
            <div class="xt-modal chat-modal" role="dialog" aria-modal="true" aria-labelledby="chatTitle">
                <div class="card-header" style="margin-bottom:0.25rem;">
                    <h3 id="chatTitle" style="margin:0;">Conversation</h3>
                    <button type="button" class="btn btn-ghost btn-sm" id="chatClose" aria-label="Close">Close</button>
                </div>
                <p class="muted" id="chatSubtitle" style="margin:0 0 0.75rem;"></p>
                <div id="chatMessages" class="chat-messages"><p class="muted"><span class="spinner-mini"></span> Loading…</p></div>
                <form id="chatForm" class="chat-form">
                    <textarea id="chatReply" class="form-control" rows="2" maxlength="2000" placeholder="Write a reply…" required></textarea>
                    <button type="submit" class="btn btn-primary" id="chatSend">Send</button>
                </form>
            </div>`;
        document.body.appendChild(overlay);
        overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
        document.getElementById('chatClose').addEventListener('click', close);
        document.getElementById('chatForm').addEventListener('submit', send);
        document.getElementById('chatReply').addEventListener('keydown', e => {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) document.getElementById('chatForm').requestSubmit();
        });
        try {
            await load();
            document.getElementById('chatReply').focus();
        } catch (err) {
            document.getElementById('chatMessages').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
        }
    };

    window.openConversationFromBell = function (propertyId, withUser) {
        document.getElementById('notificationDropdown')?.classList.remove('show');
        window.openConversation(propertyId, withUser);
    };

    document.addEventListener('keydown', e => { if (e.key === 'Escape' && current) close(); });

    // A reply in the open conversation shows up straight away
    document.addEventListener('xt:notification', e => {
        const d = e.detail || {}, rd = d.related_data || {};
        if (current && d.type === 'property_message' && rd.property_id === current.propertyId) load().catch(() => {});
    });
})();
