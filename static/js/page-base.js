    // ============================================
    // DROPDOWN TOGGLE FUNCTIONS (Mobile Friendly)
    // ============================================
    
    function toggleDropdown(event, dropdownId) {
        event.preventDefault();
        event.stopPropagation();
        
        const dropdown = document.getElementById(dropdownId);
        if (!dropdown) return;
        
        // Find the chevron icon for this dropdown
        const toggle = event.currentTarget;
        const chevron = toggle.querySelector('.chevron');
        
        // Close all other dropdowns
        document.querySelectorAll('.dropdown-menu').forEach(function(menu) {
            if (menu.id !== dropdownId) {
                menu.classList.remove('show');
                // Reset chevron for other dropdowns
                const otherToggle = menu.closest('.dropdown').querySelector('.dropdown-toggle');
                if (otherToggle) {
                    const otherChevron = otherToggle.querySelector('.chevron');
                    if (otherChevron) otherChevron.classList.remove('open');
                }
            }
        });
        
        // Toggle this dropdown
        dropdown.classList.toggle('show');
        
        // Toggle chevron rotation
        if (chevron) {
            chevron.classList.toggle('open');
        }
        
        // On mobile, close the menu when a dropdown item is clicked
        if (window.innerWidth <= 768) {
            const items = dropdown.querySelectorAll('.dropdown-item');
            items.forEach(function(item) {
                item.addEventListener('click', function() {
                    dropdown.classList.remove('show');
                    if (chevron) chevron.classList.remove('open');
                    // Also close the main mobile menu
                    const menu = document.getElementById('navMenu');
                    if (menu) {
                        menu.classList.remove('mobile-open');
                        const toggle = document.querySelector('.nav-toggle');
                        if (toggle) {
                            const icon = toggle.querySelector('i');
                            if (icon) icon.className = 'fas fa-bars';
                        }
                    }
                });
            });
        }
    }
    
    // Close dropdowns when clicking outside
    document.addEventListener('click', function(event) {
        document.querySelectorAll('.dropdown-menu').forEach(function(menu) {
            const parent = menu.closest('.dropdown');
            if (parent && !parent.contains(event.target)) {
                menu.classList.remove('show');
                const chevron = parent.querySelector('.chevron');
                if (chevron) chevron.classList.remove('open');
            }
        });
    });
    
    // Close dropdowns when pressing Escape
    document.addEventListener('keydown', function(event) {
        if (event.key === 'Escape') {
            document.querySelectorAll('.dropdown-menu.show').forEach(function(menu) {
                menu.classList.remove('show');
                const parent = menu.closest('.dropdown');
                if (parent) {
                    const chevron = parent.querySelector('.chevron');
                    if (chevron) chevron.classList.remove('open');
                }
            });
        }
    });

    // ============================================
    // MENU TOGGLE (Hamburger) - FINAL FIX
    // ============================================

    function toggleMenu(event) {
        if (event) {
            event.preventDefault();
            event.stopPropagation();
        }
        
        const menu = document.getElementById('navMenu');
        const toggle = document.querySelector('.nav-toggle');
        
        if (menu) {
            // Toggle the 'mobile-open' class
            menu.classList.toggle('mobile-open');
            
            // Change hamburger icon based on state
            if (toggle) {
                const icon = toggle.querySelector('i');
                if (menu.classList.contains('mobile-open')) {
                    icon.className = 'fas fa-times';
                    console.log('Menu opened - showing X');
                } else {
                    icon.className = 'fas fa-bars';
                    console.log('Menu closed - showing bars');
                }
            }
        }
    }

    // Close menu when clicking outside
    document.addEventListener('click', function(event) {
        const menu = document.getElementById('navMenu');
        const toggle = document.querySelector('.nav-toggle');
        const navContainer = document.querySelector('.nav-container');
        
        if (menu && toggle && window.innerWidth <= 768) {
            // Check if click is outside the nav container
            if (navContainer && !navContainer.contains(event.target)) {
                menu.classList.remove('mobile-open');
                const icon = toggle.querySelector('i');
                if (icon) icon.className = 'fas fa-bars';
                console.log('Menu closed by outside click');
            }
        }
    });

    // Close menu on resize to desktop
    window.addEventListener('resize', function() {
        if (window.innerWidth > 768) {
            const menu = document.getElementById('navMenu');
            const toggle = document.querySelector('.nav-toggle');
            if (menu) {
                menu.classList.remove('mobile-open');
            }
            if (toggle) {
                const icon = toggle.querySelector('i');
                if (icon) icon.className = 'fas fa-bars';
            }
        }
    });


// ============================================
// REPORT FUNCTIONS
// ============================================

function showReport(reportType) {
    const reportNames = {
        // EXISTING - Now will fetch data from API
        'tenants': 'All Tenants Report',
        'commissions': 'Commissions Report',
        'agents': 'All Agents Report',
        'buildings': 'Buildings Report',
        'properties': 'Properties Report',
        // NEW
        'complaints': 'All Complaints Report',
        'rents_due': 'All Rents Due Report',
        'pending_rents': 'All Pending Rents Report',
        'paid_rents': 'All Paid Rents Report',
        'additional_expenses': 'All Additional Expenses Report',
        'pl': 'Profit & Loss Report'
    };
    
    const reportIcons = {
        // EXISTING
        'tenants': '🧑‍🤝‍🧑',
        'commissions': '💼',
        'agents': '👥',
        'buildings': '🏗️',
        'properties': '🏠',
        // NEW
        'complaints': '⚠️',
        'rents_due': '⏰',
        'pending_rents': '❗',
        'paid_rents': '✅',
        'additional_expenses': '💰',
        'pl': '📊'
    };
    
    showSpinner('Loading Report...', `Generating ${reportNames[reportType] || 'Report'}`);
    
    // Close the dropdown first
    document.querySelectorAll('.dropdown-menu.show').forEach(function(menu) {
        menu.classList.remove('show');
        const parent = menu.closest('.dropdown');
        if (parent) {
            const chevron = parent.querySelector('.chevron');
            if (chevron) chevron.classList.remove('open');
        }
    });
    
    // Close the main menu on mobile
    const mainMenu = document.getElementById('navMenu');
    if (mainMenu && window.innerWidth <= 768) {
        mainMenu.classList.remove('mobile-open');
        const toggle = document.querySelector('.nav-toggle');
        if (toggle) {
            const icon = toggle.querySelector('i');
            if (icon) icon.className = 'fas fa-bars';
        }
    }
    
    // ALL reports now fetch data from API (no more toast notifications)
    fetchReportData(reportType);
}

