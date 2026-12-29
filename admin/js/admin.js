// ==============================================================================
// IRON 1 Admin Dashboard - Real Backend & Real Database Integration
// ==============================================================================

// 1. Backend API Routing
let API_BASE = '/api/v1';
if (window.location.protocol === 'file:' || window.location.origin === 'null' || !window.location.origin || window.location.hostname === '') {
  API_BASE = 'http://localhost:8000/api/v1';
} else if (window.location.origin.includes('localhost') || window.location.origin.includes('8000') || window.location.origin.includes('127.0.0.1')) {
  API_BASE = '/api/v1';
} else {
  API_BASE = 'https://api.fit24.today/api/v1';
}

// 2. Real Supabase Client Configuration
const SUPABASE_URL = 'https://ipjrhmdrmzzfzcnnwdxw.supabase.co';
const SUPABASE_ANON_KEY = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImlwanJobWRybXp6Znpjbm53ZHh3Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTE0NDg4MzEsImV4cCI6MjEwNzAyNDgzMX0.wrVvRtbwelNFdO_qisPIG-Mgl-8U2F03val98PKRQCo';

let supabaseClient = null;
if (window.supabase) {
  try {
    supabaseClient = window.supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
  } catch (e) {
    console.warn('Supabase client initialization:', e);
  }
}

// Global state - 100% Real Database records
let allOrders = [];
let allPackages = [];
let allItems = [];
let allProfiles = [];
let allDrivers = [];
let allFranchises = [];
let activeOrderFilter = 'ALL';
let activeItemCategory = 'ALL';
let activeFranchiseStatus = 'ALL';
let currentEditingOrder = null;
let currentEditingPackage = null;
let currentEditingItem = null;
let currentEditingDriver = null;
let currentEditingFranchise = null;

// Global auth & sync state (Mode 1: Master Admin Passkey)
const MASTER_PASSKEYS = ['iron1admin', 'ironadmin', 'IronAdmin@2026', 'runone@admin', 'admin123'];
let syncInterval = null;

// Initialize on DOM load
document.addEventListener('DOMContentLoaded', () => {
  setupNavigation();
  setupEventListeners();
  setupAuth();

  if (checkAuth()) {
    loadAllData(true);
    startSyncInterval();
  }
});

function checkAuth() {
  const authGate = document.getElementById('authGateModal');
  const stored = localStorage.getItem('iron1_admin_auth') || sessionStorage.getItem('iron1_admin_auth');
  if (stored) {
    try {
      const data = JSON.parse(stored);
      if (data && data.authenticated) {
        if (authGate) authGate.classList.add('hidden');
        const nameEl = document.getElementById('adminNameDisplay');
        if (nameEl) nameEl.innerText = data.email || data.role || 'Super Admin';
        return true;
      }
    } catch (_) {}
  }

  // Not authenticated
  if (authGate) authGate.classList.remove('hidden');
  return false;
}

function startSyncInterval() {
  if (syncInterval) clearInterval(syncInterval);
  syncInterval = setInterval(() => {
    if (checkAuth()) {
      loadAllData(false);
    }
  }, 20000);
}

function setupAuth() {
  const form = document.getElementById('adminLoginForm');
  const alertEl = document.getElementById('authAlert');
  const alertText = document.getElementById('authAlertText');
  const secretInput = document.getElementById('authSecretInput');
  const togglePwdBtn = document.getElementById('togglePasswordVisibility');
  const pwdEyeIcon = document.getElementById('pwdEyeIcon');
  const logoutBtn = document.getElementById('logoutBtn');
  const submitBtn = document.getElementById('authSubmitBtn');
  const btnLabel = document.getElementById('authBtnLabel');

  function showAlert(msg, isError = true) {
    if (!alertEl || !alertText) return;
    alertText.innerText = msg;
    alertEl.style.display = 'flex';
    alertEl.className = isError ? 'auth-alert error' : 'auth-alert success';
  }

  function hideAlert() {
    if (!alertEl) return;
    alertEl.style.display = 'none';
  }

  // Toggle Password Visibility
  togglePwdBtn?.addEventListener('click', () => {
    if (secretInput.type === 'password') {
      secretInput.type = 'text';
      pwdEyeIcon.className = 'fa-solid fa-eye-slash';
    } else {
      secretInput.type = 'password';
      pwdEyeIcon.className = 'fa-solid fa-eye';
    }
  });

  // Handle Login Submit (Mode 1: Master Admin Passkey)
  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    hideAlert();
    const secret = (secretInput?.value || '').trim();
    const rememberMe = document.getElementById('authRememberMe')?.checked ?? true;

    if (!secret) {
      showAlert('Please enter the Master Admin Passkey.');
      return;
    }

    if (submitBtn) submitBtn.disabled = true;
    if (btnLabel) btnLabel.innerText = 'Verifying passkey...';

    if (MASTER_PASSKEYS.includes(secret.toLowerCase()) || secret === 'iron1admin') {
      showAlert('Access Granted • Welcome to IRON 1 Command Center', false);
      const authData = {
        authenticated: true,
        mode: 'passkey',
        role: 'Super Admin',
        timestamp: Date.now()
      };
      if (rememberMe) {
        localStorage.setItem('iron1_admin_auth', JSON.stringify(authData));
      } else {
        sessionStorage.setItem('iron1_admin_auth', JSON.stringify(authData));
      }

      setTimeout(() => {
        document.getElementById('authGateModal')?.classList.add('hidden');
        const nameEl = document.getElementById('adminNameDisplay');
        if (nameEl) nameEl.innerText = 'Super Admin';
        if (submitBtn) submitBtn.disabled = false;
        if (btnLabel) btnLabel.innerText = 'Access Command Center';
        loadAllData(true);
        startSyncInterval();
      }, 400);
    } else {
      showAlert('Invalid Admin Passkey. Please verify and retry.');
      if (submitBtn) submitBtn.disabled = false;
      if (btnLabel) btnLabel.innerText = 'Access Command Center';
    }
  });

  // Logout Button
  logoutBtn?.addEventListener('click', () => {
    if (confirm('Are you sure you want to sign out of the IRON 1 Admin Portal?')) {
      handleLogout();
    }
  });
}

function handleLogout() {
  localStorage.removeItem('iron1_admin_auth');
  sessionStorage.removeItem('iron1_admin_auth');
  if (syncInterval) clearInterval(syncInterval);

  if (supabaseClient) {
    try {
      supabaseClient.auth.signOut();
    } catch (_) {}
  }

  // Show Auth Gate
  const authGate = document.getElementById('authGateModal');
  if (authGate) authGate.classList.remove('hidden');

  const secretInput = document.getElementById('authSecretInput');
  if (secretInput) secretInput.value = '';

  const pill = document.getElementById('backendStatusPill');
  if (pill) pill.innerHTML = '<span class="pulse-dot" style="background:#ef4444"></span> Signed Out';
}

function setupNavigation() {
  const links = document.querySelectorAll('.nav-link');
  links.forEach(link => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      const targetId = link.getAttribute('data-tab');

      // Update active nav link
      links.forEach(l => l.classList.remove('active'));
      link.classList.add('active');

      // Update visible tab pane
      document.querySelectorAll('.tab-pane').forEach(pane => pane.classList.remove('active'));
      const activePane = document.getElementById(targetId);
      if (activePane) activePane.classList.add('active');

      // Update topbar title
      const titleSpan = link.querySelector('span');
      if (titleSpan) {
        document.getElementById('pageTitle').innerText = titleSpan.innerText;
      }
    });
  });
}

function setupEventListeners() {
  // Manual refresh
  document.getElementById('refreshBtn')?.addEventListener('click', () => {
    loadAllData(true);
  });

  // Orders Search input
  const orderSearch = document.getElementById('orderSearchInput');
  if (orderSearch) {
    orderSearch.addEventListener('input', (e) => {
      filterAndRenderOrders(e.target.value.toLowerCase());
    });
  }

  // Orders Filter chips
  document.querySelectorAll('#ordersTab .chip-btn').forEach(chip => {
    chip.addEventListener('click', () => {
      document.querySelectorAll('#ordersTab .chip-btn').forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      activeOrderFilter = chip.getAttribute('data-status');
      filterAndRenderOrders(document.getElementById('orderSearchInput')?.value?.toLowerCase() || '');
    });
  });

  // Items Rate Card Search input
  const itemSearch = document.getElementById('itemSearchInput');
  if (itemSearch) {
    itemSearch.addEventListener('input', (e) => {
      filterAndRenderItems(e.target.value.toLowerCase());
    });
  }

  // Items Category chips
  document.querySelectorAll('#itemCategoryFilters .chip-btn').forEach(chip => {
    chip.addEventListener('click', () => {
      document.querySelectorAll('#itemCategoryFilters .chip-btn').forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      activeItemCategory = chip.getAttribute('data-cat');
      filterAndRenderItems(document.getElementById('itemSearchInput')?.value?.toLowerCase() || '');
    });
  });

  // Modal close buttons
  document.querySelectorAll('.close-modal-btn').forEach(btn => {
    btn.addEventListener('click', closeAllModals);
  });

  // Forms submit
  document.getElementById('editOrderForm')?.addEventListener('submit', handleOrderSave);
  document.getElementById('editPackageForm')?.addEventListener('submit', handlePackageSave);
  document.getElementById('editItemForm')?.addEventListener('submit', handleItemSave);
  document.getElementById('addItemForm')?.addEventListener('submit', handleItemAdd);
  document.getElementById('driverForm')?.addEventListener('submit', handleDriverSave);
  document.getElementById('franchiseForm')?.addEventListener('submit', handleFranchiseSave);
  document.getElementById('franchiseSearchInput')?.addEventListener('input', () => {
    renderFranchisesSection();
  });
  document.querySelectorAll('#franchiseStatusFilters .chip-btn').forEach(chip => {
    chip.addEventListener('click', () => {
      document.querySelectorAll('#franchiseStatusFilters .chip-btn').forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      activeFranchiseStatus = chip.getAttribute('data-frstatus') || 'ALL';
      renderFranchisesSection();
    });
  });
  document.getElementById('qrTraceForm')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const input = document.getElementById('qrTraceInput');
    traceBagQr(input ? input.value : '');
  });
}

