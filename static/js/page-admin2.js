// ============================================
// TOAST NOTIFICATION
// ============================================
function showToast(message, type = 'success') {
    const toast = document.createElement('div');
    const colors = {
        success: 'var(--success)',
        error: 'var(--danger)',
        warning: 'var(--warning)',
        info: 'var(--accent)'
    };
    
    toast.style.cssText = `
        position: fixed;
        bottom: 20px;
        right: 20px;
        background: white;
        padding: 1rem 1.5rem;
        border-radius: 0.5rem;
        box-shadow: 0 4px 12px rgba(0,0,0,0.15);
        z-index: 9999;
        border-left: 4px solid ${colors[type] || 'var(--accent)'};
        max-width: 450px;
        animation: slideIn 0.3s ease;
        font-family: inherit;
        display: flex;
        align-items: center;
        justify-content: space-between;
    `;
    
    toast.innerHTML = `
        <div style="display:flex; align-items:center; gap:0.75rem;">
            <i class="fas fa-${esc(type === 'success' ? 'check-circle' : type === 'error' ? 'exclamation-circle' : 'info-circle')}" 
               style="color:${esc(colors[type] || 'var(--accent)')}; font-size:1.25rem;"></i>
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
// GET USER VISIBILITY LEVEL
// ============================================
function getUserVisibilityLevel(userCategory) {
    // Returns the visibility level for the current user
    // Higher number = can see more categories
    const levels = {
        'Super Administrator': 5,
        'Administrator': 4,
        'Sub-Administrator': 3,
        'Agent': 2,
        'Tenant': 1,
        'User': 1
    };
    return levels[userCategory] || 1;
}

function getCategoryVisibilityLevel(category) {
    const levels = {
        'Super Administrator': 5,
        'Administrator': 4,
        'Sub-Administrator': 3,
        'Agent': 2,
        'Tenant': 1,
        'User': 0
    };
    return levels[category] || 0;
}

// ============================================
// FILTER USERS BY VISIBILITY (Global function)
// ============================================
function filterUsersByVisibility(users) {
    const currentUserCategory = XT.userCategory;
    const currentUser = XT.userId;
    
    return users.filter(user => {
        // Super Administrator can see all users
        if (currentUserCategory === 'Super Administrator') {
            return true;
        }
        
        // Administrator can see: Sub-Administrator, Agent, Tenant, User (but not other Administrators or Super Administrators)
        if (currentUserCategory === 'Administrator') {
            const category = user.user_category || 'User';
            // Can see Sub-Administrator, Agent, Tenant, User
            // Cannot see Super Administrator or Administrator (except themselves)
            if (category === 'Super Administrator') {
                return false;
            }
            if (category === 'Administrator' && user.user_id !== currentUser) {
                return false;
            }
            return true;
        }
        
        // Sub-Administrator can see: Agent, Tenant, User (but not Administrators or Super Administrators)
        if (currentUserCategory === 'Sub-Administrator') {
            const category = user.user_category || 'User';
            // Can see Agent, Tenant, User
            // Cannot see Super Administrator, Administrator, or Sub-Administrator (except themselves)
            if (category === 'Super Administrator' || category === 'Administrator') {
                return false;
            }
            if (category === 'Sub-Administrator' && user.user_id !== currentUser) {
                return false;
            }
            return true;
        }
        
        // Agent can only see regular users and tenants (for assignment)
        if (currentUserCategory === 'Agent') {
            const category = user.user_category || 'User';
            return category === 'User' || category === 'Tenant';
        }
        
        // Default: can see all
        return true;
    });
}

// ============================================
// GLOBAL VARIABLES
// ============================================
let allUsers = [];
let currentUserCategory = XT.userCategory;
let currentFilterType = 'tenant'; // Default to tenant filter

// ============================================
// LOAD ADMIN NOTIFICATIONS
// ============================================
async function loadAdminNotifications() {
    const container = document.getElementById('adminNotifications');
    if (!container) return;
    
    try {
        const response = await fetch('/api/admin/get_admin_notifications');
        const data = await response.json();
        
        if (data.success && data.notifications && data.notifications.length > 0) {
            let html = `
                <div style="background:white; padding:1rem; border-radius:8px; box-shadow:0 2px 8px rgba(0,0,0,0.1);">
                    <h3 style="margin:0 0 0.5rem 0;">Admin Notifications</h3>
            `;
            
            data.notifications.forEach(notif => {
                const colorClass = notif.type === 'overdue' ? 'red' : 'orange';
                html += `
                    <div class="notification-item ${esc(colorClass)}">
                        <span>${esc(notif.message)}</span>
                        <small style="color:var(--muted-2);">${esc(new Date(notif.created_at).toLocaleDateString())}</small>
                    </div>
                `;
            });
            
            html += `
                    <div style="display:flex; gap:1rem; margin-top:0.5rem; font-size:0.9rem;">
                        <span>🟠 Expiring Soon: ${esc(data.counts.expiring_soon || 0)}</span>
                        <span>🔴 Overdue: ${esc(data.counts.overdue || 0)}</span>
                    </div>
                </div>
            `;
            container.innerHTML = html;
        } else {
            container.innerHTML = `
                <div style="background:white; padding:1rem; border-radius:8px; box-shadow:0 2px 8px rgba(0,0,0,0.1);">
                    <h3 style="margin:0;">Admin Notifications</h3>
                    <p style="color:var(--muted);">No active notifications. All tenancies are up to date.</p>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading notifications:', error);
        // Don't show error, just show empty state
        container.innerHTML = `
            <div style="background:white; padding:1rem; border-radius:8px; box-shadow:0 2px 8px rgba(0,0,0,0.1);">
                <h3 style="margin:0;">Admin Notifications</h3>
                <p style="color:var(--muted);">No active notifications.</p>
            </div>
        `;
    }
}