async function fetchReportData(reportType) {
    try {
        const response = await fetch(`/api/admin/reports/${reportType}`);
        const data = await response.json();
        
        hideSpinner();
        
        if (data.success) {
            // Display report in a modal
            displayReportModal(reportType, data);
        } else {
            showToast('❌ Failed to load report: ' + (data.detail || 'Unknown error'), 'error');
        }
    } catch (error) {
        hideSpinner();
        showToast('❌ Error loading report: ' + error.message, 'error');
    }
}

function displayReportModal(reportType, data) {
    // Create or get modal container
    let modal = document.getElementById('reportModal');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'reportModal';
        modal.style.cssText = `
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.5);
            z-index: 99999;
            justify-content: center;
            align-items: center;
            backdrop-filter: blur(4px);
        `;
        document.body.appendChild(modal);
    }
    
    const reportTitles = {
        'tenants': 'All Tenants',
        'commissions': 'Commissions',
        'agents': 'All Agents',
        'buildings': 'The Buildings',
        'properties': 'The Properties',
        'complaints': 'All Complaints',
        'rents_due': 'All Rents Due',
        'pending_rents': 'All Pending Rents',
        'paid_rents': 'All Paid Rents',
        'additional_expenses': 'All Additional Expenses',
        'pl': 'Profit & Loss Report'
    };
    
    modal.innerHTML = `
        <div style="background:white; border-radius:12px; max-width:900px; width:95%; max-height:90vh; overflow-y:auto; padding:2rem; position:relative; animation:scaleIn 0.3s ease;">
            <button onclick="closeReportModal()" style="position:absolute; top:1rem; right:1rem; background:var(--danger); color:white; border:none; border-radius:50%; width:35px; height:35px; cursor:pointer; font-size:1.2rem;">×</button>
            
            <h2 style="color:var(--accent); margin-top:0; display:flex; align-items:center; gap:0.75rem;"><span>${esc(reportTitles[reportType] || 'Report')}</span>
                <span style="font-size:0.8rem; color:var(--muted); font-weight:normal; margin-left:auto;">
                    ${esc(new Date().toLocaleDateString())}
                </span>
            </h2>
            
            <div class="report-summary" style="background:var(--surface-2); padding:1rem; border-radius:8px; margin:1rem 0;">
                <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap:1rem;">
                    <div><strong>Total Records:</strong> <span style="color:var(--accent);">${esc(data.count || data.data?.length || 0)}</span></div>
                    ${data.summary ? `<div><strong>Summary:</strong> ${esc(data.summary)}</div>` : ''}
                    ${data.totals ? `
                        <div><strong>Income:</strong> <span style="color:var(--success);">₦${esc(data.totals.income.toLocaleString())}</span></div>
                        <div><strong>Expenses:</strong> <span style="color:var(--danger);">₦${esc(data.totals.expenses.toLocaleString())}</span></div>
                        <div><strong>Profit:</strong> <span style="color:${esc(data.totals.profit >= 0 ? 'var(--success)' : 'var(--danger)')};">₦${esc(data.totals.profit.toLocaleString())}</span></div>
                    ` : ''}
                </div>
            </div>
            
            <div id="reportContent" style="margin-top:1rem;">
                ${renderReportContent(reportType, data)}
            </div>
            
            <div style="margin-top:1rem; display:flex; gap:0.5rem; flex-wrap:wrap;">
                <button onclick="closeReportModal()" class="btn btn-secondary">Close</button>
                <button onclick="exportReport('${escJs(reportType)}')" class="btn btn-primary" style="background:var(--success);">📥 Export CSV</button>
                <button onclick="exportReportFile('${escJs(reportType)}', 'xlsx', this)" class="btn btn-primary" style="background:#1D6F42;">📊 Export Excel</button>
                <button onclick="exportReportFile('${escJs(reportType)}', 'pdf', this)" class="btn btn-primary" style="background:#B3261E;">📄 Export PDF</button>
            </div>
        </div>
    `;
    
    modal.style.display = 'flex';
}

