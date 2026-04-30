/**
 * Billable Hours Tracker - Popup Script
 * ======================================
 * Handles popup UI interactions and communicates with background service worker.
 */

// =============================================================================
// DOM ELEMENTS
// =============================================================================

const elements = {
  // Views
  loginView: document.getElementById('loginView'),
  registerView: document.getElementById('registerView'),
  trackingView: document.getElementById('trackingView'),
  loadingOverlay: document.getElementById('loadingOverlay'),

  // Login form
  loginForm: document.getElementById('loginForm'),
  loginEmail: document.getElementById('loginEmail'),
  loginPassword: document.getElementById('loginPassword'),
  loginError: document.getElementById('loginError'),
  showRegister: document.getElementById('showRegister'),

  // Register form
  registerForm: document.getElementById('registerForm'),
  regEmail: document.getElementById('regEmail'),
  regPassword: document.getElementById('regPassword'),
  regName: document.getElementById('regName'),
  regFirm: document.getElementById('regFirm'),
  registerError: document.getElementById('registerError'),
  showLogin: document.getElementById('showLogin'),

  // Tracking view
  userEmail: document.getElementById('userEmail'),
  logoutBtn: document.getElementById('logoutBtn'),
  trackingToggle: document.getElementById('trackingToggle'),
  statusIndicator: document.getElementById('statusIndicator'),
  statusText: document.getElementById('statusText'),
  caseSelect: document.getElementById('caseSelect'),
  refreshCases: document.getElementById('refreshCases'),
  lastSnapshot: document.getElementById('lastSnapshot'),
  nextSnapshot: document.getElementById('nextSnapshot'),
  tabsTracked: document.getElementById('tabsTracked'),
  manualSnapshot: document.getElementById('manualSnapshot'),
  infoBox: document.getElementById('infoBox'),

  // Settings
  settingsBtn: document.getElementById('settingsBtn'),

  // Website login check button
  checkWebsiteLogin: document.getElementById('checkWebsiteLogin'),
};

// =============================================================================
// STATE
// =============================================================================

let currentState = {
  authToken: null,
  userEmail: null,
  isTracking: false,
  selectedCaseId: null,
  lastSnapshotTime: null,
  lastTabCount: null,
  snapshotIntervalMinutes: null, // Loaded from background.js CONFIG
};

// =============================================================================
// UTILITY FUNCTIONS
// =============================================================================

function showLoading() {
  elements.loadingOverlay.classList.remove('hidden');
}

function hideLoading() {
  elements.loadingOverlay.classList.add('hidden');
}

function showView(viewName) {
  elements.loginView.classList.add('hidden');
  elements.registerView.classList.add('hidden');
  elements.trackingView.classList.add('hidden');

  switch (viewName) {
    case 'login':
      elements.loginView.classList.remove('hidden');
      break;
    case 'register':
      elements.registerView.classList.remove('hidden');
      break;
    case 'tracking':
      elements.trackingView.classList.remove('hidden');
      break;
  }
}

function showError(element, message) {
  element.textContent = message;
  element.classList.remove('hidden');
}

function hideError(element) {
  element.classList.add('hidden');
}