// ============================================
// LOAD TENANTS REPORT - Fixed
// ============================================
async function loadTenantsReport() {
    const container = document.getElementById('tenantsList');
    if (!container) return;
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading tenants...
        </div>
    `;
    
    try {
        console.log('Fetching tenants report...');
        const response = await fetch('/api/admin/get_tenants_under_admin');
        const data = await response.json();
        console.log('Tenants report response:', data);
        
        // Update summary
        document.getElementById('totalTenants').textContent = data.count || 0;
        
        let expiringCount = 0;
        let overdueCount = 0;
        
        if (data.success && data.tenants && data.tenants.length > 0) {
            let html = `<div style="margin-top:0.5rem;">`;
            
            data.tenants.forEach(tenant => {
                const statusClass = tenant.status === 'overdue' ? 'status-overdue' : 
                                   tenant.status === 'expiring_soon' ? 'status-expiring' : 'status-active';
                const statusLabel = tenant.status === 'overdue' ? '🔴 Overdue' : 
                                   tenant.status === 'expiring_soon' ? '🟠 Expiring Soon' : '✅ Active';
                
                if (tenant.status === 'expiring_soon') expiringCount++;
                if (tenant.status === 'overdue') overdueCount++;
                
                // Format days remaining
                let daysDisplay = '';
                if (tenant.days_remaining !== null && tenant.days_remaining !== undefined) {
                    if (tenant.days_remaining < 0) {
                        daysDisplay = `| ${Math.abs(tenant.days_remaining)} days overdue`;
                    } else {
                        daysDisplay = `| ${tenant.days_remaining} days remaining`;
                    }
                }
                
                html += `
                    <div class="tenant-card">
                        <div>
                            <strong style="color:var(--accent);">${esc(tenant.user_id)}</strong>
                            <span style="margin-left:0.75rem;">${esc(tenant.name)}</span>
                            <span style="margin-left:0.75rem; color:var(--muted); font-size:0.9rem;">${esc(tenant.email)}</span>
                            <br>
                            <small style="color:var(--muted);">
                                Property: ${esc(tenant.property_name || 'Unknown')} | 
                                Rent: ₦${esc(tenant.rent_amount || 0)} |
                                ${esc(tenant.rental_start_date || 'N/A')} to ${esc(tenant.rental_end_date || 'N/A')}
                                ${daysDisplay}
                            </small>
                        </div>
                        <div style="display:flex; gap:0.75rem; align-items:center; margin-top:0.5rem; flex-wrap:wrap;">
                            <span class="status-badge ${esc(statusClass)}">${esc(statusLabel)}</span>
                            <span style="color:var(--muted); font-size:0.8rem;">Payment: ${esc(tenant.payment_status || 'pending')}</span>
                            ${tenant.assigned_by ? `<span style="color:var(--muted-2); font-size:0.8rem;">Assigned by: ${esc(tenant.assigned_by)}</span>` : ''}
                        </div>
                    </div>
                `;
            });
            
            html += `</div>`;
            container.innerHTML = html;
            
            // Update summary counts
            document.getElementById('expiringSoonCount').textContent = expiringCount;
            document.getElementById('overdueCount').textContent = overdueCount;
        } else {
            container.innerHTML = `
                <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                    <p style="color:var(--muted);">No tenants under your management.</p>
                </div>
            `;
            document.getElementById('expiringSoonCount').textContent = '0';
            document.getElementById('overdueCount').textContent = '0';
        }
    } catch (error) {
        console.error('Error loading tenants:', error);
        container.innerHTML = `
            <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                <p style="color:var(--danger);">❌ Error loading tenants: ${esc(error.message)}</p>
                <button onclick="loadTenantsReport()" class="btn btn-primary" style="margin-top:0.5rem;">
                    🔄 Retry
                </button>
            </div>
        `;
    }
}


// ============================================
// LOAD TEAM (Sub-Admins & Agents) - Fixed
// ============================================
async function loadTeam() {
    const container = document.getElementById('teamList');
    if (!container) {
        console.error('Team list container not found');
        return;
    }
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading your team...
        </div>
    `;
    
    try {
        console.log('Fetching team data...');
        const response = await fetch('/api/admin/get_admin_dashboard_data');
        const data = await response.json();
        console.log('Team data response:', data);
        
        if (data.success) {
            let html = `<div style="margin-top:0.5rem;">`;
            
            // Sub-Admins section
            if (data.sub_admins && data.sub_admins.length > 0) {
                html += `<h4 style="margin-top:1rem;">Sub-Administrators (${esc(data.sub_admins.length)})</h4>`;
                data.sub_admins.forEach(subAdmin => {
                    const perms = subAdmin.permissions || {};
                    
                    html += `
                        <div class="team-card">
                            <div>
                                <strong style="color:var(--accent);">${esc(subAdmin.user_id)}</strong>
                                <span style="margin-left:0.75rem;">${esc(subAdmin.name)}</span>
                                <span style="margin-left:0.75rem; color:var(--muted); font-size:0.9rem;">${esc(subAdmin.email)}</span>
                                <br>
                                <div style="margin-top:0.25rem;">
                                    <span class="permission-tag ${esc(perms.can_create_agents ? 'enabled' : 'disabled')}">
                                        ${esc(perms.can_create_agents ? '✅' : '❌')} Create Agents
                                    </span>
                                    <span class="permission-tag ${esc(perms.can_create_buildings ? 'enabled' : 'disabled')}">
                                        ${esc(perms.can_create_buildings ? '✅' : '❌')} Create Buildings
                                    </span>
                                    <span class="permission-tag ${esc(perms.can_create_properties ? 'enabled' : 'disabled')}">
                                        ${esc(perms.can_create_properties ? '✅' : '❌')} Create Properties
                                    </span>
                                    <span class="permission-tag ${esc(perms.can_manage_tenants !== false ? 'enabled' : 'disabled')}">
                                        ${esc(perms.can_manage_tenants !== false ? '✅' : '❌')} Manage Tenants
                                    </span>
                                </div>
                            </div>
                            <div style="display:flex; gap:0.5rem; align-items:center; flex-wrap:wrap;">
                                <span class="badge badge-sub-admin">Sub-Admin</span>
                                <span class="badge badge-active">Active</span>
                                <button onclick="selectUserForManagement('${escJs(subAdmin.user_id)}')" 
                                        class="btn-manage" style="padding:0.25rem 0.75rem; font-size:0.8rem;">
                                    Manage
                                </button>
                            </div>
                        </div>
                    `;
                });
            }
            
            // Agents section
            if (data.agents && data.agents.length > 0) {
                html += `<h4 style="margin-top:1rem;">Agents (${esc(data.agents.length)})</h4>`;
                data.agents.forEach(agent => {
                    html += `
                        <div class="team-card">
                            <div>
                                <strong style="color:var(--accent);">${esc(agent.user_id)}</strong>
                                <span style="margin-left:0.75rem;">${esc(agent.name)}</span>
                                <span style="margin-left:0.75rem; color:var(--muted); font-size:0.9rem;">${esc(agent.email)}</span>
                            </div>
                            <div style="display:flex; gap:0.5rem; align-items:center; flex-wrap:wrap;">
                                <span class="badge badge-agent">Agent</span>
                                <span class="badge badge-active">Active</span>
                                <button onclick="selectUserForManagement('${escJs(agent.user_id)}')" 
                                        class="btn-manage" style="padding:0.25rem 0.75rem; font-size:0.8rem;">
                                    Manage
                                </button>
                            </div>
                        </div>
                    `;
                });
            }
            
            if (!data.sub_admins || data.sub_admins.length === 0 && (!data.agents || data.agents.length === 0)) {
                html += `
                    <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                        <p style="color:var(--muted);">You haven't created any team members yet.</p>
                        <p style="color:var(--muted-2); font-size:0.9rem;">Use the "Create User Roles" module to add team members.</p>
                    </div>
                `;
            }
            
            html += `</div>`;
            container.innerHTML = html;
        } else {
            container.innerHTML = `
                <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                    <p style="color:var(--danger);">❌ ${esc(data.detail || 'Failed to load team data')}</p>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading team:', error);
        container.innerHTML = `
            <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                <p style="color:var(--danger);">❌ Error loading team: ${esc(error.message)}</p>
                <button onclick="loadTeam()" class="btn btn-primary" style="margin-top:0.5rem;">
                    🔄 Retry
                </button>
            </div>
        `;
    }
}

// ============================================
// GET CURRENT USER CATEGORY
// ============================================
function getCurrentUserCategory() {
    // This should be set from the server-side context
    // We'll use the user_category from the template
    return XT.userCategory;
}

// ============================================
// LOAD ALL USERS (with visibility restrictions)
// ============================================
async function loadAllUsers() {
    const container = document.getElementById('userListContainer');
    if (!container) return;
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading users...
        </div>
    `;
    
    try {
        const response = await fetch('/api/admin/get_users');
        const data = await response.json();
        allUsers = data.users || [];
        
        // Apply visibility filter first, then display with tenant filter by default
        const filteredUsers = filterUsersByVisibility(allUsers);
        displayUsers(filteredUsers, 'tenant'); // Default to showing only active tenants
    } catch (error) {
        container.innerHTML = `
            <div class="alert alert-error">❌ Error loading users: ${esc(error.message)}</div>
        `;
        console.error('Error loading users:', error);
    }
}

// ============================================
// DISPLAY USERS - Updated with filter label
// ============================================
function displayUsers(users, filterType = 'all') {
    const container = document.getElementById('userListContainer');
    
    // Apply filter based on type
    let displayUsers = users;
    let filterLabel = 'All Users';
    
    if (filterType === 'tenant') {
        displayUsers = users.filter(u => 
            u.user_category === 'Tenant' && u.tenant_status === 'active'
        );
        filterLabel = 'Active Tenants';
    } else if (filterType === 'pending') {
        displayUsers = users.filter(u => 
            u.tenant_status === 'pending' || u.tenant_status === 'pending_payment' || u.tenant_status === 'pending_agreement'
        );
        filterLabel = 'Pending Users';
    } else {
        filterLabel = 'All Users';
    }
    
    // Store current filter type
    currentFilterType = filterType;
    
    if (!users || users.length === 0) {
        container.innerHTML = `
            <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                <p style="color:var(--muted);">No users found matching your criteria.</p>
            </div>
        `;
        return;
    }
    
    // Add filter info header
    let html = `
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.75rem; flex-wrap:wrap;">
            <span style="color:var(--muted); font-size:0.9rem;">
                Showing <strong>${esc(displayUsers.length)}</strong> user(s) - <span style="color:var(--accent);">${esc(filterLabel)}</span>
            </span>
            <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
                ${filterType !== 'all' ? `
                    <button onclick="displayUsers(filterUsersByVisibility(allUsers), 'all')" 
                            style="background:var(--accent); color:white; border:none; padding:0.3rem 0.8rem; border-radius:4px; cursor:pointer; font-size:0.8rem;">
                        Show All Users
                    </button>
                ` : `
                    <button onclick="displayUsers(filterUsersByVisibility(allUsers), 'tenant')" 
                            style="background:var(--success); color:white; border:none; padding:0.3rem 0.8rem; border-radius:4px; cursor:pointer; font-size:0.8rem;">
                        Show Tenants Only
                    </button>
                `}
                ${filterType !== 'pending' ? `
                    <button onclick="displayUsers(filterUsersByVisibility(allUsers), 'pending')" 
                            style="background:var(--warning); color:white; border:none; padding:0.3rem 0.8rem; border-radius:4px; cursor:pointer; font-size:0.8rem;">
                        Show Pending
                    </button>
                ` : `
                    <button onclick="displayUsers(filterUsersByVisibility(allUsers), 'tenant')" 
                            style="background:var(--success); color:white; border:none; padding:0.3rem 0.8rem; border-radius:4px; cursor:pointer; font-size:0.8rem;">
                        Show Tenants Only
                    </button>
                `}
            </div>
        </div>
        <div style="overflow-x:auto;">
            <table style="width:100%; border-collapse:collapse; font-size:0.9rem;">
                <thead style="background:var(--accent); color:white; position:sticky; top:0; z-index:10;">
                    <tr>
                        <th style="padding:0.75rem; text-align:left;">User ID</th>
                        <th style="padding:0.75rem; text-align:left;">Name</th>
                        <th style="padding:0.75rem; text-align:left;">Email</th>
                        <th style="padding:0.75rem; text-align:left;">Category</th>
                        <th style="padding:0.75rem; text-align:left;">Status</th>
                        <th style="padding:0.75rem; text-align:left;">Tenant Status</th>
                        <th style="padding:0.75rem; text-align:center;">Actions</th>
                    </tr>
                </thead>
                <tbody>
    `;
    
    displayUsers.forEach(user => {
        const statusColor = user.activity_status === 'Active' ? 'var(--success)' : 'var(--danger)';
        const statusIcon = user.activity_status === 'Active' ? '🟢' : '🔴';
        const fullName = `${user.first_name || ''} ${user.last_name || ''}`.trim() || user.username || user.user_id;
        
        // Category badge color
        const category = user.user_category || 'User';
        let badgeClass = 'badge-user';
        if (category === 'Super Administrator') badgeClass = 'badge-super-admin';
        else if (category === 'Administrator') badgeClass = 'badge-admin';
        else if (category === 'Sub-Administrator') badgeClass = 'badge-sub-admin';
        else if (category === 'Agent') badgeClass = 'badge-agent';
        else if (category === 'Tenant') badgeClass = 'badge-tenant';
        
        let tenantStatusDisplay = 'N/A';
        let tenantStatusColor = 'var(--muted-2)';
        if (user.user_category === 'Tenant') {
            if (user.tenant_status === 'active') {
                tenantStatusDisplay = '✅ Active Tenant';
                tenantStatusColor = 'var(--success)';
            } else if (user.tenant_status === 'pending') {
                tenantStatusDisplay = '⏳ Pending Approval';
                tenantStatusColor = 'var(--warning)';
            } else if (user.tenant_status === 'rejected') {
                tenantStatusDisplay = '❌ Rejected';
                tenantStatusColor = 'var(--danger)';
            } else if (user.tenant_status === 'pending_payment') {
                tenantStatusDisplay = '⏳ Payment Pending';
                tenantStatusColor = 'var(--warning)';
            } else if (user.tenant_status === 'pending_agreement') {
                tenantStatusDisplay = '📝 Awaiting Signature';
                tenantStatusColor = 'var(--warning)';
            }
        } else if (user.tenant_status === 'pending' && user.user_category !== 'Tenant') {
            tenantStatusDisplay = '⏳ Request Pending';
            tenantStatusColor = 'var(--warning)';
        }
        
        // Check if user is manageable by current user
        let canManage = true;
        const currentUser = XT.userId;
        
        // Prevent managing higher-level users
        if (currentUserCategory === 'Administrator') {
            if (category === 'Super Administrator' || (category === 'Administrator' && user.user_id !== currentUser)) {
                canManage = false;
            }
        } else if (currentUserCategory === 'Sub-Administrator') {
            if (category === 'Super Administrator' || category === 'Administrator' || 
                (category === 'Sub-Administrator' && user.user_id !== currentUser)) {
                canManage = false;
            }
        } else if (currentUserCategory === 'Agent') {
            // Agents can only manage users they created (tenants)
            if (category !== 'User' && category !== 'Tenant') {
                canManage = false;
            }
        }
        
        // Prevent deleting own account
        if (user.user_id === currentUser) {
            canManage = false;
        }
        
        html += `
            <tr style="border-bottom:1px solid var(--border); transition:background 0.2s;" 
                onmouseover="this.style.background='var(--surface-2)'" 
                onmouseout="this.style.background='white'">
                <td style="padding:0.75rem;">
                    <strong style="color:var(--accent);">${esc(user.user_id)}</strong>
                </td>
                <td style="padding:0.75rem;">
                    <strong>${esc(fullName)}</strong>
                </td>
                <td style="padding:0.75rem;">
                    <a href="mailto:${esc(user.email)}" style="color:var(--ink-2); text-decoration:none;">
                        ${esc(user.email)}
                    </a>
                </td>
                <td style="padding:0.75rem;">
                    <span class="category-badge ${esc(badgeClass)}">
                        ${esc(category)}
                    </span>
                </td>
                <td style="padding:0.75rem;">
                    <span style="color:${esc(statusColor)}; font-weight:500;">
                        ${statusIcon} ${esc(user.activity_status || 'Active')}
                    </span>
                </td>
                <td style="padding:0.75rem;">
                    <span style="color:${esc(tenantStatusColor)}; font-weight:500; font-size:0.85rem;">
                        ${tenantStatusDisplay}
                    </span>
                </td>
                <td style="padding:0.75rem; text-align:center;">
                    <div style="display:flex; gap:0.5rem; justify-content:center; flex-wrap:wrap;">
                        <button onclick="selectUserForManagement('${escJs(user.user_id)}')" 
                                style="background:var(--accent); color:white; border:none; padding:0.3rem 0.8rem; border-radius:4px; cursor:pointer; font-size:0.8rem;">
                            Manage
                        </button>
                        ${canManage ? `
                        <button onclick="deleteUser('${escJs(user.user_id)}')" 
                                style="background:var(--danger); color:white; border:none; padding:0.3rem 0.8rem; border-radius:4px; cursor:pointer; font-size:0.8rem;">
                            🗑 Delete
                        </button>
                        ` : `
                        <span style="color:var(--muted-2); font-size:0.7rem;">Protected</span>
                        `}
                    </div>
                </td>
            </tr>
        `;
    });
    
    html += `
                </tbody>
            </table>
        </div>
        <div style="margin-top:0.5rem; color:var(--muted); font-size:0.85rem;">
            Showing ${esc(displayUsers.length)} user(s) ${esc(filterType === 'tenant' ? '(Active Tenants)' : filterType === 'pending' ? '(Pending)' : '(All Users)')}
        </div>
    `;
    
    container.innerHTML = html;
}

// ============================================
// DELETE USER - Fixed
// ============================================
async function deleteUser(userId) {
    if (!confirm(`Are you sure you want to permanently delete user ${userId}? This action cannot be undone!`)) {
        return;
    }
    
    if (!confirm(`WARNING: All data associated with this user will be permanently removed. Are you absolutely sure?`)) {
        return;
    }
    
    // Find the delete button and show spinner
    const deleteButtons = document.querySelectorAll('button[onclick*="deleteUser"]');
    let targetButton = null;
    deleteButtons.forEach(btn => {
        if (btn.textContent.includes('🗑 Delete')) {
            targetButton = btn;
        }
    });
    
    if (targetButton) {
        showButtonSpinner(targetButton);
    }
    
    try {
        const response = await fetch(`/api/admin/delete_user/${userId}`, {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await response.json();
        
        if (data.success) {
            showToast(`✅ ${data.message}`, 'success');
            loadAllUsers();
            document.getElementById('manageUserId').value = '';
            document.getElementById('manageUserResult').innerHTML = `
                <div class="alert alert-success">✅ User ${esc(userId)} deleted successfully</div>
            `;
            // Also reload management list if visible
            if (document.getElementById('allUsersListContainer')) {
                loadAllUsersForManagement();
            }
        } else {
            showToast(`❌ ${data.detail || 'Failed to delete user'}`, 'error');
        }
    } catch (error) {
        console.error('Error deleting user:', error);
        showToast(`❌ Error: ${error.message}`, 'error');
    } finally {
        if (targetButton) {
            hideButtonSpinner(targetButton);
        }
    }
}

// ============================================
// SEARCH FUNCTIONS (with visibility applied)
// ============================================
function searchUsers() {
    const searchTerm = document.getElementById('userSearchInput').value.toLowerCase().trim();
    const categoryFilter = document.getElementById('userCategoryFilter').value;
    const statusFilter = document.getElementById('userStatusFilter').value;
    
    // Start with all users (already filtered by visibility)
    let filteredUsers = allUsers;
    
    // Apply visibility filter first
    filteredUsers = filterUsersByVisibility(filteredUsers);
    
    // Apply search filter
    if (searchTerm) {
        filteredUsers = filteredUsers.filter(user => {
            const userId = (user.user_id || '').toLowerCase();
            const firstName = (user.first_name || '').toLowerCase();
            const lastName = (user.last_name || '').toLowerCase();
            const email = (user.email || '').toLowerCase();
            const fullName = `${firstName} ${lastName}`;
            
            return userId.includes(searchTerm) || 
                   firstName.includes(searchTerm) || 
                   lastName.includes(searchTerm) || 
                   fullName.includes(searchTerm) ||
                   email.includes(searchTerm);
        });
    }
    
    // Apply category filter
    if (categoryFilter) {
        filteredUsers = filteredUsers.filter(user => 
            (user.user_category || '') === categoryFilter
        );
    }
    
    // Apply status filter
    if (statusFilter) {
        filteredUsers = filteredUsers.filter(user => 
            (user.activity_status || 'Active') === statusFilter
        );
    }
    
    // If no search or filters are applied, use the current filter type
    // Otherwise show all matching users
    if (searchTerm || categoryFilter || statusFilter) {
        displayUsers(filteredUsers, 'all');
    } else {
        // Use the current filter type (default: 'tenant')
        displayUsers(filteredUsers, currentFilterType);
    }
}

function resetUserSearch() {
    document.getElementById('userSearchInput').value = '';
    document.getElementById('userCategoryFilter').value = '';
    document.getElementById('userStatusFilter').value = '';
    
    // Reset with visibility filter and default to tenant view
    const filteredUsers = filterUsersByVisibility(allUsers);
    displayUsers(filteredUsers, 'tenant'); // Default to showing tenants only
}

// ============================================
// SELECT USER FOR MANAGEMENT
// ============================================
function selectUserForManagement(userId) {
    document.getElementById('manageUserId').value = userId;
    document.getElementById('manageUserResult').innerHTML = `
        <div class="alert alert-success">✅ Selected user: ${esc(userId)}</div>
    `;
    document.getElementById('manageUserId').scrollIntoView({ behavior: 'smooth', block: 'center' });
}

// ============================================
// MODULE TOGGLE - Updated with smooth scrolling and header offset
// ============================================
function toggleModule(moduleId) {
    const module = document.getElementById(moduleId);
    if (module) {
        const allModules = ['userRolesModule', 'buildingPropertyModule', 'agreementsModule', 'viewTeamModule', 'tenantsReportModule', 'manageBuildingsModule', 'managePropertiesModule', 'manageAllUsersModule'];
        allModules.forEach(id => {
            if (id !== moduleId) {
                const otherModule = document.getElementById(id);
                if (otherModule) otherModule.style.display = 'none';
            }
        });
        
        if (module.style.display === 'block') {
            module.style.display = 'none';
        } else {
            module.style.display = 'block';
            module.style.animation = 'fadeSlideIn 0.3s ease';
            
            // 👇 NEW: Scroll to the module with smooth behavior and header offset
            setTimeout(() => {
                // Get the header height (adjust based on your actual header)
                const header = document.querySelector('header') || document.querySelector('.header') || document.querySelector('nav');
                let headerHeight = 80; // Default fallback
                if (header) {
                    headerHeight = header.offsetHeight || 80;
                }
                
                const moduleRect = module.getBoundingClientRect();
                const scrollY = window.scrollY + moduleRect.top - headerHeight - 20; // 20px extra padding
                
                window.scrollTo({
                    top: scrollY,
                    behavior: 'smooth'
                });
            }, 150);
            
            // Load content based on module type
            if (moduleId === 'viewTeamModule') {
                loadTeam();
            } else if (moduleId === 'tenantsReportModule') {
                loadTenantsReport();
            } else if (moduleId === 'manageBuildingsModule') {
                loadBuildingsForManagement();
            } else if (moduleId === 'managePropertiesModule') {
                loadPropertiesForManagement();
            } else if (moduleId === 'manageAllUsersModule') {
                loadAllUsersForManagement();
            }
        }
    }
}

// ============================================
// MANAGE USER STATUS
// ============================================
async function manageUser() {
    const userId = document.getElementById('manageUserId').value;
    const action = document.getElementById('manageAction').value;
    const applyButton = document.querySelector('button[onclick="manageUser()"]');
    
    if (!userId) {
        alert('Please enter or select a User ID');
        return;
    }
    
    if (!confirm(`Are you sure you want to ${action} user ${userId}?`)) {
        return;
    }
    
    const resultDiv = document.getElementById('manageUserResult');
    if (applyButton) {
        showButtonSpinner(applyButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Processing request...</div>';
    
    try {
        const response = await fetch('/api/admin/manage_user_status', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ user_id: userId, action: action })
        });
        const data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
            loadAllUsers();
            document.getElementById('manageUserId').value = '';
        } else {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to update user')}</div>`;
        }
    } catch (error) {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
    } finally {
        if (applyButton) {
            hideButtonSpinner(applyButton);
        }
    }
}

// ============================================
// LOAD USERS FOR DROPDOWN (For Assign Tenant)
// ============================================
async function loadUsersForDropdown() {
    try {
        const response = await fetch('/api/admin/get_users_for_dropdown');
        const data = await response.json();
        const select = document.getElementById('assignTenantUserId');
        if (select && data.success) {
            select.innerHTML = '<option value="">-- Select User --</option>';
            if (data.users && data.users.length > 0) {
                data.users.forEach(user => {
                    const option = document.createElement('option');
                    option.value = user.user_id;
                    option.textContent = `${user.user_id} - ${user.name} (${user.email})`;
                    select.appendChild(option);
                });
            } else {
                const option = document.createElement('option');
                option.value = '';
                option.textContent = 'No regular users available';
                select.appendChild(option);
            }
        }
    } catch (error) {
        console.error('Error loading users for dropdown:', error);
        const select = document.getElementById('assignTenantUserId');
        if (select) {
            select.innerHTML = '<option value="">Error loading users</option>';
        }
    }
}



//  }
//}

// ============================================
// ASSIGN TENANT TO PROPERTY (Agent/Sub-Admin)
// ============================================
async function assignTenantToProperty() {
    const userId = document.getElementById('assignTenantUserId').value;
    const propertyId = document.getElementById('assignPropertyId').value;
    const startDate = document.getElementById('rentalStartDate').value;
    const endDate = document.getElementById('rentalEndDate').value;
    const assignButton = document.querySelector('button[onclick="assignTenantToProperty()"]');
    const resultDiv = document.getElementById('assignTenantResult');
    
    if (!userId || !propertyId) {
        alert('Please select both a User and a Property');
        return;
    }
    
    if (!startDate || !endDate) {
        alert('Please select both rental start and end dates');
        return;
    }
    
    const start = new Date(startDate);
    const end = new Date(endDate);
    if (end <= start) {
        alert('Rental end date must be after start date');
        return;
    }
    
    if (assignButton) {
        showButtonSpinner(assignButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Submitting tenant request...</div>';
    
    try {
        const response = await fetch('/api/admin/request_tenant_assignment', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                user_id: userId,
                property_id: propertyId,
                rental_start_date: startDate,
                rental_end_date: endDate
            })
        });
        const data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
                <p style="margin-top:0.5rem;">The administrator will review and approve your request.</p>
            `;
            document.getElementById('assignTenantUserId').value = '';
            document.getElementById('assignPropertyId').value = '';
            document.getElementById('rentalStartDate').value = '';
            document.getElementById('rentalEndDate').value = '';
            showToast('✅ Tenant request submitted for approval!', 'success');
            // Refresh dropdowns
            loadUsersForDropdown();
            loadAvailableProperties();
        } else {
            resultDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to submit request')}</div>
            `;
        }
    } catch (error) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    } finally {
        if (assignButton) {
            hideButtonSpinner(assignButton);
        }
    }
}