function renderReportContent(reportType, data) {
    const items = data.data || data.records || [];
    
    if (!items || items.length === 0) {
        return `<div style="text-align:center; padding:2rem; color:var(--muted);">No records found for this report.</div>`;
    }
    
    let html = '<div style="overflow-x:auto;"><table style="width:100%; border-collapse:collapse; font-size:0.9rem;">';
    
    // Build table headers based on report type
    let headers = [];
    let rows = [];
    
    switch(reportType) {
        case 'commissions': {
            const naira = v => '₦' + Number(v || 0).toLocaleString('en-NG', { maximumFractionDigits: 2 });
            const d = iso => iso ? String(iso).slice(0, 10) : '—';
            headers = ['#', 'Account', 'Tenant', 'Property', 'Rent', 'Rate', 'Commission', 'Earned', 'Status', 'Paid on', 'Reference'];
            rows = items.map((c, i) => [
                i + 1,
                `${esc(c.staff_name)}<br><small style="color:var(--muted);">${esc(c.staff_id)} · ${esc(c.staff_category)}</small>`,
                `${esc(c.tenant_name)}<br><small style="color:var(--muted);">${esc(c.tenant_id)}</small>`,
                esc(c.property_name || '—'),
                esc(naira(c.rent_amount)),
                esc(Number(c.rate) + '%'),
                `<strong>${esc(naira(c.amount))}</strong>`,
                esc(d(c.earned_at)),
                c.status === 'paid' ? '<span style="color:var(--success-ink);">Paid</span>' : '<span style="color:var(--warning-ink);">Unpaid</span>',
                esc(c.status === 'paid' ? d(c.paid_on || c.paid_at) : '—'),
                esc(c.status === 'paid' ? [c.paid_method, c.paid_reference].filter(Boolean).join(' · ') : '')
            ]);
            break;
        }
        case 'tenants': {
            const tone = { active: 'success', pending_agreement: 'warning', pending_payment: 'warning' };
            headers = ['#', 'Tenant', 'Contact', 'Property', 'Rent', 'Tenancy period', 'Status'];
            rows = items.map((item, i) => {
                const t = tone[item.status] || 'danger';
                return [
                    i + 1,
                    `${esc(item.tenant_name)}<br><small style="color:var(--muted);">${esc(item.user_id)}</small>`,
                    `${esc(item.email || '')}${item.phone ? '<br><small>' + esc(item.phone) + '</small>' : ''}`,
                    `${esc(item.property_name || '—')}${item.building_name ? '<br><small style="color:var(--muted);">' + esc(item.building_name) + '</small>' : ''}`,
                    esc('₦' + Number(item.rent_amount || 0).toLocaleString()),
                    esc(item.rental_start_date && item.rental_end_date ? `${item.rental_start_date} to ${item.rental_end_date}` : '—'),
                    `<span style="background:var(--${t}-tint); color:var(--${t}-ink); padding:0.2rem 0.6rem; border-radius:12px; font-size:0.75rem; white-space:nowrap;">${esc(item.status_label || item.status)}</span>`
                ];
            });
            break;
        }

        case 'agents':
            headers = ['#', 'Agent Name', 'Email', 'Phone', 'Properties', 'Tenants', 'Status', 'Created'];
            rows = items.map((item, i) => [
                i + 1,
                esc(item.name || item.user_id || 'Unknown'),
                esc(item.email || 'N/A'),
                esc(item.phone || 'N/A'),
                esc(item.property_count || 0),
                esc(item.tenant_count || 0),
                `<span style="background:${esc(item.status === 'Active' ? 'var(--success-tint)' : 'var(--danger-tint)')}; color:${esc(item.status === 'Active' ? 'var(--success-ink)' : 'var(--danger-ink)')}; padding:0.2rem 0.6rem; border-radius:12px; font-size:0.75rem;">${esc(item.status || 'Unknown')}</span>`,
                esc(item.created_at ? new Date(item.created_at).toLocaleDateString() : 'N/A')
            ]);
            break;
            
        case 'buildings':
            headers = ['#', 'Building Name', 'Address', 'State', 'Units', 'Properties', 'Available', 'Occupied'];
            rows = items.map((item, i) => [
                i + 1,
                esc(item.name || 'Unknown'),
                esc(item.address || 'N/A'),
                esc(item.state || 'N/A'),
                esc(item.number_of_units || 0),
                esc(item.property_count || 0),
                `<span style="color:var(--success);">${esc(item.available_count || 0)}</span>`,
                `<span style="color:var(--danger);">${esc(item.occupied_count || 0)}</span>`
            ]);
            break;
            
        case 'properties':
            headers = ['#', 'Property Name', 'Building', 'Price', 'Status', 'Occupant', 'Created By'];
            rows = items.map((item, i) => [
                i + 1,
                esc(item.name || 'Unknown'),
                esc(item.building_name || 'N/A'),
                `₦${Number(item.price || 0).toLocaleString()}`,
                `<span style="background:${esc(item.available ? 'var(--success-tint)' : 'var(--danger-tint)')}; color:${esc(item.available ? 'var(--success-ink)' : 'var(--danger-ink)')}; padding:0.2rem 0.6rem; border-radius:12px; font-size:0.75rem;">${esc(item.available ? 'Available' : 'Occupied')}</span>`,
                esc(item.occupant || 'Vacant'),
                esc(item.created_by || 'Unknown')
            ]);
            break;
            
        case 'complaints':
            headers = ['#', 'User', 'Subject', 'Status', 'Created'];
            rows = items.map((item, i) => [
                i + 1,
                esc(item.user_id || item.created_by || 'Unknown'),
                esc(item.subject || item.title || 'No subject'),
                `<span style="background:${esc(item.status === 'resolved' ? 'var(--success-tint)' : item.status === 'escalated' ? 'var(--warning-tint)' : 'var(--danger-tint)')}; color:${esc(item.status === 'resolved' ? 'var(--success-ink)' : item.status === 'escalated' ? 'var(--warning-ink)' : 'var(--danger-ink)')}; padding:0.2rem 0.6rem; border-radius:12px; font-size:0.75rem;">${esc(item.status || 'Open')}</span>`,
                esc(item.created_at ? new Date(item.created_at).toLocaleDateString() : 'N/A')
            ]);
            break;
            
        case 'rents_due':
        case 'pending_rents':
        case 'paid_rents':
            headers = ['#', 'Tenant', 'Property', 'Amount', 'Due Date', 'Status'];
            rows = items.map((item, i) => [
                i + 1,
                esc(item.tenant_name || item.user_id || 'Unknown'),
                esc(item.property_name || 'N/A'),
                `₦${Number(item.amount || item.rent_amount || 0).toLocaleString()}`,
                esc(item.due_date || item.rental_end_date || 'N/A'),
                `<span style="background:${esc(item.status === 'paid' ? 'var(--success-tint)' : item.status === 'overdue' ? 'var(--danger-tint)' : 'var(--warning-tint)')}; color:${esc(item.status === 'paid' ? 'var(--success-ink)' : item.status === 'overdue' ? 'var(--danger-ink)' : 'var(--warning-ink)')}; padding:0.2rem 0.6rem; border-radius:12px; font-size:0.75rem;">${esc(item.status || 'Pending')}</span>`
            ]);
            break;
            
        case 'additional_expenses':
            headers = ['#', 'Description', 'Category', 'Amount', 'Date', 'Status'];
            rows = items.map((item, i) => [
                i + 1,
                esc(item.description || item.name || 'N/A'),
                esc(item.category || 'General'),
                `₦${Number(item.amount || 0).toLocaleString()}`,
                esc(item.date ? new Date(item.date).toLocaleDateString() : 'N/A'),
                esc(item.status || 'Pending')
            ]);
            break;
            
        case 'pl':
            headers = ['#', 'Category', 'Description', 'Amount', 'Type', 'Date'];
            rows = items.map((item, i) => [
                i + 1,
                esc(item.category || 'General'),
                esc(item.description || item.name || 'N/A'),
                `₦${Number(item.amount || 0).toLocaleString()}`,
                `<span style="color:${esc(item.type === 'income' ? 'var(--success)' : 'var(--danger)')};">${esc(item.type || 'Expense')}</span>`,
                esc(item.date ? new Date(item.date).toLocaleDateString() : 'N/A')
            ]);
            break;
            
        default:
            headers = Object.keys(items[0] || {});
            rows = items.map(item => headers.map(key => esc(item[key] || 'N/A')));
    }
    
    // Build table
    html += '<thead><tr style="background:var(--accent-tint);">';
    headers.forEach(h => {
        html += `<th style="padding:0.75rem; text-align:left; border-bottom:2px solid var(--accent); font-weight:600; color:var(--ink-2);">${h}</th>`;
    });
    html += '</tr></thead><tbody>';
    
    rows.forEach(row => {
        html += '<tr style="border-bottom:1px solid var(--border);">';
        row.forEach(cell => {
            html += `<td style="padding:0.75rem; color:var(--ink-2);">${cell}</td>`;
        });
        html += '</tr>';
    });
    
    html += '</tbody></table></div>';
    
    return html;
}

function closeReportModal() {
    const modal = document.getElementById('reportModal');
    if (modal) modal.style.display = 'none';
}

