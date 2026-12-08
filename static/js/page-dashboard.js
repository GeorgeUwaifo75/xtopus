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
// PROPERTY PAGINATION AND DISPLAY
// ============================================
let allAvailableProperties = [];
let currentPage = 1;
const propertiesPerPage = 12;

// Load available properties from API
async function loadAvailablePropertiesWithPagination() {
    const grid = document.getElementById('propertyGrid');
    if (!grid) {
        console.error('Property grid not found');
        return;
    }
    
    grid.innerHTML = `
        <div style="grid-column:1/-1; text-align:center; padding:2rem; color:var(--accent);">
            <div style="display:inline-block; width:40px; height:40px; border:3px solid var(--accent-tint); border-top:3px solid var(--accent); border-radius:50%; animation:spin 0.8s linear infinite;"></div>
            <p style="margin-top:0.5rem;">Loading properties...</p>
        </div>
    `;
    
    try {
        console.log('Fetching properties from /api/properties/get_available');
        const response = await fetch('/api/properties/get_available');
        const data = await response.json();
        console.log('Properties response:', data);
        
        if (data.success && data.properties) {
            allAvailableProperties = data.properties;
            currentPage = 1;
            displayPropertiesPage();
        } else {
            grid.innerHTML = `
                <div style="grid-column:1/-1; text-align:center; padding:2rem; background:white; border-radius:8px; box-shadow:0 2px 8px rgba(0,0,0,0.1);">
                    <p style="color:var(--muted);">No properties available at the moment.</p>
                    <p style="color:var(--muted-2); font-size:0.9rem;">Check back later for new listings.</p>
                </div>
            `;
            document.getElementById('paginationControls').style.display = 'none';
        }
    } catch (error) {
        console.error('Error loading properties:', error);
        grid.innerHTML = `
            <div style="grid-column:1/-1; text-align:center; padding:2rem; background:white; border-radius:8px; box-shadow:0 2px 8px rgba(0,0,0,0.1);">
                <p style="color:var(--danger);">❌ Error loading properties: ${esc(error.message)}</p>
                <button onclick="loadAvailablePropertiesWithPagination()" class="btn btn-primary" style="margin-top:0.5rem;">🔄 Retry</button>
            </div>
        `;
    }
}

// Display current page of properties as rows
function displayPropertiesPage() {
    const grid = document.getElementById('propertyGrid');
    if (!grid) return;
    
    const totalPages = Math.ceil(allAvailableProperties.length / propertiesPerPage);
    const start = (currentPage - 1) * propertiesPerPage;
    const end = Math.min(start + propertiesPerPage, allAvailableProperties.length);
    const pageProperties = allAvailableProperties.slice(start, end);
    
    // Update pagination info
    document.getElementById('pageInfo').textContent = `Page ${currentPage} of ${totalPages || 1}`;
    document.getElementById('prevPageBtn').disabled = currentPage <= 1;
    document.getElementById('nextPageBtn').disabled = currentPage >= totalPages;
    document.getElementById('propertyCount').textContent = `(${allAvailableProperties.length} properties)`;
    
    if (pageProperties.length === 0) {
        grid.innerHTML = `
            <div style="text-align:center; padding:2rem; background:white; border-radius:8px; box-shadow:0 2px 8px rgba(0,0,0,0.1);">
                <p style="color:var(--muted);">No properties available.</p>
            </div>
        `;
        return;
    }
    
    let html = '';
    pageProperties.forEach(property => {
        const photoUrl = property.photos && property.photos.length > 0 ? property.photos[0] : null;
        const hasPhotos = property.photos && property.photos.length > 0;
        const agentName = property.agent_name || 'Property Manager';
        const propertyId = property._id || property.id;
        
        html += `
            <div class="property-row" onclick="showPropertyDetails('${escJs(propertyId)}')">
                <div class="property-image-wrap">
                    ${photoUrl ? `
                        <img loading="lazy" decoding="async" src="${esc(photoUrl)}" 
                             alt="${esc(property.name)}"
                             onerror="this.style.display='none'; this.parentElement.innerHTML='<div style=\\'display:flex; align-items:center; justify-content:center; height:100%; min-height:200px; color:var(--muted-2); font-size:3rem;\\'>🏠</div>';">
                    ` : `
                        <div style="display:flex; align-items:center; justify-content:center; height:100%; min-height:200px; color:var(--muted-2); font-size:3rem;">
                            🏠
                        </div>
                    `}
                </div>
                
                <div class="property-details">
                    <h3>${esc(property.name)}</h3>
                    <p>${esc(property.description ? property.description.substring(0, 150) : 'No description')}</p>
                    <div class="location">📍 ${esc(property.building_name || 'Unknown Building')}</div>
                    <div class="agent">👤 ${esc(agentName)}</div>
                    <div class="meta">
                        <span class="price">₦${esc(Number(property.price).toLocaleString())}</span>
                        <span class="status">Available</span>
                    </div>
                    ${hasPhotos && property.photos.length > 1 ? `
                        <div class="thumbnails">
                            ${property.photos.slice(1, 4).map(photo => `
                                <img loading="lazy" decoding="async" src="${esc(photo)}" 
                                     alt="Property photo"
                                     onclick="event.stopPropagation(); window.open('${escJs(photo)}', '_blank');">
                            `).join('')}
                            ${property.photos.length > 4 ? `
                                <span style="display:flex; align-items:center; color:var(--muted-2); font-size:0.7rem; padding:0 0.5rem;">
                                    +${esc(property.photos.length - 4)} more
                                </span>
                            ` : ''}
                        </div>
                    ` : ''}
                    <div class="click-hint">👆 Click for details & chat</div>
                </div>
            </div>
        `;
    });
    
    grid.innerHTML = html;
}