// ============================================
// LOAD PENDING TENANT REQUESTS (For Admins)
// ============================================
async function loadPendingTenantRequests() {
    const container = document.getElementById('tenantRequestsContainer');
    if (!container) return;
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading pending requests...
        </div>
    `;
    
    try {
        const response = await fetch('/api/admin/get_tenant_requests');
        const data = await response.json();
        
        if (data.success && data.requests && data.requests.length > 0) {
            let html = '<div style="margin-top:0.5rem;">';
            
            data.requests.forEach(req => {
                html += `
                    <div style="border:1px solid var(--border); padding:1rem; border-radius:8px; margin-bottom:0.75rem;">
                        <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap;">
                            <div>
                                <strong style="color:var(--accent);">${esc(req.user_id)}</strong>
                                <span style="margin-left:0.75rem;">${esc(req.user_name || req.user_id)}</span>
                                <br>
                                <small style="color:var(--muted);">
                                    Property: ${esc(req.property_name)} | 
                                    Price: ₦${esc(req.property_price || 0)} |
                                    Requested by: ${esc(req.requested_by_name || req.requested_by)}
                                </small>
                                ${req.rental_start_date && req.rental_end_date ? `
                                <br>
                                <small style="color:var(--success);">
                                    Rental Period: ${esc(req.rental_start_date)} to ${esc(req.rental_end_date)}
                                </small>
                                ` : `
                                <br>
                                <small style="color:var(--warning);">
                                    ⚠️ Rental dates not set - required for approval
                                </small>
                                `}
                                <br>
                                <small style="color:var(--muted-2);">
                                    Requested: ${esc(new Date(req.requested_at).toLocaleDateString())}
                                </small>
                            </div>
                            <div style="display:flex; gap:0.5rem; flex-wrap:wrap; margin-top:0.5rem;">
                                <button onclick="showApproveRequestForm('${escJs(req.id)}')" 
                                        class="btn btn-primary" style="background:var(--success); font-size:0.85rem;">
                                    ✅ Approve
                                </button>
                                <button onclick="rejectTenantRequest('${escJs(req.id)}')" 
                                        class="btn btn-primary" style="background:var(--danger); font-size:0.85rem;">
                                    ❌ Reject
                                </button>
                            </div>
                        </div>
                    </div>
                `;
            });
            
            html += '</div>';
            container.innerHTML = html;
        } else {
            container.innerHTML = `
                <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                    <p style="color:var(--muted);">No pending tenant requests at this time.</p>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading pending requests:', error);
        container.innerHTML = `<div class="alert alert-error">❌ Error loading requests: ${esc(error.message)}</div>`;
    }
}

// ============================================
// REJECT TENANT REQUEST
// ============================================
async function rejectTenantRequest(requestId) {
    if (!confirm('Are you sure you want to reject this tenant request?')) {
        return;
    }
    
    const resultDiv = document.getElementById('tenantRequestActionResult');
    const rejectButton = document.querySelector('#tenantRequestsContainer .btn-danger');
    
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Processing rejection...</div>';
    
    try {
        const response = await fetch('/api/admin/approve_tenant_request', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                request_id: requestId,
                action: 'reject'
            })
        });
        const data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
            `;
            loadPendingTenantRequests();
            loadAllUsers();
            showToast('✅ Tenant request rejected', 'warning');
        } else {
            resultDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to reject request')}</div>
            `;
        }
    } catch (error) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    }
}

// ============================================
// LOAD PENDING PAYMENTS (For Admins)
// ============================================
async function loadPendingPayments() {
    const container = document.getElementById('pendingPaymentsContainer');
    if (!container) return;
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading pending payments...
        </div>
    `;
    
    try {
        const response = await fetch('/api/admin/get_users');
        const data = await response.json();
        
        if (data.success) {
            // Filter users with pending_payment status
            const pendingPayments = data.users.filter(u => 
                u.user_category === 'Tenant' && 
                u.tenant_status === 'pending_payment'
            );
            
            if (pendingPayments.length === 0) {
                container.innerHTML = '<p style="color:var(--muted);">No pending payment confirmations at this time.</p>';
                return;
            }
            
            let html = '<div style="margin-top:0.5rem;">';
            pendingPayments.forEach(user => {
                html += `
                    <div style="border:1px solid var(--warning); padding:1rem; border-radius:8px; margin-bottom:0.5rem; background:var(--warning-tint);">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap;">
                            <div>
                                <strong style="color:var(--accent);">${esc(user.user_id)}</strong>
                                <span style="margin-left:0.75rem;">${esc(user.first_name)} ${esc(user.last_name)}</span>
                                <br>
                                <small style="color:var(--muted);">
                                    Rent: ₦${esc(user.rent_amount || 0)} | 
                                    ${esc(user.rental_start_date)} to ${esc(user.rental_end_date)}
                                </small>
                                ${user.payment_reference ? `<br><small style="color:var(--accent);">Payment Ref: ${esc(user.payment_reference)}</small>` : ''}
                            </div>
                            <div style="display:flex; gap:0.5rem; margin-top:0.5rem;">
                                <button onclick="verifyPaymentAndActivate('${escJs(user.user_id)}')" 
                                        class="btn btn-primary" style="background:var(--success); font-size:0.85rem;">
                                    ✅ Verify & Activate
                                </button>
                            </div>
                        </div>
                    </div>
                `;
            });
            html += '</div>';
            container.innerHTML = html;
        }
    } catch (error) {
        console.error('Error loading pending payments:', error);
        container.innerHTML = `<p style="color:var(--danger);">Error loading pending payments</p>`;
    }
}

// ============================================
// VERIFY PAYMENT AND ACTIVATE (Admin)
// ============================================
async function verifyPaymentAndActivate(userId) {
    if (!confirm(`Have you verified the payment from ${userId}? This will mark their payment as verified and activate their tenancy if their agreement has already been signed.`)) {
        return;
    }
    
    const paymentRef = prompt('Enter the payment reference or transaction ID to verify:');
    if (!paymentRef) return;
    
    const container = document.getElementById('pendingPaymentsContainer');
    
    container.innerHTML = '<div style="color:var(--accent);">⏳ Processing activation...</div>';
    
    try {
        const response = await fetch('/api/admin/verify_payment_and_activate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                user_id: userId,
                payment_reference: paymentRef
            })
        });
        const data = await response.json();
        
        if (data.success) {
            container.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
            `;
            showToast(
                data.activated ? '✅ Tenant activated successfully!' : '📝 Payment verified - awaiting tenant signature.',
                'success'
            );
            setTimeout(() => {
                loadPendingPayments();
                loadAllUsers();
                loadPendingTenantRequests();
            }, 2000);
        } else {
            container.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to activate')}</div>
            `;
        }
    } catch (error) {
        container.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    }
}


// ============================================
// SHOW APPROVE REQUEST FORM (With Date Selection)
// ============================================
function showApproveRequestForm(requestId) {
    const container = document.getElementById('tenantRequestActionResult');
    container.innerHTML = `
        <div style="border:2px solid var(--accent); padding:1.5rem; border-radius:8px; background:var(--accent-tint); margin-top:1rem;">
            <h4 style="margin-top:0;">Approve Tenant Request</h4>
            <p>Set the rental period for this tenant:</p>
            
            <div style="display:flex; gap:1rem; flex-wrap:wrap; margin:1rem 0;">
                <div style="flex:1; min-width:150px;">
                    <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Rental Start Date</label>
                    <input type="date" id="approveStartDate_${esc(requestId)}" class="form-control" required>
                </div>
                <div style="flex:1; min-width:150px;">
                    <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Rental End Date</label>
                    <input type="date" id="approveEndDate_${esc(requestId)}" class="form-control" required>
                </div>
            </div>
            
            <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
                <button onclick="approveTenantRequestWithDates('${escJs(requestId)}')" 
                        class="btn btn-primary" style="background:var(--success);">
                    ✅ Approve with Dates
                </button>
                <button onclick="document.getElementById('tenantRequestActionResult').innerHTML=''" 
                        class="btn btn-secondary">
                    Cancel
                </button>
            </div>
        </div>
    `;
    
    // Set default dates (today and 1 year from now)
    const today = new Date().toISOString().split('T')[0];
    const oneYearLater = new Date();
    oneYearLater.setFullYear(oneYearLater.getFullYear() + 1);
    const endDate = oneYearLater.toISOString().split('T')[0];
    
    document.getElementById(`approveStartDate_${requestId}`).value = today;
    document.getElementById(`approveEndDate_${requestId}`).value = endDate;
}

// ============================================
// APPROVE TENANT REQUEST WITH DATES
// ============================================
async function approveTenantRequestWithDates(requestId) {
    const startDate = document.getElementById(`approveStartDate_${requestId}`).value;
    const endDate = document.getElementById(`approveEndDate_${requestId}`).value;
    
    if (!startDate || !endDate) {
        alert('Please select both rental start and end dates.');
        return;
    }
    
    if (new Date(endDate) <= new Date(startDate)) {
        alert('Rental end date must be after start date.');
        return;
    }
    
    if (!confirm('Are you sure you want to approve this tenant request?')) {
        return;
    }
    
    const resultDiv = document.getElementById('tenantRequestActionResult');
    const approveButton = document.querySelector('#tenantRequestActionResult .btn-primary');
    
    if (approveButton) {
        showButtonSpinner(approveButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Processing approval...</div>';
    
    try {
        const response = await fetch('/api/admin/approve_tenant_request', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                request_id: requestId,
                action: 'approve',
                rental_start_date: startDate,
                rental_end_date: endDate
            })
        });
        const data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
                <p style="margin-top:0.5rem;">The tenant has been notified. They need to make payment to complete activation.</p>
            `;
            loadPendingTenantRequests();
            loadAllUsers();
            showToast('✅ Tenant request approved!', 'success');
        } else {
            resultDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to approve request')}</div>
            `;
        }
    } catch (error) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    } finally {
        if (approveButton) {
            hideButtonSpinner(approveButton);
        }
    }
}



// ============================================
// CREATE SUB-ADMINISTRATOR - Updated with tab switching
// ============================================
document.getElementById('createSubAdminForm')?.addEventListener('submit', function(e) {
    e.preventDefault();
    
    const submitButton = this.querySelector('button[type="submit"]');
    const resultDiv = document.getElementById('createSubAdminResult');
    
    // Get the user category
    const userCategorySelect = document.getElementById('subAdminUserCategory');
    const userCategory = userCategorySelect ? userCategorySelect.value : 'Sub-Administrator';
    
    const data = {
        user_id: document.getElementById('subAdminUserId').value,
        email: document.getElementById('subAdminEmail').value,
        first_name: document.getElementById('subAdminFirstName').value,
        last_name: document.getElementById('subAdminLastName').value,
        password: document.getElementById('subAdminPassword').value,
        username: document.getElementById('subAdminUsername').value,
        user_category: userCategory,
        permissions: {
            can_create_agents: document.getElementById('subCanCreateAgents').checked,
            can_create_buildings: document.getElementById('subCanCreateBuildings').checked,
            can_create_properties: document.getElementById('subCanCreateProperties').checked,
            can_manage_tenants: document.getElementById('subCanManageTenants').checked
        }
    };
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Creating user...</div>';
    
    fetch('/api/admin/create_sub_admin', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
            document.getElementById('createSubAdminForm').reset();
            showToast('✅ User created successfully!', 'success');
            
            // Switch to Agent tab after successful creation
            setTimeout(() => {
                switchTab('userRolesModule', 'tabAgent');
                // Clear the result after switching
                document.getElementById('createAgentResult').innerHTML = '';
            }, 1500);
        } else {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to create user')}</div>`;
        }
    })
    .catch(error => {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
    })
    .finally(() => {
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    });
});