// The report table as plain text: headers, rows, and the report's title/summary
function readReportTable() {
    const content = document.getElementById('reportContent');
    const table = content && content.querySelector('table');
    if (!table) return null;
    // Lines inside a cell (name / user ID, property / building) become "a · b"
    const clean = el => (el.innerText || el.textContent).split(/\n+/).map(x => x.replace(/\s+/g, ' ').trim()).filter(Boolean).join(' · ');
    const headers = [...table.querySelectorAll('thead th')].map(clean);
    const rows = [...table.querySelectorAll('tbody tr')]
        .map(tr => [...tr.querySelectorAll('td')].map(clean))
        .filter(r => r.length && !(r.length === 1 && headers.length > 1));   // skip "no data" rows
    const title = (document.querySelector('#reportModal h2 > span')?.textContent || 'Report').trim();
    const summary = (document.querySelector('#reportModal .report-summary')?.textContent || '').replace(/\s+/g, ' ').trim();
    return { headers: headers.length ? headers : (rows.shift() || []), rows, title, summary };
}

function _downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportReport(reportType) {
    const t = readReportTable();
    if (!t || !t.headers.length) { showToast('❌ No data to export', 'error'); return; }
    // Quote every cell; a leading = + - @ is neutralised so spreadsheets don't run it as a formula
    const q = v => { let s = String(v); if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; return '"' + s.replace(/"/g, '""') + '"'; };
    const csv = '\ufeff' + [t.headers, ...t.rows].map(r => r.map(q).join(',')).join('\r\n');
    _downloadBlob(new Blob([csv], { type: 'text/csv;charset=utf-8' }), `${reportType}_report_${new Date().toISOString().slice(0, 10)}.csv`);
    showToast('✅ Report exported successfully!', 'success');
}

// Excel (.xlsx) or PDF, built by the server from the table on screen
async function exportReportFile(reportType, format, button) {
    const t = readReportTable();
    if (!t || !t.headers.length) { showToast('❌ No data to export', 'error'); return; }
    if (button) showButtonSpinner(button);
    try {
        const res = await fetch('/api/admin/reports/export', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ format, ...t })
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || 'Export failed');
        }
        const blob = await res.blob();
        const name = (res.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/);
        _downloadBlob(blob, name ? name[1] : `${reportType}_report.${format}`);
        showToast(`✅ ${format === 'pdf' ? 'PDF' : 'Excel'} report downloaded`, 'success');
    } catch (err) {
        showToast(`❌ ${err.message}`, 'error');
    } finally {
        if (button) hideButtonSpinner(button);
    }
}


    // ============================================
    // DATABASE FUNCTIONS (Super Admin only)
    // ============================================
    
    async function backupDatabase() {
        if (!confirm('Are you sure you want to backup the database? This will download a copy of all data.')) {
            return;
        }
        
        showSpinner('Backing up Database...', 'Please wait while we create a backup');
        
        try {
            const response = await fetch('/api/admin/backup_database');
            const data = await response.json();
            
            hideSpinner();
            
            if (data.success) {
                // Create a download link for the backup file
                const blob = new Blob([JSON.stringify(data.data, null, 2)], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `xtopus_backup_${new Date().toISOString().slice(0,10)}.json`;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                URL.revokeObjectURL(url);
                
                showToast('✅ Database backup created successfully!', 'success');
            } else {
                showToast('❌ Backup failed: ' + (data.detail || 'Unknown error'), 'error');
            }
        } catch (error) {
            hideSpinner();
            showToast('❌ Error creating backup: ' + error.message, 'error');
        }
        
        // Close dropdown
        document.querySelectorAll('.dropdown-menu.show').forEach(function(menu) {
            menu.classList.remove('show');
            const parent = menu.closest('.dropdown');
            if (parent) {
                const chevron = parent.querySelector('.chevron');
                if (chevron) chevron.classList.remove('open');
            }
        });
    }
    
    async function restoreDatabase() {
        // Create a file input
        const fileInput = document.createElement('input');
        fileInput.type = 'file';
        fileInput.accept = '.json';
        
        fileInput.onchange = async function(event) {
            const file = event.target.files[0];
            if (!file) return;
            
            if (!confirm('WARNING: Restoring will overwrite all existing data. Are you sure you want to continue?')) {
                return;
            }
            
            showSpinner('Restoring Database...', 'Please wait while we restore from backup');
            
            try {
                const reader = new FileReader();
                reader.onload = async function(e) {
                    try {
                        const data = JSON.parse(e.target.result);
                        
                        const response = await fetch('/api/admin/restore_database', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify(data)
                        });
                        
                        const result = await response.json();
                        hideSpinner();
                        
                        if (result.success) {
                            showToast('✅ Database restored successfully!', 'success');
                            setTimeout(function() {
                                location.reload();
                            }, 2000);
                        } else {
                            showToast('❌ Restore failed: ' + (result.detail || 'Unknown error'), 'error');
                        }
                    } catch (parseError) {
                        hideSpinner();
                        showToast('❌ Invalid backup file format', 'error');
                    }
                };
                reader.readAsText(file);
            } catch (error) {
                hideSpinner();
                showToast('❌ Error restoring database: ' + error.message, 'error');
            }
        };
        
        fileInput.click();
        
        // Close dropdown
        document.querySelectorAll('.dropdown-menu.show').forEach(function(menu) {
            menu.classList.remove('show');
            const parent = menu.closest('.dropdown');
            if (parent) {
                const chevron = parent.querySelector('.chevron');
                if (chevron) chevron.classList.remove('open');
            }
        });
    }

    // ============================================
    // LOADING SPINNER FUNCTIONS
    // ============================================
    function showSpinner(text = 'Loading...', subtext = 'Please wait') {
        const overlay = document.getElementById('loadingSpinner');
        if (overlay) {
            document.getElementById('spinnerText').textContent = text;
            document.getElementById('spinnerSubtext').textContent = subtext;
            overlay.classList.add('active');
        }
    }
    
    function hideSpinner() {
        const overlay = document.getElementById('loadingSpinner');
        if (overlay) {
            overlay.classList.remove('active');
        }
    }
    
    function showButtonSpinner(button) {
        if (button) {
            const originalText = button.textContent;
            button.dataset.originalText = originalText;
            button.innerHTML = '<span class="spinner-small"></span> Processing...';
            button.classList.add('btn-loading');
            button.disabled = true;
        }
    }
    
    function hideButtonSpinner(button) {
        if (button) {
            button.innerHTML = button.dataset.originalText || 'Submit';
            button.classList.remove('btn-loading');
            button.disabled = false;
        }
    }

    // ============================================
    // NOTIFICATION SYSTEM
    // ============================================
    
    // Fetch notification counts and update badge
    async function updateNotificationBadge() {
        try {
            const response = await fetch('/api/admin/get_notification_counts');
            const data = await response.json();
            
            if (data.success && data.counts) {
                const badge = document.getElementById('notificationBadge');
                const total = data.counts.total || 0;
                
                if (total > 0) {
                    badge.textContent = total > 99 ? '99+' : total;
                    badge.classList.remove('zero');
                } else {
                    badge.classList.add('zero');
                }
                
                // Conversations waiting for a reply are listed one by one
                let conversations = [];
                if (data.counts.unread_messages > 0) {
                    try {
                        const c = await fetch('/api/properties/my_conversations').then(r => r.json());
                        conversations = (c && c.success && c.conversations) || [];
                    } catch (e) { /* fall back to the plain count */ }
                }
                let complaintThreads = [];
                if (data.counts.complaint_updates > 0) {
                    try {
                        const c = await fetch('/api/complaints/my_threads').then(r => r.json());
                        complaintThreads = (c && c.success && c.threads) || [];
                    } catch (e) { /* plain count only */ }
                }
                updateNotificationDropdown(data.counts, conversations, complaintThreads);
            }
        } catch (error) {
            console.error('Error fetching notification counts:', error);
        }
    }
    
    // Update notification dropdown content - Role-based display
    function updateNotificationDropdown(counts, conversations, complaintThreads) {
        const list = document.getElementById('notificationList');
        if (!list) return;
        
        let items = [];
        let hasNotifications = false;
        
        // Get user role from the page context (passed from server)
        let userRole = '';
        if (XT.userId) {
        userRole = XT.userCategory;
        }
        
        // Pending Tenants (only for admins and sub-admins)
        if (counts.pending_tenants > 0 && ['Super Administrator', 'Administrator', 'Sub-Administrator'].includes(userRole)) {
            hasNotifications = true;
            let description = 'Users waiting for tenant approval';
            if (userRole === 'Sub-Administrator') {
                description = 'Users you created waiting for tenant approval';
            }
            items.push({
                icon: '🟡',
                title: `${counts.pending_tenants} Pending Tenant${counts.pending_tenants > 1 ? 's' : ''}`,
                description: description,
                badge: counts.pending_tenants,
                class: 'pending-tenant',
                action: '/dashboard#pendingTenants'
            });
        }
        
        // Pending Payments (for admins, sub-admins, and agents)
        if (counts.pending_payments > 0 && ['Super Administrator', 'Administrator', 'Sub-Administrator', 'Agent'].includes(userRole)) {
            hasNotifications = true;
            let description = 'Tenants awaiting payment verification';
            if (userRole === 'Agent') {
                description = 'Your tenants awaiting payment verification';
            } else if (userRole === 'Sub-Administrator') {
                description = 'Tenants under your management awaiting payment verification';
            }
            items.push({
                icon: '💳',
                title: `${counts.pending_payments} Pending Payment${counts.pending_payments > 1 ? 's' : ''}`,
                description: description,
                badge: counts.pending_payments,
                class: 'pending-payment',
                action: '/dashboard#pendingPayments'
            });
        }
        
        // "Request property" requests for this user's properties
        if (counts.property_requests > 0) {
            hasNotifications = true;
            items.push({
                icon: '🏠',
                title: `${counts.property_requests} Property Request${counts.property_requests > 1 ? 's' : ''}`,
                description: 'People asking to rent your property',
                badge: counts.property_requests,
                class: 'pending-tenant',
                action: '/dashboard#propertyRequests'
            });
        }

        // Role upgrade requests this user can decide
        if (counts.role_requests > 0) {
            hasNotifications = true;
            items.push({
                icon: '🛡️',
                title: `${counts.role_requests} Role Request${counts.role_requests > 1 ? 's' : ''}`,
                description: 'Users asking for a higher role',
                badge: counts.role_requests,
                class: 'pending-tenant',
                action: '/dashboard#roleRequests'
            });
        }

        // Complaints with news: tapping one opens its conversation
        (complaintThreads || []).forEach(c => {
            hasNotifications = true;
            items.push({
                icon: '🛠️',
                title: `Complaint: ${c.subject || ''}`,
                description: c.preview || 'New update',
                badge: c.count,
                class: 'unread-message',
                complaint: c
            });
        });

        // Messages: one item per conversation; tapping it opens the chat
        if (conversations && conversations.length) {
            hasNotifications = true;
            conversations.forEach(c => items.push({
                icon: '💬',
                title: `${c.from_name || 'Message'} · ${c.property_name || 'Property'}`,
                description: c.preview || 'New message',
                badge: c.count,
                class: 'unread-message',
                chat: c
            }));
        } else if (counts.unread_messages > 0) {
            hasNotifications = true;
            items.push({
                icon: '💬',
                title: `${counts.unread_messages} conversation${counts.unread_messages > 1 ? 's' : ''} waiting for a reply`,
                description: 'Open the bell again to see them',
                badge: counts.unread_messages,
                class: 'unread-message',
                action: '#'
            });
        }
        
        // Build the dropdown HTML
        if (!hasNotifications) {
            list.innerHTML = `
                <div class="notification-empty">
                    <i class="fas fa-bell-slash"></i>
                    <p>All caught up! No notifications.</p>
                </div>
            `;
            return;
        }
        
        let html = '';
        items.forEach(item => {
            html += `
                <div class="notification-dropdown-item ${esc(item.class)}" role="button" tabindex="0" onclick="${item.complaint
                    ? `openComplaint('${escJs(item.complaint.complaint_id)}')`
                    : item.chat
                    ? `openConversationFromBell('${escJs(item.chat.property_id)}', '${escJs(item.chat.with || '')}')`
                    : `handleNotificationClick('${escJs(item.action)}')`}">
                    <span class="icon">${esc(item.icon)}</span>
                    <div class="content">
                        <div class="title">${esc(item.title)}</div>
                        <div class="description">${esc(item.description)}</div>
                    </div>
                    <span class="badge-count">${esc(item.badge)}</span>
                </div>
            `;
        });
        
        list.innerHTML = html;
    }

    // Handle notification click
    function handleNotificationClick(action) {
        // Close dropdown
        document.getElementById('notificationDropdown').classList.remove('show');
        
        // Navigate to the action URL
        if (!action || action === '#') return;
        // Already on that page: jump to the section (assigning the same
        // address again would do nothing).
        const url = new URL(action, location.href);
        if (url.pathname === location.pathname && url.hash) {
            const id = url.hash.slice(1);
            if (id === 'pendingPayments' && typeof openPaymentsToVerify === 'function') return openPaymentsToVerify();
            if (typeof goToSection === 'function') return goToSection(id);
            const el = document.getElementById(id);
            if (el) return el.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
        window.location.href = action;
    }
    
    // Toggle notification dropdown
    function toggleNotificationDropdown(event) {
        event.preventDefault();
        event.stopPropagation();
        
        const dropdown = document.getElementById('notificationDropdown');
        dropdown.classList.toggle('show');
        
        // If opening, refresh the counts
        if (dropdown.classList.contains('show')) {
            updateNotificationBadge();
        }
    }
    
    // Mark all notifications as read
    async function markAllAsRead(event) {
        if (event) {
            event.stopPropagation();
        }
        
        try {
            const response = await fetch('/api/admin/mark_notifications_read', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            });
            const data = await response.json();
            
            if (data.success) {
                updateNotificationBadge();
                // Close dropdown
                document.getElementById('notificationDropdown').classList.remove('show');
                // Show toast notification
                showToast('✅ All notifications marked as read', 'success');
            }
        } catch (error) {
            console.error('Error marking notifications as read:', error);
        }
    }
    
    // Close notification dropdown when clicking outside
    document.addEventListener('click', function(event) {
        const container = document.querySelector('.notification-badge-container');
        const dropdown = document.getElementById('notificationDropdown');
        
        if (container && dropdown && !container.contains(event.target)) {
            dropdown.classList.remove('show');
        }
    });
    
    // ============================================
    // TOAST NOTIFICATION (if not already defined)
    // ============================================
    function showToast(message, type = 'success') {
        // Remove existing toast
        const existing = document.querySelector('.toast-notification');
        if (existing) existing.remove();
        
        const colors = {
            success: 'var(--success)',
            error: 'var(--danger)',
            warning: 'var(--warning)',
            info: 'var(--accent)'
        };
        
        const toast = document.createElement('div');
        toast.className = 'toast-notification';
        toast.style.cssText = `
            position: fixed;
            bottom: 20px;
            right: 20px;
            background: white;
            padding: 1rem 1.5rem;
            border-radius: 0.5rem;
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
            z-index: 99999;
            border-left: 4px solid ${colors[type] || 'var(--accent)'};
            max-width: 450px;
            animation: slideIn 0.3s ease;
            font-family: inherit;
            display: flex;
            align-items: center;
            justify-content: space-between;
        `;
        
        const icons = {
            success: '✅',
            error: '❌',
            warning: '⚠️',
            info: 'ℹ️'
        };
        
        toast.innerHTML = `
            <div style="display:flex; align-items:center; gap:0.75rem;">
                <span style="font-size:1.25rem;">${esc(icons[type] || 'ℹ️')}</span>
                <span style="white-space:pre-line;">${esc(message)}</span>
            </div>
            <button onclick="this.parentElement.remove()" 
                    style="background:none; border:none; font-size:1.5rem; cursor:pointer; color:var(--muted-2); padding:0 0 0 1rem;">
                ×
            </button>
        `;
        
        document.body.appendChild(toast);
        
        setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transition = 'opacity 0.3s ease';
            setTimeout(() => toast.remove(), 300);
        }, 5000);
    }

    // ============================================
    // NAVIGATION FUNCTIONS
    // ============================================
    
    function showHelp() {
        alert('❓ Help Center\n\nXtopus Property Management System\n\nFor assistance, please contact:\nEmail: geocorpsys@gmail.com\nPhone: 09038197586');
        // Close any open dropdowns
        document.querySelectorAll('.dropdown-menu.show').forEach(function(menu) {
            menu.classList.remove('show');
            const parent = menu.closest('.dropdown');
            if (parent) {
                const chevron = parent.querySelector('.chevron');
                if (chevron) chevron.classList.remove('open');
            }
        });
    }
    
    function showAbout() {
        alert('🐙 About Xtopus\n\nXtopus is a holistic property rental management system designed to make managing properties refreshing and relaxing again.\n\nThe name comes from the Octopus with its 8 tentacles, symbolizing organized and coordinated connections.\n\nVersion: 1.0.0\n© 2026 Xtopus');
        document.querySelectorAll('.dropdown-menu.show').forEach(function(menu) {
            menu.classList.remove('show');
            const parent = menu.closest('.dropdown');
            if (parent) {
                const chevron = parent.querySelector('.chevron');
                if (chevron) chevron.classList.remove('open');
            }
        });
    }
    
    function showContact() {
        alert('📧 Contact Us\n\nEmail: geocorpsys@gmail.com\nTelephone: 09038197586\n\nWe\'d love to hear from you!');
        document.querySelectorAll('.dropdown-menu.show').forEach(function(menu) {
            menu.classList.remove('show');
            const parent = menu.closest('.dropdown');
            if (parent) {
                const chevron = parent.querySelector('.chevron');
                if (chevron) chevron.classList.remove('open');
            }
        });
    }
    
    // ============================================
    // FORM SUBMISSION WITH SPINNER
    // ============================================
    document.addEventListener('DOMContentLoaded', function() {
        // Login form
        const loginForm = document.querySelector('form[action="/api/auth/login"]');
        if (loginForm) {
            loginForm.addEventListener('submit', function(e) {
                showSpinner('Logging in...', 'Please wait while we verify your credentials');
            });
        }
        
        // Signup form
        const signupForm = document.getElementById('signupForm');
        if (signupForm) {
            signupForm.addEventListener('submit', function(e) {
                showSpinner('Creating your account...', 'Please wait while we set up your profile');
            });
        }
        
        // Initialize notification badge
        if (XT.loggedIn) {
        updateNotificationBadge();
        // Refresh every 60 s, but not while the tab is in the background
        setInterval(function() {
            if (!document.hidden) updateNotificationBadge();
        }, 60000);
        }
    });
    
    // Update when page becomes visible again
    document.addEventListener('visibilitychange', function() {
        if (!document.hidden) {
            if (XT.loggedIn) {
            updateNotificationBadge();
            }
        }
    });
    
    // Check if user is logged in
    function checkAuth() {
        const token = document.cookie.split('; ').find(row => row.startsWith('session_token='));
        return !!token;
    }