// Change page
function changePage(direction) {
    const totalPages = Math.ceil(allAvailableProperties.length / propertiesPerPage);
    if (direction === 'prev' && currentPage > 1) {
        currentPage--;
    } else if (direction === 'next' && currentPage < totalPages) {
        currentPage++;
    }
    displayPropertiesPage();
    // Scroll to top of properties section
    document.getElementById('propertiesContainer').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// ============================================
// PROPERTY DETAIL MODAL WITH CHAT AND ESCALATION
// ============================================
async function showPropertyDetails(propertyId) {
    console.log('showPropertyDetails called with:', propertyId);
    
    const modal = document.getElementById('propertyModal');
    const content = document.getElementById('modalContent');
    
    if (!modal || !content) {
        console.error('Modal elements not found');
        showToast('Error: Modal not found', 'error');
        return;
    }
    
    modal.style.display = 'flex';
    content.innerHTML = `
        <div style="text-align:center; padding:2rem; color:var(--accent);">
            <div style="display:inline-block; width:40px; height:40px; border:3px solid var(--accent-tint); border-top:3px solid var(--accent); border-radius:50%; animation:spin 0.8s linear infinite;"></div>
            <p style="margin-top:0.5rem;">Loading property details...</p>
        </div>
    `;
    
    try {
        console.log('Fetching property details for:', propertyId);
        const response = await fetch(`/api/properties/get_property_details/${propertyId}`);
        const data = await response.json();
        console.log('Property details response:', data);
        
        if (data.success && data.property) {
            const prop = data.property;
            const agent = data.agent || {};
            const escalationContacts = data.escalation_contacts || [];
            const chatMessages = data.chat_messages || [];
            const currentUserId = XT.userId;
            
            // Build escalation contacts HTML
            let escalationHtml = '';
            if (escalationContacts.length > 0) {
                escalationHtml = `
                    <div style="margin:1rem 0; padding:1rem; background:var(--warning-tint); border-radius:8px; border-left:4px solid var(--warning);">
                        <h4 style="margin-top:0; color:var(--warning-ink);">Contact & Escalation</h4>
                        <div style="display:grid; grid-template-columns: 1fr 1fr; gap:0.5rem;">
                `;
                escalationContacts.forEach((contact, index) => {
                    const levelIcon = index === 0 ? '⭐' : '⬆️';
                    const levelColor = index === 0 ? 'var(--success)' : 'var(--warning)';
                    escalationHtml += `
                        <div style="border:1px solid var(--border); padding:0.75rem; border-radius:6px; background:white;">
                            <div style="display:flex; align-items:center; gap:0.5rem;">
                                <span style="color:${esc(levelColor)};">${levelIcon}</span>
                                <strong>Level ${esc(index + 1)}:</strong>
                                <span style="color:var(--accent);">${esc(contact.role || 'Support')}</span>
                            </div>
                            <div style="font-size:0.9rem; margin-top:0.25rem;">
                                <div><strong>${esc(contact.name || 'Unknown')}</strong></div>
                                <div style="color:var(--muted); font-size:0.8rem;">
                                    📞 ${esc(contact.phone || 'Not provided')}
                                </div>
                                <div style="color:var(--muted); font-size:0.8rem;">
                                    ✉️ ${esc(contact.email || 'Not provided')}
                                </div>
                                <div style="color:var(--muted-2); font-size:0.7rem; margin-top:0.25rem;">
                                    ${esc(contact.response_time || '')}
                                </div>
                            </div>
                        </div>
                    `;
                });
                escalationHtml += `
                        </div>
                    </div>
                `;
            }
            
            // Build chat messages HTML
            let chatHtml = '';
            if (chatMessages.length > 0) {
                chatMessages.forEach(msg => {
                    const isOwn = msg.sender_id === currentUserId;
                    const msgTime = msg.created_at ? new Date(msg.created_at).toLocaleString() : '';
                    chatHtml += `
                        <div style="text-align:${esc(isOwn ? 'right' : 'left')}; margin:0.5rem 0;">
                            <div style="display:inline-block; background:${esc(isOwn ? 'var(--accent)' : 'white')}; color:${esc(isOwn ? 'white' : 'var(--ink)')}; padding:0.5rem 1rem; border-radius:12px; max-width:80%; word-wrap:break-word; ${esc(!isOwn ? 'border:1px solid var(--border);' : '')}">
                                ${esc(msg.message)}
                                <div style="font-size:0.6rem; color:${esc(isOwn ? 'rgba(255,255,255,0.7)' : 'var(--muted-2)')}; margin-top:0.25rem;">
                                    ${esc(msg.sender_name || msg.sender_id)} • ${esc(msgTime)}
                                    ${esc(msg.escalated ? ' ⚠️ Escalated' : '')}
                                </div>
                            </div>
                        </div>
                    `;
                });
            }
            
            let photosHtml = '';
            if (prop.photos && prop.photos.length > 0) {
                photosHtml = `
                    <div style="display:grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap:0.5rem; margin:1rem 0;">
                        ${prop.photos.map(photo => `
                            <img loading="lazy" decoding="async" src="${esc(photo)}" 
                                 alt="Property photo" 
                                 style="width:100%; height:120px; object-fit:cover; border-radius:8px; cursor:pointer;"
                                 onclick="window.open('${escJs(photo)}', '_blank');">
                        `).join('')}
                    </div>
                `;
            }
            
            content.innerHTML = `
                <h2 style="color:var(--accent); margin-top:0;">${esc(prop.name)}</h2>
                
                ${photosHtml}
                
                <div style="display:grid; grid-template-columns: 1fr 1fr; gap:0.5rem; margin:1rem 0; background:var(--surface-2); padding:1rem; border-radius:8px;">
                    <div><strong>📍 Building:</strong> ${esc(prop.building_name || 'Unknown')}</div>
                    <div><strong>💰 Price:</strong> ₦${esc(Number(prop.price).toLocaleString())}</div>
                    <div><strong>📋 Status:</strong> <span style="color:var(--success); font-weight:500;">Available</span></div>
                    <div><strong>📅 Added:</strong> ${esc(prop.created_at ? new Date(prop.created_at).toLocaleDateString() : 'N/A')}</div>
                    <div style="grid-column: span 2;"><strong>🏢 Address:</strong> ${esc(prop.building_address || 'Not specified')}</div>
                </div>
                
                <div style="margin:1rem 0;">
                    <h4>Description</h4>
                    <p style="background:var(--surface-2); padding:0.75rem; border-radius:8px; margin-top:0.25rem; line-height:1.6;">${esc(prop.description || 'No description available.')}</p>
                </div>
                
                ${escalationHtml}
                
                <!-- Chat Module -->
                <div style="margin:1rem 0; border:1px solid var(--border); border-radius:8px; overflow:hidden;">
                    <div style="background:var(--accent); color:white; padding:0.75rem 1rem; display:flex; justify-content:space-between; align-items:center;">
                        <span>💬 Chat with Agent</span>
                        <span style="font-size:0.8rem; opacity:0.8;">${esc(agent.name || 'Property Manager')}</span>
                    </div>
                    <div style="padding:1rem; max-height:250px; overflow-y:auto; background:var(--surface-2);" id="chatMessages">
                        ${chatHtml || '<div style="text-align:center; color:var(--muted-2); font-size:0.9rem; padding:1rem 0;">No messages yet. Start a conversation with the agent.</div>'}
                    </div>
                    <div style="display:flex; padding:0.5rem; background:white; border-top:1px solid var(--border);">
                        <input type="text" id="chatInput" placeholder="Type your message..." style="flex:1; padding:0.5rem; border:1px solid var(--border-strong); border-radius:4px; margin-right:0.5rem;" onkeypress="if(event.key==='Enter') sendChatMessage('${escJs(prop._id || prop.id)}')">
                        <button onclick="sendChatMessage('${escJs(prop._id || prop.id)}')" class="btn btn-primary" style="padding:0.5rem 1rem;">Send</button>
                    </div>
                    <div id="escalationInfo" style="padding:0.5rem 1rem; background:var(--warning-tint); display:none; font-size:0.8rem; color:var(--warning-ink);">
                        ⏳ If you don't receive a response in 3 hours, click the "Escalate" button below.
                    </div>
                    <div style="display:flex; gap:0.5rem; padding:0.5rem 1rem; background:white; border-top:1px solid var(--border);">
                        <button onclick="escalateChat('${escJs(prop._id || prop.id)}')" class="btn btn-primary" style="background:var(--warning); font-size:0.8rem;">
                            ⬆️ Escalate to Admin
                        </button>
                        <button onclick="refreshChat('${escJs(prop._id || prop.id)}')" class="btn btn-secondary" style="font-size:0.8rem;">
                            🔄 Refresh
                        </button>
                    </div>
                </div>
                
                <div style="display:flex; gap:0.5rem; margin-top:1rem; flex-wrap:wrap;">
                    <button onclick="closePropertyModal()" class="btn btn-secondary">Close</button>
                    ${prop.available ? `<button onclick="requestProperty('${escJs(prop._id || prop.id)}')" class="btn btn-primary">🏠 Request Property</button>` : ''}
                    ${escalationContacts.length > 1 ? `<span style="font-size:0.7rem; color:var(--muted); padding:0.5rem;">${esc(escalationContacts.length)} level(s) of support available</span>` : ''}
                </div>
            `;
            
            // Show escalation info if there are multiple contacts
            if (escalationContacts.length > 1) {
                const escalationInfo = document.getElementById('escalationInfo');
                if (escalationInfo) escalationInfo.style.display = 'block';
            }
            
        } else {
            content.innerHTML = `
                <div style="text-align:center; padding:2rem;">
                    <p style="color:var(--danger);">❌ ${esc(data.detail || 'Property not found')}</p>
                    <button onclick="closePropertyModal()" class="btn btn-secondary" style="margin-top:1rem;">Close</button>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading property details:', error);
        content.innerHTML = `
            <div style="text-align:center; padding:2rem;">
                <p style="color:var(--danger);">❌ Error loading property details: ${esc(error.message)}</p>
                <button onclick="closePropertyModal()" class="btn btn-secondary" style="margin-top:1rem;">Close</button>
            </div>
        `;
    }
}

function closePropertyModal() {
    document.getElementById('propertyModal').style.display = 'none';
}

// Close modal on outside click
document.getElementById('propertyModal')?.addEventListener('click', function(e) {
    if (e.target === this) {
        closePropertyModal();
    }
});

// ============================================
// SEND CHAT MESSAGE (Updated with escalation)
// ============================================
async function sendChatMessage(propertyId) {
    const input = document.getElementById('chatInput');
    const messagesContainer = document.getElementById('chatMessages');
    const message = input.value.trim();
    
    if (!message) return;
    
    // Add user message to chat
    const userMsg = document.createElement('div');
    userMsg.style.cssText = 'text-align:right; margin:0.5rem 0;';
    userMsg.innerHTML = `
        <span style="display:inline-block; background:var(--accent); color:white; padding:0.5rem 1rem; border-radius:12px; max-width:80%; word-wrap:break-word;">
            ${esc(message)}
            <div style="font-size:0.6rem; color:rgba(255,255,255,0.7); margin-top:0.25rem;">
                You • Sending...
            </div>
        </span>
    `;
    messagesContainer.appendChild(userMsg);
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
    input.value = '';
    
    try {
        console.log('Sending message to /api/properties/send_property_message');
        const response = await fetch('/api/properties/send_property_message', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                property_id: propertyId,
                message: message
            })
        });
        const data = await response.json();
        console.log('Send message response:', data);
        
        if (data.success) {
            // Update the sent message status
            const lastMsg = messagesContainer.lastChild;
            if (lastMsg) {
                lastMsg.innerHTML = `
                    <span style="display:inline-block; background:var(--accent); color:white; padding:0.5rem 1rem; border-radius:12px; max-width:80%; word-wrap:break-word;">
                        ${esc(message)}
                        <div style="font-size:0.6rem; color:rgba(255,255,255,0.7); margin-top:0.25rem;">
                            You • Sent ✓
                        </div>
                    </span>
                `;
            }
            
            // Add agent response if available
            if (data.response) {
                const agentMsg = document.createElement('div');
                agentMsg.style.cssText = 'text-align:left; margin:0.5rem 0;';
                agentMsg.innerHTML = `
                    <div style="display:inline-block; background:white; color:var(--ink); padding:0.5rem 1rem; border-radius:12px; max-width:80%; word-wrap:break-word; border:1px solid var(--border);">
                        ${esc(data.response)}
                        <div style="font-size:0.6rem; color:var(--muted-2); margin-top:0.25rem;">
                            System • Auto-response
                        </div>
                    </div>
                `;
                messagesContainer.appendChild(agentMsg);
                messagesContainer.scrollTop = messagesContainer.scrollHeight;
            }
            
            // Show escalation info if available
            if (data.escalation_available) {
                const escalationInfo = document.getElementById('escalationInfo');
                if (escalationInfo) escalationInfo.style.display = 'block';
            }
            
            showToast('✅ Message sent successfully!', 'success');
        } else {
            showToast('❌ Failed to send message: ' + (data.detail || 'Unknown error'), 'error');
            // Restore the message input
            const lastMsg = messagesContainer.lastChild;
            if (lastMsg) {
                lastMsg.innerHTML = `
                    <span style="display:inline-block; background:var(--danger); color:white; padding:0.5rem 1rem; border-radius:12px; max-width:80%; word-wrap:break-word;">
                        ${esc(message)}
                        <div style="font-size:0.6rem; color:rgba(255,255,255,0.7); margin-top:0.25rem;">
                            Failed to send ❌
                        </div>
                    </span>
                `;
            }
        }
    } catch (error) {
        console.error('Error sending chat:', error);
        showToast('❌ Error sending message: ' + error.message, 'error');
    }
}

// ============================================
// ESCALATE CHAT
// ============================================
async function escalateChat(propertyId) {
    if (!confirm('Are you sure you want to escalate this conversation to administrators? They will be notified immediately.')) {
        return;
    }
    
    try {
        console.log('Escalating chat for property:', propertyId);
        const response = await fetch('/api/properties/escalate_chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                property_id: propertyId
            })
        });
        const data = await response.json();
        console.log('Escalate response:', data);
        
        if (data.success) {
            showToast('✅ Chat escalated! Administrators have been notified.', 'success');
            
            // Add escalation notice to chat
            const messagesContainer = document.getElementById('chatMessages');
            if (messagesContainer) {
                const escalationMsg = document.createElement('div');
                escalationMsg.style.cssText = 'text-align:center; margin:0.5rem 0;';
                escalationMsg.innerHTML = `
                    <div style="display:inline-block; background:var(--warning-tint); color:var(--warning-ink); padding:0.5rem 1rem; border-radius:12px; font-size:0.8rem; border:1px solid var(--warning);">
                        ⚠️ This conversation has been escalated to administrators.
                    </div>
                `;
                messagesContainer.appendChild(escalationMsg);
                messagesContainer.scrollTop = messagesContainer.scrollHeight;
            }
            
            const escalationInfo = document.getElementById('escalationInfo');
            if (escalationInfo) escalationInfo.style.display = 'none';
        } else {
            showToast('❌ Failed to escalate: ' + (data.detail || 'Unknown error'), 'error');
        }
    } catch (error) {
        console.error('Error escalating chat:', error);
        showToast('❌ Error escalating: ' + error.message, 'error');
    }
}

// ============================================
// REFRESH CHAT
// ============================================
async function refreshChat(propertyId) {
    const messagesContainer = document.getElementById('chatMessages');
    const escalationInfo = document.getElementById('escalationInfo');
    
    if (!messagesContainer) return;
    
    messagesContainer.innerHTML = `
        <div style="text-align:center; color:var(--accent); padding:1rem 0;">
            <div style="display:inline-block; width:20px; height:20px; border:2px solid var(--accent-tint); border-top:2px solid var(--accent); border-radius:50%; animation:spin 0.8s linear infinite;"></div>
            Loading messages...
        </div>
    `;
    
    try {
        console.log('Refreshing chat for property:', propertyId);
        const response = await fetch(`/api/properties/get_property_chats/${propertyId}`);
        const data = await response.json();
        console.log('Refresh chat response:', data);
        
        if (data.success && data.messages) {
            let chatHtml = '';
            const currentUserId = XT.userId;
            data.messages.forEach(msg => {
                const isOwn = msg.sender_id === currentUserId;
                const msgTime = msg.created_at ? new Date(msg.created_at).toLocaleString() : '';
                chatHtml += `
                    <div style="text-align:${esc(isOwn ? 'right' : 'left')}; margin:0.5rem 0;">
                        <div style="display:inline-block; background:${esc(isOwn ? 'var(--accent)' : 'white')}; color:${esc(isOwn ? 'white' : 'var(--ink)')}; padding:0.5rem 1rem; border-radius:12px; max-width:80%; word-wrap:break-word; ${esc(!isOwn ? 'border:1px solid var(--border);' : '')}">
                            ${esc(msg.message)}
                            <div style="font-size:0.6rem; color:${esc(isOwn ? 'rgba(255,255,255,0.7)' : 'var(--muted-2)')}; margin-top:0.25rem;">
                                ${esc(msg.sender_name || msg.sender_id)} • ${esc(msgTime)}
                                ${esc(msg.escalated ? ' ⚠️ Escalated' : '')}
                            </div>
                        </div>
                    </div>
                `;
            });
            
            if (chatHtml) {
                messagesContainer.innerHTML = chatHtml;
            } else {
                messagesContainer.innerHTML = `
                    <div style="text-align:center; color:var(--muted-2); font-size:0.9rem; padding:1rem 0;">
                        No messages yet. Start a conversation with the agent.
                    </div>
                `;
            }
            
            // Show escalation info if there are messages
            if (data.messages.length > 0 && data.messages.some(m => !m.escalated)) {
                // Check if any message is not escalated
                const hasUnescalated = data.messages.some(m => !m.escalated);
                if (hasUnescalated && escalationInfo) {
                    escalationInfo.style.display = 'block';
                } else if (escalationInfo) {
                    escalationInfo.style.display = 'none';
                }
            }
            
            messagesContainer.scrollTop = messagesContainer.scrollHeight;
        }
    } catch (error) {
        console.error('Error refreshing chat:', error);
        messagesContainer.innerHTML = `
            <div style="text-align:center; color:var(--danger); padding:1rem 0;">
                ❌ Error loading messages
            </div>
        `;
    }
}

// ============================================
// REQUEST PROPERTY
// ============================================
async function requestProperty(propertyId) {
    if (!confirm('Would you like to request this property? The agent will be notified.')) {
        return;
    }
    
    try {
        const response = await fetch('/api/properties/request_property', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ property_id: propertyId })
        });
        const data = await response.json();
        
        if (data.success) {
            showToast('✅ ' + data.message, 'success');
            closePropertyModal();
        } else {
            showToast('❌ ' + (data.detail || 'Failed to request property'), 'error');
        }
    } catch (error) {
        showToast('❌ Error: ' + error.message, 'error');
    }
}

// ============================================
// PAYSTACK PAYMENT INITIALIZATION
// ============================================
function initializePaymentWithPaystack(email, amount, userId) {
    var resultDiv = document.getElementById('paymentResult');
    if (!resultDiv) return;
    
    var payButton = document.querySelector('#paymentSection .btn-primary');
    if (payButton) {
        showButtonSpinner(payButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Initializing payment...</div>';
    
    var paymentAmount = parseFloat(amount) || 0;
    if (paymentAmount <= 0) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">
                ❌ Error: Invalid payment amount (₦${esc(paymentAmount)}). Please contact support.
            </div>
        `;
        if (payButton) {
            hideButtonSpinner(payButton);
        }
        return;
    }
    
    setTimeout(function() {
        var paymentRef = 'PAY-' + Date.now();
        resultDiv.innerHTML = `
            <div class="alert alert-success" style="background:var(--success-tint); padding:1rem; border-radius:8px;">
                <strong>💰 Payment Initiated</strong>
                <p>Amount: ₦${esc(paymentAmount.toFixed(2))}</p>
                <p>Reference: ${esc(paymentRef)}</p>
                <p style="font-size:0.9rem; color:var(--muted); margin-top:0.5rem;">
                    In production, this would redirect to Paystack payment page.
                </p>
                <button onclick="confirmPaymentMade('${escJs(paymentRef)}')" 
                        class="btn btn-primary" style="background:var(--success); margin-top:0.5rem;">
                    ✅ Confirm Payment (Simulated)
                </button>
            </div>
        `;
        if (payButton) {
            hideButtonSpinner(payButton);
        }
    }, 1500);
}

// ============================================
// CONFIRM PAYMENT MADE (Tenant)
// ============================================
async function confirmPaymentMade(paymentRef) {
    const resultDiv = document.getElementById('paymentResult');
    if (!resultDiv) return;
    
    if (!paymentRef) {
        paymentRef = prompt('Please enter your payment reference or transaction ID:');
        if (!paymentRef) return;
    }
    
    const confirmButton = resultDiv.querySelector('.btn-primary');
    if (confirmButton) {
        showButtonSpinner(confirmButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Confirming payment...</div>';
    
    try {
        const response = await fetch('/api/admin/confirm_payment_made', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                user_id: XT.userId,
                payment_reference: paymentRef
            })
        });
        const data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
                <p style="margin-top:0.5rem;">Waiting for administrator to verify your payment and activate your tenancy.</p>
            `;
            showToast('✅ Payment confirmed! Awaiting admin verification.', 'success');
        } else {
            resultDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to confirm payment')}</div>
            `;
        }
    } catch (error) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    } finally {
        if (confirmButton) {
            hideButtonSpinner(confirmButton);
        }
    }
}