// ============================================
// CREATE AGENT
// ============================================
document.getElementById('createAgentForm')?.addEventListener('submit', function(e) {
    e.preventDefault();
    
    const submitButton = this.querySelector('button[type="submit"]');
    const resultDiv = document.getElementById('createAgentResult');
    
    const data = {
        user_id: document.getElementById('agentUserId').value,
        email: document.getElementById('agentEmail').value,
        first_name: document.getElementById('agentFirstName').value,
        last_name: document.getElementById('agentLastName').value,
        password: document.getElementById('agentPassword').value,
        username: document.getElementById('agentUsername').value
    };
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Creating Agent...</div>';
    
    fetch('/api/admin/create_agent', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
            document.getElementById('createAgentForm').reset();
            showToast('✅ Agent created successfully!', 'success');
            setTimeout(() => location.reload(), 2000);
        } else {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to create Agent')}</div>`;
        }
    })
    .catch(error => {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
    })
    .finally(() => {
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    });
});

// ============================================
// CREATE BUILDING - Updated with tab switching
// ============================================
document.getElementById('createBuildingForm')?.addEventListener('submit', function(e) {
    e.preventDefault();
    
    const submitButton = this.querySelector('button[type="submit"]');
    const resultDiv = document.getElementById('createBuildingResult');
    const formData = new FormData(this);
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Creating building...</div>';
    
    fetch('/api/admin/create_building', {
        method: 'POST',
        body: formData
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
            showToast('✅ Building created successfully!', 'success');
            
            // Switch to Property tab after successful creation
            setTimeout(() => {
                // Refresh the building dropdown in the property form
                const propertyBuildingSelect = document.getElementById('propertyBuilding');
                if (propertyBuildingSelect) {
                    // Add the new building to the dropdown
                    const newOption = document.createElement('option');
                    newOption.value = data.building._id || data.building.id;
                    newOption.textContent = data.building.name;
                    propertyBuildingSelect.appendChild(newOption);
                    propertyBuildingSelect.value = newOption.value;
                }
                switchTab('buildingPropertyModule', 'tabProperty');
                document.getElementById('createPropertyResult').innerHTML = '';
            }, 1500);
        } else {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to create building')}</div>`;
        }
    })
    .catch(error => {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
    })
    .finally(() => {
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    });
});

// ============================================
// CREATE PROPERTY - Updated with Agreement Flow
// ============================================
document.getElementById('createPropertyForm')?.addEventListener('submit', function(e) {
    e.preventDefault();
    
    const submitButton = this.querySelector('button[type="submit"]');
    const resultDiv = document.getElementById('createPropertyResult');
    const formData = new FormData(this);
    const count = parseInt(document.getElementById('propertyCount')?.value || 1);
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    
    if (count > 1) {
        resultDiv.innerHTML = `<div style="color:var(--accent);">⏳ Creating ${esc(count)} properties... This may take a moment.</div>`;
    } else {
        resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Creating property...</div>';
    }
    
    // Use the batch endpoint if count > 1
    const endpoint = count > 1 ? '/api/admin/create_multiple_properties' : '/api/admin/create_property';
    
    fetch(endpoint, {
        method: 'POST',
        body: formData
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            let message = '';
            let propertyId = null;
            let propertyName = '';
            
            if (data.count && data.count > 1) {
                message = `✅ ${data.message}`;
                showToast(`✅ ${data.count} properties created successfully!`, 'success');
                // For multiple properties, use the first one
                if (data.properties && data.properties.length > 0) {
                    propertyId = data.properties[0]._id || data.properties[0].id;
                    propertyName = data.properties[0].name;
                }
            } else {
                message = `✅ ${data.message}`;
                showToast('✅ Property created successfully!', 'success');
                propertyId = data.property?._id || data.property?.id;
                propertyName = data.property?.name || '';
            }
            
            resultDiv.innerHTML = `<div class="alert alert-success">${esc(message)}</div>`;
            
            // Reset form
            document.getElementById('createPropertyForm').reset();
            document.getElementById('propertyPhotoPreview').innerHTML = '';
            
            // 👇 NEW: Show agreement creation prompt
            if (propertyId) {
                showAgreementPrompt(propertyId, propertyName);
            } else {
                // If no property ID, just reload
                setTimeout(() => location.reload(), 2000);
            }
        } else {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to create property(ies)')}</div>`;
        }
    })
    .catch(error => {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
    })
    .finally(() => {
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    });
});

// ============================================
// SHOW AGREEMENT PROMPT AFTER PROPERTY CREATION
// ============================================
function showAgreementPrompt(propertyId, propertyName) {
    // Create a modal/prompt for agreement creation
    const overlay = document.createElement('div');
    overlay.id = 'agreementPromptOverlay';
    overlay.style.cssText = `
        position: fixed;
        top: 0;
        left: 0;
        width: 100%;
        height: 100%;
        background: rgba(0,0,0,0.5);
        z-index: 99998;
        display: flex;
        justify-content: center;
        align-items: center;
        backdrop-filter: blur(4px);
    `;
    
    const promptDiv = document.createElement('div');
    promptDiv.style.cssText = `
        background: white;
        padding: 2rem;
        border-radius: 12px;
        max-width: 500px;
        width: 95%;
        box-shadow: 0 20px 60px rgba(0,0,0,0.3);
        animation: scaleIn 0.3s ease;
        position: relative;
        z-index: 99999;
    `;
    
    promptDiv.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:1rem;">
            <h3 style="margin:0; color:var(--accent);">Create Agreement</h3>
            <button onclick="closeAgreementPrompt()" 
                    style="background:var(--danger); color:white; border:none; border-radius:50%; width:30px; height:30px; cursor:pointer; font-size:1.2rem;">×</button>
        </div>
        <p style="color:var(--muted); margin-bottom:0.5rem;">
            Property <strong>"${esc(propertyName)}"</strong> created successfully!
        </p>
        <p style="color:var(--muted); margin-bottom:1rem;">
            Would you like to create an agreement/contract for this property?
        </p>
        
        <div style="display:flex; flex-direction:column; gap:0.75rem;">
            <button onclick="openAgreementFromTemplate('${escJs(propertyId)}', '${escJs(propertyName)}')" 
                    class="btn btn-primary" style="background:var(--success); width:100%;">
                📝 Create Agreement from Template
            </button>
            <button onclick="createNewAgreement('${escJs(propertyId)}', '${escJs(propertyName)}')" 
                    class="btn btn-primary" style="background:var(--accent); width:100%;">
                ✏️ Create New Agreement
            </button>
            <button onclick="closeAgreementPrompt()" 
                    class="btn btn-secondary" style="width:100%;">
                Skip (Create Later)
            </button>
        </div>
    `;
    
    overlay.appendChild(promptDiv);
    document.body.appendChild(overlay);
    
    // 👇 FIX: Remove auto-reload - user should control when to close
    // The closeAgreementPrompt function will handle cleanup without reloading
}

// ============================================
// CLOSE AGREEMENT PROMPT - FIXED (No auto-reload)
// ============================================
function closeAgreementPrompt() {
    const overlay = document.getElementById('agreementPromptOverlay');
    if (overlay) overlay.remove();
    
    // Close template selection overlay if open
    const templateOverlay = document.getElementById('templateSelectionOverlay');
    if (templateOverlay) templateOverlay.remove();
    
    // Close agreement form overlay if open
    const formOverlay = document.getElementById('agreementFormOverlay');
    if (formOverlay) formOverlay.remove();
    
    // 👇 FIX: Do NOT reload the page - let the user continue working
    // Show a toast notification instead
    showToast('Property created! You can create an agreement later from the Agreements module.', 'info');
}

// ============================================
// OPEN AGREEMENT FROM TEMPLATE - FIXED
// ============================================
async function openAgreementFromTemplate(propertyId, propertyName) {
    // Close the prompt
    const overlay = document.getElementById('agreementPromptOverlay');
    if (overlay) overlay.remove();
    
    try {
        // Fetch available templates
        const response = await fetch('/api/admin/get_agreement_templates');
        const data = await response.json();
        
        if (data.success && data.templates && data.templates.length > 0) {
            // Show template selection
            showTemplateSelection(propertyId, propertyName, data.templates);
        } else {
            // No templates available, create new
            showToast('No existing agreement templates found. Creating a new agreement...', 'info');
            setTimeout(() => {
                createNewAgreement(propertyId, propertyName);
            }, 1000);
        }
    } catch (error) {
        console.error('Error loading templates:', error);
        showToast('Error loading templates. Creating a new agreement...', 'error');
        setTimeout(() => {
            createNewAgreement(propertyId, propertyName);
        }, 1000);
    }
}

// ============================================
// SHOW TEMPLATE SELECTION - FIXED (No auto-reload)
// ============================================
function showTemplateSelection(propertyId, propertyName, templates) {
    const overlay = document.createElement('div');
    overlay.id = 'templateSelectionOverlay';
    overlay.style.cssText = `
        position: fixed;
        top: 0;
        left: 0;
        width: 100%;
        height: 100%;
        background: rgba(0,0,0,0.5);
        z-index: 99998;
        display: flex;
        justify-content: center;
        align-items: center;
        backdrop-filter: blur(4px);
    `;
    
    let templatesHtml = templates.map(t => `
        <div style="border:1px solid var(--border); padding:0.75rem 1rem; border-radius:6px; cursor:pointer; transition:background 0.2s;"
             onmouseover="this.style.background='var(--accent-tint)'"
             onmouseout="this.style.background='white'"
             onclick="selectTemplateAndCreateAgreement('${escJs(propertyId)}', '${escJs(propertyName)}', '${escJs(t.id)}')">
            <div style="display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <strong style="color:var(--accent);">${esc(t.name || 'Template')}</strong>
                    <div style="font-size:0.85rem; color:var(--muted); margin-top:0.1rem;">
                        Property: ${esc(t.property_name || 'N/A')} | Rent: ₦${esc(t.rent_amount || 0)}
                    </div>
                </div>
                <span style="color:var(--success); font-size:0.8rem;">${esc(new Date(t.created_at).toLocaleDateString())}</span>
            </div>
        </div>
    `).join('');
    
    const selectionDiv = document.createElement('div');
    selectionDiv.style.cssText = `
        background: white;
        padding: 2rem;
        border-radius: 12px;
        max-width: 600px;
        width: 95%;
        max-height: 80vh;
        overflow-y: auto;
        box-shadow: 0 20px 60px rgba(0,0,0,0.3);
        animation: scaleIn 0.3s ease;
        position: relative;
        z-index: 99999;
    `;
    
    selectionDiv.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:1rem;">
            <h3 style="margin:0; color:var(--accent);">Select Agreement Template</h3>
            <button onclick="closeTemplateSelection()" 
                    style="background:var(--danger); color:white; border:none; border-radius:50%; width:30px; height:30px; cursor:pointer; font-size:1.2rem;">×</button>
        </div>
        <p style="color:var(--muted); margin-bottom:1rem;">
            Select an existing agreement to use as a template for <strong>"${esc(propertyName)}"</strong>
        </p>
        
        <div style="display:flex; flex-direction:column; gap:0.5rem; margin-bottom:1rem;">
            ${templatesHtml}
        </div>
        
        <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
            <button onclick="createNewAgreement('${escJs(propertyId)}', '${escJs(propertyName)}')" 
                    class="btn btn-primary" style="background:var(--accent); flex:1;">
                ✏️ Create New Instead
            </button>
            <button onclick="closeTemplateSelection()" 
                    class="btn btn-secondary">
                Cancel
            </button>
        </div>
    `;
    
    overlay.appendChild(selectionDiv);
    document.body.appendChild(overlay);
}