// ============================================
// RESET DATABASE (Super Admin only)
// ============================================

function resetDatabase() {
    // The reset now lives on the dashboard (System > Reset application),
    // where it shows what will be removed and downloads a backup first.
    window.location.href = '/dashboard#systemReset';
}


// ============================================
// SUPER ADMIN UPGRADE MODULE
// ============================================

async function showSuperAdminUpgrade() {
    // Create modal for Super Admin upgrade
    let modal = document.getElementById('superAdminUpgradeModal');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'superAdminUpgradeModal';
        modal.style.cssText = `
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.5);
            z-index: 99999;
            justify-content: center;
            align-items: center;
            backdrop-filter: blur(4px);
        `;
        document.body.appendChild(modal);
    }
    
    // Load users with free status
    modal.innerHTML = `
        <div style="background:white; border-radius:12px; max-width:700px; width:95%; max-height:90vh; overflow-y:auto; padding:2rem; position:relative; animation:scaleIn 0.3s ease;">
            <button onclick="closeSuperAdminUpgrade()" style="position:absolute; top:1rem; right:1rem; background:var(--danger); color:white; border:none; border-radius:50%; width:35px; height:35px; cursor:pointer; font-size:1.2rem;">×</button>
            
            <h2 style="color:var(--accent); margin-top:0; display:flex; align-items:center; gap:0.75rem;"><span>Super Admin - Upgrade User</span>
            </h2>
            <p style="color:var(--muted);">Manually upgrade a free user to a paid account. All users created by this user will also be upgraded.</p>
            
            <div style="margin:1rem 0;">
                <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Select User to Upgrade</label>
                <select id="superAdminUpgradeUser" class="form-control" style="width:100%;">
                    <option value="">Loading users...</option>
                </select>
            </div>
            
            <div id="superAdminUpgradeResult" style="margin-top:1rem;"></div>
            
            <div style="display:flex; gap:0.5rem; margin-top:1rem;">
                <button onclick="performSuperAdminUpgrade()" class="btn btn-primary" style="background:var(--success);">
                    ⬆️ Upgrade to Paid
                </button>
                <button onclick="closeSuperAdminUpgrade()" class="btn btn-secondary">Cancel</button>
            </div>
        </div>
    `;
    
    modal.style.display = 'flex';
    
    // Load free users
    try {
        const response = await fetch('/api/admin/get_users');
        const data = await response.json();
        
        if (data.success) {
            const select = document.getElementById('superAdminUpgradeUser');
            const freeUsers = data.users.filter(u => 
                u.payment_status === 'free' && 
                u.user_category !== 'Super Administrator'
            );
            
            if (freeUsers.length === 0) {
                select.innerHTML = '<option value="">No free users available to upgrade</option>';
            } else {
                select.innerHTML = '<option value="">-- Select User --</option>';
                freeUsers.forEach(user => {
                    const option = document.createElement('option');
                    option.value = user.user_id;
                    const name = `${user.first_name || ''} ${user.last_name || ''}`.trim() || user.user_id;
                    option.textContent = `${user.user_id} - ${name} (${user.user_category || 'User'})`;
                    select.appendChild(option);
                });
            }
        }
    } catch (error) {
        console.error('Error loading users:', error);
        document.getElementById('superAdminUpgradeUser').innerHTML = '<option value="">Error loading users</option>';
    }
    
    // Close dropdown
    document.querySelectorAll('.dropdown-menu.show').forEach(function(menu) {
        menu.classList.remove('show');
        const parent = menu.closest('.dropdown');
        if (parent) {
            const chevron = parent.querySelector('.chevron');
            if (chevron) chevron.classList.remove('open');
        }
    });
}