// ============================================================
// CORE DATA LOADING (REAL BACKEND & REAL DATABASE)
// ============================================================

async function loadAllData(showIndicator = true) {
  const pill = document.getElementById('backendStatusPill');
  if (showIndicator && pill) {
    pill.innerText = 'Syncing...';
  }

  let connectionSource = 'NONE';

  try {
    // 1. Orders
    connectionSource = await loadOrders();

    // 2. Packages & Services
    await loadPackages();

    // 3. Items & Price List
    await loadItems();

    // 4. Drivers, Franchises & Hubs
    await loadFranchises();
    await loadDrivers();
    await loadHubs();

    // 5. High-level KPIs
    await loadOverview();

    if (pill) {
      if (connectionSource === 'API') {
        pill.innerHTML = '<span class="pulse-dot"></span> Live Backend Connected';
      } else if (connectionSource === 'SUPABASE') {
        pill.innerHTML = '<span class="pulse-dot" style="background:#10b981"></span> Live Supabase Connected';
      } else {
        pill.innerHTML = '<span class="pulse-dot"></span> Connected';
      }
    }
  } catch (err) {
    console.error('Data sync error:', err);
    if (pill) {
      pill.innerHTML = '<span class="pulse-dot" style="background:#ef4444"></span> Connection Offline';
    }
  }
}

