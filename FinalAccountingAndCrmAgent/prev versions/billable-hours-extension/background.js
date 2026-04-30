/**
 * Billable Hours Tracker - Background Service Worker
 * ===================================================
 * Handles 5-minute activity snapshots, API communication, and state management.
 * Chrome Extension Manifest V3 Service Worker
 */

// =============================================================================
// CONFIGURATION
// =============================================================================

const CONFIG = {
  API_BASE_URL: 'http://localhost:8000',
  SNAPSHOT_INTERVAL_MINUTES: 5,
  SNAPSHOT_ALARM_NAME: 'billable-snapshot',
  MAX_TABS_TO_CAPTURE: 10,
  MAX_HEADINGS_PER_PAGE: 10,
  MAX_SNIPPET_LENGTH: 500,
};

// =============================================================================
// STATE MANAGEMENT
// =============================================================================

/**
 * Get current state from chrome.storage.local
 */
async function getState() {
  const result = await chrome.storage.local.get([
    'authToken',
    'userEmail',
    'userId',
    'isTracking',
    'selectedCaseId',
    'blocklist',
  ]);
  return {
    authToken: result.authToken || null,
    userEmail: result.userEmail || null,
    userId: result.userId || null,
    isTracking: result.isTracking || false,
    selectedCaseId: result.selectedCaseId || null,
    blocklist: result.blocklist || [],
  };
}

/**
 * Update state in chrome.storage.local
 */
async function setState(updates) {
  await chrome.storage.local.set(updates);
}

/**
 * Clear all state (logout)
 */
async function clearState() {
  await chrome.storage.local.clear();
}

// =============================================================================
// API COMMUNICATION
// =============================================================================

/**
 * Make an authenticated API request
 */
async function apiRequest(endpoint, options = {}) {
  const state = await getState();

  const headers = {
    'Content-Type': 'application/json',
    ...options.headers,
  };

  if (state.authToken) {
    headers['Authorization'] = `Bearer ${state.authToken}`;
  }

  const response = await fetch(`${CONFIG.API_BASE_URL}${endpoint}`, {
    ...options,
    headers,
  });

  if (response.status === 401) {
    // Token expired or invalid - clear state and notify popup
    await clearState();
    chrome.runtime.sendMessage({ type: 'AUTH_EXPIRED' });
    throw new Error('Authentication expired. Please log in again.');
  }

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(errorData.detail || `API error: ${response.status}`);
  }

  return response.json();
}

/**
 * Login with email and password
 */
async function login(email, password) {
  const response = await fetch(`${CONFIG.API_BASE_URL}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(errorData.detail || 'Login failed');
  }

  const data = await response.json();

  // Fetch user info
  const userResponse = await fetch(`${CONFIG.API_BASE_URL}/auth/me`, {
    headers: { 'Authorization': `Bearer ${data.access_token}` },
  });
  const userData = await userResponse.json();

  // Fetch blocklist
  const blocklistResponse = await fetch(`${CONFIG.API_BASE_URL}/api/user/blocklist`, {
    headers: { 'Authorization': `Bearer ${data.access_token}` },
  });
  const blocklistData = await blocklistResponse.json();

  // Save state
  await setState({
    authToken: data.access_token,
    userEmail: userData.email,
    userId: userData.id,
    blocklist: blocklistData.domains || [],
  });

  return { success: true, user: userData };
}

/**
 * Register a new user
 */
async function register(email, password, fullName, firmName) {
  const response = await fetch(`${CONFIG.API_BASE_URL}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email,
      password,
      full_name: fullName || null,
      firm_name: firmName || null,
    }),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(errorData.detail || 'Registration failed');
  }

  const data = await response.json();

  // Automatically log in after registration
  return login(email, password);
}

/**
 * Logout
 */
async function logout() {
  const state = await getState();

  if (state.authToken) {
    try {
      await apiRequest('/auth/logout', { method: 'POST' });
    } catch (e) {
      // Ignore errors during logout
    }
  }

  // Stop tracking
  await stopTracking();

  // Clear state
  await clearState();

  return { success: true };
}

/**
 * Fetch cases from API
 */
async function fetchCases() {
  return apiRequest('/api/extension/cases');
}

/**
 * Fetch blocklist from API
 */
async function fetchBlocklist() {
  const data = await apiRequest('/api/user/blocklist');
  await setState({ blocklist: data.domains || [] });
  return data.domains || [];
}