function closeSuperAdminUpgrade() {
    const modal = document.getElementById('superAdminUpgradeModal');
    if (modal) modal.style.display = 'none';
}

async function performSuperAdminUpgrade() {
    const userId = document.getElementById('superAdminUpgradeUser').value;
    const resultDiv = document.getElementById('superAdminUpgradeResult');
    const upgradeButton = document.querySelector('#superAdminUpgradeModal .btn-primary');
    
    if (!userId) {
        alert('Please select a user to upgrade.');
        return;
    }
    
    if (!confirm(`Are you sure you want to upgrade ${userId} to a paid account?\n\nAll users created by this user will also be upgraded.`)) {
        return;
    }
    
    if (upgradeButton) {
        showButtonSpinner(upgradeButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Processing upgrade...</div>';
    
    try {
        const response = await fetch('/api/admin/super_admin_upgrade_user', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ user_id: userId })
        });
        const data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">
                    ✅ ${esc(data.message)}
                    ${data.children_upgraded && data.children_upgraded.length > 0 ? 
                        `<br><br>Also upgraded: ${esc(data.children_upgraded.join(', '))}` : ''}
                </div>
            `;
            showToast('✅ User upgraded successfully!', 'success');
            setTimeout(() => closeSuperAdminUpgrade(), 3000);
        } else {
            resultDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to upgrade user')}</div>
            `;
        }
    } catch (error) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    } finally {
        if (upgradeButton) {
            hideButtonSpinner(upgradeButton);
        }
    }
}
    