// ============================================
// CLOSE TEMPLATE SELECTION
// ============================================
function closeTemplateSelection() {
    const overlay = document.getElementById('templateSelectionOverlay');
    if (overlay) overlay.remove();
    // Show the prompt again if user wants to go back
    // But don't auto-reload
}

// ============================================
// SELECT TEMPLATE AND CREATE AGREEMENT
// ============================================
async function selectTemplateAndCreateAgreement(propertyId, propertyName, templateId) {
    // Close the template selection overlay
    document.getElementById('templateSelectionOverlay')?.remove();
    
    showToast('⏳ Loading template...', 'info');
    
    try {
        const response = await fetch(`/api/admin/get_agreement_template/${templateId}`);
        const data = await response.json();
        
        if (data.success && data.template) {
            const template = data.template;
            // Open agreement form with template data
            showAgreementForm(propertyId, propertyName, template);
        } else {
            showToast('❌ Failed to load template. Creating new agreement...', 'error');
            setTimeout(() => {
                createNewAgreement(propertyId, propertyName);
            }, 1000);
        }
    } catch (error) {
        console.error('Error loading template:', error);
        showToast('❌ Error loading template. Creating new agreement...', 'error');
        setTimeout(() => {
            createNewAgreement(propertyId, propertyName);
        }, 1000);
    }
}


// ============================================
// SHOW AGREEMENT FORM (with template data) - FIXED TENANT FILTER
// ============================================
function showAgreementForm(propertyId, propertyName, template = null) {
    // Close any existing overlays
    document.getElementById('templateSelectionOverlay')?.remove();
    document.getElementById('agreementPromptOverlay')?.remove();
    
    // Get tenants for dropdown - FIXED to include pending_payment, pending_agreement and active tenants
    fetch('/api/admin/get_users')
        .then(response => response.json())
        .then(data => {
            // 👇 FIX: Include 'active', 'pending_payment', and 'pending_agreement' tenants
            const tenants = data.users?.filter(u => 
                u.user_category === 'Tenant' && 
                (u.tenant_status === 'active' || u.tenant_status === 'pending_payment' || u.tenant_status === 'pending_agreement')
            ) || [];
            
            const overlay = document.createElement('div');
            overlay.id = 'agreementFormOverlay';
            overlay.style.cssText = `
                position: fixed;
                top: 0;
                left: 0;
                width: 100%;
                height: 100%;
                background: rgba(0,0,0,0.5);
                z-index: 99998;
                display: flex;
                justify-content: center;
                align-items: center;
                backdrop-filter: blur(4px);
            `;
            
            const formDiv = document.createElement('div');
            formDiv.style.cssText = `
                background: white;
                padding: 2rem;
                border-radius: 12px;
                max-width: 600px;
                width: 95%;
                max-height: 90vh;
                overflow-y: auto;
                box-shadow: 0 20px 60px rgba(0,0,0,0.3);
                animation: scaleIn 0.3s ease;
                position: relative;
                z-index: 99999;
            `;
            
            // Generate tenant options with better display
            let tenantOptions = '<option value="">-- Select Tenant --</option>';
            if (tenants.length > 0) {
                tenants.forEach(t => {
                    const name = `${t.first_name || ''} ${t.last_name || ''}`.trim() || t.user_id;
                    const statusLabel = t.tenant_status === 'active' ? '✅ Active' : t.tenant_status === 'pending_agreement' ? '📝 Awaiting Signature' : '⏳ Payment Pending';
                    tenantOptions += `
                        <option value="${esc(t.user_id)}">${esc(t.user_id)} - ${esc(name)} (${esc(t.email || 'No email')}) ${esc(statusLabel)}</option>
                    `;
                });
            } else {
                tenantOptions += `<option value="">No tenants available</option>`;
            }
            
            const templateData = template || {};
            
            // Properly format dates from template
            let startDate = templateData.start_date || '';
            let endDate = templateData.end_date || '';
            
            // If dates exist but are not in YYYY-MM-DD format, try to format them
            if (startDate && !startDate.match(/^\d{4}-\d{2}-\d{2}$/)) {
                try {
                    const d = new Date(startDate);
                    if (!isNaN(d.getTime())) {
                        startDate = d.toISOString().split('T')[0];
                    }
                } catch (e) {
                    startDate = '';
                }
            }
            
            if (endDate && !endDate.match(/^\d{4}-\d{2}-\d{2}$/)) {
                try {
                    const d = new Date(endDate);
                    if (!isNaN(d.getTime())) {
                        endDate = d.toISOString().split('T')[0];
                    }
                } catch (e) {
                    endDate = '';
                }
            }
            
            // If no dates from template, set defaults
            if (!startDate) {
                const today = new Date();
                startDate = today.toISOString().split('T')[0];
            }
            if (!endDate) {
                const oneYearLater = new Date();
                oneYearLater.setFullYear(oneYearLater.getFullYear() + 1);
                endDate = oneYearLater.toISOString().split('T')[0];
            }
            
            formDiv.innerHTML = `
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:1rem;">
                    <h3 style="margin:0; color:var(--accent);">Create Agreement</h3>
                    <button onclick="document.getElementById('agreementFormOverlay').remove()" 
                            style="background:var(--danger); color:white; border:none; border-radius:50%; width:30px; height:30px; cursor:pointer; font-size:1.2rem;">×</button>
                </div>
                <p style="color:var(--muted); margin-bottom:1rem;">
                    Create an agreement/contract for <strong>"${esc(propertyName)}"</strong>
                    ${template ? '<span style="color:var(--success);"> (Template loaded)</span>' : ''}
                </p>
                
                <form id="agreementForm" style="display:flex; flex-direction:column; gap:0.75rem;">
                    <input type="hidden" id="agreementPropertyId" value="${esc(propertyId)}">
                    <input type="hidden" id="agreementPropertyName" value="${esc(propertyName)}">
                    
                    <div>
                        <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Agreement Name</label>
                        <input type="text" id="agreementName" class="form-control" 
                               value="${templateData.name || `Agreement - ${esc(propertyName)}`}" required>
                    </div>
                    
                    <div>
                        <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Select Tenant</label>
                        <select id="agreementTenantId" class="form-control" required>
                            ${tenantOptions}
                        </select>
                        ${tenants.length === 0 ? '<small style="color:var(--warning);">⚠️ No active tenants found. Please create a tenant first.</small>' : ''}
                    </div>
                    
                    <div style="display:grid; grid-template-columns: 1fr 1fr; gap:0.75rem;">
                        <div>
                            <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Start Date</label>
                            <input type="date" id="agreementStartDate" class="form-control" 
                                   value="${esc(startDate)}" required>
                        </div>
                        <div>
                            <label style="display:block; margin-bottom:0.25rem; font-weight:500;">End Date</label>
                            <input type="date" id="agreementEndDate" class="form-control" 
                                   value="${esc(endDate)}" required>
                        </div>
                    </div>
                    
                    <div>
                        <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Rent Amount (₦)</label>
                        <input type="number" id="agreementRentAmount" class="form-control" 
                               value="${esc(templateData.rent_amount || 0)}" required>
                    </div>
                    
                    <div>
                        <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Terms & Conditions</label>
                        <textarea id="agreementTerms" class="form-control" rows="4" required>${esc(templateData.terms || 'Standard tenancy terms apply. Tenant agrees to pay rent on time and maintain the property.')}</textarea>
                    </div>
                    
                    <div style="display:flex; gap:0.5rem; margin-top:0.5rem;">
                        <button type="submit" class="btn btn-primary" style="background:var(--success); flex:1;">
                            📄 Create Agreement
                        </button>
                        <button type="button" onclick="document.getElementById('agreementFormOverlay').remove()" 
                                class="btn btn-secondary">
                            Cancel
                        </button>
                    </div>
                </form>
                <div id="agreementFormResult" style="margin-top:0.75rem;"></div>
            `;
            
            overlay.appendChild(formDiv);
            document.body.appendChild(overlay);
            
            // Handle form submission
            document.getElementById('agreementForm').addEventListener('submit', function(e) {
                e.preventDefault();
                submitAgreementForm();
            });
        })
        .catch(error => {
            console.error('Error loading tenants:', error);
            showToast('❌ Error loading tenants for agreement', 'error');
        });
}

// ============================================
// SUBMIT AGREEMENT FORM - FIXED VALIDATION
// ============================================
async function submitAgreementForm() {
    const submitButton = document.querySelector('#agreementForm button[type="submit"]');
    const resultDiv = document.getElementById('agreementFormResult');
    
    const startDateInput = document.getElementById('agreementStartDate');
    const endDateInput = document.getElementById('agreementEndDate');
    const tenantSelect = document.getElementById('agreementTenantId');
    
    const data = {
        property_id: document.getElementById('agreementPropertyId').value,
        property_name: document.getElementById('agreementPropertyName').value,
        tenant_id: tenantSelect.value,
        name: document.getElementById('agreementName').value,
        start_date: startDateInput.value,
        end_date: endDateInput.value,
        rent_amount: parseFloat(document.getElementById('agreementRentAmount').value) || 0,
        terms: document.getElementById('agreementTerms').value
    };
    
    // Validate
    if (!data.tenant_id) {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Please select a tenant.</div>`;
        tenantSelect.focus();
        return;
    }
    
    if (!data.start_date || !data.end_date) {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Please select both start and end dates.</div>`;
        if (!data.start_date) startDateInput.focus();
        else endDateInput.focus();
        return;
    }
    
    // Better date validation
    try {
        const start = new Date(data.start_date);
        const end = new Date(data.end_date);
        
        if (isNaN(start.getTime()) || isNaN(end.getTime())) {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ Invalid date format. Please select valid dates.</div>`;
            return;
        }
        
        if (end <= start) {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ End date must be after start date.</div>`;
            endDateInput.focus();
            return;
        }
    } catch (e) {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Invalid date format. Please select valid dates.</div>`;
        return;
    }
    
    if (data.rent_amount <= 0) {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Rent amount must be greater than 0.</div>`;
        document.getElementById('agreementRentAmount').focus();
        return;
    }
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Creating agreement...</div>';
    
    try {
        const response = await fetch('/api/agreements/create_agreement', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
        const result = await response.json();
        
        if (result.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(result.message)}</div>
                <p style="margin-top:0.5rem; color:var(--success);">🎉 Agreement created successfully!</p>
            `;
            showToast('✅ Agreement created successfully!', 'success');
            
            // Close the form and show success
            setTimeout(() => {
                // Remove all overlays
                const formOverlay = document.getElementById('agreementFormOverlay');
                if (formOverlay) formOverlay.remove();
                
                const templateOverlay = document.getElementById('templateSelectionOverlay');
                if (templateOverlay) templateOverlay.remove();
                
                const promptOverlay = document.getElementById('agreementPromptOverlay');
                if (promptOverlay) promptOverlay.remove();
                
                // Update the property list or show a success message in the result area
                const resultDiv = document.getElementById('createPropertyResult');
                if (resultDiv) {
                    resultDiv.innerHTML += `
                        <div style="margin-top:1rem; padding:1rem; background:var(--success-tint); border-radius:8px; border-left:4px solid var(--success);">
                            <strong style="color:var(--success-ink);">✅ Agreement created successfully!</strong>
                            <p style="color:var(--success-ink); margin-top:0.25rem;">The tenant has been notified to review and sign the agreement.</p>
                        </div>
                    `;
                }
                
                // Refresh the page after a longer delay
                setTimeout(() => {
                    location.reload();
                }, 3000);
            }, 1500);
        } else {
            resultDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(result.detail || 'Failed to create agreement')}</div>
            `;
        }
    } catch (error) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    } finally {
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    }
}

// ============================================
// CREATE NEW AGREEMENT (without template) - FIXED
// ============================================
function createNewAgreement(propertyId, propertyName) {
    // Close the prompt first
    const overlay = document.getElementById('agreementPromptOverlay');
    if (overlay) overlay.remove();
    
    // Show agreement form without template data
    setTimeout(() => {
        showAgreementForm(propertyId, propertyName, null);
    }, 300);
}

// ============================================
// PROPERTY NAME PREVIEW (for batch creation)
// ============================================
document.getElementById('propertyName')?.addEventListener('input', updatePropertyNamePreview);
document.getElementById('propertyCount')?.addEventListener('input', updatePropertyNamePreview);

function updatePropertyNamePreview() {
    const name = document.getElementById('propertyName').value || '[Property Name]';
    const count = parseInt(document.getElementById('propertyCount').value) || 1;
    const preview = document.getElementById('propertyNamePreview');
    
    if (preview) {
        if (count > 1) {
            preview.innerHTML = `
                ${esc(name)} - Unit 1<br>
                <span style="color:var(--muted-2); font-size:0.8rem;">... through ${esc(name)} - Unit ${esc(count)}</span>
            `;
        } else {
            preview.textContent = name;
        }
    }
}

