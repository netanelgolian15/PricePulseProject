// Initialize Amazon Cognito UserPool
const poolData = {
    UserPoolId: CONFIG.USER_POOL_ID,
    ClientId: CONFIG.CLIENT_ID
};
const userPool = new AmazonCognitoIdentity.CognitoUserPool(poolData);

// Global Application State
let currentUser = null;
let idToken = null;
let isAdminUser = false;
let pendingConfirmEmail = '';
let catalogProducts = [];
let watchlistItems = [];
let priceChartInstance = null;

// On Page Load: Check if user already has an active Cognito session
window.addEventListener('DOMContentLoaded', () => {
    const cognitoUser = userPool.getCurrentUser();
    if (cognitoUser) {
        cognitoUser.getSession((err, session) => {
            if (!err && session && session.isValid()) {
                currentUser = cognitoUser;
                onAuthenticated(session);
            }
        });
    }
});

// UI Helper: Toast Notifications
function showToast(message, type = 'info') {
    const toast = document.getElementById('toast');
    toast.textContent = message;
    toast.className = `toast ${type}`;
    setTimeout(() => toast.classList.add('hidden'), 5000);
}

// ==========================================
// 1. AUTHENTICATION (UC-01, UC-02)
// ==========================================
function toggleAuthMode(mode) {
    document.getElementById('tab-login').classList.toggle('active', mode === 'login');
    document.getElementById('tab-register').classList.toggle('active', mode === 'register');
    document.getElementById('login-form').classList.toggle('hidden', mode !== 'login');
    document.getElementById('register-form').classList.toggle('hidden', mode !== 'register');
    document.getElementById('confirm-form').classList.add('hidden');
}

// UC-01: User Registration
function handleRegister(e) {
    e.preventDefault();
    const btn = e.target.querySelector('button[type="submit"]');
    const name = document.getElementById('reg-name').value.trim();
    const email = document.getElementById('reg-email').value.trim();
    const password = document.getElementById('reg-password').value;

    const attributeList = [
        new AmazonCognitoIdentity.CognitoUserAttribute({ Name: 'email', Value: email }),
        new AmazonCognitoIdentity.CognitoUserAttribute({ Name: 'name', Value: name })
    ];

    if (btn) btn.disabled = true;
    userPool.signUp(email, password, attributeList, null, (err, result) => {
        if (btn) btn.disabled = false;
        if (err) {
            showToast(err.message || 'שגיאה בהרשמה', 'error');
            return;
        }
        pendingConfirmEmail = email;
        document.getElementById('register-form').classList.add('hidden');
        document.getElementById('confirm-form').classList.remove('hidden');
        showToast('נרשמת בהצלחה! הזן את קוד האימות שנשלח למייל.', 'success');
    });
}

// UC-01 Step 2: Confirm Email Verification Code
function handleConfirmSignUp(e) {
    e.preventDefault();
    const btn = e.target.querySelector('button[type="submit"]');
    const code = document.getElementById('confirm-code').value.trim();
    const cognitoUser = new AmazonCognitoIdentity.CognitoUser({
        Username: pendingConfirmEmail,
        Pool: userPool
    });

    if (btn) btn.disabled = true;
    cognitoUser.confirmRegistration(code, true, (err) => {
        if (btn) btn.disabled = false;
        if (err) {
            const msg = err.message || '';
            if (msg.includes('Current status is CONFIRMED')) {
                showToast('החשבון כבר אומת! כעת ניתן להתחבר.', 'success');
                toggleAuthMode('login');
                document.getElementById('login-email').value = pendingConfirmEmail;
                return;
            }
            showToast(msg || 'קוד אימות שגוי', 'error');
            return;
        }
        showToast('החשבון אומת בהצלחה! כעת ניתן להתחבר.', 'success');
        toggleAuthMode('login');
        document.getElementById('login-email').value = pendingConfirmEmail;
    });
}

