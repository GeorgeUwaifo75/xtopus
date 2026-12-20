// Buildings & Properties page: search, filter and page through what you may
// manage, then view / edit / delete (functions from manage-items.js).
(function () {
    const state = { kind: 'buildings', q: '', page: 1, status: 'all', building: '' };
    const PER_PAGE = 10;
    let timer = null, seq = 0;

    const $ = id => document.getElementById(id);
    const money = n => '₦' + Number(n || 0).toLocaleString('en-NG');
    const day = iso => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleDateString('en-NG', { day: 'numeric', month: 'short', year: 'numeric' }); };

    function readHash() {
        const h = new URLSearchParams(location.hash.slice(1));
        if (h.get('tab') === 'properties') state.kind = 'properties';
        state.q = h.get('q') || '';
        state.page = Math.max(1, parseInt(h.get('page') || '1', 10) || 1);
    }
    function writeHash() {
        const h = new URLSearchParams();
        if (state.kind === 'properties') h.set('tab', 'properties');
        if (state.q) h.set('q', state.q);
        if (state.page > 1) h.set('page', state.page);
        history.replaceState(null, '', location.pathname + (h.toString() ? '#' + h : ''));
    }

    function buildingCard(b) {
        const id = escJs(b._id || b.id);
        return `<li class="complaint-item">
            <div class="complaint-head">
                <strong>${esc(b.name)}</strong>
                <span class="badge badge-accent">${esc(b.property_count || 0)} propert${b.property_count === 1 ? 'y' : 'ies'}</span>
            </div>
            <p class="complaint-meta">${esc(b.address || '')}${b.state ? ' · ' + esc(b.state) : ''}${b.country ? ', ' + esc(b.country) : ''} · ${esc(b.unit_type || '')}${b.number_of_units ? ' · ' + esc(b.number_of_units) + ' units' : ''}</p>
            <p class="complaint-meta">Created ${esc(day(b.created_at))}${b.created_by_name ? ' by ' + esc(b.created_by_name) : ''}</p>
            <div class="row" style="gap:0.5rem; margin-top:0.6rem;">
                <button type="button" class="btn btn-secondary btn-sm" onclick="viewBuilding('${id}')">View</button>
                <button type="button" class="btn btn-primary btn-sm" onclick="editBuilding('${id}')">Edit</button>
                <button type="button" class="btn btn-ghost btn-sm" onclick="deleteBuilding('${id}')" ${b.property_count ? 'title="Delete its properties first"' : ''}>Delete</button>
            </div>
        </li>`;
    }

    function propertyCard(p) {
        const id = escJs(p._id || p.id);
        const let_ = p.occupied_by || p.available === false;
        return `<li class="complaint-item">
            <div class="complaint-head">
                <strong>${esc(p.name)}</strong>
                <span class="row" style="gap:0.35rem;"><span class="badge ${let_ ? 'badge-warning' : 'badge-success'}">${let_ ? 'Let' : 'Available'}</span><span class="badge badge-accent">${esc(XTRent.priceLabel(p))}</span></span>
            </div>
            <p class="complaint-meta">${esc(p.building_name || '')}${p.building_state ? ' · ' + esc(p.building_state) : ''}${p.building_country ? ', ' + esc(p.building_country) : ''}${p.occupied_by ? ' · tenant: ' + esc(p.occupant_name || p.occupied_by) : ''}</p>
            <p class="complaint-meta">Created ${esc(day(p.created_at))}${p.created_by_name ? ' by ' + esc(p.created_by_name) : ''}</p>
            <div class="row" style="gap:0.5rem; margin-top:0.6rem;">
                <button type="button" class="btn btn-secondary btn-sm" onclick="viewProperty('${id}')">View</button>
                <button type="button" class="btn btn-primary btn-sm" onclick="editProperty('${id}')">Edit</button>
                <button type="button" class="btn btn-ghost btn-sm" onclick="deleteProperty('${id}')" ${p.occupied_by ? 'title="The tenant must be removed first"' : ''}>Delete</button>
            </div>
        </li>`;
    }

    function pager(page, pages) {
        const nav = $('itemsPager');
        if (pages <= 1) { nav.innerHTML = ''; return; }
        const nums = [];
        for (let i = 1; i <= pages; i++) {
            if (i === 1 || i === pages || Math.abs(i - page) <= 1) nums.push(i);
            else if (nums[nums.length - 1] !== '…') nums.push('…');
        }
        nav.innerHTML = `
            <button type="button" class="btn btn-ghost btn-sm" data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''} aria-label="Previous page">‹ Prev</button>
            ${nums.map(n => n === '…' ? '<span class="muted">…</span>'
                : `<button type="button" class="btn btn-sm ${n === page ? 'btn-primary' : 'btn-ghost'}" data-page="${n}" ${n === page ? 'aria-current="page"' : ''}>${n}</button>`).join('')}
            <button type="button" class="btn btn-ghost btn-sm" data-page="${page + 1}" ${page >= pages ? 'disabled' : ''} aria-label="Next page">Next ›</button>`;
    }

    async function load() {
        const my = ++seq;
        const params = new URLSearchParams({ kind: state.kind, q: state.q, page: state.page, per_page: PER_PAGE });
        if (state.kind === 'properties') { params.set('status', state.status); if (state.building) params.set('building_id', state.building); }
        $('itemsList').setAttribute('aria-busy', 'true');
        try {
            const data = await fetch('/api/admin/manage_items?' + params).then(r => r.json());
            if (my !== seq) return;                       // a newer search is on its way
            if (!data.success) throw new Error(data.detail || 'Could not load');
            state.page = data.page;
            writeHash();
            $(state.kind === 'buildings' ? 'countBuildings' : 'countProperties').textContent = state.q || state.status !== 'all' || state.building ? '' : data.total;
            if (state.kind === 'properties' && data.buildings) {
                const sel = $('itemsBuilding'), keep = state.building;
                sel.innerHTML = '<option value="">All buildings</option>' + data.buildings.map(b => `<option value="${esc(b._id)}">${esc(b.name)}</option>`).join('');
                sel.value = keep;
            }
            const what = state.kind === 'buildings' ? 'building' : 'property';
            const plural = state.kind === 'buildings' ? 'buildings' : 'properties';
            if (!data.total) {
                $('itemsSummary').textContent = '';
                $('itemsList').innerHTML = `<div class="empty-state"><p>${state.q || state.status !== 'all' || state.building ? `No ${plural} match your search.` : `No ${plural} to manage yet.`}</p></div>`;
            } else {
                const from = (data.page - 1) * data.per_page + 1, to = from + data.items.length - 1;
                $('itemsSummary').textContent = `Showing ${from}–${to} of ${data.total} ${data.total === 1 ? what : plural}${state.q ? ` matching “${state.q}”` : ''}`;
                $('itemsList').innerHTML = '<ul class="complaint-list">' + data.items.map(state.kind === 'buildings' ? buildingCard : propertyCard).join('') + '</ul>';
            }
            pager(data.page, data.pages);
        } catch (e) {
            if (my === seq) $('itemsList').innerHTML = `<div class="alert alert-danger">${esc(e.message)}</div>`;
        } finally {
            if (my === seq) $('itemsList').removeAttribute('aria-busy');
        }
    }

    function setKind(kind) {
        state.kind = kind; state.page = 1;
        document.querySelectorAll('.tabs .tab').forEach(t => {
            const on = t.dataset.kind === kind;
            t.classList.toggle('active', on); t.setAttribute('aria-selected', on);
        });
        document.querySelectorAll('.props-only').forEach(el => { el.hidden = kind !== 'properties'; });
        $('itemsQuery').placeholder = kind === 'buildings'
            ? 'Search buildings by name, address or state…'
            : 'Search properties by name, building, location or tenant…';
        load();
    }

    // After view / edit / delete (manage-items.js calls these), refresh the current page
    window.loadBuildingsForManagement = () => { if (state.kind === 'buildings') load(); };
    window.loadPropertiesForManagement = () => { if (state.kind === 'properties') load(); };

    document.addEventListener('DOMContentLoaded', () => {
        readHash();
        $('itemsQuery').value = state.q;
        $('itemsQuery').addEventListener('input', e => {
            clearTimeout(timer);
            timer = setTimeout(() => { state.q = e.target.value.trim(); state.page = 1; load(); }, 300);
        });
        $('itemsStatus').addEventListener('change', e => { state.status = e.target.value; state.page = 1; load(); });
        $('itemsBuilding').addEventListener('change', e => { state.building = e.target.value; state.page = 1; load(); });
        document.querySelectorAll('.tabs .tab').forEach(t => t.addEventListener('click', () => {
            if (t.dataset.kind !== state.kind) { $('itemsQuery').value = ''; state.q = ''; state.status = 'all'; state.building = ''; $('itemsStatus').value = 'all'; setKind(t.dataset.kind); }
        }));
        $('itemsPager').addEventListener('click', e => {
            const b = e.target.closest('[data-page]');
            if (!b || b.disabled) return;
            state.page = parseInt(b.dataset.page, 10);
            load();
            $('panelItems').scrollIntoView({ behavior: 'smooth', block: 'start' });
        });
        setKind(state.kind);
        // the other tab's total, for the count badge
        fetch(`/api/admin/manage_items?kind=${state.kind === 'buildings' ? 'properties' : 'buildings'}&per_page=1`).then(r => r.json()).then(d => {
            if (d.success) $(state.kind === 'buildings' ? 'countProperties' : 'countBuildings').textContent = d.total;
        }).catch(() => {});
    });
})();
