async function loadDashboardComplaints() {
    let container = document.getElementById('adminComplaintsList');
    if (!container) {
        container = document.getElementById('myComplaintsList');
    }
    if (!container) {
        console.log('No complaints container found on this page');
        return;
    }

    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading complaints...
        </div>
    `;

    try {
        const response = await fetch('/api/complaints/assigned');
        const data = await response.json();
        console.log('Complaints data:', data);

        if (data.success && data.complaints) {
            // Update stats if they exist (only in admin.html)
            if (document.getElementById('adminTotalComplaints')) {
                const total = data.complaints.length;
                const unattended = data.complaints.filter(c => c.status === 'unattended').length;
                const inProgress = data.complaints.filter(c => c.status === 'contacted' || c.status === 'in_progress').length;
                const resolved = data.complaints.filter(c => c.status === 'resolved').length;
                const escalated = data.complaints.filter(c => c.escalated).length;

                document.getElementById('adminTotalComplaints').textContent = total;
                document.getElementById('adminUnattendedComplaints').textContent = unattended;
                document.getElementById('adminInProgressComplaints').textContent = inProgress;
                document.getElementById('adminResolvedComplaints').textContent = resolved;
                document.getElementById('adminEscalatedComplaints').textContent = escalated;
            }

            if (data.complaints.length === 0) {
                container.innerHTML = `
                    <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                        <p style="color:var(--muted);">No complaints to display.</p>
                    </div>
                `;
                return;
            }

            let html = '<div style="margin-top:0.5rem;">';

            // Show only the most recent 5 complaints on dashboard
            const recentComplaints = data.complaints.slice(0, 5);

            recentComplaints.forEach(complaint => {
                const statusColors = {
                    'unattended': 'var(--warning)',
                    'contacted': 'var(--accent)',
                    'in_progress': 'var(--info)',
                    'completed': 'var(--success)',
                    'resolved': 'var(--success)',
                    'not_resolved': 'var(--danger)'
                };
                const statusLabels = {
                    'unattended': '⏳ Unattended',
                    'contacted': '📞 Contacted',
                    'in_progress': '🔄 In Progress',
                    'completed': '✅ Completed',
                    'resolved': '✅ Resolved',
                    'not_resolved': '❌ Not Resolved'
                };
                const priorityLabels = {
                    'low': '🟢 Low',
                    'medium': '🟡 Medium',
                    'high': '🔴 High',
                    'emergency': '🚨 Emergency'
                };

                const statusColor = statusColors[complaint.status] || 'var(--muted-2)';
                const statusLabel = statusLabels[complaint.status] || complaint.status;
                const priorityLabel = priorityLabels[complaint.priority] || complaint.priority;

                let resolutionStatus = '';
                if (complaint.status === 'completed' && complaint.resolved === null) {
                    resolutionStatus = '<span style="color:var(--warning); font-size:0.8rem;">⏳ Awaiting tenant confirmation</span>';
                } else if (complaint.resolved === true) {
                    resolutionStatus = '<span style="color:var(--success); font-size:0.8rem;">✅ Tenant confirmed resolved</span>';
                } else if (complaint.resolved === false) {
                    resolutionStatus = '<span style="color:var(--danger); font-size:0.8rem;">❌ Tenant said not resolved</span>';
                }

                let escalationIndicator = '';
                if (complaint.escalated) {
                    escalationIndicator = `<span style="display:inline-block; background:var(--danger); color:white; padding:0.1rem 0.5rem; border-radius:4px; font-size:0.6rem; margin-left:0.5rem;">⚠️ Escalated</span>`;
                }

                html += `
                    <div style="border:1px solid var(--border); padding:1rem 1.5rem; border-radius:8px; margin-bottom:0.75rem; border-left:4px solid ${esc(statusColor)};">
                        <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap;">
                            <div>
                                <strong style="color:var(--accent);">${esc(complaint.subject)}</strong>
                                ${escalationIndicator}
                                <br>
                                <small style="color:var(--muted);">
                                    From: ${esc(complaint.tenant_name || complaint.tenant_id)} |
                                    Priority: ${esc(priorityLabel)}
                                </small>
                                <br>
                                <small style="color:var(--muted-2);">
                                    ${esc(new Date(complaint.created_at).toLocaleString())}
                                    ${complaint.updated_at ? `| Updated: ${esc(new Date(complaint.updated_at).toLocaleString())}` : ''}
                                </small>
                            </div>
                            <div style="text-align:right;">
                                <span style="padding:0.25rem 0.75rem; border-radius:12px; font-size:0.8rem; background:${esc(statusColor)}20; color:${esc(statusColor)}; font-weight:500;">
                                    ${esc(statusLabel)}
                                </span>
                                ${resolutionStatus ? `<br>${resolutionStatus}` : ''}
                                ${complaint.cost > 0 ? `<br><span style="font-size:0.8rem; color:var(--accent);">💰 ₦${esc(complaint.cost)}</span>` : ''}
                            </div>
                        </div>
                        <div style="margin-top:0.5rem; color:var(--ink-2); font-size:0.9rem;">
                            ${esc(complaint.description.substring(0, 100))}${esc(complaint.description.length > 100 ? '...' : '')}
                        </div>
                        <div style="margin-top:0.5rem; display:flex; gap:0.5rem; flex-wrap:wrap;">
                            <button type="button" class="btn btn-primary btn-sm" onclick="openComplaint('${escJs(complaint._id)}')"><i class="fas fa-comments" aria-hidden="true"></i> Conversation</button>
                            <a href="/complaints" class="btn-manage" style="padding:0.3rem 0.8rem; font-size:0.8rem; text-decoration:none; display:inline-block;">
                                👁️ Manage
                            </a>
                        </div>
                    </div>
                `;
            });

            if (data.complaints.length > 5) {
                html += `
                    <div style="text-align:center; margin-top:0.5rem;">
                        <a href="/complaints" class="btn btn-primary" style="background:var(--accent); text-decoration:none;">
                            View All ${esc(data.complaints.length)} Complaints →
                        </a>
                    </div>
                `;
            }

            html += '</div>';
            container.innerHTML = html;
        } else {
            container.innerHTML = `
                <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                    <p style="color:var(--danger);">❌ ${esc(data.detail || 'Failed to load complaints')}</p>
                    <button onclick="loadDashboardComplaints()" class="btn btn-primary" style="margin-top:0.5rem;">🔄 Retry</button>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading complaints:', error);
        container.innerHTML = `
            <div style="text-align:center; padding:2rem; background:var(--surface-2); border-radius:8px;">
                <p style="color:var(--danger);">❌ Error loading complaints: ${esc(error.message)}</p>
                <button onclick="loadDashboardComplaints()" class="btn btn-primary" style="margin-top:0.5rem;">🔄 Retry</button>
            </div>
        `;
    }
}

document.addEventListener('DOMContentLoaded', function() {
    loadDashboardComplaints();
});