// ============================================
// LOAD PENDING CONFIRMATIONS (Admin)
// ============================================
async function loadPendingConfirmations() {
    const container = document.getElementById('pendingConfirmationsList');
    if (!container) return;
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading pending confirmations...
        </div>
    `;
    
    try {
        const response = await fetch('/api/admin/get_users');
        const data = await response.json();
        
        if (data.success) {
            const pendingPayments = data.users.filter(function(u) {
                return u.user_category === 'Tenant' && u.tenant_status === 'pending_payment';
            });
            
            if (pendingPayments.length === 0) {
                container.innerHTML = '<p style="color:var(--muted);">No pending payment confirmations at this time.</p>';
                return;
            }
            
            var html = '<div style="margin-top:0.5rem;">';
            for (var i = 0; i < pendingPayments.length; i++) {
                var user = pendingPayments[i];
                html += `
                    <div style="border:1px solid var(--border); padding:1rem; border-radius:8px; margin-bottom:0.5rem;">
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
                                        class="btn btn-primary" style="background:var(--success);">
                                    ✅ Verify & Activate
                                </button>
                            </div>
                        </div>
                    </div>
                `;
            }
            html += '</div>';
            container.innerHTML = html;
        }
    } catch (error) {
        console.error('Error loading pending confirmations:', error);
        container.innerHTML = '<p style="color:var(--danger);">Error loading pending confirmations</p>';
    }
}

// ============================================
// VERIFY PAYMENT AND ACTIVATE (Admin)
// ============================================
async function verifyPaymentAndActivate(userId) {
    if (!confirm('Have you verified the payment from ' + userId + '? This will activate their tenancy.')) {
        return;
    }
    
    var paymentRef = prompt('Enter the payment reference or transaction ID to verify:');
    if (!paymentRef) return;
    
    var container = document.getElementById('pendingConfirmationsList');
    var confirmButton = document.querySelector('#pendingConfirmationsList .btn-primary');
    
    if (confirmButton) {
        showButtonSpinner(confirmButton);
    }
    container.innerHTML = '<div style="color:var(--accent);">⏳ Processing activation...</div>';
    
    try {
        var response = await fetch('/api/admin/verify_payment_and_activate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                user_id: userId,
                payment_reference: paymentRef
            })
        });
        var data = await response.json();
        
        if (data.success) {
            container.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
            `;
            showToast('✅ Tenant activated successfully!', 'success');
            setTimeout(function() {
                loadPendingConfirmations();
                //loadAllUsers();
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
    } finally {
        if (confirmButton) {
            hideButtonSpinner(confirmButton);
        }
    }
}

// ============================================
// LOAD AGREEMENT DETAILS FOR TENANT
// ============================================
async function loadAgreementDetails() {
    var container = document.getElementById('agreementDetails');
    if (!container) return;
    
    var agreementId = XT.agreementId;
    if (!agreementId) {
        container.innerHTML = '<p style="color:var(--muted-2);">No agreement found.</p>';
        return;
    }
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading agreement details...
        </div>
    `;
    
    try {
        var response = await fetch('/api/agreements/get_agreement_status/' + agreementId);
        var data = await response.json();
        
        if (data.success) {
            var agreement = data.agreement;
            container.innerHTML = `
                <div style="display:grid; grid-template-columns: 1fr 1fr; gap:0.5rem;">
                    <div><strong>Property:</strong> ${esc(agreement.property_name)}</div>
                    <div><strong>Rent Amount:</strong> ₦${esc(agreement.rent_amount)}</div>
                    <div><strong>Start Date:</strong> ${esc(agreement.start_date)}</div>
                    <div><strong>End Date:</strong> ${esc(agreement.end_date)}</div>
                    <div style="grid-column: span 2; margin-top:0.5rem;">
                        <strong>Terms & Conditions:</strong>
                        <p style="background:white; padding:0.5rem; border-radius:4px; border:1px solid var(--border); margin-top:0.25rem;">
                            ${esc(agreement.terms || 'Standard tenancy terms apply.')}
                        </p>
                    </div>
                    <div style="grid-column: span 2; margin-top:0.5rem;">
                        <strong>Status:</strong>
                        <span style="
                            background: ${esc(agreement.status === 'pending' ? 'var(--warning-tint)' : agreement.status === 'signed' ? 'var(--success-tint)' : 'var(--danger-tint)')};
                            color: ${esc(agreement.status === 'pending' ? 'var(--warning-ink)' : agreement.status === 'signed' ? 'var(--success-ink)' : 'var(--danger-ink)')};
                            padding:0.25rem 0.75rem; border-radius:12px; font-size:0.8rem;
                        ">
                            ${esc(agreement.status.charAt(0).toUpperCase() + agreement.status.slice(1))}
                        </span>
                        ${esc(agreement.signed ? '✅ Signed on ' + new Date(agreement.signed_at).toLocaleDateString() : '⏳ Awaiting signature')}
                    </div>
                </div>
            `;
            
            if (!agreement.signed) {
                document.getElementById('signatureSection').style.display = 'block';
                document.getElementById('paymentSection').style.display = 'none';
            } else if (agreement.signed && !agreement.payment_confirmed) {
                document.getElementById('signatureSection').style.display = 'none';
                document.getElementById('paymentSection').style.display = 'block';
                document.getElementById('paymentAmount').textContent = '₦' + agreement.rent_amount;
            } else if (agreement.signed && agreement.payment_confirmed && agreement.approved) {
                document.getElementById('signatureSection').style.display = 'none';
                document.getElementById('paymentSection').style.display = 'none';
                document.getElementById('activationComplete').style.display = 'block';
            }
        }
    } catch (error) {
        console.error('Error loading agreement:', error);
        container.innerHTML = '<p style="color:var(--danger);">Error loading agreement details</p>';
    }
}

// ============================================
// SIGN AGREEMENT
// ============================================
async function signAgreement() {
    if (!confirm('By clicking "OK", you agree to all terms and conditions outlined in this agreement. This serves as your digital signature.')) {
        return;
    }
    
    var statusDiv = document.getElementById('agreementStatus');
    var signButton = document.querySelector('#signatureSection button');
    
    if (signButton) {
        showButtonSpinner(signButton);
    }
    statusDiv.innerHTML = '<div style="color:var(--accent);">⏳ Processing your signature...</div>';
    
    try {
        var response = await fetch('/api/agreements/sign_agreement', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                agreement_id: XT.agreementId
            })
        });
        var data = await response.json();
        
        if (data.success) {
            statusDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
            `;
            setTimeout(function() { loadAgreementDetails(); }, 1500);
        } else {
            statusDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to sign agreement')}</div>
            `;
        }
    } catch (error) {
        statusDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    } finally {
        if (signButton) {
            hideButtonSpinner(signButton);
        }
    }
}

// ============================================
// INITIALIZE PAYMENT (with correct amount)
// ============================================
function initializePayment() {
    var resultDiv = document.getElementById('paymentResult');
    var payButton = document.querySelector('#paymentSection .btn-primary');
    
    if (payButton) {
        showButtonSpinner(payButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Initializing payment...</div>';
    
    var amountElement = document.getElementById('paymentAmount');
    var amount = 15000;
    if (amountElement) {
        var amountText = amountElement.textContent.replace('₦', '').replace(/,/g, '');
        amount = parseFloat(amountText) || 15000;
    }
    
    var email = XT.email;
    
    setTimeout(function() {
        resultDiv.innerHTML = `
            <div class="alert alert-success">
                ✅ Payment simulation successful!<br>
                Amount: ₦${esc(amount)}<br>
                Reference: PAY-${esc(Date.now())}
                <br><br>
                <p style="font-size:0.9rem; color:var(--muted);">Your payment has been submitted. The administrator will confirm it.</p>
                <button onclick="confirmPaymentAfterSign()" class="btn btn-primary" style="background:var(--success); margin-top:0.5rem;">
                    ✅ Confirm Payment (Tenant)
                </button>
            </div>
        `;
        if (payButton) {
            hideButtonSpinner(payButton);
        }
    }, 2000);
}

// ============================================
// CONFIRM PAYMENT (Tenant)
// ============================================
async function confirmPaymentAfterSign() {
    var paymentRef = prompt('Please enter your payment reference or transaction ID:');
    if (!paymentRef) return;
    
    var resultDiv = document.getElementById('paymentResult');
    var confirmButton = document.querySelector('#paymentResult .btn-primary');
    
    if (confirmButton) {
        showButtonSpinner(confirmButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Confirming payment...</div>';
    
    try {
        var response = await fetch('/api/admin/notify_payment_made', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                agreement_id: XT.agreementId,
                payment_reference: paymentRef
            })
        });
        var data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
                <p style="margin-top:0.5rem;">Waiting for administrator to confirm payment and activate your tenancy.</p>
            `;
            setTimeout(function() { location.reload(); }, 5000);
        } else {
            resultDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to confirm payment')}</div>
            `;
        }
    } catch (error) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    } finally {
        if (confirmButton) {
            hideButtonSpinner(confirmButton);
        }
    }
}

// ============================================
// CONFIRM PAYMENT AND ACTIVATE (Admin)
// ============================================
async function confirmPaymentAndActivate(agreementId) {
    if (!confirm('Have you confirmed that the payment has been made? This will activate the tenant.')) {
        return;
    }
    
    var paymentRef = prompt('Enter the payment reference or transaction ID:');
    if (!paymentRef) return;
    
    var container = document.getElementById('pendingConfirmationsList');
    var confirmButton = event && event.target || document.querySelector('#pendingConfirmationsList .btn-primary');
    
    if (confirmButton) {
        showButtonSpinner(confirmButton);
    }
    container.innerHTML = '<div style="color:var(--accent);">⏳ Processing activation...</div>';
    
    try {
        var response = await fetch('/api/admin/confirm_payment_and_activate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                agreement_id: agreementId,
                payment_reference: paymentRef
            })
        });
        var data = await response.json();
        
        if (data.success) {
            container.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
            `;
            setTimeout(function() { loadPendingConfirmations(); }, 2000);
        } else {
            container.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to activate')}</div>
            `;
        }
    } catch (error) {
        container.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    } finally {
        if (confirmButton) {
            hideButtonSpinner(confirmButton);
        }
    }
}

// ============================================
// LOAD USERS FOR DROPDOWN - Updated with debugging
// ============================================
async function loadUsers() {
    var select = document.getElementById('selectUserId');
    var userCountDiv = document.getElementById('userCount');
    
    if (!select) {
        console.error('Select element not found');
        return;
    }
    
    select.innerHTML = '<option value="">Loading users...</option>';
    if (userCountDiv) {
        userCountDiv.textContent = '⏳ Loading...';
    }
    
    try {
        console.log('Fetching users for dropdown...');
        var response = await fetch('/api/admin/get_users_for_tenant');
        var data = await response.json();
        console.log('Users response:', data);
        
        if (data.success && data.users) {
            select.innerHTML = '<option value="">-- Select User --</option>';
            
            if (data.users.length > 0) {
                for (var i = 0; i < data.users.length; i++) {
                    var user = data.users[i];
                    var option = document.createElement('option');
                    option.value = user.user_id;
                    option.textContent = user.user_id + ' - ' + user.name + ' (' + user.email + ')';
                    select.appendChild(option);
                }
                if (userCountDiv) {
                    userCountDiv.textContent = '✅ ' + data.users.length + ' regular users available';
                    userCountDiv.style.color = 'var(--success)';
                }
            } else {
                var option = document.createElement('option');
                option.value = '';
                option.textContent = 'No unassigned regular users available';
                select.appendChild(option);
                if (userCountDiv) {
                    userCountDiv.textContent = 'ℹ️ No regular users available for assignment';
                    userCountDiv.style.color = 'var(--warning)';
                }
            }
        } else {
            console.error('Failed to load users:', data);
            select.innerHTML = '<option value="">Error loading users</option>';
            if (userCountDiv) {
                userCountDiv.textContent = '❌ Error loading users';
                userCountDiv.style.color = 'var(--danger)';
            }
        }
    } catch (error) {
        console.error('Error loading users:', error);
        select.innerHTML = '<option value="">Error loading users</option>';
        if (userCountDiv) {
            userCountDiv.textContent = '❌ ' + error.message;
            userCountDiv.style.color = 'var(--danger)';
        }
    }
}

// ============================================
// LOAD AVAILABLE PROPERTIES
// ============================================
async function loadAvailableProperties() {
    try {
        var response = await fetch('/api/admin/get_available_properties');
        var data = await response.json();
        var select = document.getElementById('selectPropertyId');
        if (select) {
            select.innerHTML = '<option value="">-- Select Property --</option>';
            if (data.properties && data.properties.length > 0) {
                for (var i = 0; i < data.properties.length; i++) {
                    var property = data.properties[i];
                    var option = document.createElement('option');
                    option.value = property._id || property.id;
                    option.textContent = property.name + ' - ₦' + property.price;
                    select.appendChild(option);
                }
            }
        }
    } catch (error) {
        console.error('Error loading properties:', error);
    }
}

// ============================================
// SUBMIT TENANT REQUEST - Updated with optional dates
// ============================================
async function submitTenantRequest() {
    var userId = document.getElementById('selectUserId').value;
    var propertyId = document.getElementById('selectPropertyId').value;
    var startDate = document.getElementById('requestRentalStart').value;
    var endDate = document.getElementById('requestRentalEnd').value;
    
    if (!userId || !propertyId) {
        alert('Please select both a user and a property');
        return;
    }
    
    if (startDate && endDate) {
        var start = new Date(startDate);
        var end = new Date(endDate);
        if (end <= start) {
            alert('Rental end date must be after start date');
            return;
        }
    }
    
    var resultDiv = document.getElementById('tenantRequestResult');
    var submitButton = document.querySelector('button[onclick="submitTenantRequest()"]');
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Submitting request...</div>';
    
    try {
        var requestBody = {
            user_id: userId,
            property_id: propertyId
        };
        
        if (startDate) {
            requestBody.rental_start_date = startDate;
        }
        if (endDate) {
            requestBody.rental_end_date = endDate;
        }
        
        console.log('Submitting request:', requestBody);
        
        var response = await fetch('/api/admin/request_tenant_assignment', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(requestBody)
        });
        var data = await response.json();
        console.log('Request response:', data);
        
        if (data.success) {
            resultDiv.innerHTML = '<div class="alert alert-success">✅ ' + esc(data.message) + '</div>';
            document.getElementById('selectUserId').value = '';
            document.getElementById('selectPropertyId').value = '';
            document.getElementById('requestRentalStart').value = '';
            document.getElementById('requestRentalEnd').value = '';
            loadUsers();
            showToast('✅ Tenant request submitted for approval!', 'success');
        } else {
            resultDiv.innerHTML = '<div class="alert alert-error">❌ ' + esc(data.detail || 'Failed to submit request') + '</div>';
        }
    } catch (error) {
        console.error('Error submitting request:', error);
        resultDiv.innerHTML = '<div class="alert alert-error">❌ Error: ' + esc(error.message) + '</div>';
    } finally {
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    }
}

// ============================================
// LOAD DATA ON PAGE LOAD - Updated
// ============================================
document.addEventListener('DOMContentLoaded', function() {
    console.log('Dashboard loaded');
    
    // Load properties with pagination - ONLY if not a tenant
    if (XT.showAvailableProperties) {
    loadAvailablePropertiesWithPagination();
    } else {
    console.log('Properties hidden for tenant user');
    // If tenant, show a message or hide the grid
    const grid = document.getElementById('propertyGrid');
    if (grid) {
        grid.innerHTML = `
            <div style="text-align:center; padding:2rem; background:white; border-radius:8px; box-shadow:0 2px 8px rgba(0,0,0,0.1);">
                <p style="color:var(--muted);">As a tenant, you cannot view or request other properties.</p>
                <p style="color:var(--muted-2); font-size:0.9rem;">Contact your property manager for any inquiries.</p>
            </div>
        `;
    }
    const paginationControls = document.getElementById('paginationControls');
    if (paginationControls) {
        paginationControls.style.display = 'none';
    }
    }
    
    // Load agreement details for tenant
    loadAgreementDetails();
    
    // Load pending confirmations for admin
    loadPendingConfirmations();
    
    // Load payment status and usage
    loadPaymentStatus();
    
    // Load role upgrade requests for admins
    loadRoleUpgradeRequests();
    
    // Load users and properties for dropdowns - only if can_assign_tenant is true
    if (XT.canAssignTenant) {
    console.log('Loading users and properties for tenant assignment...');
    loadUsers();
    loadAvailableProperties();
    } else {
    console.log('User does not have permission to assign tenants');
    }
    
    // Load complaints for Agents and Sub-Admins (and Admins on their dashboard)
    const userCategory = XT.userCategory;
    if (['Super Administrator', 'Administrator', 'Sub-Administrator', 'Agent'].includes(userCategory)) {
        // Check if we're on admin.html or dashboard.html
        const adminComplaintsList = document.getElementById('adminComplaintsList');
        const myComplaintsList = document.getElementById('myComplaintsList');
        
        if (adminComplaintsList) {
            loadDashboardComplaints(); // This will use adminComplaintsList
        } else if (myComplaintsList) {
            loadDashboardComplaints(); // This will use myComplaintsList
        }
    }
});

// ============================================
// LOAD PROPERTY CHAT MESSAGES
// ============================================
async function loadPropertyChats(propertyId) {
    const messagesContainer = document.getElementById('chatMessages');
    if (!messagesContainer) return;
    
    try {
        const response = await fetch(`/api/chat/get_property_chats/${propertyId}`);
        const data = await response.json();
        
        if (data.success && data.messages && data.messages.length > 0) {
            messagesContainer.innerHTML = '';
            data.messages.forEach(msg => {
                const isOwn = msg.sender_id === XT.userId;
                const msgDiv = document.createElement('div');
                msgDiv.style.cssText = `text-align:${isOwn ? 'right' : 'left'}; margin:0.5rem 0;`;
                msgDiv.innerHTML = `
                    <span style="display:inline-block; background:${esc(isOwn ? 'var(--accent)' : 'white')}; color:${esc(isOwn ? 'white' : 'var(--ink)')}; padding:0.5rem 1rem; border-radius:12px; max-width:80%; word-wrap:break-word; ${esc(!isOwn ? 'border:1px solid var(--border);' : '')}">
                        ${esc(msg.message)}
                        <div style="font-size:0.6rem; color:${esc(isOwn ? 'rgba(255,255,255,0.7)' : 'var(--muted-2)')}; margin-top:0.25rem;">
                            ${esc(new Date(msg.created_at).toLocaleString())}
                        </div>
                    </span>
                `;
                messagesContainer.appendChild(msgDiv);
            });
            messagesContainer.scrollTop = messagesContainer.scrollHeight;
        } else {
            messagesContainer.innerHTML = `
                <div style="text-align:center; color:var(--muted-2); font-size:0.9rem; padding:1rem 0;">
                    No messages yet. Start a conversation with the agent.
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading chat messages:', error);
    }
}


