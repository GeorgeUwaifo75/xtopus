// Manage buildings and properties: list, view, edit, delete.
// Used on the Administrator dashboard (Manage Buildings / Manage Properties)
// and on Sub-Administrator and Agent dashboards. The server decides what each
// person may change: their own items, those created by people below them,
// and everything for the Super Administrator.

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
                                ${esc(XTRent.priceLabel(property))} | ${esc(property.visibility || 'local')}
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
// VIEW BUILDING
// ============================================
async function viewBuilding(buildingId) {
    try {
        const data = await fetch(`/api/admin/get_building_details/${encodeURIComponent(buildingId)}`).then(r => r.json());
        if (!data.success) throw new Error(data.detail || 'Could not load the building');
        const b = data.building;
        _itemDetails(b.name, [
            ['Address', b.address], ['Location', [b.state, b.country].filter(Boolean).join(', ')],
            ['Type', b.unit_type], ['Units', b.number_of_units], ['Category', b.category],
            ['Created by', b.created_by_name || b.created_by], ['Created', b.created_at && new Date(b.created_at).toLocaleDateString('en-NG')],
        ], b.description, b.photos, () => editBuilding(buildingId));
    } catch (e) { showToast(e.message, 'error'); }
}

function _itemDetails(title, rows, description, photos, onEdit) {
    document.getElementById('itemDetails')?.remove();
    const overlay = document.createElement('div');
    overlay.id = 'itemDetails';
    overlay.className = 'xt-modal-overlay';
    overlay.innerHTML = `
        <div class="xt-modal" role="dialog" aria-modal="true" aria-labelledby="itemDetailsTitle">
            <div class="card-header"><h3 id="itemDetailsTitle" style="margin:0;">${esc(title || '')}</h3>
                <button type="button" class="btn btn-ghost btn-sm" data-close>Close</button></div>
            ${(photos || []).length ? `<div class="row" style="gap:0.5rem; margin:0.75rem 0; overflow-x:auto;">${photos.slice(0, 6).map(u => `<img src="${esc(u)}" alt="" loading="lazy" style="height:90px; border-radius:8px;">`).join('')}</div>` : ''}
            ${description ? `<p>${esc(description)}</p>` : ''}
            <dl class="complaint-facts">${rows.filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
            <div class="row" style="gap:0.5rem; margin-top:1rem;"><button type="button" class="btn btn-primary" data-edit>Edit</button></div>
        </div>`;
    document.body.appendChild(overlay);
    overlay.addEventListener('click', e => {
        if (e.target === overlay || e.target.closest('[data-close]')) overlay.remove();
        if (e.target.closest('[data-edit]')) { overlay.remove(); onEdit(); }
    });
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
            showToast(data.message || 'Building deleted', 'success');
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
async function viewProperty(propertyId) {
    try {
        const data = await fetch(`/api/admin/get_property_details_for_edit/${encodeURIComponent(propertyId)}`).then(r => r.json());
        if (!data.success) throw new Error(data.detail || 'Could not load the property');
        const p = data.property;
        _itemDetails(p.name, [
            ['Building', p.building_name], ['Location', [p.building_state, p.building_country].filter(Boolean).join(', ')],
            ['Rent', p.monthly_price ? `${XTRent.naira(p.monthly_price)} a month × ${p.rent_months || 12} = ${XTRent.naira(p.price)}` : XTRent.naira(p.price)], ['Status', p.available === false ? 'Let' : 'Available'],
            ['Tenant', p.occupied_by], ['Created by', p.created_by_name || p.created_by],
        ], p.description, p.photos, () => editProperty(propertyId));
    } catch (e) { showToast(e.message, 'error'); }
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
            showToast(data.message || 'Property deleted', 'success');
            loadPropertiesForManagement();
        } else {
            showToast(`❌ ${data.detail || 'Failed to delete property'}`, 'error');
        }
    } catch (error) {
        showToast(`❌ Error: ${error.message}`, 'error');
    }
}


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
                    <div class="row" style="gap:0.5rem; margin-bottom:0.5rem;">
                        <div style="flex:1; min-width:150px;">
                            <label for="editBuildingCountry">Country</label>
                            <select name="country" id="editBuildingCountry" class="form-control" required data-region-target="editBuildingState">
                                ${regionCountryOptions(building.country)}
                            </select>
                        </div>
                        <div style="flex:1; min-width:150px;">
                            <label for="editBuildingState" id="editBuildingStateLabel">State</label>
                            <select name="state" id="editBuildingState" class="form-control" required data-region-label="editBuildingStateLabel"></select>
                        </div>
                    </div>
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
            fillRegionSelect(document.getElementById('editBuildingCountry'), building.state);
            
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