/**
 * Add domain to blocklist
 */
async function addToBlocklist(domain) {
  await apiRequest('/api/user/blocklist/add', {
    method: 'POST',
    body: JSON.stringify({ domain }),
  });
  return fetchBlocklist();
}

/**
 * Remove domain from blocklist
 */
async function removeFromBlocklist(domain) {
  await apiRequest('/api/user/blocklist/remove', {
    method: 'POST',
    body: JSON.stringify({ domain }),
  });
  return fetchBlocklist();
}

// =============================================================================
// TRACKING MANAGEMENT
// =============================================================================

/**
 * Start tracking activity
 */
async function startTracking() {
  // Create alarm for snapshots
  await chrome.alarms.create(CONFIG.SNAPSHOT_ALARM_NAME, {
    periodInMinutes: CONFIG.SNAPSHOT_INTERVAL_MINUTES,
  });

  await setState({ isTracking: true });

  // Take immediate snapshot
  await captureSnapshot();

  console.log('[BHT] Tracking started');
  return { success: true };
}

/**
 * Stop tracking activity
 */
async function stopTracking() {
  await chrome.alarms.clear(CONFIG.SNAPSHOT_ALARM_NAME);
  await setState({ isTracking: false });
  console.log('[BHT] Tracking stopped');
  return { success: true };
}

/**
 * Set the active case for tracking
 */
async function setActiveCase(caseId) {
  await setState({ selectedCaseId: caseId });
  return { success: true, caseId };
}

// =============================================================================
// SNAPSHOT CAPTURE
// =============================================================================

/**
 * Extract domain from URL
 */
function extractDomain(url) {
  try {
    const urlObj = new URL(url);
    return urlObj.hostname.replace('www.', '');
  } catch {
    return null;
  }
}

/**
 * Check if a URL is in the blocklist
 */
async function isBlockedUrl(url) {
  const state = await getState();
  const domain = extractDomain(url);

  if (!domain) return false;

  return state.blocklist.some(blocked =>
    domain === blocked || domain.endsWith(`.${blocked}`)
  );
}

/**
 * Get DOM data from a tab using content script
 */
async function getTabDomData(tabId) {
  try {
    const response = await chrome.tabs.sendMessage(tabId, { type: 'GET_DOM_DATA' });
    return response || {};
  } catch (error) {
    // Content script not available (e.g., chrome:// pages)
    return {};
  }
}

/**
 * Capture a snapshot of all open tabs
 */
async function captureSnapshot() {
  const state = await getState();

  if (!state.isTracking || !state.authToken) {
    console.log('[BHT] Skipping snapshot: not tracking or not authenticated');
    return;
  }

  try {
    // Get all tabs
    const allTabs = await chrome.tabs.query({});

    // Filter out incognito, chrome://, and blocked tabs
    const validTabs = [];

    for (const tab of allTabs) {
      // Skip incognito
      if (tab.incognito) continue;

      // Skip chrome:// and extension pages
      if (!tab.url || tab.url.startsWith('chrome://') || tab.url.startsWith('chrome-extension://')) {
        continue;
      }

      // Skip blocked domains
      if (await isBlockedUrl(tab.url)) {
        continue;
      }

      validTabs.push(tab);
    }

    // Limit to top 10 tabs (sorted by last accessed if available, otherwise by index)
    const tabsToCapture = validTabs.slice(0, CONFIG.MAX_TABS_TO_CAPTURE);

    // Gather tab data
    const openTabs = [];

    for (const tab of tabsToCapture) {
      const tabData = {
        url: tab.url,
        title: tab.title || '',
        main_headings: [],
        meta_description: null,
        snippet: null,
      };

      // Try to get DOM data from content script
      try {
        const domData = await getTabDomData(tab.id);

        if (domData.headings) {
          tabData.main_headings = domData.headings.slice(0, CONFIG.MAX_HEADINGS_PER_PAGE);
        }
        if (domData.metaDescription) {
          tabData.meta_description = domData.metaDescription;
        }
        if (domData.snippet) {
          tabData.snippet = domData.snippet.substring(0, CONFIG.MAX_SNIPPET_LENGTH);
        }
      } catch (error) {
        // Content script not available, use basic tab info
      }

      openTabs.push(tabData);
    }

    // Build snapshot payload
    const snapshot = {
      timestamp: new Date().toISOString(),
      case_id: state.selectedCaseId || 'UNASSIGNED',
      snapshot_interval_seconds: CONFIG.SNAPSHOT_INTERVAL_MINUTES * 60,
      open_tabs: openTabs,
    };

    // Send to API
    const result = await apiRequest('/api/extension/activity', {
      method: 'POST',
      body: JSON.stringify(snapshot),
    });

    console.log(`[BHT] Snapshot captured: ${openTabs.length} tabs, record ID: ${result.db_record_id}`);

    // Notify popup of successful snapshot
    chrome.runtime.sendMessage({
      type: 'SNAPSHOT_CAPTURED',
      data: { tabCount: openTabs.length, recordId: result.db_record_id }
    }).catch(() => {});

    return result;

  } catch (error) {
    console.error('[BHT] Snapshot capture failed:', error);

    // Notify popup of error
    chrome.runtime.sendMessage({
      type: 'SNAPSHOT_ERROR',
      error: error.message
    }).catch(() => {});

    throw error;
  }
}

