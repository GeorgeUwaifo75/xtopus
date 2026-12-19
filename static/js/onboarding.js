// ============================================
// GETTING-STARTED GUIDE
// Shown on the dashboard after someone's first sign-in: the next steps for
// their kind of account. Steps tick themselves off as the work gets done;
// the person can hide it for now, dismiss it, or reopen it from
// Coy Info -> Getting started.
// ============================================
(function () {
    const slot = () => document.getElementById('onboardingSlot');
    const HIDE_KEY = 'xtOnboardingHidden';
    let guide = null;
    let refreshTimer = null;

    function toast(msg, type) {
        if (typeof showToast === 'function') showToast(msg, type || 'info');
    }
    function e(v) {
        return typeof esc === 'function' ? esc(v) : String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }
    async function call(url, body) {
        const res = await fetch(url, body === undefined ? {} : {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        const data = await res.json();
        if (!data.success) throw new Error(data.detail || 'Something went wrong');
        return data;
    }
    function hiddenForNow() {
        try { return sessionStorage.getItem(HIDE_KEY) === '1'; } catch (err) { return false; }
    }
    function setHidden(v) {
        try { v ? sessionStorage.setItem(HIDE_KEY, '1') : sessionStorage.removeItem(HIDE_KEY); } catch (err) { /* ignore */ }
    }

    function render() {
        const el = slot();
        if (!el) return;
        if (!guide || !guide.show || !guide.steps.length) { el.innerHTML = ''; return; }
        const pct = Math.round(100 * guide.done / guide.total);
        if (hiddenForNow()) {
            el.innerHTML = `
                <div class="onb-bar" id="getting-started">
                    <span><i class="fas fa-list-check" aria-hidden="true"></i> Getting started · ${guide.done} of ${guide.total} done</span>
                    <button type="button" class="btn btn-ghost btn-sm" data-onb="show">Show steps</button>
                </div>`;
            return;
        }
        const first = guide.done === 0;
        const next = guide.steps.find(s => !s.done);
        el.innerHTML = `
            <section class="card section-card onb" id="getting-started" aria-labelledby="onbTitle">
                <div class="onb-head">
                    <div>
                        <h2 id="onbTitle">${guide.all_done ? "You're all set" : first ? 'Welcome to Xtopus! Here’s how to get started' : 'Getting started'}</h2>
                        <p class="muted">${guide.all_done
                            ? 'You’ve done the main steps. You can close this guide; it stays under Coy Info → Getting started.'
                            : 'A few steps to get you going. They tick themselves off as you do them.'}</p>
                    </div>
                    <button type="button" class="onb-close" data-onb="dismiss" aria-label="Dismiss the getting-started guide" title="Dismiss">×</button>
                </div>
                <div class="onb-progress" role="progressbar" aria-valuemin="0" aria-valuemax="${guide.total}" aria-valuenow="${guide.done}" aria-label="Steps done">
                    <span style="width:${pct}%"></span>
                </div>
                <p class="onb-count muted">${guide.done} of ${guide.total} done</p>
                <ol class="onb-steps">
                    ${guide.steps.map((s, i) => `
                    <li class="onb-step${s.done ? ' done' : ''}${next && next.key === s.key ? ' next' : ''}">
                        <button type="button" class="onb-check" data-onb="tick" data-key="${e(s.key)}" aria-pressed="${s.done}"
                            aria-label="${s.done ? 'Done' : 'Mark as done'}: ${e(s.title)}" title="${s.done ? 'Done' : 'Mark as done'}">
                            ${s.done ? '<i class="fas fa-check" aria-hidden="true"></i>' : i + 1}
                        </button>
                        <div class="onb-text">
                            <strong>${e(s.title)}${s.optional ? ' <span class="muted">(optional)</span>' : ''}</strong>
                            <span class="muted">${e(s.text)}</span>
                        </div>
                        ${s.done ? '' : `<button type="button" class="btn ${next && next.key === s.key ? 'btn-primary' : 'btn-secondary'} btn-sm" data-onb="go" data-key="${e(s.key)}">${e(s.label)}</button>`}
                    </li>`).join('')}
                </ol>
                <div class="onb-foot">
                    ${guide.all_done
                        ? '<button type="button" class="btn btn-primary btn-sm" data-onb="dismiss">Close guide</button>'
                        : '<button type="button" class="btn btn-ghost btn-sm" data-onb="hide">Hide for now</button><button type="button" class="btn btn-ghost btn-sm" data-onb="dismiss">Dismiss guide</button>'}
                </div>
            </section>`;
    }

    async function load() {
        if (!slot()) return;
        try {
            guide = await call('/api/onboarding');
            if (!guide.show && location.hash === '#getting-started') return reopen();
            render();
        } catch (err) { /* the guide is optional: stay quiet */ }
    }
    function refreshSoon(ms) {
        if (!guide || !guide.show) return;
        clearTimeout(refreshTimer);
        refreshTimer = setTimeout(load, ms || 1500);
    }

    function go(step) {
        const a = step.action || {};
        if (a.kind === 'tick') return tick(step.key, true);
        if (a.kind === 'link') { location.href = a.target; return; }
        if (a.kind === 'menu') {
            const toggle = document.querySelector(`[onclick*="${a.target}"]`);
            if (toggle) { window.scrollTo({ top: 0, behavior: 'smooth' }); toggle.click(); return; }
        }
        const el = document.getElementById(a.target);
        if (!el) { toast('That isn’t available on your account yet.', 'info'); return; }
        if (a.kind === 'module' && typeof openModule === 'function') openModule(a.target);
        else if (el.classList.contains('module-panel') && el.style.display === 'none' && typeof toggleModule === 'function') toggleModule(a.target);
        if (a.tab && typeof switchTab === 'function' && el.querySelector(`[data-tab="${a.tab}"]`)) switchTab(a.target, a.tab);
        if (typeof goToSection === 'function' && a.kind !== 'module') goToSection(a.target);
        else el.scrollIntoView({ behavior: 'smooth', block: 'start' });
        const field = el.querySelector('input:not([type=hidden]), select, textarea');
        if (field) setTimeout(() => field.focus({ preventScroll: true }), 450);
    }

    async function tick(key, done) {
        try { guide = await call('/api/onboarding/tick', { key, done }); render(); }
        catch (err) { toast(err.message, 'error'); }
    }

    async function dismiss() {
        try {
            await call('/api/onboarding/dismiss', {});
            guide.show = false; setHidden(false); render();
            toast('Guide dismissed. Reopen it any time from Coy Info → Getting started.', 'info');
        } catch (err) { toast(err.message, 'error'); }
    }

    async function reopen(ev) {
        if (!slot()) return true;           // not on the dashboard: follow the link there
        if (ev) ev.preventDefault();
        document.querySelectorAll('.dropdown-menu.show').forEach(m => m.classList.remove('show'));
        try {
            guide = await call('/api/onboarding/reopen', {});
            setHidden(false); render();
            document.getElementById('getting-started')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        } catch (err) { toast(err.message, 'error'); }
        return false;
    }

    document.addEventListener('click', ev => {
        const b = ev.target.closest('[data-onb]');
        if (!b || !guide) return;
        const what = b.dataset.onb;
        const step = guide.steps.find(s => s.key === b.dataset.key);
        if (what === 'go' && step) go(step);
        else if (what === 'tick' && step) tick(step.key, !step.done);
        else if (what === 'dismiss') dismiss();
        else if (what === 'hide') { setHidden(true); render(); }
        else if (what === 'show') { setHidden(false); render(); }
    });
    // Steps tick themselves off: look again after forms are sent, when
    // something happens elsewhere, and when the person comes back to the tab.
    document.addEventListener('submit', () => refreshSoon(2000), true);
    window.addEventListener('xt:notification', () => refreshSoon(800));
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshSoon(300); });

    window.XTOnboarding = { reload: load, reopen };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', load);
    else load();
})();