// Who holds the property, shown at the top of the Edit window. A property
// marked as let with no tenant (for example after the tenant's account was
// deleted) can be released here.
function occupancyBox(occupancy, propertyId) {
    if (occupancy.state === 'occupied') {
        return `<div class="occupancy-box" style="padding:0.6rem 0.8rem; border-radius:8px; background:var(--surface-2); margin-bottom:0.75rem; font-size:0.9rem;">
            <i class="fas fa-user" aria-hidden="true"></i> Let to <strong>${esc(occupancy.tenant_name)}</strong> (${esc(occupancy.tenant_id)})
            ${['Super Administrator', 'Administrator'].includes((window.XT || {}).userCategory) ? `<button type="button" class="btn btn-ghost btn-sm" style="margin-left:0.5rem;" onclick="openTenancyDates('${escJs(occupancy.tenant_id)}')">Change rental dates</button>` : ''}</div>`;
    }
    if (occupancy.state === 'orphaned') {
        return `<div class="occupancy-box" id="occupancyBox" style="padding:0.75rem 0.9rem; border-radius:8px; border:1px solid var(--warning); background:var(--warning-tint); margin-bottom:0.75rem; font-size:0.9rem;">
            <strong>Marked as let, but it has no tenant.</strong>
            <div style="margin:0.25rem 0 0.6rem; color:var(--muted);">${occupancy.tenant_id
                ? `The account it was let to (${esc(occupancy.tenant_id)}) no longer exists or isn't its tenant.`
                : 'No tenant is assigned to it.'} Release it so it can be let again.</div>
            <button type="button" class="btn btn-primary btn-sm" onclick="releaseProperty(this, '${escJs(propertyId)}')">
                <i class="fas fa-unlock" aria-hidden="true"></i>Release property</button>
        </div>`;
    }
    return `<div class="occupancy-box" style="padding:0.6rem 0.8rem; border-radius:8px; background:var(--success-tint); color:var(--success-ink); margin-bottom:0.75rem; font-size:0.9rem;">
        <i class="fas fa-circle-check" aria-hidden="true"></i> Free to let</div>`;
}

async function releaseProperty(button, propertyId) {
    showButtonSpinner(button);
    try {
        const data = await fetch(`/api/admin/release_property/${encodeURIComponent(propertyId)}`, { method: 'POST' }).then(r => r.json());
        if (!data.success) throw new Error(data.detail || 'Could not release the property');
        const box = document.getElementById('occupancyBox');
        if (box) box.outerHTML = occupancyBox({ state: 'vacant' }, propertyId);
        showToast(data.message, 'success');
        if (typeof loadPropertiesForManagement === 'function') loadPropertiesForManagement();
    } catch (err) {
        showToast(err.message, 'error');
        hideButtonSpinner(button);
    }
}

async function editProperty(propertyId) {
    showToast('⏳ Loading property details...', 'info');
    
    try {
        const response = await fetch(`/api/admin/get_property_details_for_edit/${propertyId}`);
        const data = await response.json();
        
        if (data.success) {
            const prop = data.property;
            const occupancy = data.occupancy || { state: 'vacant' };
            const terms = data.terms || { monthly_price: prop.price ? Math.round(prop.price / 12 * 100) / 100 : '', rent_months: 12 };
            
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
                ${occupancyBox(occupancy, propertyId)}
                <form id="editPropertyForm" enctype="multipart/form-data">
                    <input type="text" name="name" value="${esc(prop.name || '')}" placeholder="Property Name" class="form-control" required style="margin-bottom:0.5rem;">
                    <textarea name="description" placeholder="Description" class="form-control" required style="margin-bottom:0.5rem;">${esc(prop.description || '')}</textarea>
                    <select name="building_id" class="form-control" required style="margin-bottom:0.5rem;">
                        ${buildingOptions}
                    </select>
                    <div class="rent-fields" style="margin-bottom:0.5rem;">
                        <label for="editMonthlyPrice">Rent per month (₦)
                            <input type="number" name="monthly_price" id="editMonthlyPrice" min="1" step="any" value="${esc(terms.monthly_price || '')}" class="form-control" required></label>
                        <label for="editRentMonths">Number of months
                            <select name="rent_months" id="editRentMonths" class="form-control">${XTRent.monthOptions(terms.rent_months)}</select></label>
                        <div class="rent-total"><span class="muted">Total rent (the rental price)</span><output id="editTotalPrice">—</output></div>
                    </div>
                    <small class="muted" style="display:block; margin:-0.25rem 0 0.5rem;">Changing the rent doesn't change existing tenancies: they keep their agreed rent.</small>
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
            XTRent.bindRentFields(document.getElementById('editMonthlyPrice'), document.getElementById('editRentMonths'), document.getElementById('editTotalPrice'));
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