function formatTime(date) {
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function sendMessage(message) {
  return new Promise((resolve, reject) => {
    chrome.runtime.sendMessage(message, (response) => {
      if (chrome.runtime.lastError) {
        reject(new Error(chrome.runtime.lastError.message));
      } else if (response && response.error) {
        reject(new Error(response.error));
      } else {
        resolve(response);
      }
    });
  });
}

// =============================================================================
// AUTHENTICATION
// =============================================================================

async function handleLogin(event) {
  event.preventDefault();
  hideError(elements.loginError);
  showLoading();

  try {
    const email = elements.loginEmail.value.trim();
    const password = elements.loginPassword.value;

    const result = await sendMessage({
      type: 'LOGIN',
      email,
      password,
    });

    if (result.success) {
      await loadState();
      await loadCases();
      showView('tracking');
    }
  } catch (error) {
    showError(elements.loginError, error.message);
  } finally {
    hideLoading();
  }
}

async function handleRegister(event) {
  event.preventDefault();
  hideError(elements.registerError);
  showLoading();

  try {
    const email = elements.regEmail.value.trim();
    const password = elements.regPassword.value;
    const fullName = elements.regName.value.trim() || null;
    const firmName = elements.regFirm.value.trim() || null;

    const result = await sendMessage({
      type: 'REGISTER',
      email,
      password,
      fullName,
      firmName,
    });

    if (result.success) {
      await loadState();
      await loadCases();
      showView('tracking');
    }
  } catch (error) {
    showError(elements.registerError, error.message);
  } finally {
    hideLoading();
  }
}

async function handleLogout() {
  showLoading();
  try {
    await sendMessage({ type: 'LOGOUT' });
    currentState = {
      authToken: null,
      userEmail: null,
      isTracking: false,
      selectedCaseId: null,
    };
    showView('login');
  } catch (error) {
    console.error('Logout error:', error);
  } finally {
    hideLoading();
  }
}

// =============================================================================
// TRACKING
// =============================================================================

async function handleTrackingToggle() {
  const isEnabled = elements.trackingToggle.checked;
  showLoading();

  try {
    if (isEnabled) {
      await sendMessage({ type: 'START_TRACKING' });
    } else {
      await sendMessage({ type: 'STOP_TRACKING' });
    }
    await loadState();
    updateTrackingUI();
  } catch (error) {
    console.error('Tracking toggle error:', error);
    // Revert toggle
    elements.trackingToggle.checked = !isEnabled;
  } finally {
    hideLoading();
  }
}

async function handleCaseChange() {
  const caseId = elements.caseSelect.value;

  try {
    await sendMessage({ type: 'SET_CASE', caseId: caseId || null });
    currentState.selectedCaseId = caseId || null;
  } catch (error) {
    console.error('Case selection error:', error);
  }
}

async function handleManualSnapshot() {
  showLoading();
  elements.manualSnapshot.disabled = true;

  try {
    const result = await sendMessage({ type: 'CAPTURE_SNAPSHOT' });
    currentState.lastSnapshotTime = new Date();
    updateSnapshotInfo();

    // Flash success
    elements.infoBox.classList.add('success-flash');
    setTimeout(() => {
      elements.infoBox.classList.remove('success-flash');
    }, 500);
  } catch (error) {
    console.error('Manual snapshot error:', error);
    alert('Failed to capture snapshot: ' + error.message);
  } finally {
    hideLoading();
    elements.manualSnapshot.disabled = false;
  }
}

// =============================================================================
// CASES
// =============================================================================

async function loadCases() {
  try {
    const cases = await sendMessage({ type: 'FETCH_CASES' });

    // Clear existing options (except first)
    while (elements.caseSelect.options.length > 1) {
      elements.caseSelect.remove(1);
    }

    // Add case options
    for (const c of cases) {
      const option = document.createElement('option');
      option.value = c.case_id;
      option.textContent = `${c.case_id} - ${c.client_name}`;
      elements.caseSelect.appendChild(option);
    }

    // Restore selected case
    if (currentState.selectedCaseId) {
      elements.caseSelect.value = currentState.selectedCaseId;
    }
  } catch (error) {
    console.error('Failed to load cases:', error);
  }
}

// =============================================================================
// UI UPDATES
// =============================================================================

function updateTrackingUI() {
  const isTracking = currentState.isTracking;

  elements.trackingToggle.checked = isTracking;
  elements.statusText.textContent = isTracking ? 'Tracking ON' : 'Tracking OFF';

  if (isTracking) {
    elements.statusIndicator.classList.add('active');
  } else {
    elements.statusIndicator.classList.remove('active');
  }

  updateSnapshotInfo();
}

function updateSnapshotInfo() {
  if (currentState.lastSnapshotTime) {
    elements.lastSnapshot.textContent = formatTime(currentState.lastSnapshotTime);
  } else {
    elements.lastSnapshot.textContent = '--';
  }

  if (currentState.isTracking) {
    const nextTime = new Date();
    // Use interval from background.js config
    nextTime.setMinutes(nextTime.getMinutes() + currentState.snapshotIntervalMinutes);
    elements.nextSnapshot.textContent = formatTime(nextTime);
  } else {
    elements.nextSnapshot.textContent = '--';
  }

  if (currentState.lastTabCount !== null) {
    elements.tabsTracked.textContent = currentState.lastTabCount;
  } else {
    elements.tabsTracked.textContent = '--';
  }
}

// =============================================================================
// STATE MANAGEMENT
// =============================================================================

async function loadState() {
  try {
    const state = await sendMessage({ type: 'GET_STATE' });
    currentState = {
      ...currentState,
      authToken: state.authToken,
      userEmail: state.userEmail,
      isTracking: state.isTracking,
      selectedCaseId: state.selectedCaseId,
      snapshotIntervalMinutes: state.snapshotIntervalMinutes,
    };

    if (currentState.userEmail) {
      elements.userEmail.textContent = currentState.userEmail;
    }

    return state;
  } catch (error) {
    console.error('Failed to load state:', error);
    return null;
  }
}

// =============================================================================
// MESSAGE LISTENER
// =============================================================================

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  switch (message.type) {
    case 'AUTH_EXPIRED':
      showView('login');
      showError(elements.loginError, 'Session expired. Please log in again.');
      break;

    case 'SNAPSHOT_CAPTURED':
      currentState.lastSnapshotTime = new Date();
      currentState.lastTabCount = message.data.tabCount;
      updateSnapshotInfo();
      break;

    case 'SNAPSHOT_ERROR':
      console.error('Snapshot error:', message.error);
      break;
  }
});

