// Create building / property forms (templates/_building_property_forms.html).
// Used on the Administrator dashboard and on the dashboards of Sub-Administrators
// and Agents who are allowed to create buildings or properties. After properties
// are created, Administrators get the agreement step (page-admin2.js); others
// just see the result.

// Tab switching for pages that don't load page-admin2.js
if (typeof switchTab !== 'function') {
    window.switchTab = function (moduleId, tabId) {
        const module = document.getElementById(moduleId);
        if (!module) return;
        const target = document.getElementById(tabId);
        if (!target) return;
        module.querySelectorAll('.tab-btn').forEach(btn => {
            const on = btn.dataset.tab === tabId;
            btn.classList.toggle('active', on);
            btn.style.color = on ? 'var(--accent)' : 'var(--muted)';
            btn.style.borderBottom = on ? '3px solid var(--accent)' : '3px solid transparent';
        });
        module.querySelectorAll('.tab-content').forEach(c => { c.style.display = c === target ? 'block' : 'none'; });
    };
}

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
            const created = (data.properties && data.properties.length) ? data.properties : (data.property ? [data.property] : []);
            showToast(created.length > 1 ? `${created.length} properties created` : 'Property created', 'success');
            resultDiv.innerHTML = `<div class="alert alert-success">${esc(data.message)}</div>`;
            document.getElementById('createPropertyForm').reset();
            document.getElementById('propertyPhotoPreview').innerHTML = '';
            updatePropertyNamePreview();

            // Offer an agreement for each new property, one after the other
            const queue = created.map(p => ({ id: p._id || p.id, name: p.name || '', price: Number(p.price) || 0, months: Number(p.rent_months) || 12 }))
                                 .filter(p => p.id);
            if (queue.length && typeof startAgreementWizard === 'function') startAgreementWizard(queue);
            else setTimeout(() => location.reload(), 2000);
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
// COUNTRY -> STATE / REGION / COUNTY / PROVINCE DROPDOWNS
// (the lists come from regions.py on the server, as window.XT_REGIONS)
// ============================================
function regionCountryOptions(selected) {
    const countries = Object.keys(window.XT_REGIONS || {});
    const current = countries.includes(selected) ? selected : (window.XT_DEFAULT_COUNTRY || countries[0]);
    return countries.map(c => `<option value="${esc(c)}"${c === current ? ' selected' : ''}>${esc(c)}</option>`).join('');
}

function _matchRegion(regions, value) {
    if (!value) return '';
    let v = String(value).trim().toLowerCase().replace(/\s+state$/, '');
    if (['fct', 'abuja', 'federal capital territory'].includes(v)) v = 'federal capital territory (abuja)';
    return regions.find(r => r.toLowerCase() === v) || '';
}

function fillRegionSelect(countrySelect, selectedRegion) {
    if (!countrySelect || !window.XT_REGIONS) return;
    const target = document.getElementById(countrySelect.dataset.regionTarget);
    const info = window.XT_REGIONS[countrySelect.value];
    if (!target || !info) return;
    const label = document.getElementById(target.dataset.regionLabel);
    if (label) label.textContent = info.division;
    const keep = _matchRegion(info.regions, selectedRegion !== undefined ? selectedRegion : target.value);
    target.innerHTML = `<option value="">Select ${esc(info.division.toLowerCase())}</option>` +
        info.regions.map(r => `<option value="${esc(r)}"${r === keep ? ' selected' : ''}>${esc(r)}</option>`).join('');
}

document.addEventListener('change', function (e) {
    if (e.target.matches && e.target.matches('select[data-region-target]')) fillRegionSelect(e.target, '');
});




// Rent per month x number of months = total rent
if (window.XTRent) XTRent.bindRentFields(document.getElementById('propertyMonthlyPrice'),
    document.getElementById('propertyRentMonths'), document.getElementById('propertyTotalPrice'));