// =============================================================================
// PERSONAL SITE DETECTION
// =============================================================================

/**
 * Check if current tab is a personal/blocked site and notify user
 */
async function checkCurrentTabForBlockedSite(tabId, url) {
  const state = await getState();

  // Only check if tracking is active
  if (!state.isTracking) return;

  const isBlocked = await isBlockedUrl(url);

  if (isBlocked) {
    // Show a brief notification badge
    chrome.action.setBadgeText({ text: '!' });
    chrome.action.setBadgeBackgroundColor({ color: '#FF9800' });

    // Clear badge after 3 seconds
    setTimeout(() => {
      chrome.action.setBadgeText({ text: '' });
    }, 3000);
  }
}

// =============================================================================
// EVENT LISTENERS
// =============================================================================

// Handle alarm for snapshots
chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name === CONFIG.SNAPSHOT_ALARM_NAME) {
    await captureSnapshot();
  }
});

// Handle tab updates to detect personal sites
chrome.tabs.onActivated.addListener(async (activeInfo) => {
  try {
    const tab = await chrome.tabs.get(activeInfo.tabId);
    if (tab.url) {
      await checkCurrentTabForBlockedSite(activeInfo.tabId, tab.url);
    }
  } catch (error) {
    // Tab may have been closed
  }
});

chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  if (changeInfo.status === 'complete' && tab.url) {
    await checkCurrentTabForBlockedSite(tabId, tab.url);
  }
});

// Handle messages from popup and content scripts
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const handleMessage = async () => {
    try {
      switch (message.type) {
        case 'LOGIN':
          return await login(message.email, message.password);

        case 'REGISTER':
          return await register(message.email, message.password, message.fullName, message.firmName);

        case 'LOGOUT':
          return await logout();

        case 'GET_STATE':
          return await getState();

        case 'START_TRACKING':
          return await startTracking();

        case 'STOP_TRACKING':
          return await stopTracking();

        case 'SET_CASE':
          return await setActiveCase(message.caseId);

        case 'FETCH_CASES':
          return await fetchCases();

        case 'FETCH_BLOCKLIST':
          return await fetchBlocklist();

        case 'ADD_TO_BLOCKLIST':
          return await addToBlocklist(message.domain);

        case 'REMOVE_FROM_BLOCKLIST':
          return await removeFromBlocklist(message.domain);

        case 'CAPTURE_SNAPSHOT':
          return await captureSnapshot();

        default:
          throw new Error(`Unknown message type: ${message.type}`);
      }
    } catch (error) {
      return { error: error.message };
    }
  };

  handleMessage().then(sendResponse);
  return true; // Keep message channel open for async response
});

// Initialize on install
chrome.runtime.onInstalled.addListener(async (details) => {
  if (details.reason === 'install') {
    console.log('[BHT] Extension installed');
    // Open options page for initial setup
    // chrome.runtime.openOptionsPage();
  } else if (details.reason === 'update') {
    console.log('[BHT] Extension updated');
  }
});

// Restore tracking state on service worker startup
(async () => {
  const state = await getState();
  if (state.isTracking && state.authToken) {
    // Recreate alarm if tracking was active
    await chrome.alarms.create(CONFIG.SNAPSHOT_ALARM_NAME, {
      periodInMinutes: CONFIG.SNAPSHOT_INTERVAL_MINUTES,
    });
    console.log('[BHT] Restored tracking state');
  }
})();

console.log('[BHT] Background service worker loaded');