// ============================================
// PHOTO PREVIEW
// ============================================
document.getElementById('buildingPhotos')?.addEventListener('change', function(e) {
    const preview = document.getElementById('buildingPhotoPreview');
    preview.innerHTML = '';
    const files = Array.from(e.target.files);
    
    if (files.length > 4) {
        alert('Maximum 4 photos allowed');
        this.value = '';
        return;
    }
    
    files.forEach(file => {
        if (file.size > 5 * 1024 * 1024) {
            alert(`File ${file.name} is too large. Maximum size is 5MB.`);
            this.value = '';
            preview.innerHTML = '';
            return;
        }
        const reader = new FileReader();
        reader.onload = function(e) {
            const img = document.createElement('img');
            img.src = e.target.result;
            img.style.cssText = 'width:100px; height:100px; object-fit:cover; border-radius:8px; border:1px solid var(--border-strong);';
            preview.appendChild(img);
        };
        reader.readAsDataURL(file);
    });
});

document.getElementById('propertyPhotos')?.addEventListener('change', function(e) {
    const preview = document.getElementById('propertyPhotoPreview');
    preview.innerHTML = '';
    const files = Array.from(e.target.files);
    
    if (files.length > 4) {
        alert('Maximum 4 photos allowed');
        this.value = '';
        return;
    }
    
    files.forEach(file => {
        if (file.size > 5 * 1024 * 1024) {
            alert(`File ${file.name} is too large. Maximum size is 5MB.`);
            this.value = '';
            preview.innerHTML = '';
            return;
        }
        const reader = new FileReader();
        reader.onload = function(e) {
            const img = document.createElement('img');
            img.src = e.target.result;
            img.style.cssText = 'width:100px; height:100px; object-fit:cover; border-radius:8px; border:1px solid var(--border-strong);';
            preview.appendChild(img);
        };
        reader.readAsDataURL(file);
    });
});

// ============================================
// LOAD FUNCTIONS ON PAGE LOAD
// ============================================
document.addEventListener('DOMContentLoaded', function() {
    //loadAllUsers();
    loadTenantRequests();

    // Load users for dropdown
    loadUsersForDropdown();
    
    // Load pending tenant requests (for admins)
    loadPendingTenantRequests();
    
    // Load pending payments (for admins)
    loadPendingPayments();
    
    // Load all users for management table
    loadAllUsers();
    
    // Load available properties for dropdown
    loadAvailableProperties();
    
    // Only load admin notifications if user is Super Admin or Administrator
    const userCategory = XT.userCategory;
    if (userCategory === 'Super Administrator' || userCategory === 'Administrator') {
        loadAdminNotifications();
    }
    
    // Load users and properties for dropdowns
    loadUsers();
    loadAvailableProperties();
    
    // Add Enter key support for search
    document.getElementById('userSearchInput')?.addEventListener('keypress', function(e) {
        if (e.key === 'Enter') {
            searchUsers();
        }
    });
    
    document.getElementById('userCategoryFilter')?.addEventListener('change', searchUsers);
    document.getElementById('userStatusFilter')?.addEventListener('change', searchUsers);
});

// ============================================
// LOAD USERS FOR DROPDOWN
// ============================================
async function loadUsers() {
    try {
        const response = await fetch('/api/admin/get_users_for_tenant');
        const data = await response.json();
        const select = document.getElementById('selectUserId');
        if (select) {
            select.innerHTML = '<option value="">-- Select User --</option>';
            if (data.users && data.users.length > 0) {
                data.users.forEach(user => {
                    const option = document.createElement('option');
                    option.value = user.user_id;
                    option.textContent = `${user.user_id} - ${user.name}`;
                    select.appendChild(option);
                });
            } else {
                const option = document.createElement('option');
                option.value = '';
                option.textContent = 'No unassigned regular users available';
                select.appendChild(option);
            }
        }
    } catch (error) {
        console.error('Error loading users:', error);
    }
}

// ============================================
// LOAD AVAILABLE PROPERTIES
// ============================================
async function loadAvailableProperties() {
    try {
        const response = await fetch('/api/admin/get_available_properties');
        const data = await response.json();
        const select = document.getElementById('selectPropertyId');
        if (select) {
            select.innerHTML = '<option value="">-- Select Property --</option>';
            data.properties.forEach(property => {
                const option = document.createElement('option');
                option.value = property._id || property.id;
                option.textContent = `${property.name} - ₦${property.price}`;
                select.appendChild(option);
            });
        }
    } catch (error) {
        console.error('Error loading properties:', error);
    }
}

// ============================================
// LOAD TENANT REQUESTS
// ============================================
function loadTenantRequests() {
    try {
        const container = document.getElementById('tenantRequestsContainer');
        if (container) {
            container.innerHTML = '<div style="color:var(--accent);">⏳ Loading requests...</div>';
        }
        // The actual implementation would be here
    } catch (error) {
        console.error('Error loading tenant requests:', error);
    }
}

// ============================================
// AGREEMENTS & DOCUMENTS FUNCTIONS
// ============================================
// ============================================
// CREATE AGREEMENT / CONTRACT
// ============================================
document.getElementById('createAgreementForm')?.addEventListener('submit', function(e) {
    e.preventDefault();
    
    const submitButton = this.querySelector('button[type="submit"]');
    const resultDiv = document.getElementById('createAgreementResult');
    
    const data = {
        property_id: document.getElementById('agreementProperty').value,
        tenant_id: document.getElementById('agreementTenant').value,
        start_date: document.getElementById('agreementStartDate').value,
        end_date: document.getElementById('agreementEndDate').value,
        rent_amount: document.getElementById('agreementRentAmount').value,
        terms: document.getElementById('agreementTerms').value
    };
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Creating agreement...</div>';
    
    fetch('/api/agreements/create_agreement', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
            document.getElementById('createAgreementForm').reset();
            showToast('✅ Agreement created successfully!', 'success');
        } else {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to create agreement')}</div>`;
        }
    })
    .catch(error => {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
    })
    .finally(() => {
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    });
});


// ============================================
// CREATE WARNING LETTER
// ============================================
document.getElementById('createWarningForm')?.addEventListener('submit', function(e) {
    e.preventDefault();
    
    const submitButton = this.querySelector('button[type="submit"]');
    const resultDiv = document.getElementById('createWarningResult');
    
    const data = {
        property_id: document.getElementById('warningProperty').value,
        tenant_id: document.getElementById('warningTenant').value,
        subject: document.getElementById('warningSubject').value,
        body: document.getElementById('warningBody').value,
        date: document.getElementById('warningDate').value
    };
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Sending warning letter...</div>';
    
    fetch('/api/agreements/create_warning', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
            document.getElementById('createWarningForm').reset();
            showToast('✅ Warning letter sent!', 'success');
        } else {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to send warning')}</div>`;
        }
    })
    .catch(error => {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
    })
    .finally(() => {
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    });
});


// ============================================
// CREATE EVICTION NOTICE
// ============================================
document.getElementById('createEvictionForm')?.addEventListener('submit', function(e) {
    e.preventDefault();
    
    const submitButton = this.querySelector('button[type="submit"]');
    const resultDiv = document.getElementById('createEvictionResult');
    
    const data = {
        property_id: document.getElementById('evictionProperty').value,
        tenant_id: document.getElementById('evictionTenant').value,
        reason: document.getElementById('evictionReason').value,
        eviction_date: document.getElementById('evictionDate').value,
        details: document.getElementById('evictionDetails').value
    };
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Issuing eviction notice...</div>';
    
    fetch('/api/agreements/create_eviction', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
            document.getElementById('createEvictionForm').reset();
            showToast('✅ Eviction notice issued!', 'success');
        } else {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to issue eviction')}</div>`;
        }
    })
    .catch(error => {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
    })
    .finally(() => {
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    });
});

// ============================================
// SUBMIT TENANT REQUEST
// ============================================
async function submitTenantRequest() {
    const userId = document.getElementById('selectUserId').value;
    const propertyId = document.getElementById('selectPropertyId').value;
    const startDate = document.getElementById('requestRentalStart').value;
    const endDate = document.getElementById('requestRentalEnd').value;
    
    if (!userId || !propertyId) {
        alert('Please select both a user and a property');
        return;
    }
    
    if (!startDate || !endDate) {
        alert('Please select both rental start and end dates');
        return;
    }
    
    const start = new Date(startDate);
    const end = new Date(endDate);
    if (end <= start) {
        alert('Rental end date must be after start date');
        return;
    }
    
    const resultDiv = document.getElementById('tenantRequestResult');
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Submitting request...</div>';
    
    try {
        const response = await fetch('/api/admin/request_tenant_assignment', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                user_id: userId,
                property_id: propertyId,
                rental_start_date: startDate,
                rental_end_date: endDate
            })
        });
        const data = await response.json();
        if (data.success) {
            resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
            document.getElementById('selectUserId').value = '';
            document.getElementById('selectPropertyId').value = '';
            document.getElementById('requestRentalStart').value = '';
            document.getElementById('requestRentalEnd').value = '';
            loadUsers();
        } else {
            resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to submit request')}</div>`;
        }
    } catch (error) {
        resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
    }
}

// ============================================
// LOAD BUILDINGS FOR MANAGEMENT
// ============================================
async function loadBuildingsForManagement() {
    const container = document.getElementById('buildingsListContainer');
    if (!container) return;
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading buildings...
        </div>
    `;
    
    try {
        const response = await fetch('/api/admin/get_all_buildings');
        const data = await response.json();
        
        if (data.success && data.buildings && data.buildings.length > 0) {
            let html = `<div style="margin-top:0.5rem;">`;
            
            data.buildings.forEach(building => {
                const photoCount = building.photos ? building.photos.length : 0;
                html += `
                    <div class="building-card">
                        <div>
                            <strong style="color:var(--accent);">${esc(building.name)}</strong>
                            <span style="margin-left:0.75rem; color:var(--muted); font-size:0.9rem;">${esc(building.address)}</span>
                            <br>
                            <small style="color:var(--muted);">
                                ${esc(building.unit_type)} | ${esc(building.number_of_units)} units | ${esc(building.category)}
                                ${building.state ? `| ${esc(building.state)}` : ''}
                            </small>
                            <br>
                            <small style="color:var(--muted-2);">
                                Created: ${esc(new Date(building.created_at).toLocaleDateString())} | 
                                By: ${esc(building.created_by_name || building.created_by || 'Unknown')}
                                ${photoCount > 0 ? `| 📷 ${esc(photoCount)} photos` : ''}
                            </small>
                        </div>
                        <div class="action-buttons">
                            <button onclick="viewBuilding('${escJs(building._id || building.id)}')" class="btn-view">
                                👁️ View
                            </button>
                            <button onclick="editBuilding('${escJs(building._id || building.id)}')" class="btn-edit">
                                ✏️ Edit
                            </button>
                            <button onclick="deleteBuilding('${escJs(building._id || building.id)}')" class="btn-delete">
                                🗑️ Delete
                            </button>
                        </div>
                    </div>
                `;
            });
            
            html += `</div>`;
            container.innerHTML = html;
        } else {
            container.innerHTML = `
                <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                    <p style="color:var(--muted);">No buildings found.</p>
                    <p style="color:var(--muted-2); font-size:0.9rem;">Create a building using the "Create Building & Property" module.</p>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading buildings:', error);
        container.innerHTML = `
            <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                <p style="color:var(--danger);">❌ Error loading buildings: ${esc(error.message)}</p>
                <button onclick="loadBuildingsForManagement()" class="btn btn-primary" style="margin-top:0.5rem;">
                    🔄 Retry
                </button>
            </div>
        `;
    }
}

// ============================================
// LOAD PROPERTIES FOR MANAGEMENT - Updated with occupant names
// ============================================
async function loadPropertiesForManagement() {
    const container = document.getElementById('propertiesListContainer');
    if (!container) return;
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading properties...
        </div>
    `;
    
    try {
        const response = await fetch('/api/admin/get_all_properties_with_occupants');
        const data = await response.json();
        
        if (data.success && data.properties && data.properties.length > 0) {
            let html = `<div style="margin-top:0.5rem;">`;
            
            data.properties.forEach(property => {
                const statusClass = property.available ? 'badge-available' : 'badge-occupied';
                const statusText = property.available ? '✅ Available' : '🔴 Occupied';
                const photoCount = property.photos ? property.photos.length : 0;
                
                // Display occupant name if occupied
                let occupantDisplay = '';
                if (!property.available && property.occupied_by) {
                    if (property.occupant_name) {
                        occupantDisplay = `<span style="color:var(--accent);">👤 Occupant: ${esc(property.occupant_name)} (${esc(property.occupied_by)})</span>`;
                    } else {
                        occupantDisplay = `<span style="color:var(--accent);">👤 Occupant: ${esc(property.occupied_by)}</span>`;
                    }
                }
                
                html += `
                    <div class="property-card">
                        <div>
                            <strong style="color:var(--accent);">${esc(property.name)}</strong>
                            <span style="margin-left:0.75rem; color:var(--muted); font-size:0.9rem;">${esc(property.building_name || 'No Building')}</span>
                            <br>
                            <small style="color:var(--muted);">
                                ₦${esc(property.price)} | ${esc(property.visibility || 'local')}
                                ${property.occupied_by ? `| ${occupantDisplay}` : ''}
                            </small>
                            <br>
                            <small style="color:var(--muted-2);">
                                Created: ${esc(new Date(property.created_at).toLocaleDateString())} | 
                                By: ${esc(property.created_by_name || property.created_by || 'Unknown')}
                                ${photoCount > 0 ? `| 📷 ${esc(photoCount)} photos` : ''}
                            </small>
                            <br>
                            <span class="badge ${esc(statusClass)}" style="font-size:0.7rem; padding:0.15rem 0.5rem;">
                                ${esc(statusText)}
                            </span>
                            ${!property.available && property.rental_start_date && property.rental_end_date ? `
                            <br>
                            <small style="color:var(--muted);">
                                📅 Rental: ${esc(property.rental_start_date)} to ${esc(property.rental_end_date)}
                            </small>
                            ` : ''}
                        </div>
                        <div class="action-buttons">
                            <button onclick="viewProperty('${escJs(property._id || property.id)}')" class="btn-view">
                                👁️ View
                            </button>
                            <button onclick="editProperty('${escJs(property._id || property.id)}')" class="btn-edit">
                                ✏️ Edit
                            </button>
                            <button onclick="deleteProperty('${escJs(property._id || property.id)}')" class="btn-delete">
                                🗑️ Delete
                            </button>
                        </div>
                    </div>
                `;
            });
            
            html += `</div>`;
            container.innerHTML = html;
        } else {
            container.innerHTML = `
                <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                    <p style="color:var(--muted);">No properties found.</p>
                    <p style="color:var(--muted-2); font-size:0.9rem;">Create a property using the "Create Building & Property" module.</p>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading properties:', error);
        container.innerHTML = `
            <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                <p style="color:var(--danger);">❌ Error loading properties: ${esc(error.message)}</p>
                <button onclick="loadPropertiesForManagement()" class="btn btn-primary" style="margin-top:0.5rem;">
                    🔄 Retry
                </button>
            </div>
        `;
    }
}