// ============================================
// LOAD PAYMENT STATUS AND USAGE (Updated with Paystack)
// ============================================
async function loadPaymentStatus() {
    const container = document.getElementById('paymentStatusContainer');
    if (!container) return;
    
    try {
        const response = await fetch('/api/admin/get_user_payment_status');
        const data = await response.json();
        
        if (data.success) {
            const isFree = data.is_free;
            const usage = data.usage;
            const permissions = data.permissions || {};
            const userCategory = data.user_category || '';
            
            // Check if user can upgrade (free plan and admin, super admin, or sub-admin)
            // Sub-admins should also be able to upgrade their plan
            const canUpgrade = permissions.can_upgrade || (isFree && ['Super Administrator', 'Administrator', 'Sub-Administrator'].includes(userCategory));
            
            let html = `
                <div style="border:1px solid ${esc(isFree ? 'var(--warning)' : 'var(--success)')}; padding:1rem; border-radius:8px; background:${esc(isFree ? 'var(--warning-tint)' : '#F0FDF4')};">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap;">
                        <div>
                            <span style="font-weight:bold; font-size:1.1rem; color:${esc(isFree ? 'var(--warning-ink)' : 'var(--success-ink)')};">
                                ${esc(isFree ? '🆓 Free Plan' : '💎 Paid Plan')}
                            </span>
                            <p style="margin-top:0.25rem; color:var(--muted); font-size:0.9rem;">
                                ${esc(data.message)}
                            </p>
                        </div>
                        ${canUpgrade ? `
                            <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
                                <button onclick="showUpgradePrompt()" class="btn btn-primary" style="background:var(--accent);">
                                    ⬆️ Upgrade Plan
                                </button>
                            </div>
                        ` : ''}
                    </div>
                    <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap:0.5rem; margin-top:1rem; padding-top:0.5rem; border-top:1px solid ${esc(isFree ? '#FDE68A' : '#A7F3D0')};">
                        <div>
                            <div style="font-size:0.8rem; color:var(--muted);">Buildings</div>
                            <div style="font-weight:bold; color:${esc(usage.buildings >= usage.max_buildings ? 'var(--danger)' : 'var(--success)')};">
                                ${esc(usage.buildings)} / ${esc(usage.max_buildings)}
                            </div>
                        </div>
                        <div>
                            <div style="font-size:0.8rem; color:var(--muted);">Properties</div>
                            <div style="font-weight:bold; color:${esc(usage.properties >= usage.max_properties ? 'var(--danger)' : 'var(--success)')};">
                                ${esc(usage.properties)} / ${esc(usage.max_properties)}
                            </div>
                        </div>
                        <div>
                            <div style="font-size:0.8rem; color:var(--muted);">Tenants</div>
                            <div style="font-weight:bold; color:${esc(usage.tenants >= usage.max_tenants ? 'var(--danger)' : 'var(--success)')};">
                                ${esc(usage.tenants)} / ${esc(usage.max_tenants)}
                            </div>
                        </div>
                        <div>
                            <div style="font-size:0.8rem; color:var(--muted);">Status</div>
                            <div style="font-weight:bold; color:${esc(isFree ? 'var(--warning)' : 'var(--success)')};">
                                ${esc(isFree ? '⚠️ Limited' : '✅ Unlimited')}
                            </div>
                        </div>
                    </div>
                </div>
            `;
            container.innerHTML = html;
        } else {
            container.innerHTML = '<p style="color:var(--danger);">Error loading plan information</p>';
        }
    } catch (error) {
        console.error('Error loading payment status:', error);
        container.innerHTML = '<p style="color:var(--danger);">Error loading plan information</p>';
    }
}