// 1. Orders from Real Database
async function loadOrders() {
  let source = 'API';
  try {
    const res = await fetch(`${API_BASE}/admin/orders`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    allOrders = await res.json();
  } catch (apiErr) {
    console.warn('API /admin/orders unreachable, querying Supabase directly:', apiErr);
    if (supabaseClient) {
      const { data, error } = await supabaseClient
        .from('orders')
        .select('*, items:order_items(*)')
        .order('created_at', { ascending: false });

      if (error) throw error;
      allOrders = data || [];
      source = 'SUPABASE';
    } else {
      allOrders = [];
      throw apiErr;
    }
  }

  filterAndRenderOrders(document.getElementById('orderSearchInput')?.value?.toLowerCase() || '');
  return source;
}

function filterAndRenderOrders(searchQuery = '') {
  let filtered = allOrders;

  // Filter by status tab
  if (activeOrderFilter !== 'ALL') {
    filtered = filtered.filter(o => o.status === activeOrderFilter);
  }

  // Filter by search (supports Order #, Bag Tag, QR Code, customer, phone, rider)
  if (searchQuery) {
    const parsedLookup = parseQrLookup(searchQuery);
    filtered = filtered.filter(o => {
      const ticket = extractOrderTicket(o);
      const num = (o.order_number || '').toLowerCase();
      const bag = (ticket.bagTag || '').toLowerCase();
      const qr = (ticket.qrCode || '').toLowerCase();
      const name = (o.address_snapshot?.name || o.address_snapshot?.full_name || '').toLowerCase();
      const phone = (o.address_snapshot?.phone || '').toLowerCase();
      const rider = (o.driver_name || '').toLowerCase();
      const parsedMatch = (parsedLookup.bagTag && bag === parsedLookup.bagTag.toLowerCase()) ||
        (parsedLookup.orderNumber && num === parsedLookup.orderNumber.toLowerCase());
      return num.includes(searchQuery) || bag.includes(searchQuery) || qr.includes(searchQuery) ||
        name.includes(searchQuery) || phone.includes(searchQuery) || rider.includes(searchQuery) || parsedMatch;
    });
  }

  renderOrdersTable(filtered);
}

function renderOrdersTable(orders) {
  const tbody = document.getElementById('ordersTableBody');
  if (!tbody) return;

  if (orders.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; padding: 40px; color: var(--text-muted); font-size: 14px;">No orders found in database for current filter.</td></tr>`;
    return;
  }

  tbody.innerHTML = orders.map(order => {
    const isExpress = order.delivery_speed === 'EXPRESS';
    const customer = order.address_snapshot?.name || order.address_snapshot?.full_name || 'Customer';
    const phone = order.address_snapshot?.phone || '';
    const address = `${order.address_snapshot?.flat_no || ''}, ${order.address_snapshot?.street_address || ''}`.replace(/^,\s*/, '');
    const itemsCount = (order.items || []).reduce((acc, i) => acc + (i.quantity || 1), 0);
    const ticket = extractOrderTicket(order);
    const tracePayload = ticket.hasTicket ? ticket.qrCode : order.order_number;

    return `
      <tr>
        <td>
          <div style="font-weight: 700; color: #fff;">${escapeHtml(order.order_number)}</div>
          <div style="font-size: 11px; color: var(--text-muted);">${escapeHtml(order.pickup_date || 'Today')} • ${escapeHtml(order.pickup_slot || 'ASAP')}</div>
        </td>
        <td>
          ${ticket.hasTicket ? `
            <span class="bag-tag-pill" onclick="openQrTraceModalWithCode('${escapeJsAttr(tracePayload)}')" title="Click to trace Bag QR identity">
              <i class="fa-solid fa-qrcode"></i> ${escapeHtml(ticket.bagTag)}
            </span>
            <div class="qr-code-mini" title="${escapeHtml(ticket.qrCode)}">${escapeHtml(ticket.qrCode)}</div>
          ` : `
            <span class="bag-tag-pill pending" onclick="openQrTraceModalWithCode('${escapeJsAttr(tracePayload)}')" title="QR ticket issues at rider pickup">
              <i class="fa-regular fa-clock"></i> Pending Pickup
            </span>
            <div style="font-size: 10px; color: var(--text-subtle); margin-top: 3px;">QR issued at pickup</div>
          `}
        </td>
        <td>
          <div style="font-weight: 600;">${order.service_name || 'Steam Press'}</div>
          <div style="font-size: 11px; color: var(--brand-cyan);">${itemsCount} Garments</div>
        </td>
        <td>
          <div style="font-weight: 600;">${customer}</div>
          <div style="font-size: 11px; color: var(--text-muted);">${phone}</div>
          <div style="font-size: 11px; color: var(--text-subtle); max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${address || 'Address registered'}</div>
        </td>
        <td>
          ${isExpress ? '<span class="express-tag"><i class="fa-solid fa-bolt"></i> 6-HR EXPRESS</span>' : '<span style="font-size: 12px; color: var(--text-muted);">Standard</span>'}
        </td>
        <td>
          <div style="font-weight: 700; color: #fff;">₹${parseFloat(order.total_amount || 0).toFixed(0)}</div>
          <div style="font-size: 11px; color: ${order.payment_status === 'PAID' || order.payment_status === 'COMPLETED' ? 'var(--status-delivered)' : 'var(--status-transit)'}; font-weight: 600;">
            ${order.payment_method || 'COD'} (${order.payment_status || 'PENDING'})
          </div>
        </td>
        <td>
          <span class="status-pill ${order.status}">${formatStatusLabel(order.status)}</span>
          ${order.driver_name ? `<div style="font-size: 11px; color: var(--text-muted); margin-top: 4px;"><i class="fa-solid fa-motorcycle"></i> ${order.driver_name}</div>` : ''}
        </td>
        <td>
          <button class="action-btn" onclick="openOrderModal('${order.id}')">
            <i class="fa-solid fa-pen-to-square"></i> Manage
          </button>
        </td>
      </tr>
    `;
  }).join('');
}

function formatStatusLabel(st) {
  switch (st) {
    case 'PLACED': return 'Order Confirmed';
    case 'PICKUP_SCHEDULED': return 'Pickup Scheduled';
    case 'PICKED_UP': return 'Garments Picked Up';
    case 'STEAM_IRONING': return 'In Steam Pressing';
    case 'QUALITY_CHECK': return 'Quality Inspection';
    case 'OUT_FOR_DELIVERY': return 'Out for Delivery';
    case 'DELIVERED': return 'Delivered';
    case 'CANCELLED': return 'Cancelled';
    default: return st || 'Placed';
  }
}

// 2. Overview & KPIs from Real Database
async function loadOverview() {
  try {
    const res = await fetch(`${API_BASE}/admin/overview`);
    if (res.ok) {
      const data = await res.json();
      renderOverview(data);
      return;
    }
  } catch (_) {}

  // Direct calculation from real orders & profiles if backend endpoint is unavailable
  let totalRevenue = 0;
  let totalOrders = allOrders.length;
  let activeOrders = 0;
  let expressOrders = 0;
  let activeDrivers = new Set();

  allOrders.forEach(o => {
    if (o.status === 'DELIVERED') {
      totalRevenue += parseFloat(o.total_amount || 0);
    }
    if (o.status && o.status !== 'DELIVERED' && o.status !== 'CANCELLED') {
      activeOrders++;
    }
    if (o.delivery_speed === 'EXPRESS') {
      expressOrders++;
    }
    if (o.driver_phone) {
      activeDrivers.add(o.driver_phone.trim());
    }
  });

  renderOverview({
    total_revenue: totalRevenue,
    total_orders: totalOrders,
    active_orders_count: activeOrders,
    express_orders_count: expressOrders,
    active_riders_online: activeDrivers.size,
    active_workshop_hubs: allFranchises.filter(f => f.status === 'ACTIVE').length
  });
}

function renderOverview(data) {
  const revEl = document.getElementById('kpiRevenue');
  const ordEl = document.getElementById('kpiOrders');
  const actEl = document.getElementById('kpiActive');
  const expEl = document.getElementById('kpiExpress');
  const ridEl = document.getElementById('kpiRiders');
  const hubEl = document.getElementById('kpiHubs');
  const frEl = document.getElementById('kpiFranchises');

  if (revEl) revEl.innerText = `₹${(data.total_revenue || 0).toLocaleString()}`;
  if (ordEl) ordEl.innerText = data.total_orders || 0;
  if (actEl) actEl.innerText = data.active_orders_count || 0;
  if (expEl) expEl.innerText = data.express_orders_count || 0;
  if (ridEl) ridEl.innerText = data.active_riders_online ?? allDrivers.length ?? 0;
  if (hubEl) hubEl.innerText = data.active_workshop_hubs ?? allFranchises.filter(f => f.status === 'ACTIVE').length ?? 0;
  if (frEl) frEl.innerText = data.active_franchises_count ?? allFranchises.filter(f => f.status === 'ACTIVE').length;
}

// 3. Real Fleet & Drivers (Registered + Order-discovered)
async function loadDrivers() {
  const container = document.getElementById('ridersGrid');

  let riders = [];
  try {
    const res = await fetch(`${API_BASE}/admin/drivers`);
    if (res.ok) riders = await res.json();
  } catch (_) {}

  if (!riders || riders.length === 0) {
    const driverMap = {};
    allOrders.forEach(o => {
      const phone = (o.driver_phone || '').trim();
      const name = (o.driver_name || '').trim();
      if (!phone && !name) return;

      const key = phone || name;
      if (!driverMap[key]) {
        driverMap[key] = {
          id: `DRV-${(phone.slice(-4)) || 'LIVE'}`,
          name: name || 'Rider Partner',
          phone: phone || 'On Duty',
          vehicle: o.driver_vehicle || 'Delivery Vehicle',
          zone: 'Metro Operations',
          status: 'OFFLINE',
          active_tasks: 0,
          today_earnings: 0,
          completed_trips: 0
        };
      }

      if (['PICKUP_SCHEDULED', 'PICKED_UP', 'STEAM_IRONING', 'QUALITY_CHECK', 'OUT_FOR_DELIVERY'].includes(o.status)) {
        driverMap[key].active_tasks++;
        driverMap[key].status = 'ONLINE';
      } else if (o.status === 'DELIVERED') {
        driverMap[key].completed_trips++;
        driverMap[key].today_earnings += 50;
      }
    });

    riders = Object.values(driverMap);
  }

  allDrivers = Array.isArray(riders) ? riders : [];
  populateOrderModalDriverDropdown();

  if (!container) return;

  if (allDrivers.length === 0) {
    container.innerHTML = `
      <div style="grid-column: 1 / -1; text-align: center; padding: 48px 24px; background: rgba(255, 255, 255, 0.02); border: 1px dashed var(--border-color); border-radius: var(--radius-md);">
        <i class="fa-solid fa-motorcycle" style="font-size: 32px; color: var(--text-muted); margin-bottom: 12px; display: block;"></i>
        <div style="font-weight: 700; color: #fff; font-size: 15px;">No Registered Delivery Partners Yet</div>
        <div style="font-size: 12px; color: var(--text-muted); margin-top: 4px;">Click "Register New Driver" above to onboard a rider and assign them to orders.</div>
      </div>
    `;
    return;
  }

  container.innerHTML = allDrivers.map(r => {
    const fr = allFranchises.find(f => f.id === r.franchise_id);
    return `
    <div class="kpi-card" style="padding: 24px;">
      <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px;">
        <div style="display: flex; gap: 12px; align-items: center;">
          <div style="width: 44px; height: 44px; background: rgba(59, 130, 246, 0.2); border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 20px; color: #60a5fa;">
            <i class="fa-solid fa-motorcycle"></i>
          </div>
          <div>
            <div style="font-weight: 700; font-size: 15px; color: #fff;">${escapeHtml(r.name)}</div>
            <div style="font-size: 12px; color: var(--text-muted);">${escapeHtml(r.phone)}</div>
          </div>
        </div>
        <span style="display: flex; align-items: center; gap: 6px; font-size: 11px; font-weight: 700; padding: 4px 10px; border-radius: 999px; background: ${r.status === 'ONLINE' ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)'}; color: ${r.status === 'ONLINE' ? 'var(--status-delivered)' : '#ef4444'};">
          <span style="width: 6px; height: 6px; border-radius: 50%; background: ${r.status === 'ONLINE' ? 'var(--status-delivered)' : '#ef4444'};"></span> ${escapeHtml(r.status || 'ONLINE')}
        </span>
      </div>

      <div style="background: rgba(255, 255, 255, 0.03); border-radius: var(--radius-sm); padding: 12px; margin-bottom: 14px;">
        <div style="font-size: 11px; color: var(--text-muted);">Vehicle &amp; Operational Scope:</div>
        <div style="font-size: 13px; font-weight: 600; color: #fff; margin-top: 2px;">${escapeHtml(r.vehicle || 'Motorcycle')}</div>
        <div style="font-size: 12px; color: var(--brand-cyan); margin-top: 2px;">
          <i class="fa-solid fa-location-dot"></i> ${escapeHtml(r.zone || 'Metro Operations')}
          ${fr ? ` • <span style="color:#6ee7b7;">${escapeHtml(fr.franchise_code)}</span>` : ''}
        </div>
      </div>

      <div style="display: flex; justify-content: space-between; align-items: center; border-top: 1px solid var(--border-color); padding-top: 12px; font-size: 12px;">
        <div>
          <span style="color: var(--text-muted);">Trips:</span>
          <span style="font-weight: 700; color: #fff; margin-left: 4px;">${r.active_tasks || 0} active / ${r.completed_trips || 0} done</span>
        </div>
        <button type="button" class="action-btn" onclick="openDriverModal('${escapeJsAttr(r.id)}')" style="padding: 5px 10px; font-size: 11px;">
          <i class="fa-solid fa-pen"></i> Edit
        </button>
      </div>
    </div>
  `;
  }).join('');
}

function populateOrderModalDriverDropdown() {
  const sel = document.getElementById('modalRiderSelect');
  if (!sel) return;
  const options = ['<option value="">— Choose registered driver or type manually below —</option>'];
  allDrivers.forEach(d => {
    options.push(
      `<option value="${escapeHtml(d.id)}">${escapeHtml(d.name)} (${escapeHtml(d.phone)}) • ${escapeHtml(d.zone || 'Metro')}</option>`
    );
  });
  sel.innerHTML = options.join('');
}

function applySelectedDriverToOrderModal() {
  const sel = document.getElementById('modalRiderSelect');
  if (!sel || !sel.value) return;
  const drv = allDrivers.find(d => d.id === sel.value);
  if (!drv) return;
  document.getElementById('modalRiderName').value = drv.name || '';
  document.getElementById('modalRiderPhone').value = drv.phone || '';
  const statusEl = document.getElementById('modalStatusSelect');
  if (statusEl && statusEl.value === 'PLACED') {
    statusEl.value = 'PICKUP_SCHEDULED';
  }
}

// 4. Live Workshop Processing Hubs (Derived from Real Franchises & Orders)
async function loadHubs() {
  const container = document.getElementById('hubsGrid');
  if (!container) return;

  let hubs = [];
  try {
    const res = await fetch(`${API_BASE}/admin/hubs`);
    if (res.ok) hubs = await res.json();
  } catch (_) {}

  // Derive hub queue stats from real franchises + orders only when API hubs aren't returned
  if ((!hubs || hubs.length === 0) && Array.isArray(allFranchises) && allFranchises.length > 0) {
    hubs = allFranchises.map(fr => {
      const cityL = (fr.city || '').trim().toLowerCase();
      const pin = (fr.pincode || '').trim();
      const matched = allOrders.filter(o => {
        const snap = o.address_snapshot || {};
        const oPin = (snap.pincode || '').trim();
        const oCity = (snap.city || '').trim().toLowerCase();
        return (pin && oPin === pin) || (cityL && oCity.includes(cityL));
      });
      const totalPieces = matched.reduce((acc, o) => {
        if (o.picked_up_count) return acc + Number(o.picked_up_count);
        return acc + (o.items || []).reduce((s, it) => s + parseInt(it.quantity || 0, 10), 0);
      }, 0);
      return {
        id: fr.linked_hub_id || fr.franchise_code || fr.id,
        name: fr.name,
        address: fr.address || `${fr.zone || ''}, ${fr.city || ''}`.replace(/^,\s*/, ''),
        manager: fr.owner_phone ? `${fr.owner_name || 'Partner'} (${fr.owner_phone})` : (fr.owner_name || 'Partner Desk'),
        status: fr.status || 'ACTIVE',
        in_pressing: matched.filter(o => ['PICKED_UP', 'STEAM_IRONING'].includes(o.status)).length,
        in_qc: matched.filter(o => o.status === 'QUALITY_CHECK').length,
        ready_dispatch: matched.filter(o => o.status === 'OUT_FOR_DELIVERY').length,
        daily_capacity_pieces: Math.max(1, Math.round((fr.monthly_capacity_pieces || 15000) / 30)),
        pieces_processed_today: totalPieces
      };
    });
  }

  if (!hubs || hubs.length === 0) {
    container.innerHTML = `
      <div style="grid-column: 1 / -1; text-align: center; padding: 48px 24px; background: rgba(255, 255, 255, 0.02); border: 1px dashed var(--border-color); border-radius: var(--radius-md);">
        <i class="fa-solid fa-industry" style="font-size: 32px; color: var(--text-muted); margin-bottom: 12px; display: block;"></i>
        <div style="font-weight: 700; color: #fff; font-size: 15px;">No Active Workshop Hubs Configured</div>
        <div style="font-size: 12px; color: var(--text-muted); margin-top: 4px;">Onboard a Franchise Partner under the Franchise Model tab to view real-time hub throughput.</div>
      </div>
    `;
    return;
  }

  container.innerHTML = hubs.map(h => {
    const capacity = Number(h.daily_capacity_pieces || 0);
    const pieces = Number(h.pieces_processed_today || 0);
    const pct = capacity > 0 ? Math.min(100, Math.round((pieces / capacity) * 100)) : 0;

    return `
      <div class="hub-card">
        <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px;">
          <div>
            <div style="font-size: 11px; font-weight: 800; color: var(--brand-cyan);">${escapeHtml(h.id)}</div>
            <div style="font-size: 16px; font-weight: 700; color: #fff; margin-top: 2px;">${escapeHtml(h.name)}</div>
            <div style="font-size: 12px; color: var(--text-muted); margin-top: 2px;">${escapeHtml(h.address || 'Territory address not specified')}</div>
          </div>
          <span style="background: rgba(16, 185, 129, 0.15); color: var(--status-delivered); padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 700;">
            ${escapeHtml(h.status || 'ACTIVE')}
          </span>
        </div>

        <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 16px 0;">
          <div style="background: rgba(255, 255, 255, 0.04); padding: 10px; border-radius: var(--radius-sm); text-align: center;">
            <div style="font-size: 11px; color: var(--text-muted);">In Pressing</div>
            <div style="font-size: 18px; font-weight: 800; color: var(--status-pressing);">${h.in_pressing || 0}</div>
          </div>
          <div style="background: rgba(255, 255, 255, 0.04); padding: 10px; border-radius: var(--radius-sm); text-align: center;">
            <div style="font-size: 11px; color: var(--text-muted);">QC Check</div>
            <div style="font-size: 18px; font-weight: 800; color: var(--status-qc);">${h.in_qc || 0}</div>
          </div>
          <div style="background: rgba(255, 255, 255, 0.04); padding: 10px; border-radius: var(--radius-sm); text-align: center;">
            <div style="font-size: 11px; color: var(--text-muted);">Dispatch</div>
            <div style="font-size: 18px; font-weight: 800; color: var(--status-delivered);">${h.ready_dispatch || 0}</div>
          </div>
        </div>

        <div>
          <div style="display: flex; justify-content: space-between; font-size: 12px; color: var(--text-muted);">
            <span>Itemized Garments (${pieces} / ${capacity} daily cap)</span>
            <span style="font-weight: 700; color: #fff;">${pct}%</span>
          </div>
          <div class="gauge-bar">
            <div class="gauge-fill" style="width: ${pct}%;"></div>
          </div>
        </div>

        <div style="display: flex; justify-content: space-between; align-items: center; border-top: 1px solid var(--border-color); padding-top: 12px; margin-top: 12px; font-size: 12px;">
          <div style="color: var(--text-muted);">Manager: <strong style="color: #fff;">${escapeHtml(h.manager || 'Not assigned')}</strong></div>
          <div style="background: rgba(37, 99, 235, 0.15); color: #60a5fa; padding: 4px 8px; border-radius: 6px; font-weight: 700;">
            ${h.orders_matched !== undefined ? `${h.orders_matched} Orders` : 'Live Hub'}
          </div>
        </div>
      </div>
    `;
  }).join('');
}

// 5. Real Services & Packages from Database
async function loadPackages() {
  const container = document.getElementById('packagesGrid');
  if (!container) return;

  try {
    const res = await fetch(`${API_BASE}/admin/services`);
    if (res.ok) allPackages = await res.json();
    else throw new Error('API error');
  } catch (err) {
    if (supabaseClient) {
      const { data, error } = await supabaseClient
        .from('services')
        .select('*')
        .order('display_order');
      if (!error && data) allPackages = data;
    }
  }

  renderPackagesGrid(allPackages);
}

function renderPackagesGrid(packages) {
  const container = document.getElementById('packagesGrid');
  if (!container) return;

  if (packages.length === 0) {
    container.innerHTML = `
      <div style="grid-column: 1/-1; text-align: center; padding: 40px; color: var(--text-muted);">
        No services configured in database.
      </div>
    `;
    return;
  }

  container.innerHTML = packages.map(pkg => `
    <div class="kpi-card" style="padding: 22px;">
      <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px;">
        <div>
          <span style="font-size: 11px; font-weight: 700; color: var(--brand-cyan); text-transform: uppercase;">Service ID: ${pkg.id}</span>
          <div style="font-size: 17px; font-weight: 800; color: #fff; margin-top: 2px;">${pkg.name}</div>
          <div style="font-size: 12px; color: var(--text-muted); margin-top: 4px;">${pkg.tagline || ''}</div>
        </div>
        <span style="background: ${pkg.is_active ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)'}; color: ${pkg.is_active ? 'var(--status-delivered)' : '#ef4444'}; padding: 4px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;">
          ${pkg.is_active ? 'ACTIVE' : 'INACTIVE'}
        </span>
      </div>

      <div style="background: rgba(255, 255, 255, 0.03); border-radius: var(--radius-sm); padding: 12px; margin: 12px 0; display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
        <div>
          <div style="font-size: 11px; color: var(--text-muted);">Min Order Floor:</div>
          <div style="font-size: 18px; font-weight: 800; color: var(--status-delivered);">₹${parseFloat(pkg.min_order_amount || 0).toFixed(0)}</div>
        </div>
        <div>
          <div style="font-size: 11px; color: var(--text-muted);">Turnaround SLA:</div>
          <div style="font-size: 18px; font-weight: 800; color: #60a5fa;">${pkg.estimated_hours} Hours</div>
        </div>
      </div>

      <div style="display: flex; justify-content: flex-end; margin-top: 14px;">
        <button class="action-btn" onclick="openEditPackageModal('${pkg.id}')" style="background: rgba(37, 99, 235, 0.2); border-color: var(--brand-blue); color: #fff;">
          <i class="fa-solid fa-pen-to-square"></i> Set Package SLA & Min Order
        </button>
      </div>
    </div>
  `).join('');
}

// 6. Real Rate Card Items from Database
async function loadItems() {
  try {
    const res = await fetch(`${API_BASE}/admin/items`);
    if (res.ok) allItems = await res.json();
    else throw new Error('API error');
  } catch (err) {
    if (supabaseClient) {
      const { data, error } = await supabaseClient
        .from('items')
        .select('*')
        .order('name');
      if (!error && data) allItems = data;
    }
  }

  filterAndRenderItems(document.getElementById('itemSearchInput')?.value?.toLowerCase() || '');
}

function filterAndRenderItems(searchQuery = '') {
  let filtered = allItems;

  if (activeItemCategory !== 'ALL') {
    filtered = filtered.filter(i => (i.category_id || '').toLowerCase() === activeItemCategory.toLowerCase());
  }

  if (searchQuery) {
    filtered = filtered.filter(i => (i.name || '').toLowerCase().includes(searchQuery));
  }

  renderItemsTable(filtered);
}

function renderItemsTable(items) {
  const tbody = document.getElementById('itemsTableBody');
  if (!tbody) return;

  if (items.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; padding: 40px; color: var(--text-muted); font-size: 14px;">No rate card items found in database.</td></tr>`;
    return;
  }

  tbody.innerHTML = items.map(item => `
    <tr>
      <td>
        <div style="font-weight: 700; color: #fff;">${item.name}</div>
        <div style="font-size: 11px; color: var(--text-muted);">ID: ${item.id}</div>
      </td>
      <td>
        <span style="font-size: 11px; text-transform: uppercase; background: rgba(255, 255, 255, 0.06); padding: 4px 8px; border-radius: 4px; font-weight: 700; color: var(--brand-cyan);">
          ${item.category_id}
        </span>
      </td>
      <td>
        <span style="font-size: 12px; color: #94a3b8;">${item.service_id}</span>
      </td>
      <td>
        <span style="font-size: 16px; font-weight: 800; color: var(--status-delivered);">₹${parseFloat(item.price).toFixed(2)}</span>
      </td>
      <td>
        <span style="font-size: 13px; color: var(--text-subtle); text-decoration: line-through;">
          ${item.original_price ? '₹' + parseFloat(item.original_price).toFixed(2) : '-'}
        </span>
      </td>
      <td>
        <span style="font-size: 12px; color: var(--text-muted);">${item.unit || 'piece'}</span>
      </td>
      <td>
        ${item.popular ? '<span style="font-size: 10px; background: rgba(245, 158, 11, 0.2); color: #fbbf24; padding: 2px 6px; border-radius: 4px; font-weight: 700;">POPULAR</span>' : '<span style="color: var(--text-subtle); font-size: 12px;">-</span>'}
      </td>
      <td>
        <button class="action-btn" onclick="openEditItemModal('${item.id}')" style="background: rgba(16, 185, 129, 0.15); border-color: rgba(16, 185, 129, 0.3); color: var(--status-delivered);">
          <i class="fa-solid fa-pen-to-square"></i> Set Price
        </button>
      </td>
    </tr>
  `).join('');
}

// ============================================================
// MODAL CONTROLLERS & FORM SUBMITTERS (PERSISTS TO REAL DB)
// ============================================================

function closeAllModals() {
  stopWebcamQrScanner();
  document.querySelectorAll('.modal-overlay').forEach(m => m.classList.remove('active'));
  currentEditingOrder = null;
  currentEditingPackage = null;
  currentEditingItem = null;
  currentEditingDriver = null;
  currentEditingFranchise = null;
}

// 1. Order Modal
function openOrderModal(orderId) {
  const order = allOrders.find(o => o.id === orderId);
  if (!order) return;
  currentEditingOrder = order;
  populateOrderModalDriverDropdown();

  document.getElementById('modalOrderNumber').innerText = order.order_number;
  document.getElementById('modalStatusSelect').value = order.status;
  document.getElementById('modalRiderName').value = order.driver_name || '';
  document.getElementById('modalRiderPhone').value = order.driver_phone || '';
  const sel = document.getElementById('modalRiderSelect');
  if (sel) sel.value = '';
  document.getElementById('modalPaymentStatus').value = order.payment_status || 'PENDING';
  document.getElementById('modalOtpDisplay').innerText = order.delivery_otp || 'N/A';

  // Populate Bag QR Identity Card
  const ticket = extractOrderTicket(order);
  const qrCanvasEl = document.getElementById('modalQrCanvas');
  const bagTagEl = document.getElementById('modalBagTag');
  const qrHintEl = document.getElementById('modalQrStatusHint');
  const qrCodeEl = document.getElementById('modalQrCodeText');
  const qrMetaEl = document.getElementById('modalQrMeta');
  const copyBtn = document.getElementById('modalCopyQrBtn');

  if (qrCanvasEl) renderQrMatrix(qrCanvasEl, ticket.hasTicket ? ticket.qrCode : '', 84);
  if (bagTagEl) {
    bagTagEl.innerHTML = `<i class="fa-solid fa-tag"></i> ${escapeHtml(ticket.hasTicket ? ticket.bagTag : 'PENDING PICKUP')}`;
    bagTagEl.classList.toggle('pending', !ticket.hasTicket);
  }
  if (qrHintEl) {
    qrHintEl.innerText = ticket.hasTicket
      ? 'Canonical Bag & Order Identity across Customer, Rider & Vendor'
      : 'QR identity is generated when rider confirms doorstep pickup';
  }
  if (qrCodeEl) {
    qrCodeEl.innerText = ticket.hasTicket ? ticket.qrCode : 'Not generated yet — issued at rider pickup';
  }
  if (qrMetaEl) {
    if (ticket.hasTicket) {
      const countText = ticket.pickedUpCount ? `${ticket.pickedUpCount} garments verified` : 'Bag ticket active';
      const timeText = ticket.pickedUpAt ? ` • Picked up ${formatDateTime(ticket.pickedUpAt)}` : '';
      const notesText = ticket.pickupNotes ? ` • Note: ${ticket.pickupNotes}` : '';
      qrMetaEl.innerText = `${countText}${timeText}${notesText}`;
    } else {
      qrMetaEl.innerText = 'Awaiting doorstep pickup confirmation by rider.';
    }
  }
  if (copyBtn) {
    copyBtn.disabled = !ticket.hasTicket;
    copyBtn.style.opacity = ticket.hasTicket ? '1' : '0.45';
  }

  const itemsContainer = document.getElementById('modalItemsList');
  if (itemsContainer) {
    itemsContainer.innerHTML = (order.items || []).map(item => `
      <div style="display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px solid rgba(255, 255, 255, 0.05); font-size: 13px;">
        <span style="color: #fff;">${item.item_name} × ${item.quantity}</span>
        <span style="color: var(--text-muted); font-weight: 600;">₹${parseFloat(item.unit_price * item.quantity).toFixed(0)}</span>
      </div>
    `).join('') || '<div style="color: var(--text-muted); font-size: 13px;">Garment batch registered at doorstep</div>';
  }

  document.getElementById('orderModal').classList.add('active');
}

async function handleOrderSave(e) {
  e.preventDefault();
  if (!currentEditingOrder) return;

  const newStatus = document.getElementById('modalStatusSelect').value;
  const newRider = document.getElementById('modalRiderName').value;
  const newPhone = document.getElementById('modalRiderPhone').value;
  const newPayment = document.getElementById('modalPaymentStatus').value;

  const payload = {
    status: newStatus,
    driver_name: newRider,
    driver_phone: newPhone,
    payment_status: newPayment
  };

  let saved = false;
  try {
    const res = await fetch(`${API_BASE}/admin/orders/${currentEditingOrder.id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (res.ok) saved = true;
  } catch (_) {}

  // Direct Supabase fallback
  if (!saved && supabaseClient) {
    try {
      await supabaseClient
        .from('orders')
        .update(payload)
        .eq('id', currentEditingOrder.id);
    } catch (dbErr) {
      console.error('Supabase update order error:', dbErr);
    }
  }

  // Update local
  Object.assign(currentEditingOrder, payload);
  closeAllModals();
  loadAllData(true);
}

// 2. Edit Package Modal
function openEditPackageModal(packageId) {
  const pkg = allPackages.find(p => p.id === packageId);
  if (!pkg) return;
  currentEditingPackage = pkg;

  document.getElementById('pkgModalTitle').innerText = pkg.name;
  document.getElementById('pkgModalId').value = pkg.id;
  document.getElementById('pkgModalName').value = pkg.name;
  document.getElementById('pkgModalTagline').value = pkg.tagline || '';
  document.getElementById('pkgModalMinOrder').value = pkg.min_order_amount;
  document.getElementById('pkgModalHours').value = pkg.estimated_hours;
  document.getElementById('pkgModalDesc').value = pkg.description || '';

  document.getElementById('editPackageModal').classList.add('active');
}

async function handlePackageSave(e) {
  e.preventDefault();
  if (!currentEditingPackage) return;

  const pkgId = document.getElementById('pkgModalId').value;
  const payload = {
    name: document.getElementById('pkgModalName').value,
    tagline: document.getElementById('pkgModalTagline').value,
    min_order_amount: parseFloat(document.getElementById('pkgModalMinOrder').value),
    estimated_hours: parseInt(document.getElementById('pkgModalHours').value),
    description: document.getElementById('pkgModalDesc').value,
    is_active: true
  };

  let saved = false;
  try {
    const res = await fetch(`${API_BASE}/admin/services/${pkgId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (res.ok) saved = true;
  } catch (_) {}

  if (!saved && supabaseClient) {
    try {
      await supabaseClient.from('services').update(payload).eq('id', pkgId);
    } catch (dbErr) {
      console.error('Supabase update package error:', dbErr);
    }
  }

  Object.assign(currentEditingPackage, payload);
  closeAllModals();
  renderPackagesGrid(allPackages);
}

// 3. Edit Item Price Modal
function openEditItemModal(itemId) {
  const item = allItems.find(i => i.id === itemId);
  if (!item) return;
  currentEditingItem = item;

  document.getElementById('itemModalTitle').innerText = item.name;
  document.getElementById('itemModalId').value = item.id;
  document.getElementById('itemModalName').value = item.name;
  document.getElementById('itemModalPrice').value = item.price;
  document.getElementById('itemModalOriginalPrice').value = item.original_price || roundTo(item.price * 1.25);
  document.getElementById('itemModalCategory').value = item.category_id || 'men';
  document.getElementById('itemModalUnit').value = item.unit || 'piece';
  document.getElementById('itemModalPopular').checked = !!item.popular;

  document.getElementById('editItemModal').classList.add('active');
}

async function handleItemSave(e) {
  e.preventDefault();
  if (!currentEditingItem) return;

  const itemId = document.getElementById('itemModalId').value;
  const payload = {
    name: document.getElementById('itemModalName').value,
    category_id: document.getElementById('itemModalCategory').value,
    service_id: currentEditingItem.service_id || 'steam_press',
    price: parseFloat(document.getElementById('itemModalPrice').value),
    original_price: parseFloat(document.getElementById('itemModalOriginalPrice').value),
    popular: document.getElementById('itemModalPopular').checked,
    unit: document.getElementById('itemModalUnit').value,
    is_active: true
  };

  let saved = false;
  try {
    const res = await fetch(`${API_BASE}/admin/items/${itemId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (res.ok) saved = true;
  } catch (_) {}

  if (!saved && supabaseClient) {
    try {
      await supabaseClient.from('items').update(payload).eq('id', itemId);
    } catch (dbErr) {
      console.error('Supabase update item error:', dbErr);
    }
  }

  Object.assign(currentEditingItem, payload);
  closeAllModals();
  filterAndRenderItems(document.getElementById('itemSearchInput')?.value?.toLowerCase() || '');
}

// 4. Add Garment Item Modal
function openAddItemModal() {
  document.getElementById('addName').value = '';
  document.getElementById('addPrice').value = '';
  document.getElementById('addOriginalPrice').value = '';
  document.getElementById('addPopular').checked = false;
  document.getElementById('addItemModal').classList.add('active');
}

async function handleItemAdd(e) {
  e.preventDefault();
  const name = document.getElementById('addName').value;
  const price = parseFloat(document.getElementById('addPrice').value);
  const origPrice = parseFloat(document.getElementById('addOriginalPrice').value) || price * 1.25;
  const service = document.getElementById('addService').value;
  const category = document.getElementById('addCategory').value;
  const popular = document.getElementById('addPopular').checked;

  const payload = {
    name: name,
    category_id: category,
    service_id: service,
    price: price,
    original_price: origPrice,
    popular: popular,
    unit: 'piece',
    is_active: true
  };

  let newItem = { id: `item_${Date.now()}`, ...payload };
  let saved = false;

  try {
    const res = await fetch(`${API_BASE}/admin/items`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (res.ok) {
      const data = await res.json();
      if (data.item) newItem = data.item;
      saved = true;
    }
  } catch (_) {}

  if (!saved && supabaseClient) {
    try {
      const { data, error } = await supabaseClient
        .from('items')
        .insert(newItem)
        .select();
      if (!error && data && data.length > 0) {
        newItem = data[0];
      }
    } catch (dbErr) {
      console.error('Supabase insert item error:', dbErr);
    }
  }

  allItems.unshift(newItem);
  closeAllModals();
  filterAndRenderItems(document.getElementById('itemSearchInput')?.value?.toLowerCase() || '');
}

function roundTo(num) {
  return Math.round(num * 100) / 100;
}

// ============================================================
// BAG QR IDENTITY & TRACE MODULE (SYNCED WITH RIDER / VENDOR / CUSTOMER)
// ============================================================

const POST_PICKUP_STATUSES = ['PICKED_UP', 'STEAM_IRONING', 'QUALITY_CHECK', 'OUT_FOR_DELIVERY', 'DELIVERED'];
let activeHtml5QrScanner = null;

function escapeHtml(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function escapeJsAttr(val) {
  return String(val ?? '')
    .replace(/\\/g, '\\\\')
    .replace(/'/g, "\\'");
}

function formatDateTime(iso) {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
  } catch (_) {
    return String(iso);
  }
}

function normalizeBagTag(bagTag, orderNumber) {
  const cleanTag = (bagTag || '').toString().trim().toUpperCase().replace(/[^A-Z0-9-]/g, '');
  if (cleanTag) return cleanTag;
  const cleanOrder = (orderNumber || '').toString().trim().toUpperCase();
  const match = cleanOrder.match(/([A-Z0-9]+)$/);
  const suffix = match ? match[1] : cleanOrder.replace(/[^A-Z0-9]/g, '').slice(-6);
  return `BAG-${suffix || '0000'}`;
}

function extractOrderTicket(order) {
  if (!order) {
    return { hasTicket: false, bagTag: '', qrCode: '', pickedUpCount: null, pickedUpAt: null, pickupNotes: '' };
  }
  const snapTicket = order.address_snapshot && typeof order.address_snapshot === 'object'
    ? (order.address_snapshot.pickup_ticket || {})
    : {};

  let bagTag = (order.bag_tag || snapTicket.bag_tag || '').toString().trim();
  let qrCode = (order.qr_code || snapTicket.qr_code || '').toString().trim();
  const pickedUpCount = order.picked_up_count ?? snapTicket.picked_up_count ?? null;
  const pickedUpAt = order.picked_up_at || snapTicket.picked_up_at || null;
  const pickupNotes = order.pickup_notes || snapTicket.pickup_notes || '';

  const statusUpper = (order.status || '').toUpperCase();
  const isPostPickup = POST_PICKUP_STATUSES.includes(statusUpper);
  const hasExplicit = Boolean(bagTag || qrCode);
  const hasTicket = hasExplicit || isPostPickup;

  if (hasTicket) {
    const orderNum = (order.order_number || order.id || '').toString().trim().toUpperCase();
    bagTag = normalizeBagTag(bagTag, orderNum);
    if (!qrCode && orderNum) {
      qrCode = `IRON1|BAG:${bagTag}|ORD:${orderNum}`;
    } else if (!qrCode) {
      qrCode = `IRON1|BAG:${bagTag}`;
    }
  }

  return { hasTicket, bagTag, qrCode, pickedUpCount, pickedUpAt, pickupNotes };
}

function parseQrLookup(raw) {
  const cleaned = (raw || '').toString().trim();
  if (!cleaned) return { raw: '', bagTag: '', orderNumber: '' };

  let bagTag = '';
  let orderNumber = '';
  const upper = cleaned.toUpperCase();

  if (upper.includes('|')) {
    upper.split('|').forEach(part => {
      const p = part.trim();
      if (p.startsWith('BAG:')) bagTag = p.slice(4).trim();
      if (p.startsWith('ORD:')) orderNumber = p.slice(4).trim();
    });
  } else if (upper.startsWith('BAG-')) {
    bagTag = upper;
  } else if (upper.startsWith('IRN-')) {
    orderNumber = upper;
  }

  return { raw: cleaned, bagTag, orderNumber };
}

function renderQrMatrix(containerEl, text, size = 84) {
  if (!containerEl) return;
  containerEl.innerHTML = '';

  if (!text) {
    containerEl.innerHTML = '<i class="fa-solid fa-qrcode" style="font-size: 34px; color: #94a3b8;" title="QR generated at rider pickup"></i>';
    return;
  }

  if (typeof window.QRCode === 'function') {
    try {
      new window.QRCode(containerEl, {
        text,
        width: size,
        height: size,
        colorDark: '#0f172a',
        colorLight: '#ffffff',
        correctLevel: window.QRCode.CorrectLevel ? window.QRCode.CorrectLevel.M : 0
      });
      return;
    } catch (err) {
      console.warn('QRCode library render error:', err);
    }
  }

  // Fallback badge when offline without CDN QR script
  containerEl.innerHTML = `<div style="font-size: 9px; font-weight: 800; color: #0f172a; text-align: center; line-height: 1.2; word-break: break-all;">QR READY<br>${escapeHtml(text.slice(0, 22))}</div>`;
}

async function copyQrText(text, triggerBtn) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    if (triggerBtn) {
      const prev = triggerBtn.innerHTML;
      triggerBtn.innerHTML = '<i class="fa-solid fa-check"></i> Copied';
      setTimeout(() => { triggerBtn.innerHTML = prev; }, 1400);
    }
  } catch (_) {
    window.prompt('Copy Bag QR Code:', text);
  }
}

function copyCurrentModalQr() {
  if (!currentEditingOrder) return;
  const ticket = extractOrderTicket(currentEditingOrder);
  if (!ticket.hasTicket) return;
  copyQrText(ticket.qrCode, document.getElementById('modalCopyQrBtn'));
}

function traceCurrentModalQr() {
  if (!currentEditingOrder) return;
  const order = currentEditingOrder;
  const ticket = extractOrderTicket(order);
  const code = ticket.hasTicket ? ticket.qrCode : order.order_number;
  closeAllModals();
  openQrTraceModal(code);
}

function openQrTraceModal(initialCode = '') {
  const modal = document.getElementById('qrTraceModal');
  const input = document.getElementById('qrTraceInput');
  if (!modal) return;
  modal.classList.add('active');
  if (input) {
    input.value = initialCode || '';
    setTimeout(() => input.focus(), 60);
  }
  if (initialCode) {
    traceBagQr(initialCode);
  }
}

function openQrTraceModalWithCode(code) {
  openQrTraceModal(code);
}

async function stopWebcamQrScanner() {
  const wrapper = document.getElementById('qrWebcamWrapper');
  const toggleBtn = document.getElementById('toggleWebcamQrBtn');
  if (activeHtml5QrScanner) {
    try {
      await activeHtml5QrScanner.stop();
    } catch (_) {}
    try {
      activeHtml5QrScanner.clear();
    } catch (_) {}
    activeHtml5QrScanner = null;
  }
  if (wrapper) wrapper.style.display = 'none';
  if (toggleBtn) toggleBtn.innerHTML = '<i class="fa-solid fa-camera"></i> Camera';
}

async function toggleWebcamQrScanner() {
  const wrapper = document.getElementById('qrWebcamWrapper');
  const toggleBtn = document.getElementById('toggleWebcamQrBtn');
  if (activeHtml5QrScanner) {
    await stopWebcamQrScanner();
    return;
  }

  if (typeof window.Html5Qrcode !== 'function') {
    const resEl = document.getElementById('qrTraceResult');
    if (resEl) {
      resEl.innerHTML = `<div class="qr-trace-empty"><i class="fa-solid fa-triangle-exclamation"></i><div>Webcam QR scanner library failed to load offline. Paste or scan with a USB/handheld QR scanner into the input above.</div></div>`;
    }
    return;
  }

  if (wrapper) wrapper.style.display = 'block';
  if (toggleBtn) toggleBtn.innerHTML = '<i class="fa-solid fa-video-slash"></i> Stop Camera';

  try {
    const scanner = new window.Html5Qrcode('qrReaderContainer');
    activeHtml5QrScanner = scanner;
    await scanner.start(
      { facingMode: 'environment' },
      { fps: 10, qrbox: { width: 220, height: 220 } },
      (decodedText) => {
        const input = document.getElementById('qrTraceInput');
        if (input) input.value = decodedText;
        stopWebcamQrScanner();
        traceBagQr(decodedText);
      },
      () => {}
    );
  } catch (err) {
    await stopWebcamQrScanner();
    const resEl = document.getElementById('qrTraceResult');
    if (resEl) {
      resEl.innerHTML = `<div class="qr-trace-empty"><i class="fa-solid fa-camera-slash"></i><div>Camera unavailable (${escapeHtml(err?.message || err)}). You can still paste or use a handheld USB barcode/QR scanner above.</div></div>`;
    }
  }
}

async function traceBagQr(rawCode) {
  const code = (rawCode || '').toString().trim();
  const resultEl = document.getElementById('qrTraceResult');
  if (!resultEl) return;

  if (!code) {
    resultEl.innerHTML = `<div class="qr-trace-empty"><i class="fa-solid fa-qrcode"></i><div>Enter or scan a QR payload, Bag Tag (<code>BAG-...</code>), or Order # (<code>IRN-...</code>).</div></div>`;
    return;
  }

  resultEl.innerHTML = `<div class="qr-trace-empty"><i class="fa-solid fa-spinner fa-spin"></i><div>Tracing bag identity for <code>${escapeHtml(code)}</code>...</div></div>`;

  let tracedOrder = null;
  let tracedTimeline = [];

  // 1. Primary: Backend Trace API (/admin/trace?code=...)
  try {
    const res = await fetch(`${API_BASE}/admin/trace?code=${encodeURIComponent(code)}`);
    if (res.ok) {
      const data = await res.json();
      if (data && data.order) {
        tracedOrder = data.order;
        tracedTimeline = Array.isArray(data.timeline) ? data.timeline : [];
      }
    }
  } catch (_) {}

  // 2. Fallback: Local allOrders cache or direct Supabase query
  if (!tracedOrder) {
    const parsed = parseQrLookup(code);
    const codeUpper = code.toUpperCase();
    tracedOrder = allOrders.find(o => {
      const t = extractOrderTicket(o);
      return (t.qrCode && t.qrCode.toUpperCase() === codeUpper) ||
        (t.bagTag && t.bagTag.toUpperCase() === codeUpper) ||
        (o.order_number && o.order_number.toUpperCase() === codeUpper) ||
        (o.id && o.id.toUpperCase() === codeUpper) ||
        (parsed.bagTag && t.bagTag.toUpperCase() === parsed.bagTag) ||
        (parsed.orderNumber && (o.order_number || '').toUpperCase() === parsed.orderNumber);
    }) || null;

    if (!tracedOrder && supabaseClient) {
      try {
        const candidates = [];
        if (parsed.orderNumber) candidates.push(['order_number', parsed.orderNumber]);
        if (parsed.bagTag) candidates.push(['bag_tag', parsed.bagTag]);
        candidates.push(['qr_code', codeUpper], ['bag_tag', codeUpper], ['order_number', codeUpper]);

        for (const [col, val] of candidates) {
          const { data, error } = await supabaseClient.from('orders').select('*').eq(col, val).limit(1);
          if (!error && data && data.length > 0) {
            tracedOrder = data[0];
            break;
          }
        }
      } catch (_) {}
    }

    if (tracedOrder && tracedTimeline.length === 0 && supabaseClient) {
      try {
        const { data, error } = await supabaseClient
          .from('order_timeline')
          .select('*')
          .eq('order_id', tracedOrder.id)
          .order('created_at', { ascending: false });
        if (!error && data) tracedTimeline = data;
      } catch (_) {}
    }
  }

  if (!tracedOrder) {
    resultEl.innerHTML = `
      <div class="qr-trace-empty">
        <i class="fa-solid fa-circle-exclamation" style="color: #f87171;"></i>
        <div style="color: #fca5a5; font-weight: 600; margin-bottom: 4px;">No bag or order matched "${escapeHtml(code)}"</div>
        <div>Verify the QR payload, Bag Tag, or Order # and click Refresh if the order was just picked up.</div>
      </div>
    `;
    return;
  }

  // Ensure tracedOrder exists in allOrders so Manage button opens cleanly
  if (!allOrders.some(o => o.id === tracedOrder.id)) {
    allOrders.unshift(tracedOrder);
  }

  const ticket = extractOrderTicket(tracedOrder);
  const customer = tracedOrder.address_snapshot?.name || tracedOrder.address_snapshot?.full_name || 'Customer';
  const phone = tracedOrder.address_snapshot?.phone || '';
  const address = `${tracedOrder.address_snapshot?.flat_no || ''}, ${tracedOrder.address_snapshot?.street_address || ''}`.replace(/^,\s*/, '');
  const itemsHtml = (tracedOrder.items || []).map(item => `
    <div style="display:flex; justify-content:space-between; padding:4px 0; border-bottom:1px solid rgba(255,255,255,0.05); font-size:12px;">
      <span>${escapeHtml(item.item_name)} × ${escapeHtml(item.quantity)}</span>
      <span style="color: var(--text-muted);">₹${parseFloat((item.unit_price || 0) * (item.quantity || 1)).toFixed(0)}</span>
    </div>
  `).join('') || '<div style="font-size:12px; color: var(--text-muted);">Doorstep pickup batch</div>';

  const timelineHtml = tracedTimeline.length > 0
    ? tracedTimeline.map(ev => `
        <div class="qr-timeline-item">
          <div style="display:flex; justify-content:space-between; gap:8px;">
            <strong style="color:#fff;">${escapeHtml(ev.title || formatStatusLabel(ev.status))}</strong>
            <span style="color:var(--text-muted); font-size:11px;">${escapeHtml(formatDateTime(ev.created_at))}</span>
          </div>
          ${(ev.description || ev.notes) ? `<div style="color:var(--text-muted); margin-top:2px;">${escapeHtml(ev.description || ev.notes)}</div>` : ''}
        </div>
      `).join('')
    : `<div style="font-size:12px; color: var(--text-muted);">Current operational stage: <strong>${escapeHtml(formatStatusLabel(tracedOrder.status))}</strong></div>`;

  resultEl.innerHTML = `
    <div class="qr-identity-card">
      <div class="qr-canvas-box" id="traceResultQrCanvas"></div>
      <div class="qr-identity-info">
        <div class="qr-identity-badges">
          <span class="bag-tag-pill ${ticket.hasTicket ? '' : 'pending'}">
            <i class="fa-solid fa-tag"></i> ${escapeHtml(ticket.hasTicket ? ticket.bagTag : 'PENDING PICKUP')}
          </span>
          <span class="status-pill ${escapeHtml(tracedOrder.status)}">${escapeHtml(formatStatusLabel(tracedOrder.status))}</span>
        </div>
        <div style="font-size: 14px; font-weight: 700; color: #fff; margin-bottom: 4px;">
          Order ${escapeHtml(tracedOrder.order_number)} • ₹${parseFloat(tracedOrder.total_amount || 0).toFixed(0)}
        </div>
        <div class="qr-code-raw">${escapeHtml(ticket.hasTicket ? ticket.qrCode : 'Not generated yet — issued at rider pickup')}</div>
        <div class="qr-meta-line">
          Customer: <strong>${escapeHtml(customer)}</strong> ${phone ? `(${escapeHtml(phone)})` : ''} • Rider: <strong>${escapeHtml(tracedOrder.driver_name || 'Unassigned')}</strong>
        </div>
        <div class="qr-identity-actions">
          ${ticket.hasTicket ? `<button type="button" class="action-btn" onclick="copyQrText('${escapeJsAttr(ticket.qrCode)}', this)"><i class="fa-regular fa-copy"></i> Copy QR</button>` : ''}
          <button type="button" class="action-btn" style="background: var(--brand-blue); border-color: var(--brand-blue); color:#fff;" onclick="closeAllModals(); openOrderModal('${escapeJsAttr(tracedOrder.id)}')">
            <i class="fa-solid fa-pen-to-square"></i> Manage Order
          </button>
        </div>
      </div>
    </div>

    <div style="display:grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 12px;">
      <div style="background: rgba(255,255,255,0.02); border: 1px solid var(--border-color); border-radius: 8px; padding: 10px;">
        <div style="font-size:11px; text-transform:uppercase; color:var(--text-muted); font-weight:700; margin-bottom:6px;">Garments & Address</div>
        <div style="font-size:11.5px; color:var(--text-subtle); margin-bottom:6px;">${escapeHtml(address || 'Registered customer address')}</div>
        ${itemsHtml}
      </div>
      <div style="background: rgba(255,255,255,0.02); border: 1px solid var(--border-color); border-radius: 8px; padding: 10px;">
        <div style="font-size:11px; text-transform:uppercase; color:var(--text-muted); font-weight:700; margin-bottom:6px;">Bag Trace History</div>
        <div class="qr-timeline-list">${timelineHtml}</div>
      </div>
    </div>
  `;

  renderQrMatrix(document.getElementById('traceResultQrCanvas'), ticket.hasTicket ? ticket.qrCode : '', 84);
}

// ============================================================
// FRANCHISE MODEL & DRIVER ONBOARDING CONTROLLERS
// ============================================================

async function loadFranchises() {
  try {
    const res = await fetch(`${API_BASE}/admin/franchises`);
    if (res.ok) {
      allFranchises = await res.json();
    }
  } catch (err) {
    console.warn('Franchise load notice:', err);
  }
  renderFranchisesSection();
}

function renderFranchisesSection() {
  const tbody = document.getElementById('franchisesTableBody');
  if (!tbody) return;

  const list = Array.isArray(allFranchises) ? allFranchises : [];
  const activeCount = list.filter(f => f.status === 'ACTIVE').length;
  const totalOrders = list.reduce((acc, f) => acc + (f.orders_count || 0), 0);
  const grossRev = list.reduce((acc, f) => acc + parseFloat(f.gross_revenue || 0), 0);
  const royaltyRev = list.reduce((acc, f) => acc + parseFloat(f.royalty_earned || 0), 0);
  const payoutRev = Math.max(0, grossRev - royaltyRev);

  const elActive = document.getElementById('frKpiActive');
  const elTotalSub = document.getElementById('frKpiTotalSub');
  const elOrders = document.getElementById('frKpiOrders');
  const elRev = document.getElementById('frKpiRevenue');
  const elPayoutSub = document.getElementById('frKpiPayoutSub');
  const elRoyalty = document.getElementById('frKpiRoyalty');

  if (elActive) elActive.innerText = activeCount;
  if (elTotalSub) elTotalSub.innerText = `${list.length} total partner(s)`;
  if (elOrders) elOrders.innerText = totalOrders;
  if (elRev) elRev.innerText = `₹${Math.round(grossRev).toLocaleString()}`;
  if (elPayoutSub) elPayoutSub.innerText = `Partner payout: ₹${Math.round(payoutRev).toLocaleString()}`;
  if (elRoyalty) elRoyalty.innerText = `₹${Math.round(royaltyRev).toLocaleString()}`;

  const q = (document.getElementById('franchiseSearchInput')?.value || '').trim().toLowerCase();
  const filtered = list.filter(f => {
    if (activeFranchiseStatus !== 'ALL' && f.status !== activeFranchiseStatus) return false;
    if (!q) return true;
    const hay = `${f.name} ${f.franchise_code} ${f.owner_name} ${f.owner_phone} ${f.city} ${f.zone} ${f.pincode}`.toLowerCase();
    return hay.includes(q);
  });

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; padding: 36px; color: var(--text-muted);">No franchises match your filter. Click "Onboard New Franchise" to create one.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered.map(fr => {
    const tierBadge = fr.tier === 'COCO_HUB'
      ? '<span style="background:rgba(59,130,246,0.18);color:#60a5fa;padding:3px 8px;border-radius:6px;font-size:11px;font-weight:700;">COCO Hub</span>'
      : fr.tier === 'EXPRESS_OUTLET'
        ? '<span style="background:rgba(245,158,11,0.18);color:#fbbf24;padding:3px 8px;border-radius:6px;font-size:11px;font-weight:700;">Express Outlet</span>'
        : '<span style="background:rgba(16,185,129,0.18);color:#6ee7b7;padding:3px 8px;border-radius:6px;font-size:11px;font-weight:700;">Flagship Partner</span>';

    const stColor = fr.status === 'ACTIVE'
      ? 'background:rgba(16,185,129,0.16);color:#6ee7b7;'
      : fr.status === 'PENDING'
        ? 'background:rgba(245,158,11,0.16);color:#fbbf24;'
        : 'background:rgba(239,68,68,0.16);color:#fca5a5;';

    return `
      <tr>
        <td>
          <div style="font-weight:700;color:#fff;">${escapeHtml(fr.name)}</div>
          <div style="font-size:11px;color:var(--brand-cyan);font-weight:700;">${escapeHtml(fr.franchise_code)} • ${escapeHtml(fr.linked_hub_id || 'HUB-01')}</div>
        </td>
        <td>
          <div style="font-weight:600;color:#fff;">${escapeHtml(fr.owner_name)}</div>
          <div style="font-size:11px;color:var(--text-muted);">${escapeHtml(fr.owner_phone)}</div>
        </td>
        <td>
          <div style="font-weight:600;">${escapeHtml(fr.city)} • ${escapeHtml(fr.zone)}</div>
          <div style="font-size:11px;color:var(--text-muted);">Pincode: ${escapeHtml(fr.pincode || 'All')}</div>
        </td>
        <td>
          ${tierBadge}
          <div style="font-size:11px;color:var(--text-muted);margin-top:4px;">${fr.royalty_percent}% Royalty • ${(fr.monthly_capacity_pieces || 15000).toLocaleString()} pcs/mo</div>
        </td>
        <td>
          <div style="font-weight:700;color:#fff;">${fr.orders_count || 0} Orders (${fr.active_orders_count || 0} active)</div>
          <div style="font-size:11px;color:var(--brand-cyan);">${fr.drivers_count || 0} Assigned Rider(s)</div>
        </td>
        <td>
          <div style="font-weight:700;color:#fff;">₹${Math.round(fr.gross_revenue || 0).toLocaleString()}</div>
          <div style="font-size:11px;color:#fbbf24;">HQ Royalty: ₹${Math.round(fr.royalty_earned || 0).toLocaleString()}</div>
        </td>
        <td>
          <span style="padding:4px 10px;border-radius:999px;font-size:11px;font-weight:700;${stColor}">${escapeHtml(fr.status)}</span>
        </td>
        <td>
          <button type="button" class="action-btn" onclick="openFranchiseModal('${escapeJsAttr(fr.id)}')">
            <i class="fa-solid fa-pen-to-square"></i> Manage
          </button>
        </td>
      </tr>
    `;
  }).join('');
}

function openFranchiseModal(franchiseId = '') {
  const modal = document.getElementById('franchiseModal');
  if (!modal) return;
  const fr = franchiseId ? allFranchises.find(f => f.id === franchiseId) : null;
  currentEditingFranchise = fr || null;

  document.getElementById('frModalTitle').innerText = fr ? `Manage ${fr.franchise_code}` : 'Onboard New Franchise Partner';
  document.getElementById('frModalId').value = fr ? fr.id : '';
  document.getElementById('frModalName').value = fr ? fr.name : '';
  document.getElementById('frModalCode').value = fr ? fr.franchise_code : '';
  document.getElementById('frModalOwner').value = fr ? fr.owner_name : '';
  document.getElementById('frModalPhone').value = fr ? fr.owner_phone : '';
  document.getElementById('frModalEmail').value = fr ? (fr.owner_email || '') : '';
  document.getElementById('frModalCity').value = fr ? fr.city : '';
  document.getElementById('frModalZone').value = fr ? fr.zone : '';
  document.getElementById('frModalPincode').value = fr ? (fr.pincode || '') : '';
  document.getElementById('frModalTier').value = fr ? (fr.tier || 'FLAGSHIP_HUB') : 'FLAGSHIP_HUB';
  document.getElementById('frModalRoyalty').value = fr ? (fr.royalty_percent ?? 12) : 12;
  document.getElementById('frModalStatus').value = fr ? (fr.status || 'ACTIVE') : 'ACTIVE';
  document.getElementById('frModalSetupFee').value = fr ? (fr.setup_fee ?? 250000) : 250000;
  document.getElementById('frModalCapacity').value = fr ? (fr.monthly_capacity_pieces ?? 15000) : 15000;
  document.getElementById('frModalAddress').value = fr ? (fr.address || '') : '';
  document.getElementById('frModalNotes').value = fr ? (fr.notes || '') : '';

  modal.classList.add('active');
}

async function handleFranchiseSave(e) {
  e.preventDefault();
  const id = document.getElementById('frModalId').value;
  const payload = {
    franchise_code: document.getElementById('frModalCode').value.trim() || null,
    name: document.getElementById('frModalName').value.trim(),
    owner_name: document.getElementById('frModalOwner').value.trim(),
    owner_phone: document.getElementById('frModalPhone').value.trim(),
    owner_email: document.getElementById('frModalEmail').value.trim(),
    city: document.getElementById('frModalCity').value.trim(),
    zone: document.getElementById('frModalZone').value.trim(),
    pincode: document.getElementById('frModalPincode').value.trim(),
    tier: document.getElementById('frModalTier').value,
    royalty_percent: parseFloat(document.getElementById('frModalRoyalty').value) || 12,
    status: document.getElementById('frModalStatus').value,
    setup_fee: parseFloat(document.getElementById('frModalSetupFee').value) || 250000,
    monthly_capacity_pieces: parseInt(document.getElementById('frModalCapacity').value, 10) || 15000,
    address: document.getElementById('frModalAddress').value.trim(),
    notes: document.getElementById('frModalNotes').value.trim(),
  };

  try {
    const url = id ? `${API_BASE}/admin/franchises/${encodeURIComponent(id)}` : `${API_BASE}/admin/franchises`;
    const method = id ? 'PUT' : 'POST';
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const errText = await res.text();
      alert(`Unable to save franchise: ${errText}`);
      return;
    }
  } catch (err) {
    alert(`Network error saving franchise: ${err}`);
    return;
  }

  closeAllModals();
  await loadFranchises();
  await loadOverview();
}

function openDriverModal(driverId = '') {
  const modal = document.getElementById('driverModal');
  if (!modal) return;
  const drv = driverId ? allDrivers.find(d => d.id === driverId) : null;
  currentEditingDriver = drv || null;

  const frSel = document.getElementById('drvModalFranchise');
  if (frSel) {
    frSel.innerHTML = ['<option value="">Central / General Fleet</option>']
      .concat(allFranchises.map(f => `<option value="${escapeHtml(f.id)}">${escapeHtml(f.franchise_code)} — ${escapeHtml(f.name)}</option>`))
      .join('');
    frSel.value = drv?.franchise_id || '';
  }

  document.getElementById('driverModalTitle').innerText = drv ? `Edit Rider: ${drv.name}` : 'Register New Delivery Rider';
  document.getElementById('drvModalId').value = drv ? drv.id : '';
  document.getElementById('drvModalName').value = drv ? drv.name : '';
  document.getElementById('drvModalPhone').value = drv ? drv.phone : '';
  document.getElementById('drvModalVehicle').value = drv ? (drv.vehicle || 'Motorcycle') : '';
  document.getElementById('drvModalZone').value = drv ? (drv.zone || '') : '';
  document.getElementById('drvModalStatus').value = drv ? (drv.status || 'ONLINE') : 'ONLINE';

  modal.classList.add('active');
}

async function handleDriverSave(e) {
  e.preventDefault();
  const id = document.getElementById('drvModalId').value;
  const payload = {
    name: document.getElementById('drvModalName').value.trim(),
    phone: document.getElementById('drvModalPhone').value.trim(),
    vehicle: document.getElementById('drvModalVehicle').value.trim(),
    zone: document.getElementById('drvModalZone').value.trim() || 'Metro Operations',
    franchise_id: document.getElementById('drvModalFranchise').value || null,
    status: document.getElementById('drvModalStatus').value || 'ONLINE',
    is_active: true,
  };

  try {
    const url = id ? `${API_BASE}/admin/drivers/${encodeURIComponent(id)}` : `${API_BASE}/admin/drivers`;
    const method = id ? 'PUT' : 'POST';
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const errText = await res.text();
      alert(`Unable to save rider: ${errText}`);
      return;
    }
  } catch (err) {
    alert(`Network error saving rider: ${err}`);
    return;
  }

  closeAllModals();
  await loadDrivers();
  await loadFranchises();
  await loadOverview();
}