// ============================================
// LOAD ALL USERS FOR MANAGEMENT
// ============================================
async function loadAllUsersForManagement() {
    const container = document.getElementById('allUsersListContainer');
    if (!container) return;
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading users...
        </div>
    `;
    
    try {
        const response = await fetch('/api/admin/get_users');
        const data = await response.json();
        
        if (data.success && data.users && data.users.length > 0) {
            let html = `<div style="margin-top:0.5rem; overflow-x:auto;">
                <table style="width:100%; border-collapse:collapse; font-size:0.9rem;">
                    <thead style="background:var(--accent); color:white; position:sticky; top:0; z-index:10;">
                        <tr>
                            <th style="padding:0.75rem; text-align:left;">User ID</th>
                            <th style="padding:0.75rem; text-align:left;">Name</th>
                            <th style="padding:0.75rem; text-align:left;">Email</th>
                            <th style="padding:0.75rem; text-align:left;">Category</th>
                            <th style="padding:0.75rem; text-align:left;">Status</th>
                            <th style="padding:0.75rem; text-align:left;">Tenant Status</th>
                            <th style="padding:0.75rem; text-align:center;">Actions</th>
                        </tr>
                    </thead>
                    <tbody>
            `;
            
            data.users.forEach(user => {
                const statusColor = user.activity_status === 'Active' ? 'var(--success)' : 'var(--danger)';
                const statusIcon = user.activity_status === 'Active' ? '🟢' : '🔴';
                const fullName = `${user.first_name || ''} ${user.last_name || ''}`.trim() || user.username || user.user_id;
                
                // Category badge color
                const category = user.user_category || 'User';
                let badgeClass = 'badge-user';
                if (category === 'Super Administrator') badgeClass = 'badge-super-admin';
                else if (category === 'Administrator') badgeClass = 'badge-admin';
                else if (category === 'Sub-Administrator') badgeClass = 'badge-sub-admin';
                else if (category === 'Agent') badgeClass = 'badge-agent';
                else if (category === 'Tenant') badgeClass = 'badge-tenant';
                
                let tenantStatusDisplay = user.tenant_status_display || 'N/A';
                let tenantStatusColor = 'var(--muted-2)';
                if (tenantStatusDisplay.includes('Active Tenant')) {
                    tenantStatusColor = 'var(--success)';
                } else if (tenantStatusDisplay.includes('Payment Pending')) {
                    tenantStatusColor = 'var(--warning)';
                } else if (tenantStatusDisplay.includes('Pending Approval')) {
                    tenantStatusColor = 'var(--accent)';
                } else if (tenantStatusDisplay.includes('Request Pending')) {
                    tenantStatusColor = 'var(--accent)';
                }
                
                // Check if user can be deleted by current user
                let canDelete = true;
                const currentUser = XT.userId;
                const currentCategory = XT.userCategory;
                
                if (user.user_id === currentUser) {
                    canDelete = false;
                }
                if (category === 'Super Administrator') {
                    canDelete = false;
                }
                if (currentCategory === 'Administrator' && user.created_by !== currentUser) {
                    canDelete = false;
                }
                
                html += `
                    <tr style="border-bottom:1px solid var(--border); transition:background 0.2s;" 
                        onmouseover="this.style.background='var(--surface-2)'" 
                        onmouseout="this.style.background='white'">
                        <td style="padding:0.75rem;">
                            <strong style="color:var(--accent);">${esc(user.user_id)}</strong>
                        </td>
                        <td style="padding:0.75rem;">
                            <strong>${esc(fullName)}</strong>
                        </td>
                        <td style="padding:0.75rem;">
                            <a href="mailto:${esc(user.email)}" style="color:var(--ink-2); text-decoration:none;">
                                ${esc(user.email)}
                            </a>
                        </td>
                        <td style="padding:0.75rem;">
                            <span class="category-badge ${esc(badgeClass)}">
                                ${esc(category)}
                            </span>
                        </td>
                        <td style="padding:0.75rem;">
                            <span style="color:${esc(statusColor)}; font-weight:500;">
                                ${statusIcon} ${esc(user.activity_status || 'Active')}
                            </span>
                        </td>
                        <td style="padding:0.75rem;">
                            <span style="color:${esc(tenantStatusColor)}; font-weight:500; font-size:0.85rem;">
                                ${tenantStatusDisplay}
                            </span>
                        </td>
                        <td style="padding:0.75rem; text-align:center;">
                            <div style="display:flex; gap:0.5rem; justify-content:center; flex-wrap:wrap;">
                                <button onclick="viewUserDetails('${escJs(user.user_id)}')" class="btn-view" style="padding:0.2rem 0.6rem; font-size:0.75rem;">
                                    👁️ View
                                </button>
                                ${canDelete ? `
                                <button onclick="deleteUserManagement('${escJs(user.user_id)}')" class="btn-delete" style="padding:0.2rem 0.6rem; font-size:0.75rem;">
                                    🗑️ Delete
                                </button>
                                ` : `
                                <span style="color:var(--muted-2); font-size:0.7rem;">Protected</span>
                                `}
                            </div>
                        </td>
                    </tr>
                `;
            });
            
            html += `
                    </tbody>
                </table>
                <div style="margin-top:0.5rem; color:var(--muted); font-size:0.85rem;">
                    Showing ${esc(data.users.length)} user(s)
                </div>
            </div>`;
            container.innerHTML = html;
        } else {
            container.innerHTML = `
                <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                    <p style="color:var(--muted);">No users found.</p>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading users:', error);
        container.innerHTML = `
            <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                <p style="color:var(--danger);">❌ Error loading users: ${esc(error.message)}</p>
                <button onclick="loadAllUsersForManagement()" class="btn btn-primary" style="margin-top:0.5rem;">
                    🔄 Retry
                </button>
            </div>
        `;
    }
}

// ============================================
// VIEW BUILDING
// ============================================
function viewBuilding(buildingId) {
    alert(`📋 Building Details\n\nBuilding ID: ${buildingId}\n\nFull details would be displayed in a modal or separate page.`);
}

// ============================================
// EDIT BUILDING
// ============================================
function editBuilding(buildingId) {
    alert(`✏️ Edit Building\n\nBuilding ID: ${buildingId}\n\nEdit form would open here.`);
}