// ============================================
// SHOW UPGRADE PROMPT (With Paystack Plans)
// ============================================
async function showUpgradePrompt() {
    const container = document.getElementById('paymentStatusContainer');
    if (!container) return;
    
    try {
        // Get payment plans
        const response = await fetch('/api/payments/get_payment_plans');
        const data = await response.json();
        
        if (!data.success) {
            showToast('❌ Failed to load payment plans', 'error');
            return;
        }
        
        const plans = data.plans;
        const isPaid = data.is_paid || false;
        
        if (isPaid) {
            showToast('You are already on a paid plan!', 'info');
            return;
        }
        
        // Check if user is Administrator or Sub-Administrator
        const userCategory = XT.userCategory;
        if (!['Super Administrator', 'Administrator', 'Sub-Administrator'].includes(userCategory)) {
            showToast('Plan upgrades are only available for Administrators and Sub-Administrators.', 'warning');
            return;
        }
        
        let plansHtml = '';
        for (const [key, plan] of Object.entries(plans)) {
            if (key === 'free') continue;
            plansHtml += `
                <div style="border:2px solid var(--border); border-radius:8px; padding:1.5rem; text-align:center; flex:1; min-width:200px; background:white;">
                    <h4 style="color:var(--accent);">${esc(plan.name)}</h4>
                    <div style="font-size:2rem; font-weight:bold; color:var(--accent); margin:0.5rem 0;">
                        ${esc(plan.price_display)}
                    </div>
                    <ul style="list-style:none; padding:0; text-align:left; margin:1rem 0;">
                        ${plan.features.map(f => `<li style="padding:0.25rem 0; display:flex; align-items:center; gap:0.5rem;">✅ ${esc(f)}</li>`).join('')}
                    </ul>
                    ${plan.savings ? `<div style="color:var(--success); font-size:0.9rem; margin-bottom:0.5rem;">${esc(plan.savings)}</div>` : ''}
                    <button onclick="upgradePlanWithPaystack('${escJs(key)}')" 
                            class="btn btn-primary upgrade-plan-btn" 
                            style="background:var(--accent); width:100%;">
                        Choose ${esc(plan.name)}
                    </button>
                </div>
            `;
        }
        
        // Add a cancel button and show the plans
        const upgradeHtml = `
            <div style="margin-top:1rem; padding:1rem; border:2px solid var(--accent); border-radius:8px; background:var(--accent-tint);" class="upgrade-prompt">
                <h4 style="color:var(--accent);">Upgrade Your Plan</h4>
                <p>Choose a plan to unlock unlimited features:</p>
                <div style="display:flex; gap:1rem; flex-wrap:wrap; margin-top:1rem;">
                    ${plansHtml}
                </div>
                <div style="margin-top:1rem;">
                    <button onclick="document.querySelector('.upgrade-prompt').remove()" class="btn btn-secondary">
                        Cancel
                    </button>
                </div>
                <div id="upgradeResult" style="margin-top:0.5rem;"></div>
            </div>
        `;
        
        // Append to container or show as modal
        container.innerHTML += upgradeHtml;
        
        // Scroll to the upgrade section
        const upgradeSection = container.querySelector('.upgrade-prompt');
        if (upgradeSection) {
            upgradeSection.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
    } catch (error) {
        console.error('Error loading plans:', error);
        showToast('❌ Error loading payment plans', 'error');
    }
}

// ============================================
// SIMULATE UPGRADE
// ============================================
async function simulateUpgrade() {
    const resultDiv = document.getElementById('upgradeResult');
    if (!resultDiv) return;
    
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Processing upgrade...</div>';
    
    try {
        const response = await fetch('/api/admin/upgrade_user_plan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                payment_reference: 'UPGRADE-' + Date.now(),
                amount: 10000
            })
        });
        const data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
            `;
            showToast('✅ Plan upgraded successfully!', 'success');
            setTimeout(() => loadPaymentStatus(), 2000);
        } else {
            resultDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to upgrade')}</div>
            `;
        }
    } catch (error) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    }
}