// =============================================================================
// EVENT LISTENERS
// =============================================================================

// Login/Register view toggle
elements.showRegister.addEventListener('click', (e) => {
  e.preventDefault();
  hideError(elements.loginError);
  showView('register');
});

elements.showLogin.addEventListener('click', (e) => {
  e.preventDefault();
  hideError(elements.registerError);
  showView('login');
});

// Forms
elements.loginForm.addEventListener('submit', handleLogin);
elements.registerForm.addEventListener('submit', handleRegister);

// Tracking controls
elements.logoutBtn.addEventListener('click', handleLogout);
elements.trackingToggle.addEventListener('change', handleTrackingToggle);
elements.caseSelect.addEventListener('change', handleCaseChange);
elements.refreshCases.addEventListener('click', async () => {
  showLoading();
  await loadCases();
  hideLoading();
});
elements.manualSnapshot.addEventListener('click', handleManualSnapshot);

// Settings button
elements.settingsBtn.addEventListener('click', () => {
  chrome.runtime.openOptionsPage();
});

// Check website login button - detects if user logged in on website
elements.checkWebsiteLogin.addEventListener('click', async () => {
  showLoading();
  hideError(elements.loginError);

  try {
    const verifyResult = await sendMessage({ type: 'VERIFY_AUTH' });

    if (verifyResult && verifyResult.valid) {
      // User is logged in via website!
      console.log('Website login detected:', verifyResult.user);
      await loadState();
      await loadCases();
      updateTrackingUI();
      showView('tracking');
    } else {
      showError(elements.loginError, 'No website login detected. Please sign in.');
    }
  } catch (error) {
    showError(elements.loginError, 'Could not check website login: ' + error.message);
  } finally {
    hideLoading();
  }
});

// =============================================================================
// INITIALIZATION
// =============================================================================

async function initialize() {
  showLoading();

  try {
    // Always verify auth with backend on popup open
    // This handles both stored token auth AND cookie-based website login
    const verifyResult = await sendMessage({ type: 'VERIFY_AUTH' });

    if (verifyResult && verifyResult.valid) {
      // User is authenticated (either via stored token or website cookie)
      console.log('✅ Auth valid:', verifyResult.viaCookie ? 'via website cookie' : 'via stored token');

      // Load state to get user info
      await loadState();
      await loadCases();
      updateTrackingUI();
      showView('tracking');
    } else {
      // Not authenticated
      console.log('❌ Not authenticated');
      showView('login');
    }
  } catch (error) {
    console.error('Initialization error:', error);
    showView('login');
  } finally {
    hideLoading();
  }
}

// Start initialization
document.addEventListener('DOMContentLoaded', initialize);