// ============================================
// DELETE BUILDING
// ============================================
async function deleteBuilding(buildingId) {
    if (!confirm(`Are you sure you want to permanently delete this building? This action cannot be undone!\n\nBuilding ID: ${buildingId}`)) {
        return;
    }
    
    try {
        const response = await fetch(`/api/admin/delete_building/${buildingId}`, {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await response.json();
        
        if (data.success) {
            showToast('✅ Building deleted successfully!', 'success');
            loadBuildingsForManagement();
        } else {
            showToast(`❌ ${data.detail || 'Failed to delete building'}`, 'error');
        }
    } catch (error) {
        showToast(`❌ Error: ${error.message}`, 'error');
    }
}

// ============================================
// VIEW PROPERTY
// ============================================
function viewProperty(propertyId) {
    alert(`📋 Property Details\n\nProperty ID: ${propertyId}\n\nFull details would be displayed in a modal or separate page.`);
}

// ============================================
// EDIT PROPERTY
// ============================================
function editProperty(propertyId) {
    alert(`✏️ Edit Property\n\nProperty ID: ${propertyId}\n\nEdit form would open here.`);
}

// ============================================
// DELETE PROPERTY
// ============================================
async function deleteProperty(propertyId) {
    if (!confirm(`Are you sure you want to permanently delete this property? This action cannot be undone!\n\nProperty ID: ${propertyId}`)) {
        return;
    }
    
    try {
        const response = await fetch(`/api/admin/delete_property/${propertyId}`, {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await response.json();
        
        if (data.success) {
            showToast('✅ Property deleted successfully!', 'success');
            loadPropertiesForManagement();
        } else {
            showToast(`❌ ${data.detail || 'Failed to delete property'}`, 'error');
        }
    } catch (error) {
        showToast(`❌ Error: ${error.message}`, 'error');
    }
}

// ============================================
// VIEW USER DETAILS
// ============================================
function viewUserDetails(userId) {
    alert(`👤 User Details\n\nUser ID: ${userId}\n\nFull user details would be displayed in a modal or separate page.`);
}

// ============================================
// DELETE USER (Management) - Fixed
// ============================================
async function deleteUserManagement(userId) {
    if (!confirm(`Are you sure you want to permanently delete user ${userId}? This action cannot be undone!`)) {
        return;
    }
    
    // Show loading state on the button
    const buttons = document.querySelectorAll('button[onclick*="deleteUserManagement"]');
    let targetButton = null;
    buttons.forEach(btn => {
        if (btn.textContent.includes('🗑️ Delete')) {
            targetButton = btn;
        }
    });
    
    if (targetButton) {
        showButtonSpinner(targetButton);
    }
    
    try {
        console.log(`Deleting user: ${userId}`);
        const response = await fetch(`/api/admin/delete_user/${userId}`, {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await response.json();
        console.log('Delete response:', data);
        
        if (data.success) {
            showToast('✅ User deleted successfully!', 'success');
            // Reload both management list and main user list
            loadAllUsersForManagement();
            if (document.getElementById('userListContainer')) {
                loadAllUsers();
            }
        } else {
            showToast(`❌ ${data.detail || 'Failed to delete user'}`, 'error');
        }
    } catch (error) {
        console.error('Error deleting user:', error);
        showToast(`❌ Error: ${error.message}`, 'error');
    } finally {
        if (targetButton) {
            hideButtonSpinner(targetButton);
        }
    }
}

// ============================================
// TAB SWITCHING FUNCTION
// ============================================
function switchTab(moduleId, tabId) {
    // Find the module container
    const module = document.getElementById(moduleId);
    if (!module) return;
    
    // Find all tab buttons and contents within this module
    const tabButtons = module.querySelectorAll('.tab-btn');
    const tabContents = module.querySelectorAll('.tab-content');
    
    // Get the target button
    const targetButton = module.querySelector(`.tab-btn[data-tab="${tabId}"]`);
    if (!targetButton) return;
    
    // Get the target content
    const targetContent = document.getElementById(tabId);
    if (!targetContent) return;
    
    // Reset all tabs in this module
    tabButtons.forEach(btn => {
        btn.style.color = 'var(--muted)';
        btn.style.borderBottom = '3px solid transparent';
        btn.classList.remove('active');
    });
    
    tabContents.forEach(content => {
        content.style.display = 'none';
    });
    
    // Activate the selected tab
    targetButton.style.color = targetButton.dataset.tab === 'tabAgreement' ? 'var(--success)' : 
                               targetButton.dataset.tab === 'tabWarning' ? 'var(--warning)' : 
                               targetButton.dataset.tab === 'tabEviction' ? 'var(--danger)' : 'var(--accent)';
    targetButton.style.borderBottom = '3px solid ' + (targetButton.dataset.tab === 'tabAgreement' ? 'var(--success)' : 
                                                       targetButton.dataset.tab === 'tabWarning' ? 'var(--warning)' : 
                                                       targetButton.dataset.tab === 'tabEviction' ? 'var(--danger)' : 'var(--accent)');
    targetButton.classList.add('active');
    
    // Show the target content
    targetContent.style.display = 'block';
}

// Add these functions to admin.html

// ============================================
// BUILDING EDIT FUNCTIONS
// ============================================

async function editBuilding(buildingId) {
    // Show loading
    showToast('⏳ Loading building details...', 'info');
    
    try {
        const response = await fetch(`/api/admin/get_building_details/${buildingId}`);
        const data = await response.json();
        
        if (data.success) {
            const building = data.building;
            
            // Create edit form
            const editForm = document.createElement('div');
            editForm.id = 'buildingEditForm';
            editForm.style.cssText = `
                position: fixed;
                top: 50%;
                left: 50%;
                transform: translate(-50%, -50%);
                background: white;
                padding: 2rem;
                border-radius: 12px;
                box-shadow: 0 20px 60px rgba(0,0,0,0.3);
                z-index: 99999;
                max-width: 500px;
                width: 95%;
                max-height: 90vh;
                overflow-y: auto;
            `;
            
            editForm.innerHTML = `
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:1rem;">
                    <h3 style="margin:0; color:var(--accent);">Edit Building</h3>
                    <button onclick="document.getElementById('buildingEditForm').remove()" 
                            style="background:var(--danger); color:white; border:none; border-radius:50%; width:30px; height:30px; cursor:pointer; font-size:1.2rem;">×</button>
                </div>
                <form id="editBuildingForm" enctype="multipart/form-data">
                    <input type="text" name="name" value="${esc(building.name || '')}" placeholder="Building Name" class="form-control" required style="margin-bottom:0.5rem;">
                    <textarea name="description" placeholder="Description" class="form-control" required style="margin-bottom:0.5rem;">${esc(building.description || '')}</textarea>
                    <input type="text" name="address" value="${esc(building.address || '')}" placeholder="Address" class="form-control" required style="margin-bottom:0.5rem;">
                    <input type="text" name="state" value="${esc(building.state || '')}" placeholder="State" class="form-control" required style="margin-bottom:0.5rem;">
                    <input type="text" name="unit_type" value="${esc(building.unit_type || '')}" placeholder="Unit Type" class="form-control" required style="margin-bottom:0.5rem;">
                    <input type="number" name="number_of_units" value="${esc(building.number_of_units || '')}" placeholder="Number of Units" class="form-control" required style="margin-bottom:0.5rem;">
                    <input type="text" name="category" value="${esc(building.category || '')}" placeholder="Category" class="form-control" required style="margin-bottom:0.5rem;">
                    
                    <div style="border:1px dashed var(--border-strong); padding:1rem; border-radius:8px; margin-bottom:0.5rem;">
                        <label style="display:block; margin-bottom:0.5rem; font-weight:500;">Add Photos (Optional - Max 4)</label>
                        <input type="file" name="photos" accept="image/*" multiple class="form-control" style="padding:0.5rem;">
                        <small style="color:var(--muted);">Leave empty to keep existing photos. Max 4 photos.</small>
                        ${building.photos && building.photos.length > 0 ? `
                            <div style="margin-top:0.5rem;">
                                <p style="font-size:0.8rem; color:var(--muted);">Current photos: ${esc(building.photos.length)}</p>
                                <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
                                    ${building.photos.slice(0, 4).map(photo => `
                                        <img loading="lazy" decoding="async" src="${esc(photo)}" style="width:60px; height:60px; object-fit:cover; border-radius:4px; border:1px solid var(--border);">
                                    `).join('')}
                                </div>
                            </div>
                        ` : ''}
                    </div>
                    
                    <button type="submit" class="btn btn-primary" style="width:100%;">Update Building</button>
                </form>
                <div id="editBuildingResult" style="margin-top:0.5rem;"></div>
            `;
            
            document.body.appendChild(editForm);
            
            // Add overlay
            const overlay = document.createElement('div');
            overlay.id = 'editOverlay';
            overlay.style.cssText = `
                position: fixed;
                top: 0;
                left: 0;
                width: 100%;
                height: 100%;
                background: rgba(0,0,0,0.5);
                z-index: 99998;
            `;
            overlay.onclick = function() {
                document.getElementById('buildingEditForm')?.remove();
                this.remove();
            };
            document.body.appendChild(overlay);
            
            // Handle form submission
            document.getElementById('editBuildingForm').addEventListener('submit', async function(e) {
                e.preventDefault();
                
                const submitButton = this.querySelector('button[type="submit"]');
                const resultDiv = document.getElementById('editBuildingResult');
                const formData = new FormData(this);
                
                if (submitButton) {
                    showButtonSpinner(submitButton);
                }
                resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Updating building...</div>';
                
                try {
                    const response = await fetch(`/api/admin/update_building/${buildingId}`, {
                        method: 'PUT',
                        body: formData
                    });
                    const data = await response.json();
                    
                    if (data.success) {
                        resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
                        showToast('✅ Building updated successfully!', 'success');
                        setTimeout(() => {
                            document.getElementById('buildingEditForm')?.remove();
                            document.getElementById('editOverlay')?.remove();
                            loadBuildingsForManagement();
                        }, 1500);
                    } else {
                        resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to update building')}</div>`;
                    }
                } catch (error) {
                    resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
                } finally {
                    if (submitButton) {
                        hideButtonSpinner(submitButton);
                    }
                }
            });
            
        } else {
            showToast('❌ ' + (data.detail || 'Failed to load building details'), 'error');
        }
    } catch (error) {
        showToast('❌ Error: ' + error.message, 'error');
    }
}


// ============================================
// PROPERTY EDIT FUNCTIONS
// ============================================

async function editProperty(propertyId) {
    showToast('⏳ Loading property details...', 'info');
    
    try {
        const response = await fetch(`/api/admin/get_property_details_for_edit/${propertyId}`);
        const data = await response.json();
        
        if (data.success) {
            const prop = data.property;
            
            // Get all buildings for dropdown
            const buildingsResponse = await fetch('/api/admin/get_all_buildings');
            const buildingsData = await buildingsResponse.json();
            const buildings = buildingsData.success ? buildingsData.buildings : [];
            
            const editForm = document.createElement('div');
            editForm.id = 'propertyEditForm';
            editForm.style.cssText = `
                position: fixed;
                top: 50%;
                left: 50%;
                transform: translate(-50%, -50%);
                background: white;
                padding: 2rem;
                border-radius: 12px;
                box-shadow: 0 20px 60px rgba(0,0,0,0.3);
                z-index: 99999;
                max-width: 500px;
                width: 95%;
                max-height: 90vh;
                overflow-y: auto;
            `;
            
            let buildingOptions = '<option value="">Select Building</option>';
            buildings.forEach(b => {
                const selected = b._id === prop.building_id || b.id === prop.building_id ? 'selected' : '';
                buildingOptions += `<option value="${esc(b._id || b.id)}" ${selected}>${esc(b.name)}</option>`;
            });
            
            editForm.innerHTML = `
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:1rem;">
                    <h3 style="margin:0; color:var(--accent);">Edit Property</h3>
                    <button onclick="document.getElementById('propertyEditForm').remove(); document.getElementById('editOverlay')?.remove();" 
                            style="background:var(--danger); color:white; border:none; border-radius:50%; width:30px; height:30px; cursor:pointer; font-size:1.2rem;">×</button>
                </div>
                <form id="editPropertyForm" enctype="multipart/form-data">
                    <input type="text" name="name" value="${esc(prop.name || '')}" placeholder="Property Name" class="form-control" required style="margin-bottom:0.5rem;">
                    <textarea name="description" placeholder="Description" class="form-control" required style="margin-bottom:0.5rem;">${esc(prop.description || '')}</textarea>
                    <select name="building_id" class="form-control" required style="margin-bottom:0.5rem;">
                        ${buildingOptions}
                    </select>
                    <input type="number" name="price" value="${esc(prop.price || '')}" placeholder="Price (₦)" class="form-control" required style="margin-bottom:0.5rem;">
                    <select name="visibility" class="form-control" style="margin-bottom:0.5rem;">
                        <option value="local" ${esc(prop.visibility === 'local' ? 'selected' : '')}>Local</option>
                        <option value="public" ${esc(prop.visibility === 'public' ? 'selected' : '')}>Public</option>
                    </select>
                    
                    <div style="border:1px dashed var(--border-strong); padding:1rem; border-radius:8px; margin-bottom:0.5rem;">
                        <label style="display:block; margin-bottom:0.5rem; font-weight:500;">Add Photos (Optional - Max 4)</label>
                        <input type="file" name="photos" accept="image/*" multiple class="form-control" style="padding:0.5rem;">
                        <small style="color:var(--muted);">Leave empty to keep existing photos. Max 4 photos.</small>
                        ${prop.photos && prop.photos.length > 0 ? `
                            <div style="margin-top:0.5rem;">
                                <p style="font-size:0.8rem; color:var(--muted);">Current photos: ${esc(prop.photos.length)}</p>
                                <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
                                    ${prop.photos.slice(0, 4).map(photo => `
                                        <img loading="lazy" decoding="async" src="${esc(photo)}" style="width:60px; height:60px; object-fit:cover; border-radius:4px; border:1px solid var(--border);">
                                    `).join('')}
                                </div>
                            </div>
                        ` : ''}
                    </div>
                    
                    <button type="submit" class="btn btn-primary" style="width:100%;">Update Property</button>
                </form>
                <div id="editPropertyResult" style="margin-top:0.5rem;"></div>
            `;
            
            document.body.appendChild(editForm);
            
            // Add overlay
            const overlay = document.createElement('div');
            overlay.id = 'editOverlay';
            overlay.style.cssText = `
                position: fixed;
                top: 0;
                left: 0;
                width: 100%;
                height: 100%;
                background: rgba(0,0,0,0.5);
                z-index: 99998;
            `;
            overlay.onclick = function() {
                document.getElementById('propertyEditForm')?.remove();
                this.remove();
            };
            document.body.appendChild(overlay);
            
            // Handle form submission
            document.getElementById('editPropertyForm').addEventListener('submit', async function(e) {
                e.preventDefault();
                
                const submitButton = this.querySelector('button[type="submit"]');
                const resultDiv = document.getElementById('editPropertyResult');
                const formData = new FormData(this);
                
                if (submitButton) {
                    showButtonSpinner(submitButton);
                }
                resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Updating property...</div>';
                
                try {
                    const response = await fetch(`/api/admin/update_property/${propertyId}`, {
                        method: 'PUT',
                        body: formData
                    });
                    const data = await response.json();
                    
                    if (data.success) {
                        resultDiv.innerHTML = `<div class="alert alert-success">✅ ${esc(data.message)}</div>`;
                        showToast('✅ Property updated successfully!', 'success');
                        setTimeout(() => {
                            document.getElementById('propertyEditForm')?.remove();
                            document.getElementById('editOverlay')?.remove();
                            loadPropertiesForManagement();
                        }, 1500);
                    } else {
                        resultDiv.innerHTML = `<div class="alert alert-error">❌ ${esc(data.detail || 'Failed to update property')}</div>`;
                    }
                } catch (error) {
                    resultDiv.innerHTML = `<div class="alert alert-error">❌ Error: ${esc(error.message)}</div>`;
                } finally {
                    if (submitButton) {
                        hideButtonSpinner(submitButton);
                    }
                }
            });
            
        } else {
            showToast('❌ ' + (data.detail || 'Failed to load property details'), 'error');
        }
    } catch (error) {
        showToast('❌ Error: ' + error.message, 'error');
    }
}


// ============================================
// SYSTEM RESET (Super Administrator only)
// ============================================
async function loadResetSummary() {
    const box = document.getElementById('resetSummary');
    if (!box) return;
    try {
        const res = await fetch('/api/admin/system/summary', { credentials: 'same-origin' });
        const info = await res.json();
        if (!res.ok) throw new Error(info.detail || 'Could not load the summary');
        const keepStaff = document.getElementById('resetKeepStaff').checked;
        const items = info.counts.map(c => {
            let n = c.count;
            if (c.key === 'users' && keepStaff) n = c.count - (c.staff || 0);
            return `<div class="item"><strong>${esc(n)}</strong><span>${esc(c.label)}</span></div>`;
        }).join('');
        const kept = info.super_admins_kept.map(esc).join(', ');
        box.outerHTML = `<div id="resetSummary"><div class="reset-summary">${items}</div>
            <p class="muted" style="margin-top:0.75rem;">Kept: Super Administrator account${info.super_admins_kept.length === 1 ? '' : 's'} ${kept}${keepStaff ? ', plus staff accounts' : ''}. Settings such as the default agreement template are kept.</p></div>`;
        const photoBox = document.getElementById('resetPhotos');
        const photoCount = document.getElementById('resetPhotoCount');
        if (!info.firebase_configured) {
            photoBox.checked = false;
            photoBox.disabled = true;
            photoCount.textContent = '(Firebase is not set up on this server)';
        } else {
            photoBox.disabled = false;
            photoCount.textContent = `(${info.photos} photo${info.photos === 1 ? '' : 's'})`;
        }
        if (!info.enabled) {
            document.getElementById('resetSubmit').disabled = true;
            document.getElementById('resetConfirm').disabled = true;
            document.getElementById('resetResult').innerHTML =
                '<div class="alert alert-warning">Reset is switched off on this server (ALLOW_APP_RESET=false).</div>';
        }
    } catch (e) {
        box.innerHTML = `<div class="alert alert-danger">${esc(e.message)}</div>`;
    }
}

async function downloadBackup() {
    const res = await fetch('/api/admin/system/backup', { credentials: 'same-origin' });
    if (!res.ok) throw new Error('The backup could not be downloaded, so nothing was reset.');
    const blob = await res.blob();
    const match = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') || '');
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = match ? match[1] : 'xtopus-backup.json';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

async function runAppReset() {
    const out = document.getElementById('resetResult');
    const button = document.getElementById('resetSubmit');
    const confirmWord = document.getElementById('resetConfirm').value.trim();
    if (confirmWord !== 'RESET') return;
    if (!window.confirm('Last check: permanently delete all buildings, properties, tenants, agreements, payments, complaints and user accounts?')) return;

    button.disabled = true;
    out.innerHTML = '<p class="muted"><span class="spinner-mini"></span> Working…</p>';
    try {
        if (document.getElementById('resetBackup').checked) await downloadBackup();
        const res = await fetch('/api/admin/system/reset', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                password: document.getElementById('resetPassword').value,
                confirm: confirmWord,
                keep_staff: document.getElementById('resetKeepStaff').checked,
                delete_photos: document.getElementById('resetPhotos').checked,
            }),
        });
        const result = await res.json();
        if (!res.ok) throw new Error(result.detail || 'Reset failed');
        document.getElementById('resetPassword').value = '';
        document.getElementById('resetConfirm').value = '';
        const removed = Object.values(result.removed).reduce((a, b) => a + b, 0);
        const photos = result.photos_queued
            ? ` ${esc(result.photos_queued)} photo${result.photos_queued === 1 ? ' is' : 's are'} being deleted from Firebase; you'll get a notification when that finishes.`
            : '';
        out.innerHTML = `<div class="alert alert-success">Done. ${esc(removed)} records removed. Kept accounts: ${result.kept_users.map(esc).join(', ')}.${photos} Reloading…</div>`;
        showToast('Application reset complete');
        setTimeout(() => { window.location.hash = ''; window.location.reload(); }, photos ? 4500 : 2500);
    } catch (e) {
        out.innerHTML = `<div class="alert alert-danger">${esc(e.message)}</div>`;
        button.disabled = false;
    }
}