// UC-02: User Login
function handleLogin(e) {
    e.preventDefault();
    const btn = e.target.querySelector('button[type="submit"]');
    const email = document.getElementById('login-email').value.trim();
    const password = document.getElementById('login-password').value;

    const authDetails = new AmazonCognitoIdentity.AuthenticationDetails({
        Username: email,
        Password: password
    });

    const cognitoUser = new AmazonCognitoIdentity.CognitoUser({
        Username: email,
        Pool: userPool
    });
    cognitoUser.setAuthenticationFlowType('USER_PASSWORD_AUTH');

    if (btn) btn.disabled = true;
    cognitoUser.authenticateUser(authDetails, {
        onSuccess: (session) => {
            if (btn) btn.disabled = false;
            currentUser = cognitoUser;
            onAuthenticated(session);
            showToast('התחברת בהצלחה!', 'success');
        },
        onFailure: (err) => {
            if (btn) btn.disabled = false;
            showToast(err.message || 'פרטי התחברות שגויים', 'error');
        }
    });
}

function onAuthenticated(session) {
    idToken = session.getIdToken().getJwtToken();
    const payload = session.getIdToken().decodePayload();
    const email = payload.email || '';
    const groups = payload['cognito:groups'] || [];
    isAdminUser = Array.isArray(groups) ? groups.includes('Admins') : String(groups).includes('Admins');

    document.getElementById('user-display-email').textContent = email;
    document.getElementById('admin-nav-btn').classList.toggle('hidden', !isAdminUser);

    document.getElementById('auth-view').classList.add('hidden');
    document.getElementById('navbar').classList.remove('hidden');

    switchView('catalog');
}

function logout() {
    if (currentUser) {
        currentUser.signOut();
    }
    currentUser = null;
    idToken = null;
    isAdminUser = false;
    document.getElementById('navbar').classList.add('hidden');
    document.querySelectorAll('section.container').forEach(sec => sec.classList.add('hidden'));
    document.getElementById('auth-view').classList.remove('hidden');
    showToast('התנתקת מהמערכת');
}

function deleteAccount() {
    if (!currentUser) return;
    if (!confirm('האם אתה בטוח שברצונך למחוק את החשבון לצמיתות? פעולה זו אינה ניתנת לביטול.')) return;

    currentUser.getSession((err, session) => {
        if (err || !session || !session.isValid()) {
            showToast('פג תוקף החיבור. התחבר מחדש כדי למחוק את החשבון.', 'error');
            logout();
            return;
        }

        currentUser.deleteUser((delErr) => {
            if (delErr) {
                showToast(delErr.message || 'שגיאה במחיקת החשבון', 'error');
                return;
            }
            currentUser = null;
            idToken = null;
            isAdminUser = false;
            document.getElementById('navbar').classList.add('hidden');
            document.querySelectorAll('section.container').forEach(sec => sec.classList.add('hidden'));
            document.getElementById('auth-view').classList.remove('hidden');
            showToast('החשבון נמחק לצמיתות.', 'success');
        });
    });
}

// Generic Authenticated API Request Helper
async function apiCall(endpoint, method = 'GET', body = null) {
    const headers = {
        'Content-Type': 'application/json',
        'Authorization': idToken
    };
    const options = { method, headers };
    if (body) options.body = JSON.stringify(body);

    const res = await fetch(`${CONFIG.API_URL}${endpoint}`, options);
    const data = await res.json();
    if (!res.ok) {
        throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
}

// Navigation Switcher
function switchView(viewName) {
    document.querySelectorAll('.nav-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.view === viewName);
    });

    document.getElementById('catalog-view').classList.toggle('hidden', viewName !== 'catalog');
    document.getElementById('watchlist-view').classList.toggle('hidden', viewName !== 'watchlist');
    document.getElementById('admin-view').classList.toggle('hidden', viewName !== 'admin');

    if (viewName === 'catalog') loadCatalog();
    if (viewName === 'watchlist') loadWatchlist();
    if (viewName === 'admin') loadAdminPanel();
}

