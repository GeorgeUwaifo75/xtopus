// ============================================
// RENT TERMS - rent per month x number of months = the rental price, and
// rental end dates that follow the number of months
// ============================================
window.XTRent = (function () {
    const naira = n => '₦' + Number(n || 0).toLocaleString('en-NG', { maximumFractionDigits: 2 });
    const pad = n => String(n).padStart(2, '0');
    function endDate(startIso, months) {
        if (!startIso) return '';
        const [y, m, d] = startIso.split('-').map(Number);
        const target = new Date(Date.UTC(y, m - 1 + Number(months || 12), 1));
        const lastDay = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
        target.setUTCDate(Math.min(d, lastDay));
        target.setUTCDate(target.getUTCDate() - 1);
        return `${target.getUTCFullYear()}-${pad(target.getUTCMonth() + 1)}-${pad(target.getUTCDate())}`;
    }
    function longDate(iso) {
        if (!iso) return '';
        const [y, m, d] = iso.split('-').map(Number);
        return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
    }
    function monthOptions(selected) {
        const sel = Number(selected) || 12;
        return Array.from({ length: 12 }, (_, i) => i + 1)
            .map(n => `<option value="${n}"${n === sel ? ' selected' : ''}>${n} month${n > 1 ? 's' : ''}</option>`).join('');
    }
    const cache = {};
    async function terms(propertyId) {
        if (!propertyId) return null;
        if (!cache[propertyId]) {
            cache[propertyId] = fetch(`/api/admin/property_terms/${encodeURIComponent(propertyId)}`)
                .then(r => r.json()).then(d => (d.success ? d : null)).catch(() => null);
        }
        return cache[propertyId];
    }
    // Keep a rent-per-month input, a months list and a total display in step
    function bindRentFields(monthlyEl, monthsEl, totalEl) {
        if (!monthlyEl || !monthsEl || !totalEl) return;
        const update = () => {
            const months = Number(monthsEl.value) || 12;
            const monthly = Number(monthlyEl.value) || 0;
            totalEl.textContent = monthly ? `${naira(monthly * months)} for ${months} month${months > 1 ? 's' : ''}` : '—';
        };
        monthlyEl.addEventListener('input', update);
        monthsEl.addEventListener('change', update);
        monthlyEl.form?.addEventListener('reset', () => setTimeout(update, 0));
        update();
    }
    // When a start date is picked, fill in the end date from the property's
    // number of months (end = start + months - 1 day)
    function linkDates(startEl, endEl, propertyId, opts = {}) {
        if (!startEl || !endEl) return;
        let hint = opts.hint || endEl.parentNode.querySelector('.rent-period-hint');
        if (!hint) {
            hint = document.createElement('small');
            hint.className = 'rent-period-hint muted';
            hint.style.display = 'block';
            hint.style.marginTop = '0.25rem';
            endEl.insertAdjacentElement('afterend', hint);
        }
        const pid = () => (typeof propertyId === 'function' ? propertyId() : propertyId);
        async function update(fromStart) {
            const t = await terms(pid());
            const months = (t && t.rent_months) || opts.months || 12;
            if (startEl.value) {
                endEl.min = startEl.value;
                if (fromStart !== false || !endEl.value) endEl.value = endDate(startEl.value, months);
            }
            hint.textContent = t
                ? `${months} month${months > 1 ? 's' : ''} at ${naira(t.monthly_price)} a month (${naira(t.total)})${endEl.value ? ' · ends ' + longDate(endEl.value) : ''}`
                : (startEl.value ? `${months} months · ends ${longDate(endEl.value)}` : '');
        }
        startEl.addEventListener('change', () => update(true));
        endEl.addEventListener('change', () => update(false));
        opts.propertySelect?.addEventListener('change', () => update(true));
        update(!endEl.value);
        return update;
    }
    // "₦600,000 for 12 months" (older properties without months count as 12)
    function priceLabel(p) {
        const months = Number(p && p.rent_months) || 12;
        return `${naira(p && p.price)} for ${months} month${months > 1 ? 's' : ''}`;
    }
    function rentDetail(p) {
        const months = Number(p && p.rent_months) || 12;
        const monthly = Number(p && p.monthly_price) || (Number(p && p.price) / months);
        return `${naira(monthly)} a month × ${months} month${months > 1 ? 's' : ''} = ${naira(p && p.price)}`;
    }
    return { naira, endDate, monthOptions, terms, bindRentFields, linkDates, priceLabel, rentDetail };
})();

