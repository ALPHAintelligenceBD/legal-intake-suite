/**
 * Billable Hours Tracker - Background Service Worker
 * ===================================================
 * Handles 5-minute activity snapshots, API communication, and state management.
 * Chrome Extension Manifest V3 Service Worker
 *
 * UPDATED: Added Source Verification functionality
 * - source_link_generator handler for opening EUR-Lex tabs
 * - Parallel tab opening with text search
 * - VERIFY_COMPLETE notification back to frontend
 */

// =============================================================================
// CONFIGURATION
// =============================================================================

const CONFIG = {
  API_BASE_URL: 'http://localhost:8000',
  SNAPSHOT_INTERVAL_MINUTES: 1,
  SNAPSHOT_ALARM_NAME: 'billable-snapshot',
  MAX_TABS_TO_CAPTURE: 10,
  MAX_HEADINGS_PER_PAGE: 10,
  MAX_SNIPPET_LENGTH: 500,
  // Source verification config
  PAGE_LOAD_TIMEOUT: 30000, // 30 seconds
  DYNAMIC_CONTENT_DELAY: 2000, // 2 seconds after "complete" status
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
    // Include config so popup can display correct interval
    snapshotIntervalMinutes: CONFIG.SNAPSHOT_INTERVAL_MINUTES,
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
 * Uses credentials: 'include' to support cookie-based auth from website login
 */
async function apiRequest(endpoint, options = {}) {
  const state = await getState();

  const headers = {
    'Content-Type': 'application/json',
    ...options.headers,
  };

  // Add bearer token if we have one (extension login)
  if (state.authToken) {
    headers['Authorization'] = `Bearer ${state.authToken}`;
  }

  const response = await fetch(`${CONFIG.API_BASE_URL}${endpoint}`, {
    ...options,
    headers,
    credentials: 'include', // Always include cookies for website login support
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
    credentials: 'include', // Set cookies for website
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
    credentials: 'include',
  });
  const userData = await userResponse.json();

  // Fetch blocklist
  const blocklistResponse = await fetch(`${CONFIG.API_BASE_URL}/bhr/blocklist`, {
    headers: { 'Authorization': `Bearer ${data.access_token}` },
    credentials: 'include',
  });
  const blocklistData = await blocklistResponse.json();

  // Save state
  await setState({
    authToken: data.access_token,
    userEmail: userData.email,
    userId: userData.id,
    blocklist: blocklistData.domains || [],
  });

  // Refresh any open website tabs so they detect the new login
  await refreshWebsiteTabs();

  return { success: true, user: userData };
}

/**
 * Refresh any open LexAI website tabs to sync auth state
 * Called after extension login to update website UI
 */
async function refreshWebsiteTabs() {
  try {
    // Get ALL tabs and filter manually - more reliable than URL pattern matching
    const allTabs = await chrome.tabs.query({});

    // URLs to look for (development and production)
    const targetPatterns = [
      'localhost:3000',
      'localhost:3001',
      'privacce.com',
    ];

    const matchingTabs = allTabs.filter(tab => {
      if (!tab.url) return false;
      return targetPatterns.some(pattern => tab.url.includes(pattern));
    });

    console.log(`[BHT] Found ${matchingTabs.length} website tabs to refresh:`, matchingTabs.map(t => t.url));

    for (const tab of matchingTabs) {
      console.log('[BHT] Refreshing website tab:', tab.url);
      await chrome.tabs.reload(tab.id);
    }

    if (matchingTabs.length > 0) {
      console.log(`[BHT] Refreshed ${matchingTabs.length} website tab(s) after login`);
    } else {
      console.log('[BHT] No LexAI website tabs found to refresh');
    }
  } catch (error) {
    console.error('[BHT] Error refreshing website tabs:', error);
    // Non-critical error, don't throw
  }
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
  console.log('[BHT] Logout started...');
  const state = await getState();
  console.log('[BHT] Current state:', { hasToken: !!state.authToken, email: state.userEmail });

  // Call backend logout to clear cookies
  try {
    console.log('[BHT] Calling backend logout API...');
    const response = await fetch(`${CONFIG.API_BASE_URL}/auth/logout`, {
      method: 'POST',
      credentials: 'include', // IMPORTANT: Include cookies so backend can clear them
      headers: {
        'Content-Type': 'application/json',
        ...(state.authToken ? { 'Authorization': `Bearer ${state.authToken}` } : {}),
      },
    });
    console.log('[BHT] Logout API response:', response.status, response.statusText);

    if (response.ok) {
      const data = await response.json().catch(() => ({}));
      console.log('[BHT] Logout API success:', data);
    } else {
      console.warn('[BHT] Logout API returned non-OK:', response.status);
    }
  } catch (e) {
    console.error('[BHT] Logout API error:', e);
  }

  // Stop tracking
  console.log('[BHT] Stopping tracking...');
  await stopTracking();

  // Clear extension state
  console.log('[BHT] Clearing extension state...');
  await clearState();

  // Refresh website tabs so they also log out
  console.log('[BHT] Refreshing website tabs...');
  await refreshWebsiteTabs();

  console.log('[BHT] Logout complete!');
  return { success: true };
}

/**
 * Verify auth token with backend
 * This detects if user logged in via website (cookie-based auth)
 * Uses credentials: 'include' to send HTTP-only cookies set by website
 */
async function verifyAuth() {
  const state = await getState();

  // PRIORITY 1: If we have a stored token, verify it's still valid
  if (state.authToken) {
    try {
      const response = await fetch(`${CONFIG.API_BASE_URL}/auth/me`, {
        headers: { 'Authorization': `Bearer ${state.authToken}` },
        credentials: 'include', // Also send cookies for potential refresh
      });

      if (response.ok) {
        const userData = await response.json();
        return { valid: true, user: userData };
      } else {
        // Token is invalid, clear state
        await clearState();
        return { valid: false };
      }
    } catch (error) {
      console.error('[BHT] Auth verification failed:', error);
      return { valid: false };
    }
  }

  // PRIORITY 2: No stored token - try cookie-based auth (website login)
  // This works because browser sends cookies to same-origin requests
  try {
    console.log('[BHT] No stored token, checking for website cookie login...');
    const response = await fetch(`${CONFIG.API_BASE_URL}/auth/check`, {
      credentials: 'include', // This sends HTTP-only cookies if they exist!
    });

    if (response.ok) {
      const data = await response.json();
      if (data.authenticated) {
        console.log('[BHT] Detected website login! User:', data.email);

        // Get full user info and store token
        const meResponse = await fetch(`${CONFIG.API_BASE_URL}/auth/me`, {
          credentials: 'include',
        });

        if (meResponse.ok) {
          const userData = await meResponse.json();

          // We can't get the actual token from cookies, but we can work with cookie-auth
          // Store minimal state to indicate logged in via cookie
          await setState({
            userEmail: userData.email,
            userId: userData.id,
            // Note: authToken stays null - we rely on cookies
          });

          return { valid: true, user: userData, viaCookie: true };
        }
      }
    }
  } catch (error) {
    console.log('[BHT] Cookie auth check failed:', error);
  }

  return { valid: false };
}

/**
 * Fetch cases from API
 */
async function fetchCases() {
  return apiRequest('/bhr/extension/cases');
}

/**
 * Fetch blocklist from API
 */
async function fetchBlocklist() {
  const data = await apiRequest('/bhr/blocklist');
  await setState({ blocklist: data.domains || [] });
  return data.domains || [];
}

/**
 * Add domain to blocklist
 */
async function addToBlocklist(domain) {
  await apiRequest('/bhr/blocklist/add', {
    method: 'POST',
    body: JSON.stringify({ domain }),
  });
  return fetchBlocklist();
}

/**
 * Remove domain from blocklist
 */
async function removeFromBlocklist(domain) {
  await apiRequest('/bhr/blocklist/remove', {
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
  console.log('[BHT] captureSnapshot called');

  const state = await getState();
  console.log('[BHT] Current state:', {
    isTracking: state.isTracking,
    authToken: state.authToken ? 'present' : 'null',
    userId: state.userId,
    userEmail: state.userEmail,
    selectedCaseId: state.selectedCaseId,
  });

  // Check for authentication: either via stored token (extension login) or userId (cookie login)
  const isAuthenticated = state.authToken || state.userId;

  if (!state.isTracking) {
    console.log('[BHT] Skipping snapshot: tracking is OFF');
    return { skipped: true, reason: 'not tracking' };
  }

  if (!isAuthenticated) {
    console.log('[BHT] Skipping snapshot: not authenticated (no token or userId)');
    return { skipped: true, reason: 'not authenticated' };
  }

  console.log('[BHT] Auth check passed, proceeding with snapshot...');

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
    const result = await apiRequest('/bhr/activity', {
      method: 'POST',
      body: JSON.stringify(snapshot),
    });

    console.log(`[BHT] Snapshot captured: ${openTabs.length} tabs, record ID: ${result.db_record_id}`);

    // Notify popup of successful snapshot
    chrome.runtime.sendMessage({
      type: 'SNAPSHOT_CAPTURED',
      data: { tabCount: openTabs.length, recordId: result.db_record_id }
    }).catch(() => { });

    return result;

  } catch (error) {
    console.error('[BHT] Snapshot capture failed:', error);

    // Notify popup of error
    chrome.runtime.sendMessage({
      type: 'SNAPSHOT_ERROR',
      error: error.message
    }).catch(() => { });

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
// SOURCE VERIFICATION - Tab Management
// =============================================================================

/**
 * Wait for a tab to finish loading with timeout
 * @param {number} tabId - Chrome tab ID
 * @param {number} timeout - Timeout in milliseconds
 * @returns {Promise<void>}
 */
function waitForTabLoad(tabId, timeout) {
  return new Promise((resolve, reject) => {
    const timeoutId = setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(listener);
      console.warn(`[RAG Verify] Tab ${tabId} load timeout after ${timeout}ms`);
      // Resolve anyway - tab might still be usable
      resolve();
    }, timeout);

    function listener(id, info) {
      if (id === tabId && info.status === 'complete') {
        clearTimeout(timeoutId);
        chrome.tabs.onUpdated.removeListener(listener);
        console.log(`[RAG Verify] Tab ${tabId} loaded`);
        resolve();
      }
    }

    chrome.tabs.onUpdated.addListener(listener);

    // Also check if tab is already complete
    chrome.tabs.get(tabId).then(tab => {
      if (tab.status === 'complete') {
        clearTimeout(timeoutId);
        chrome.tabs.onUpdated.removeListener(listener);
        console.log(`[RAG Verify] Tab ${tabId} already complete`);
        resolve();
      }
    }).catch(() => {
      // Tab might not exist, timeout will handle it
    });
  });
}

/**
 * Inject content script into a tab if needed
 * @param {number} tabId - Chrome tab ID
 */
async function ensureContentScriptInjected(tabId) {
  try {
    // Try to ping the content script
    await chrome.tabs.sendMessage(tabId, { type: 'PING' });
    console.log(`[RAG Verify] Content script already present in tab ${tabId}`);
  } catch (error) {
    // Content script not present, inject it
    console.log(`[RAG Verify] Injecting content script into tab ${tabId}`);
    try {
      await chrome.scripting.executeScript({
        target: { tabId: tabId },
        files: ['content.js']
      });
      console.log(`[RAG Verify] Content script injected into tab ${tabId}`);
    } catch (injectError) {
      console.error(`[RAG Verify] Failed to inject content script:`, injectError);
      throw injectError;
    }
  }
}

/**
 * Open EUR-Lex tabs in parallel and trigger text search
 * @param {Array} verifications - Array of {url, celexId, chunkText}
 * @param {Object} sender - Message sender info
 * @returns {Promise<Object>} Results from all tabs
 */
async function handleSourceLinkGenerator(verifications, sender) {
  console.log(`[RAG Verify] Opening ${verifications.length} EUR-Lex tab(s)...`);

  const results = [];

  // Process each verification in parallel
  const tabPromises = verifications.map(async (v, index) => {
    try {
      console.log(`[RAG Verify] [${index + 1}/${verifications.length}] Opening: ${v.url}`);

      // Create tab (opens in background to not disrupt user)
      const tab = await chrome.tabs.create({
        url: v.url,
        active: index === 0 // Only first tab is active
      });

      console.log(`[RAG Verify] [${index + 1}] Tab created: ${tab.id}`);

      // Wait for page load with timeout
      await waitForTabLoad(tab.id, CONFIG.PAGE_LOAD_TIMEOUT);

      // Extra delay for dynamic content (EUR-Lex uses JavaScript)
      console.log(`[RAG Verify] [${index + 1}] Waiting ${CONFIG.DYNAMIC_CONTENT_DELAY}ms for dynamic content...`);
      await new Promise(r => setTimeout(r, CONFIG.DYNAMIC_CONTENT_DELAY));

      // Ensure content script is injected
      await ensureContentScriptInjected(tab.id);

      // Small delay after injection
      await new Promise(r => setTimeout(r, 500));

      // Send search message to content script
      console.log(`[RAG Verify] [${index + 1}] Sending SEARCH_TEXT to tab ${tab.id}`);
      const searchResult = await chrome.tabs.sendMessage(tab.id, {
        type: 'SEARCH_TEXT',
        chunkText: v.chunkText
      });

      console.log(`[RAG Verify] [${index + 1}] Search result:`, searchResult);

      return {
        celexId: v.celexId,
        tabId: tab.id,
        url: v.url,
        success: true,
        found: searchResult?.found || false
      };

    } catch (error) {
      console.error(`[RAG Verify] [${index + 1}] Error for ${v.celexId}:`, error);

      return {
        celexId: v.celexId,
        success: false,
        error: error.message
      };
    }
  });

  // Wait for all tabs to complete
  const allResults = await Promise.all(tabPromises);

  console.log('[RAG Verify] All tabs processed:', allResults);

  // Notify frontend that verification is complete (re-enable button)
  if (sender?.tab?.id) {
    try {
      await chrome.tabs.sendMessage(sender.tab.id, {
        type: 'VERIFY_COMPLETE',
        results: allResults
      });
      console.log('[RAG Verify] Sent VERIFY_COMPLETE to frontend tab');
    } catch (e) {
      console.log('[RAG Verify] Could not notify frontend (tab may have closed):', e.message);
    }
  }

  return { success: true, results: allResults };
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

        case 'VERIFY_AUTH':
          // Verify auth with backend - detects website logins
          return await verifyAuth();

        case 'WEBSITE_LOGOUT':
          // Website logged out - sync extension state
          console.log('[BHT] Website logout detected, syncing extension state...');
          await stopTracking();
          await clearState();
          return { success: true, synced: true };

        // ===========================================
        // SOURCE VERIFICATION HANDLER
        // ===========================================
        case 'source_link_generator':
          console.log('[RAG Verify] Received source_link_generator message');
          return await handleSourceLinkGenerator(message.verifications, sender);

        default:
          console.log('[BHT] Unknown message type:', message.type);
          throw new Error(`Unknown message type: ${message.type}`);
      }
    } catch (error) {
      console.error('[BHT] Message handler error:', error);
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

console.log('[BHT] Background service worker loaded with Source Verification support');