// ============================================
// REQUEST ROLE UPGRADE
// ============================================
async function requestRoleUpgrade() {
    const role = document.getElementById('upgradeRole').value;
    const reason = document.getElementById('upgradeReason').value;
    const resultDiv = document.getElementById('upgradeResult');
    const submitButton = document.querySelector('button[onclick="requestRoleUpgrade()"]');
    
    if (!role) {
        alert('Please select a role to upgrade to.');
        return;
    }
    
    if (!reason || reason.length < 10) {
        alert('Please provide a reason for your upgrade request (minimum 10 characters).');
        return;
    }
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Submitting request...</div>';
    
    try {
        const response = await fetch('/api/admin/request_role_upgrade', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                requested_role: role,
                reason: reason
            })
        });
        const data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
                <p style="margin-top:0.5rem;">You will be notified once an administrator reviews your request.</p>
            `;
            document.getElementById('upgradeReason').value = '';
            showToast('✅ Role upgrade request submitted!', 'success');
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
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    }
}

// ============================================
// LOAD ROLE UPGRADE REQUESTS (For all roles)
// ============================================
async function loadRoleUpgradeRequests() {
    const container = document.getElementById('roleUpgradeRequestsContainer');
    if (!container) return;
    
    container.innerHTML = `
        <div class="loading-placeholder">
            <div class="spinner-mini"></div>
            Loading requests...
        </div>
    `;
    
    try {
        const response = await fetch('/api/admin/get_role_upgrade_requests');
        const data = await response.json();
        
        if (data.success && data.requests && data.requests.length > 0) {
            let html = '<div style="margin-top:0.5rem;">';
            
            data.requests.forEach(req => {
                // Show which role can approve this request
                let approverNeeded = '';
                if (req.requested_role === 'Tenant') {
                    approverNeeded = 'Can be approved by: Agent, Sub-Admin, Admin, Super Admin';
                } else if (req.requested_role === 'Agent') {
                    approverNeeded = 'Can be approved by: Sub-Admin, Admin, Super Admin';
                } else if (req.requested_role === 'Sub-Administrator') {
                    approverNeeded = 'Can be approved by: Admin, Super Admin';
                } else if (req.requested_role === 'Administrator') {
                    approverNeeded = 'Can only be approved by: Super Admin';
                }
                
                html += `
                    <div style="border:1px solid var(--border); padding:1rem; border-radius:8px; margin-bottom:0.75rem;">
                        <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap;">
                            <div>
                                <strong style="color:var(--accent);">${esc(req.user_id)}</strong>
                                <span style="margin-left:0.75rem;">${esc(req.first_name)} ${esc(req.last_name)}</span>
                                <br>
                                <small style="color:var(--muted);">
                                    Email: ${esc(req.email)} | Requested: <strong>${esc(req.requested_role)}</strong>
                                </small>
                                <br>
                                <small style="color:var(--muted-2);">
                                    Approver: ${esc(req.approver_name || 'Not assigned')} | 
                                    Reason: ${esc(req.reason || 'No reason provided')}
                                </small>
                                <br>
                                <small style="color:var(--muted-2); font-size:0.7rem;">
                                    Submitted: ${esc(new Date(req.requested_at).toLocaleString())}
                                </small>
                                <br>
                                <small style="color:var(--muted-2); font-size:0.7rem;">
                                    ${esc(approverNeeded)}
                                </small>
                            </div>
                            <div style="display:flex; gap:0.5rem; flex-wrap:wrap; margin-top:0.5rem;">
                                <button onclick="processRoleUpgrade('${escJs(req.user_id)}', 'approve', '${escJs(req.requested_role)}')" 
                                        class="btn btn-primary" style="background:var(--success); font-size:0.85rem;">
                                    ✅ Approve
                                </button>
                                <button onclick="processRoleUpgradeWithReason('${escJs(req.user_id)}', 'reject')" 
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
                    <p style="color:var(--muted);">No pending role upgrade requests.</p>
                </div>
            `;
        }
    } catch (error) {
        console.error('Error loading role upgrade requests:', error);
        container.innerHTML = `<div class="alert alert-error">❌ Error loading requests: ${esc(error.message)}</div>`;
    }
}

// ============================================
// PROCESS ROLE UPGRADE WITH REASON (for reject)
// ============================================
async function processRoleUpgradeWithReason(userId, action) {
    const reason = prompt('Please provide a reason for rejecting this request:');
    if (reason === null) return;
    if (!reason || reason.trim() === '') {
        alert('Please provide a reason for rejection.');
        return;
    }
    window._rejectionReason = reason;
    await processRoleUpgrade(userId, action, null);
}

// ============================================
// PROCESS ROLE UPGRADE (Updated with reason)
// ============================================
async function processRoleUpgrade(userId, action, requestedRole) {
    if (action === 'approve') {
        const roleText = requestedRole || 'the requested role';
        if (!confirm(`Are you sure you want to approve ${userId} to become a ${roleText}?`)) {
            return;
        }
    }
    
    const resultDiv = document.getElementById('roleUpgradeActionResult');
    const confirmButton = event?.target || document.querySelector('#roleUpgradeRequestsContainer .btn-primary');
    
    if (confirmButton) {
        showButtonSpinner(confirmButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Processing...</div>';
    
    try {
        const body = {
            user_id: userId,
            action: action
        };
        
        if (action === 'approve') {
            body.requested_role = requestedRole;
        } else {
            body.reason = window._rejectionReason || 'No reason provided';
        }
        
        const response = await fetch('/api/admin/process_role_upgrade', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        const data = await response.json();
        
        if (data.success) {
            let statusMessage = data.message;
            if (data.payment_status) {
                statusMessage += ` (Payment Status: ${data.payment_status})`;
            }
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(statusMessage)}</div>
            `;
            showToast('✅ ' + data.message, 'success');
            loadRoleUpgradeRequests();
            // Also reload notifications and users
            updateNotificationBadge();
        } else {
            resultDiv.innerHTML = `
                <div class="alert alert-error">❌ ${esc(data.detail || 'Failed to process request')}</div>
            `;
        }
    } catch (error) {
        resultDiv.innerHTML = `
            <div class="alert alert-error">❌ Error: ${esc(error.message)}</div>
        `;
    } finally {
        if (confirmButton) {
            hideButtonSpinner(confirmButton);
        }
        window._rejectionReason = null;
    }
}