// ============================================
// CHANGE A TENANCY'S DATES (Administrators). The tenant's agreement for the
// property (signed or awaiting signature) is updated to the same dates.
// ============================================
async function openTenancyDates(userId) {
    let t;
    try {
        t = await fetch(`/api/admin/tenancy/${encodeURIComponent(userId)}`).then(r => r.json());
        if (!t.success) throw new Error(t.detail || 'Could not load the tenancy');
    } catch (err) { showToast(err.message, 'error'); return; }
    document.getElementById('tenancyDatesDialog')?.remove();
    const day = iso => iso ? new Date(String(iso).slice(0, 10) + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—';
    const agr = t.agreement;
    const overlay = document.createElement('div');
    overlay.id = 'tenancyDatesDialog';
    overlay.className = 'xt-modal-overlay';
    overlay.style.zIndex = '10050';
    overlay.innerHTML = `
        <div class="xt-modal" role="dialog" aria-modal="true" aria-labelledby="tdTitle" style="max-width:480px;">
            <h3 id="tdTitle" style="margin:0 0 0.25rem;">Change rental dates</h3>
            <p class="muted" style="margin:0 0 0.75rem;">${esc(t.tenant_name)} · ${esc(t.property_name)}<br>Now: ${esc(day(t.start_date))} to ${esc(day(t.end_date))}</p>
            <form id="tdForm" class="stack">
                <div class="row" style="gap:0.75rem;">
                    <div style="flex:1; min-width:140px;"><label for="tdStart">Start date</label><input type="date" id="tdStart" class="form-control" required value="${esc(String(t.start_date || '').slice(0, 10))}"></div>
                    <div style="flex:1; min-width:140px;"><label for="tdEnd">End date</label><input type="date" id="tdEnd" class="form-control" required value="${esc(String(t.end_date || '').slice(0, 10))}"></div>
                </div>
                <p class="muted" style="margin:0; font-size:0.85rem;">${agr
                    ? (agr.signed ? 'The tenant’s <strong>signed agreement</strong> will be updated to these dates, and they’ll be told.'
                                  : 'The agreement awaiting their signature will be updated to these dates.')
                    : 'There’s no agreement for this tenancy yet; only the tenancy dates change.'}</p>
                <div id="tdResult"></div>
                <div class="row" style="gap:0.5rem;">
                    <button type="submit" class="btn btn-primary" style="flex:1;">Save dates</button>
                    <button type="button" class="btn btn-ghost" data-close>Cancel</button>
                </div>
            </form>
        </div>`;
    document.body.appendChild(overlay);
    overlay.addEventListener('click', e => { if (e.target === overlay || e.target.closest('[data-close]')) overlay.remove(); });
    const start = document.getElementById('tdStart'), end = document.getElementById('tdEnd');
    // A new start date suggests the end from the property's number of months; the end stays editable
    if (window.XTRent) XTRent.linkDates(start, end, t.property_id);
    document.getElementById('tdForm').addEventListener('submit', async function (e) {
        e.preventDefault();
        const button = this.querySelector('button[type=submit]');
        showButtonSpinner(button);
        try {
            const data = await fetch('/api/admin/update_tenancy_dates', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ user_id: userId, start_date: start.value, end_date: end.value })
            }).then(r => r.json());
            if (!data.success) throw new Error(data.detail || 'Could not save the new dates');
            overlay.remove();
            showToast(data.message, 'success');
            ['loadTenantsReport', 'loadAgreementsList', 'loadPropertiesForManagement'].forEach(fn => {
                if (typeof window[fn] === 'function') { try { window[fn](); } catch (err) { /* ignore */ } }
            });
        } catch (err) {
            document.getElementById('tdResult').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
            hideButtonSpinner(button);
        }
    });
}