// ============================================
// CHANGE ACCOUNT TYPE (Super Admin) - for users who chose the wrong type at sign-up
// ============================================
async function changeAccountType() {
    const userId = prompt('User ID of the account to change:');
    if (!userId || !userId.trim()) return;
    const choice = prompt(`Change ${userId.trim()} to which account type?\n\n1 = Normal User (can rent; no staff role or paid plan)\n2 = Others (can request a role and a paid plan)`, '2');
    if (choice === null) return;
    const account_type = choice.trim() === '1' ? 'normal' : choice.trim() === '2' ? 'others' : null;
    if (!account_type) { showToast('Type 1 or 2', 'error'); return; }
    try {
        const res = await fetch('/api/admin/set_account_type', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ user_id: userId.trim(), account_type })
        });
        const data = await res.json();
        showToast(data.success ? data.message : (data.detail || 'Could not change the account type'), data.success ? 'success' : 'error');
    } catch (e) {
        showToast(e.message, 'error');
    }
}


// ============================================
// SESSION GUARD
// A page can outlive its sign-in: signing in as another account (or signing
// out) in another tab of the same browser replaces the cookie every tab
// uses. When that happens, say so plainly instead of letting the next save
// fail with "Not authenticated".
// ============================================
(function () {
    if (!window.XT || !window.XT.loggedIn || !window.XT.userId) return;
    let lastCheck = 0, shown = false;

    function showSessionNotice(state, otherUser) {
        if (shown) return;
        shown = true;
        const me = esc(window.XT.userId);
        const overlay = document.createElement('div');
        overlay.className = 'xt-modal-overlay';
        overlay.id = 'sessionNotice';
        overlay.innerHTML = `
            <div class="xt-modal" role="alertdialog" aria-modal="true" aria-labelledby="snTitle" style="max-width:460px;">
                <h3 id="snTitle" style="margin-top:0;">${state === 'other' ? 'You switched accounts' : 'You have been signed out'}</h3>
                <p>${state === 'other'
                    ? `This browser is now signed in as <strong>${esc(otherUser)}</strong>, probably from another tab. This page still belongs to <strong>${me}</strong>, so its actions would fail or act as the wrong account.`
                    : `This page belongs to <strong>${me}</strong>, but the browser is no longer signed in, so nothing can be saved. This usually happens after signing out, or signing in as another account, in another tab.`}</p>
                <p class="muted">Tip: to test several accounts at once, use a separate browser profile or a private window for each.</p>
                <div class="row" style="gap:0.5rem; margin-top:1rem;">
                    ${state === 'other' ? `<button type="button" class="btn btn-primary" onclick="location.reload()">Continue as ${esc(otherUser)}</button>` : ''}
                    <a class="btn ${state === 'other' ? 'btn-secondary' : 'btn-primary'}" href="/login">Sign in${state === 'other' ? ' as ' + me : ' again'}</a>
                </div>
            </div>`;
        document.body.appendChild(overlay);
    }

    async function checkSession(force) {
        const now = Date.now();
        if (shown || (!force && now - lastCheck < 15000)) return;
        lastCheck = now;
        try {
            const r = await _origFetch('/api/auth/check', { credentials: 'same-origin', cache: 'no-store' });
            const d = await r.json();
            if (!d.authenticated) showSessionNotice('signed_out');
            else if (d.user && d.user.user_id && d.user.user_id !== window.XT.userId) showSessionNotice('other', d.user.user_id);
        } catch (e) { /* offline: try again later */ }
    }

    // Any API call answered "not signed in" triggers a check
    const _origFetch = window.fetch.bind(window);
    window.fetch = async function (input, init) {
        const res = await _origFetch(input, init);
        try {
            const url = typeof input === 'string' ? input : (input && input.url) || '';
            if (res.status === 401 && /^\/api\/|\/\/[^/]*\/api\//.test(url) && !url.includes('/api/auth/')) checkSession(true);
        } catch (e) { /* never break the caller */ }
        return res;
    };
    window.checkSession = checkSession;

    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') checkSession(false); });
    window.addEventListener('focus', () => checkSession(false));
})();


// ============================================
// LIVE UPDATES
// New notifications arrive the moment they are created (Server-Sent Events
// from /api/live/stream): the bell updates, a short message shows, and the
// lists on the current page refresh. The browser reconnects by itself.
// ============================================
(function () {
    if (!window.XT || !window.XT.loggedIn || !window.EventSource) return;
    // Notifications that change what a tenant / user dashboard shows
    const PAGE_CHANGING = /^(tenant_|agreement_|payment|rent_|tenancy|property_request_declined|role_upgrade|account_type_changed|permissions_changed)/;
    const REFRESHERS = ['loadDashboardStats', 'loadTenantsReport', 'loadCommissions', 'loadPendingTenantRequests', 'loadPendingPayments', 'loadPropertyRequests', 'loadRoleUpgradeRequests',
                        'loadTenanciesNeedingAgreement', 'loadTenantComplaints', 'loadAdminComplaints', 'loadAgreementsList'];
    let refreshTimer = null;

    function refreshLists() {
        clearTimeout(refreshTimer);
        refreshTimer = setTimeout(() => {
            if (typeof updateNotificationBadge === 'function') updateNotificationBadge();
            REFRESHERS.forEach(name => { if (typeof window[name] === 'function') { try { window[name](); } catch (e) { /* ignore */ } } });
        }, 300);
    }

    function refreshBar(text) {
        if (document.getElementById('liveRefreshBar')) return;
        const bar = document.createElement('div');
        bar.id = 'liveRefreshBar';
        bar.className = 'live-bar';
        bar.setAttribute('role', 'status');
        bar.innerHTML = `<span>${esc(text)}</span>
            <button type="button" class="btn btn-primary btn-sm" onclick="location.reload()">Refresh</button>
            <button type="button" class="btn btn-ghost btn-sm" aria-label="Dismiss" onclick="this.parentElement.remove()">×</button>`;
        document.body.appendChild(bar);
    }

    function onNotification(e) {
        let d;
        try { d = JSON.parse(e.data); } catch (err) { return; }
        refreshLists();
        document.dispatchEvent(new CustomEvent('xt:notification', { detail: d }));
        const msg = String(d.message || 'You have a new notification');
        if (typeof showToast === 'function') showToast(msg.length > 160 ? msg.slice(0, 157) + '…' : msg, 'info');
        const onDashboard = location.pathname === '/dashboard';
        const tenantSide = ['User', 'Tenant'].includes(window.XT.userCategory);
        if (onDashboard && tenantSide && PAGE_CHANGING.test(d.type || '')) {
            refreshBar('Your dashboard has new information.');
        }
    }

    let source = null;
    function connect() {
        if (source) source.close();
        source = new EventSource('/api/live/stream');
        source.addEventListener('notification', onNotification);
        // A dropped connection reconnects automatically; when we come back
        // after one, catch up on anything we missed
        source.addEventListener('hello', () => { if (connect.seen) refreshLists(); connect.seen = true; });
    }
    connect();
    window.addEventListener('pagehide', () => source && source.close());
})();


// ============================================
// PASSWORD VISIBILITY - an eye button on every password box, including
// boxes added to the page later (dialogs, forms built by scripts)
// ============================================
(function () {
    const EYE = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"/><circle cx="12" cy="12" r="3"/></svg>';
    const EYE_OFF = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 19c-7 0-11-7-11-7a18.45 18.45 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 7 11 7a18.5 18.5 0 0 1-2.16 3.19"/><path d="M14.12 14.12a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';

    function enhance(input) {
        if (input.dataset.pwToggle) return;
        input.dataset.pwToggle = '1';
        const wrap = document.createElement('span');
        wrap.className = 'pw-field';
        // The wrapper takes the box's outer spacing so the eye stays centred
        const cs = getComputedStyle(input);
        wrap.style.margin = `${cs.marginTop} ${cs.marginRight} ${cs.marginBottom} ${cs.marginLeft}`;
        if (cs.display === 'none') wrap.style.display = 'none';
        input.style.margin = '0';
        input.parentNode.insertBefore(wrap, input);
        wrap.appendChild(input);
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'pw-toggle';
        btn.setAttribute('aria-label', 'Show password');
        btn.setAttribute('aria-pressed', 'false');
        btn.title = 'Show password';
        btn.innerHTML = EYE;
        wrap.appendChild(btn);
        btn.addEventListener('mousedown', e => e.preventDefault()); // keep focus in the box
        btn.addEventListener('click', () => {
            const show = input.type === 'password';
            input.type = show ? 'text' : 'password';
            btn.innerHTML = show ? EYE_OFF : EYE;
            const label = show ? 'Hide password' : 'Show password';
            btn.setAttribute('aria-label', label);
            btn.title = label;
            btn.setAttribute('aria-pressed', String(show));
        });
        // Hide it again when the form is sent, so browsers treat it as a password
        if (input.form && !input.form.dataset.pwReset) {
            input.form.dataset.pwReset = '1';
            input.form.addEventListener('submit', function () {
                this.querySelectorAll('input[data-pw-toggle]').forEach(i => {
                    if (i.type === 'text') i.parentNode.querySelector('.pw-toggle')?.click();
                });
            }, true);
        }
    }
    function scan(root) {
        if (!root || !root.querySelectorAll) return;
        if (root.matches && root.matches('input[type="password"]')) enhance(root);
        root.querySelectorAll('input[type="password"]').forEach(enhance);
    }
    function start() {
        scan(document);
        new MutationObserver(list => list.forEach(m => m.addedNodes.forEach(scan)))
            .observe(document.body, { childList: true, subtree: true });
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
    window.enhancePasswordFields = scan;
})();