// Add this to the dashboard.html script section

// ============================================
// PAYSTACK PAYMENT INTEGRATION
// ============================================

// Load Paystack script dynamically
function loadPaystackScript() {
    return new Promise((resolve, reject) => {
        if (window.PaystackPop) {
            resolve();
            return;
        }
        const script = document.createElement('script');
        script.src = 'https://js.paystack.co/v1/inline.js';
        script.onload = resolve;
        script.onerror = reject;
        document.head.appendChild(script);
    });
}

// Initialize Paystack Payment
async function initializePaystackPayment(paymentType, amount, email, metadata) {
    try {
        // Load Paystack script if not loaded
        await loadPaystackScript();
        
        // Get public key
        const keyResponse = await fetch('/api/payments/get_paystack_public_key');
        const keyData = await keyResponse.json();
        
        if (!keyData.success) {
            showToast('❌ Failed to load payment configuration', 'error');
            return;
        }
        
        // Initialize payment on server
        const response = await fetch('/api/payments/initialize_payment', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                payment_type: paymentType,
                amount: amount,
                email: email,
                user_id: XT.userId,
                property_id: metadata?.property_id || null,
                payment_plan: metadata?.payment_plan || 'monthly',
                callback_url: window.location.href
            })
        });
        
        const data = await response.json();
        
        if (!data.success) {
            showToast('❌ ' + (data.detail || 'Payment initialization failed'), 'error');
            return;
        }
        
        // Open Paystack popup
        // Amount and email come from the server, not from this page
        const handler = PaystackPop.setup({
            key: keyData.public_key,
            email: data.data.email || email,
            amount: Math.round(Number(data.data.amount) * 100),
            currency: 'NGN',
            ref: data.data.reference,
            metadata: {
                payment_type: paymentType,
                user_id: XT.userId,
                ...metadata
            },
            callback: function(response) {
                // Payment successful - verify on server
                verifyPayment(response.reference, paymentType);
            },
            onClose: function() {
                showToast('Payment cancelled', 'warning');
                // Update UI to remove loading state
                hidePaymentLoading();
            }
        });
        
        handler.openIframe();
        
    } catch (error) {
        console.error('Error initializing payment:', error);
        showToast('❌ Error: ' + error.message, 'error');
        hidePaymentLoading();
    }
}

