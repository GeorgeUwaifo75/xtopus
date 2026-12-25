// ============================================
// COMMISSIONS (Administrators): what Sub-Administrators and Agents have
// earned on the rent of tenants they processed, and paying it (each payment
// is recorded as a "Commission" expense).
// ============================================
(function () {
    let current = [];      // commissions shown
    const selected = new Set();
    const money = n => '₦' + Number(n || 0).toLocaleString('en-NG', { minimumFractionDigits: 0, maximumFractionDigits: 2 });
    const day = iso => iso ? new Date(String(iso).slice(0, 10) + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—';

    function updateButtons() {
        const unpaidSelected = current.filter(c => selected.has(c._id) && c.status !== 'paid');
        const btn = document.getElementById('paySelectedBtn');
        if (btn) {
            btn.disabled = !unpaidSelected.length;
            btn.textContent = unpaidSelected.length
                ? `Pay selected (${unpaidSelected.length} · ${money(unpaidSelected.reduce((t, c) => t + Number(c.amount || 0), 0))})`
                : 'Pay selected';
        }
    }

    async function loadCommissions() {
        const box = document.getElementById('commissionsContainer');
        if (!box) return;
        const status = document.getElementById('commissionStatus')?.value ?? 'unpaid';
        const staffSel = document.getElementById('commissionStaff');
        const staff = staffSel?.value || '';
        let data;
        try {
            data = await fetch(`/api/admin/commissions?status=${encodeURIComponent(status)}&staff_id=${encodeURIComponent(staff)}`).then(r => r.json());
            if (!data.success) throw new Error(data.detail || 'Could not load commissions');
        } catch (err) {
            box.innerHTML = `<p style="color:var(--danger);">${esc(err.message)}</p>`;
            return;
        }
        current = data.commissions;
        [...selected].forEach(id => { if (!current.some(c => c._id === id && c.status !== 'paid')) selected.delete(id); });
        // accounts filter
        if (staffSel) {
            const keep = staffSel.value;
            staffSel.innerHTML = '<option value="">Everyone</option>' + data.staff.map(s =>
                `<option value="${esc(s.user_id)}">${esc(s.name)} (${esc(s.category === 'Sub-Administrator' ? 'Sub-Admin' : s.category)})</option>`).join('');
            staffSel.value = keep;
        }
        const t = data.totals;
        document.getElementById('commissionTotals').innerHTML = `
            <div><span class="muted">Unpaid</span><strong>${esc(money(t.unpaid))}</strong><small class="muted">${esc(t.unpaid_count)} commission${t.unpaid_count === 1 ? '' : 's'}</small></div>
            <div><span class="muted">Paid so far</span><strong>${esc(money(t.paid))}</strong></div>`;
        if (typeof setNavCount === 'function') setNavCount('navCountCommissions', t.unpaid_count);
        document.getElementById('payAllBtn').disabled = !t.unpaid_count || !data.can_pay;
        document.getElementById('payAllBtn').textContent = staff ? 'Pay all unpaid for this account' : 'Pay all unpaid';

        if (!current.length) {
            box.innerHTML = `<p class="muted">${status === 'unpaid' ? 'No unpaid commissions.' : 'No commissions yet.'} Commissions appear when a tenant processed by a Sub-Administrator or Agent with a commission rate pays rent and it is confirmed.</p>`;
            updateButtons();
            return;
        }
        const unpaidShown = current.filter(c => c.status !== 'paid');
        box.innerHTML = `
            <div style="overflow-x:auto;"><table class="commission-table">
                <thead><tr>
                    <th>${unpaidShown.length && data.can_pay ? '<input type="checkbox" id="commissionSelectAll" aria-label="Select all unpaid">' : ''}</th>
                    <th>Account</th><th>Tenant</th><th>Property</th><th class="num">Rent</th><th class="num">Rate</th><th class="num">Commission</th><th>Earned</th><th>Status</th><th></th>
                </tr></thead>
                <tbody>${current.map(c => {
                    const paid = c.status === 'paid';
                    return `<tr class="${paid ? 'is-paid' : ''}">
                        <td>${!paid && data.can_pay ? `<input type="checkbox" class="commission-check" data-id="${esc(c._id)}" ${selected.has(c._id) ? 'checked' : ''} aria-label="Select commission for ${esc(c.staff_name)}">` : ''}</td>
                        <td><strong>${esc(c.staff_name)}</strong><br><small class="muted">${esc(c.staff_id)} · ${esc(c.staff_category)}</small></td>
                        <td>${esc(c.tenant_name)}<br><small class="muted">${esc(c.tenant_id)}</small></td>
                        <td>${esc(c.property_name || '—')}<br><small class="muted">${esc(day(c.rental_start_date))} – ${esc(day(c.rental_end_date))}</small></td>
                        <td class="num">${esc(money(c.rent_amount))}</td>
                        <td class="num">${esc(Number(c.rate).toLocaleString(undefined, { maximumFractionDigits: 2 }))}%</td>
                        <td class="num"><strong>${esc(money(c.amount))}</strong></td>
                        <td>${esc(day(c.earned_at))}<br><small class="muted">${esc(c.payment_source || '')}</small></td>
                        <td>${paid
                            ? `<span class="pill pill-success">Paid ${esc(day(c.paid_on || c.paid_at))}</span><br><small class="muted">${esc(c.paid_method || '')}${c.paid_reference ? ' · ' + esc(c.paid_reference) : ''}</small>`
                            : '<span class="pill pill-warning">Unpaid</span>'}</td>
                        <td>${!paid && data.can_pay ? `<button type="button" class="btn btn-primary btn-sm" onclick="openPayCommissions('one', '${escJs(c._id)}')">Pay</button>` : ''}</td>
                    </tr>`; }).join('')}</tbody>
            </table></div>`;
        box.querySelectorAll('.commission-check').forEach(cb => cb.addEventListener('change', () => {
            cb.checked ? selected.add(cb.dataset.id) : selected.delete(cb.dataset.id); updateButtons();
        }));
        document.getElementById('commissionSelectAll')?.addEventListener('change', e => {
            unpaidShown.forEach(c => e.target.checked ? selected.add(c._id) : selected.delete(c._id));
            box.querySelectorAll('.commission-check').forEach(cb => { cb.checked = e.target.checked; });
            updateButtons();
        });
        updateButtons();
    }

    // which: 'one' (with an id), 'selected' or 'all' (all unpaid shown, for the chosen account if any)
    function openPayCommissions(which, id) {
        const staff = document.getElementById('commissionStaff')?.value || '';
        let items;
        if (which === 'one') items = current.filter(c => c._id === id);
        else if (which === 'selected') items = current.filter(c => selected.has(c._id) && c.status !== 'paid');
        else items = null;   // every unpaid one: the server decides, the window shows what is in view
        const preview = items || current.filter(c => c.status !== 'paid');
        if (!preview.length && which !== 'all') { showToast('Nothing selected to pay', 'info'); return; }
        const byStaff = {};
        preview.forEach(c => { (byStaff[c.staff_id] = byStaff[c.staff_id] || { name: c.staff_name, total: 0, n: 0 }); byStaff[c.staff_id].total += Number(c.amount || 0); byStaff[c.staff_id].n++; });
        const total = Object.values(byStaff).reduce((t, s) => t + s.total, 0);
        document.getElementById('payCommissionDialog')?.remove();
        const overlay = document.createElement('div');
        overlay.id = 'payCommissionDialog';
        overlay.className = 'xt-modal-overlay';
        overlay.innerHTML = `
            <div class="xt-modal" role="dialog" aria-modal="true" aria-labelledby="pcTitle" style="max-width:520px;">
                <h3 id="pcTitle" style="margin:0 0 0.5rem;">Pay commission</h3>
                ${which === 'all' ? `<p class="muted" style="margin:0 0 0.5rem;">All unpaid commissions${staff ? ' for this account' : ''}${document.getElementById('commissionStatus')?.value === 'unpaid' ? '' : ' (including any not shown in the current view)'}.</p>` : ''}
                <ul class="pay-breakdown">${Object.entries(byStaff).map(([sid, s]) =>
                    `<li><span>${esc(s.name)} <small class="muted">(${esc(sid)} · ${s.n} tenanc${s.n === 1 ? 'y' : 'ies'})</small></span><strong>${esc(money(s.total))}</strong></li>`).join('')}
                    <li class="total"><span>Total</span><strong>${esc(money(total))}</strong></li></ul>
                <form id="pcForm" class="stack">
                    <div class="row" style="gap:0.75rem;">
                        <div style="flex:1; min-width:150px;"><label for="pcMethod">Paid by</label>
                            <select id="pcMethod" class="form-control"><option>Bank transfer</option><option>Cash</option><option>Cheque</option><option>Mobile money</option><option>Other</option></select></div>
                        <div style="flex:1; min-width:150px;"><label for="pcDate">Payment date</label>
                            <input type="date" id="pcDate" class="form-control" value="${new Date().toISOString().slice(0, 10)}" required></div>
                    </div>
                    <label for="pcRef">Reference (optional)</label>
                    <input id="pcRef" class="form-control" maxlength="100" placeholder="e.g. bank transfer reference">
                    <label for="pcNote">Note (optional)</label>
                    <input id="pcNote" class="form-control" maxlength="300">
                    <p class="muted" style="margin:0; font-size:0.85rem;">Each account paid is recorded as a <strong>Commission</strong> expense (it appears in Profit &amp; Loss), and they are notified.</p>
                    <div id="pcResult"></div>
                    <div class="row" style="gap:0.5rem;">
                        <button type="submit" class="btn btn-primary" style="flex:1;">Record payment of ${esc(money(total))}</button>
                        <button type="button" class="btn btn-ghost" data-close>Cancel</button>
                    </div>
                </form>
            </div>`;
        document.body.appendChild(overlay);
        overlay.addEventListener('click', e => { if (e.target === overlay || e.target.closest('[data-close]')) overlay.remove(); });
        overlay.querySelector('#pcForm').addEventListener('submit', async function (e) {
            e.preventDefault();
            const button = this.querySelector('button[type=submit]');
            showButtonSpinner(button);
            const body = { method: overlay.querySelector('#pcMethod').value, paid_on: overlay.querySelector('#pcDate').value,
                           reference: overlay.querySelector('#pcRef').value.trim(), note: overlay.querySelector('#pcNote').value.trim() };
            if (items) body.commission_ids = items.map(c => c._id);
            else { body.all_unpaid = true; if (staff) body.staff_id = staff; }
            try {
                const data = await fetch('/api/admin/commissions/pay', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then(r => r.json());
                if (!data.success) throw new Error(data.detail || 'Could not record the payment');
                overlay.remove();
                showToast(data.message, 'success');
                selected.clear();
                loadCommissions();
                if (typeof loadDashboardStats === 'function') loadDashboardStats();
            } catch (err) {
                overlay.querySelector('#pcResult').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
                hideButtonSpinner(button);
            }
        });
    }

    window.loadCommissions = loadCommissions;
    window.openPayCommissions = openPayCommissions;
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', loadCommissions);
    else loadCommissions();
})();