// ==========================================
// 2. PRODUCT CATALOG & WATCHLIST ADD (UC-03, UC-04)
// ==========================================
async function loadCatalog() {
    try {
        const [catData, watchData] = await Promise.all([
            apiCall('/products'),
            apiCall('/watchlist')
        ]);
        catalogProducts = catData.products || [];
        watchlistItems = watchData.watchlist || [];
        renderCatalog();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function renderCatalog() {
    const grid = document.getElementById('catalog-grid');
    const search = document.getElementById('catalog-search').value.trim().toLowerCase();
    const category = document.getElementById('catalog-category-filter').value;
    const watchedIds = new Set(watchlistItems.map(w => w.productId));

    const filtered = catalogProducts.filter(p => {
        const matchesSearch = p.name.toLowerCase().includes(search);
        const matchesCat = category === 'ALL' || p.category === category;
        return matchesSearch && matchesCat;
    });

    if (filtered.length === 0) {
        grid.innerHTML = '<p class="subtitle">לא נמצאו מוצרים תואמים בקטלוג.</p>';
        return;
    }

    const fallbackImg = 'https://cdn-icons-png.flaticon.com/512/679/679821.png';
    grid.innerHTML = filtered.map(prod => {
        const isWatched = watchedIds.has(prod.productId);
        const storesHtml = (prod.stores || []).map(s => `<span class="store-tag">${s}</span>`).join('');
        return `
            <div class="product-card">
                <div>
                    <img class="product-img" src="${prod.imageUrl || fallbackImg}" onerror="this.src='${fallbackImg}'" alt="${prod.name}">
                    <span class="category-badge">${prod.category}</span>
                    <h3>${prod.name}</h3>
                    <div class="stores-tags">${storesHtml}</div>
                </div>
                ${isWatched
                    ? `<button class="btn-secondary full-width" onclick="switchView('watchlist')">✓ במעקב שלי (צפה במחירים)</button>`
                    : `<button class="btn-primary full-width" onclick="openAddWatchModal('${prod.productId}', '${prod.name.replace(/'/g, "\\'")}')">+ הוסף למעקב</button>`
                }
            </div>
        `;
    }).join('');
}

function openAddWatchModal(productId, productName) {
    document.getElementById('watch-modal-prod-id').value = productId;
    document.getElementById('watch-modal-prod-name').textContent = productName;
    document.getElementById('watch-modal-target').value = '';
    document.getElementById('add-watch-modal').classList.remove('hidden');
}

async function confirmAddToWatchlist(e) {
    e.preventDefault();
    const productId = document.getElementById('watch-modal-prod-id').value;
    const targetPrice = parseFloat(document.getElementById('watch-modal-target').value);

    try {
        await apiCall('/watchlist', 'POST', { productId, targetPrice });
        closeModal('add-watch-modal');
        showToast('המוצר נוסף לרשימת המעקב שלך!', 'success');
        loadCatalog();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

// ==========================================
// 3. PERSONAL WATCHLIST, COMPARISON & CHART (UC-05, UC-06, UC-07)
// ==========================================
async function loadWatchlist() {
    try {
        const data = await apiCall('/watchlist');
        watchlistItems = data.watchlist || [];
        renderWatchlist();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function renderWatchlist() {
    const grid = document.getElementById('watchlist-grid');
    if (watchlistItems.length === 0) {
        grid.innerHTML = '<p class="subtitle">רשימת המעקב שלך ריקה כרגע. עבור לקטלוג כדי להוסיף מוצרים.</p>';
        return;
    }

    const fallbackImg = 'https://cdn-icons-png.flaticon.com/512/679/679821.png';
    grid.innerHTML = watchlistItems.map(item => {
        const prices = item.currentPrices || {};
        const storeEntries = Object.entries(prices).map(([s, p]) => [s, parseFloat(p)]);
        let bestStore = 'טרם נסרק';
        let bestPrice = null;

        if (storeEntries.length > 0) {
            storeEntries.sort((a, b) => a[1] - b[1]);
            bestStore = storeEntries[0][0];
            bestPrice = storeEntries[0][1];
        }

        const isDeal = bestPrice !== null && bestPrice <= item.targetPrice;

        return `
            <div class="product-card">
                <div>
                    <img class="product-img" src="${item.imageUrl || fallbackImg}" onerror="this.src='${fallbackImg}'" alt="${item.name}">
                    <span class="category-badge">${item.category}</span>
                    <h3>${item.name}</h3>
                    <div class="price-summary-box">
                        <div class="price-row">
                            <span>מחיר היעד שלך:</span>
                            <strong>₪${item.targetPrice}</strong>
                        </div>
                        <div class="price-row">
                            <span>המחיר הנמוך כעת:</span>
                            <strong>${bestPrice !== null ? `₪${bestPrice} (${bestStore})` : 'ממתין לסריקה'}</strong>
                        </div>
                        ${isDeal ? `<div class="deal-alert">🎉 ירד מתחת למחיר היעד!</div>` : ''}
                    </div>
                </div>
                <div class="card-actions">
                    <button class="btn-primary" onclick="openDetailsModal('${item.productId}')">השוואה וגרף</button>
                    <button class="btn-secondary" onclick="promptUpdateTarget('${item.productId}', ${item.targetPrice})">עדכן יעד</button>
                    <button class="btn-danger" onclick="removeFromWatchlist('${item.productId}')">הסר</button>
                </div>
            </div>
        `;
    }).join('');
}

async function promptUpdateTarget(productId, currentTarget) {
    const input = prompt('הזן מחיר יעד חדש (₪):', currentTarget);
    if (input === null) return;
    const newTarget = parseFloat(input);
    if (isNaN(newTarget) || newTarget <= 0) {
        showToast('יש להזין מחיר חיובי תקין', 'error');
        return;
    }

    try {
        await apiCall(`/watchlist/${productId}`, 'PUT', { targetPrice: newTarget });
        showToast('מחיר היעד עודכן בהצלחה', 'success');
        loadWatchlist();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

async function removeFromWatchlist(productId) {
    if (!confirm('להסיר מוצר זה מרשימת המעקב?')) return;
    try {
        await apiCall(`/watchlist/${productId}`, 'DELETE');
        showToast('המוצר הוסר מרשימת המעקב');
        loadWatchlist();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

// UC-06 & UC-07: Store Comparison Table (with per-user store toggle) & Price History Line Chart
function openDetailsModal(productId) {
    const item = watchlistItems.find(w => w.productId === productId);
    if (!item) return;

    document.getElementById('details-prod-name').textContent = item.name;
    document.getElementById('details-target-badge').textContent = `מחיר יעד מוגדר: ₪${item.targetPrice}`;

    const tbody = document.getElementById('details-stores-tbody');
    const allStoreUrls = item.allStoreUrls || item.storeUrls || {};
    const trackedSet = new Set(item.trackedStores || Object.keys(item.storeUrls || {}));
    const currentPrices = item.currentPrices || {};

    const rows = Object.keys(allStoreUrls).map(store => {
        const isTracked = trackedSet.has(store);
        return {
            store,
            isTracked,
            price: isTracked && currentPrices[store] !== undefined ? parseFloat(currentPrices[store]) : null,
            url: allStoreUrls[store]
        };
    });

    rows.sort((a, b) => {
        if (a.isTracked !== b.isTracked) return a.isTracked ? -1 : 1;
        return (a.price ?? Infinity) - (b.price ?? Infinity);
    });
    const lowestPrice = rows.find(r => r.isTracked && r.price !== null)?.price;

    tbody.innerHTML = rows.map(r => {
        const isBest = r.isTracked && r.price !== null && r.price === lowestPrice;
        const actionBtn = r.isTracked
            ? `<button class="btn-danger" style="padding: 4px 10px; font-size: 0.85rem;" onclick="toggleUserTrackedStore('${item.productId}', '${r.store}', false)">הסר ממעקב</button>`
            : `<button class="btn-primary" style="padding: 4px 10px; font-size: 0.85rem;" onclick="toggleUserTrackedStore('${item.productId}', '${r.store}', true)">+ החזר למעקב</button>`;

        return `
            <tr class="${isBest ? 'best-price-row' : ''}" style="${!r.isTracked ? 'opacity: 0.55;' : ''}">
                <td>${r.store} ${isBest ? '🏆' : ''}</td>
                <td>${!r.isTracked ? 'לא במעקב' : (r.price !== null ? `₪${r.price}` : 'טרם נסרק')}</td>
                <td>
                    <a href="${r.url}" target="_blank" rel="noopener">מעבר לחנות ↗</a>
                    <div style="margin-top: 6px;">${actionBtn}</div>
                </td>
            </tr>
        `;
    }).join('');

    renderPriceHistoryChart(item);
    document.getElementById('details-modal').classList.remove('hidden');
}

async function toggleUserTrackedStore(productId, storeName, enable) {
    const item = watchlistItems.find(w => w.productId === productId);
    if (!item) return;

    const currentTracked = new Set(item.trackedStores || Object.keys(item.storeUrls || {}));
    if (enable) {
        currentTracked.add(storeName);
    } else {
        if (currentTracked.size <= 1) {
            showToast('חובה להשאיר לפחות חנות אחת במעקב', 'error');
            return;
        }
        currentTracked.delete(storeName);
    }

    try {
        await apiCall(`/watchlist/${productId}`, 'PUT', {
            trackedStores: Array.from(currentTracked)
        });
        showToast(enable ? `${storeName} הוחזרה למעקב שלך` : `${storeName} הוסרה מהמעקב שלך`, 'success');
        await loadWatchlist();
        openDetailsModal(productId);
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function renderPriceHistoryChart(item) {
    const ctx = document.getElementById('priceHistoryChart').getContext('2d');
    if (priceChartInstance) {
        priceChartInstance.destroy();
    }

    const history = item.priceHistory || [];
    const labels = history.map(h => h.date);
    const stores = item.trackedStores || Object.keys(item.storeUrls || {});
    const palette = {
        TMS: '#2563eb',
        Ivory: '#16a34a',
        Bug: '#dc2626',
        Amazon: '#f59e0b'
    };

    const datasets = stores.map(store => ({
        label: store,
        data: history.map(h => (h.prices && h.prices[store] !== undefined ? parseFloat(h.prices[store]) : null)),
        borderColor: palette[store] || '#64748b',
        backgroundColor: 'transparent',
        tension: 0.25,
        spanGaps: true
    }));

    // Add dashed target price reference line
    if (labels.length > 0) {
        datasets.push({
            label: 'מחיר יעד',
            data: labels.map(() => item.targetPrice),
            borderColor: '#7c3aed',
            borderDash: [6, 6],
            pointRadius: 0,
            fill: false
        });
    }

    priceChartInstance = new Chart(ctx, {
        type: 'line',
        data: { labels, datasets },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { position: 'bottom' }
            },
            scales: {
                y: {
                    beginAtZero: false,
                    title: { display: true, text: 'מחיר (₪)' }
                }
            }
        }
    });
}

function closeModal(modalId) {
    document.getElementById(modalId).classList.add('hidden');
}

// ==========================================
// 4. ADMIN PANEL (UC-10, UC-11, UC-12)
// ==========================================
async function loadAdminPanel() {
    try {
        const data = await apiCall('/products');
        catalogProducts = data.products || [];
        renderAdminTable();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function renderAdminTable() {
    const tbody = document.getElementById('admin-products-tbody');
    if (catalogProducts.length === 0) {
        tbody.innerHTML = '<tr><td colspan="4">אין מוצרים בקטלוג עדיין.</td></tr>';
        return;
    }

    tbody.innerHTML = catalogProducts.map(prod => `
        <tr>
            <td><strong>${prod.name}</strong></td>
            <td>${prod.category}</td>
            <td>${(prod.stores || []).join(', ')}</td>
            <td>
                <button class="btn-secondary" onclick="startEditProduct('${prod.productId}')">ערוך</button>
                <button class="btn-danger" onclick="deleteProduct('${prod.productId}')">מחק</button>
            </td>
        </tr>
    `).join('');
}

// UC-10 & UC-11: Create or Update Catalog Product (Add/Edit/Remove Stores)
async function handleAdminSaveProduct(e) {
    e.preventDefault();
    const editId = document.getElementById('admin-edit-id').value;
    const name = document.getElementById('admin-prod-name').value.trim();
    const category = document.getElementById('admin-prod-category').value;
    const imageUrl = document.getElementById('admin-prod-img').value.trim();

    const storeUrls = {};
    ['TMS', 'Ivory', 'Bug', 'Amazon'].forEach(store => {
        const val = document.getElementById(`url-${store}`).value.trim();
        if (val) storeUrls[store] = val;
    });

    if (Object.keys(storeUrls).length === 0) {
        showToast('יש להזין לפחות קישור אחד לרשת קניות', 'error');
        return;
    }

    try {
        if (editId) {
            await apiCall(`/products/${editId}`, 'PUT', { name, category, imageUrl, storeUrls });
            showToast('המוצר והחנויות עודכנו בהצלחה!', 'success');
        } else {
            await apiCall('/products', 'POST', { name, category, imageUrl, storeUrls });
            showToast('המוצר נוסף לקטלוג!', 'success');
        }
        resetAdminForm();
        loadAdminPanel();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

function startEditProduct(productId) {
    const prod = catalogProducts.find(p => p.productId === productId);
    if (!prod) return;

    document.getElementById('admin-edit-id').value = prod.productId;
    document.getElementById('admin-form-title').textContent = `עריכת מוצר וחנויות: ${prod.name}`;
    document.getElementById('admin-prod-name').value = prod.name;
    document.getElementById('admin-prod-category').value = prod.category;
    document.getElementById('admin-prod-img').value = prod.imageUrl || '';
    document.getElementById('admin-cancel-edit').classList.remove('hidden');

    const savedUrls = prod.storeUrls || {};
    ['TMS', 'Ivory', 'Bug', 'Amazon'].forEach(store => {
        document.getElementById(`url-${store}`).value = savedUrls[store] || '';
    });
}

function resetAdminForm() {
    document.getElementById('admin-product-form').reset();
    document.getElementById('admin-edit-id').value = '';
    document.getElementById('admin-form-title').textContent = 'הוספת מוצר חדש לקטלוג';
    document.getElementById('admin-cancel-edit').classList.add('hidden');
}

async function deleteProduct(productId) {
    if (!confirm('למחוק מוצר זה מהקטלוג לצמיתות?')) return;
    try {
        await apiCall(`/products/${productId}`, 'DELETE');
        showToast('המוצר נמחק מהקטלוג');
        loadAdminPanel();
    } catch (err) {
        showToast(err.message, 'error');
    }
}

// UC-12: Admin Manual Force Scrape
async function triggerManualScrape() {
    const btn = document.getElementById('force-scrape-btn');
    btn.disabled = true;
    btn.textContent = '⏳ סורק מחירים ברשתות...';

    try {
        const res = await apiCall('/scrape', 'POST');
        if (res.emailErrors && res.emailErrors.length > 0) {
            showToast(`הסריקה הושלמה, אך שליחת המייל נכשלה: ${res.emailErrors[0]}`, 'error');
        } else {
            showToast(`הסריקה הושלמה! עודכנו ${res.productsUpdated} מוצרים ונשלחו ${res.alertsSent} התראות למייל.`, 'success');
        }
    } catch (err) {
        showToast(err.message, 'error');
    } finally {
        btn.disabled = false;
        btn.textContent = '🚀 הפעל סריקת מחירים ושליחת התראות כעת';
    }
}