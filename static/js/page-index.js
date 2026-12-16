// ============================================
// TOAST NOTIFICATION
// ============================================
function showToast(message, type = 'success') {
    const colors = {
        success: 'var(--success)',
        error: 'var(--danger)',
        warning: 'var(--warning)',
        info: 'var(--accent)'
    };
    
    // Remove existing toast
    const existing = document.querySelector('.toast-notification');
    if (existing) existing.remove();
    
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
// PROPERTY DETAIL MODAL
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
        // Check if user is logged in - we can check for session token in cookies
        const hasSession = document.cookie.split('; ').some(row => row.startsWith('session_token='));
        
        // If not logged in, show login prompt instead of trying to load
        if (!hasSession) {
            content.innerHTML = `
                <div style="text-align:center; padding:1rem;">
                    <h2 style="color:var(--accent); margin-top:0;">Login Required</h2>
                    <p style="color:var(--muted); margin:1rem 0;">Please log in to view property details and chat with the agent.</p>
                    <div style="display:flex; gap:1rem; justify-content:center; flex-wrap:wrap;">
                        <a href="/login" class="btn btn-primary" style="text-decoration:none;">🔑 Login</a>
                        <a href="/signup" class="btn btn-secondary" style="text-decoration:none;">📝 Sign Up</a>
                        <button onclick="closePropertyModal()" class="btn btn-secondary">Close</button>
                    </div>
                </div>
            `;
            return;
        }
        
        // User is logged in, fetch property details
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
// SEND CHAT MESSAGE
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
        const response = await fetch('/api/properties/send_property_message', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                property_id: propertyId,
                message: message
            })
        });
        const data = await response.json();
        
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
        const response = await fetch('/api/properties/escalate_chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                property_id: propertyId
            })
        });
        const data = await response.json();
        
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
        const response = await fetch(`/api/properties/get_property_chats/${propertyId}`);
        const data = await response.json();
        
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
    if (!confirm('Request this property? The landlord will be notified and can assign it to you.')) {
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
// HOME PAGE SEARCH (filters the listings shown on the page)
// ============================================
function filterHomes() {
    // value is "Country|State", or "Country|" for a whole country
    const location = (document.getElementById('searchState') || {}).value || '';
    const [wantCountry, wantState] = location.split('|');
    const max = parseFloat((document.getElementById('searchMax') || {}).value) || 0;
    const text = ((document.getElementById('searchText') || {}).value || '').trim().toLowerCase();
    const cards = document.querySelectorAll('#homesGrid .property-card');
    let shown = 0;
    cards.forEach(card => {
        const [country, state] = (card.dataset.location || '|').split('|');
        const ok = (!location || (country === wantCountry && (!wantState || state === wantState)))
            && (!max || parseFloat(card.dataset.price || 0) <= max)
            && (!text || (card.dataset.text || '').includes(text));
        card.hidden = !ok;
        if (ok) shown++;
    });
    const count = document.getElementById('homesCount');
    if (count) count.textContent = `${shown} of ${cards.length} shown`;
    const none = document.getElementById('homesNoMatch');
    if (none) none.hidden = shown !== 0;
}