// Verify payment after callback
async function verifyPayment(reference, paymentType) {
    try {
        showToast('⏳ Verifying payment...', 'info');
        
        const response = await fetch(`/api/payments/verify_payment/${reference}`);
        const data = await response.json();
        
        if (data.success) {
            showToast('✅ Payment successful!', 'success');
            
            if (paymentType === 'plan_upgrade') {
                // Reload payment status
                setTimeout(() => {
                    loadPaymentStatus();
                    location.reload();
                }, 2000);
            } else if (paymentType === 'rent') {
                // Reload tenant status
                setTimeout(() => {
                    location.reload();
                }, 2000);
            }
        } else {
            showToast('❌ Payment verification failed: ' + (data.detail || 'Unknown error'), 'error');
        }
    } catch (error) {
        console.error('Error verifying payment:', error);
        showToast('❌ Error verifying payment: ' + error.message, 'error');
    }
}

// Hide payment loading states
function hidePaymentLoading() {
    const spinners = document.querySelectorAll('.payment-spinner');
    spinners.forEach(el => el.style.display = 'none');
}

// ============================================
// UPGRADE PLAN WITH PAYSTACK
// ============================================
async function upgradePlanWithPaystack(planType) {
    const userEmail = XT.email;
    const planPrices = {
        monthly: 15000,
        annual: 162000
    };
    
    const amount = planPrices[planType];
    if (!amount) {
        showToast('❌ Invalid plan selected', 'error');
        return;
    }
    
    const planNames = {
        monthly: 'Monthly Plan',
        annual: 'Annual Plan'
    };
    
    if (!confirm(`You are about to upgrade to the ${planNames[planType]} for ₦${amount.toLocaleString()}. Continue?`)) {
        return;
    }
    
    // Show loading state
    const buttons = document.querySelectorAll('.upgrade-plan-btn');
    let targetButton = null;
    buttons.forEach(btn => {
        if (btn.textContent.includes('Choose')) {
            targetButton = btn;
        }
    });
    
    if (targetButton) {
        showButtonSpinner(targetButton);
    }
    
    try {
        await initializePaystackPayment('plan_upgrade', amount, userEmail, {
            payment_plan: planType,
            plan_name: planNames[planType]
        });
    } catch (error) {
        console.error('Error upgrading plan:', error);
        showToast('❌ Error: ' + error.message, 'error');
        if (targetButton) {
            hideButtonSpinner(targetButton);
        }
    }
}

// ============================================
// PAY RENT WITH PAYSTACK
// ============================================
async function payRentWithPaystack() {
    const userEmail = XT.email;
    const rentAmount = XT.rentAmount;
    const propertyId = XT.assignedPropertyId;
    const propertyName = XT.assignedPropertyName;
    
    if (!rentAmount || rentAmount <= 0) {
        showToast('❌ Invalid rent amount. Please contact support.', 'error');
        return;
    }
    
    if (!confirm(`You are about to pay rent of ₦${rentAmount.toLocaleString()} for ${propertyName}. Continue?`)) {
        return;
    }
    
    // Show loading state
    const button = document.querySelector('.pay-rent-btn');
    if (button) {
        showButtonSpinner(button);
    }
    
    await initializePaystackPayment('rent', rentAmount, userEmail, {
        property_id: propertyId,
        property_name: propertyName,
        user_id: XT.userId
    });
}


// ============================================
// SHOW UPGRADE OPTIONS (Role Upgrade with Approver)
// ============================================
async function showUpgradeOptions() {
    const resultDiv = document.getElementById('upgradeOptionsResult');
    if (!resultDiv) {
        // Try alternate ID
        const altDiv = document.getElementById('upgradeResult');
        if (altDiv) {
            showRoleUpgradeModal();
        }
        return;
    }
    
    // Show role upgrade options
    resultDiv.innerHTML = `
        <div style="border:2px solid var(--accent); padding:1.5rem; border-radius:8px; background:var(--accent-tint); margin-top:1rem;">
            <h4 style="color:var(--accent);">Request Role Upgrade</h4>
            <p style="color:var(--muted); font-size:0.9rem;">Request to be upgraded to a higher role with more permissions.</p>
            
            <div style="display:grid; grid-template-columns: 1fr 1fr; gap:1rem; margin-top:1rem;">
                <div>
                    <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Select Role</label>
                    <select id="upgradeRoleSelect" class="form-control">
                        <option value="Agent">Agent</option>
                        <option value="Sub-Administrator">Sub-Administrator</option>
                        <option value="Administrator">Administrator</option>
                    </select>
                </div>
                <div>
                    <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Select Approver</label>
                    <select id="upgradeApproverSelect" class="form-control">
                        <option value="">Loading approvers...</option>
                    </select>
                </div>
            </div>
            <div style="margin-top:1rem;">
                <label style="display:block; margin-bottom:0.25rem; font-weight:500;">Reason for Request</label>
                <textarea id="upgradeReasonText" class="form-control" placeholder="Why do you want to be upgraded?" rows="2"></textarea>
            </div>
            <div style="display:flex; gap:0.5rem; margin-top:1rem;">
                <button onclick="submitRoleUpgradeRequest()" class="btn btn-primary">Submit Request</button>
                <button onclick="document.getElementById('upgradeOptionsResult').innerHTML=''" class="btn btn-secondary">Cancel</button>
            </div>
            <div id="roleUpgradeSubmitResult" style="margin-top:1rem;"></div>
        </div>
    `;
    
    // Load approvers
    try {
        const response = await fetch('/api/admin/get_approvers_for_upgrade');
        const data = await response.json();
        const select = document.getElementById('upgradeApproverSelect');
        
        if (data.success && data.approvers && data.approvers.length > 0) {
            select.innerHTML = '<option value="">-- Select Approver --</option>';
            data.approvers.forEach(approver => {
                const option = document.createElement('option');
                option.value = approver.user_id;
                option.textContent = `${approver.name} (${approver.user_category}) - ${approver.email}`;
                select.appendChild(option);
            });
        } else {
            select.innerHTML = '<option value="">No approvers available</option>';
        }
    } catch (error) {
        console.error('Error loading approvers:', error);
        document.getElementById('upgradeApproverSelect').innerHTML = '<option value="">Error loading approvers</option>';
    }
}

// ============================================
// SUBMIT ROLE UPGRADE REQUEST
// ============================================
async function submitRoleUpgradeRequest() {
    const role = document.getElementById('upgradeRoleSelect').value;
    const approverId = document.getElementById('upgradeApproverSelect').value;
    const reason = document.getElementById('upgradeReasonText').value;
    const resultDiv = document.getElementById('roleUpgradeSubmitResult');
    const submitButton = document.querySelector('#upgradeOptionsResult .btn-primary');
    
    if (!role) {
        alert('Please select a role to upgrade to.');
        return;
    }
    
    if (!approverId) {
        alert('Please select an approver for your request.');
        return;
    }
    
    if (!reason || reason.length < 10) {
        alert('Please provide a reason for your upgrade request (minimum 10 characters).');
        return;
    }
    
    if (submitButton) {
        showButtonSpinner(submitButton);
    }
    resultDiv.innerHTML = '<div style="color:var(--accent);">⏳ Submitting request...</div>';
    
    try {
        const response = await fetch('/api/admin/request_role_upgrade', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                requested_role: role,
                approver_id: approverId,
                reason: reason
            })
        });
        const data = await response.json();
        
        if (data.success) {
            resultDiv.innerHTML = `
                <div class="alert alert-success">✅ ${esc(data.message)}</div>
                <p style="margin-top:0.5rem;">You will be notified once your request is reviewed.</p>
            `;
            document.getElementById('upgradeReasonText').value = '';
            showToast('✅ Role upgrade request submitted!', 'success');
            // Hide the options after a delay
            setTimeout(() => {
                document.getElementById('upgradeOptionsResult').innerHTML = '';
            }, 5000);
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
        if (submitButton) {
            hideButtonSpinner(submitButton);
        }
    }
}


// ============================================
// LOAD COMPLAINTS FOR DASHBOARD
// ============================================

async function loadDashboardComplaints() {
    // Try both possible container IDs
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
                            <a href="/complaints" class="btn-manage" style="padding:0.3rem 0.8rem; font-size:0.8rem; text-decoration:none; display:inline-block;">
                                👁️ Manage
                            </a>
                        </div>
                    </div>
                `;
            });
            
            // If there are more complaints, show a "View All" link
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

// Call this function on page load if user is Admin, Sub-Admin, or Agent
document.addEventListener('DOMContentLoaded', function() {
    const userCategory = XT.userCategory;
    if (['Super Administrator', 'Administrator', 'Sub-Administrator', 'Agent'].includes(userCategory)) {
        loadDashboardComplaints();
    }
});
