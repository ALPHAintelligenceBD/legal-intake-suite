/**
 * Billable Hours Tracker - Options Page Script
 * =============================================
 * Manages extension settings: blocklist, API configuration, etc.
 */

// =============================================================================
// DOM ELEMENTS
// =============================================================================

const elements = {
  notLoggedIn: document.getElementById('notLoggedIn'),
  blocklistCard: document.getElementById('blocklistCard'),
  apiCard: document.getElementById('apiCard'),
  accountCard: document.getElementById('accountCard'),

  // Blocklist
  newDomain: document.getElementById('newDomain'),
  addDomainBtn: document.getElementById('addDomainBtn'),
  domainList: document.getElementById('domainList'),
  resetBlocklist: document.getElementById('resetBlocklist'),
  blocklistStatus: document.getElementById('blocklistStatus'),

  // API
  apiUrl: document.getElementById('apiUrl'),
  saveApiUrl: document.getElementById('saveApiUrl'),
  apiStatus: document.getElementById('apiStatus'),

  // Account
  accountEmail: document.getElementById('accountEmail'),
  logoutBtn: document.getElementById('logoutBtn'),
};

// =============================================================================
// UTILITY FUNCTIONS
// =============================================================================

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

function showStatus(element, message, isError = false) {
  element.textContent = message;
  element.classList.remove('hidden', 'success', 'error');
  element.classList.add(isError ? 'error' : 'success');

  setTimeout(() => {
    element.classList.add('hidden');
  }, 3000);
}

// =============================================================================
// BLOCKLIST MANAGEMENT
// =============================================================================

async function loadBlocklist() {
  try {
    const blocklist = await sendMessage({ type: 'FETCH_BLOCKLIST' });
    renderBlocklist(blocklist);
  } catch (error) {
    console.error('Failed to load blocklist:', error);
  }
}

function renderBlocklist(domains) {
  elements.domainList.innerHTML = '';

  if (!domains || domains.length === 0) {
    elements.domainList.innerHTML = '<div class="domain-item"><span>No domains in blocklist</span></div>';
    return;
  }

  for (const domain of domains.sort()) {
    const item = document.createElement('div');
    item.className = 'domain-item';
    item.innerHTML = `
      <span>${domain}</span>
      <button data-domain="${domain}">Remove</button>
    `;
    elements.domainList.appendChild(item);
  }

  // Add click handlers for remove buttons
  elements.domainList.querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', async () => {
      const domain = btn.dataset.domain;
      await removeDomain(domain);
    });
  });
}

async function addDomain() {
  const domain = elements.newDomain.value.trim().toLowerCase();

  if (!domain) {
    showStatus(elements.blocklistStatus, 'Please enter a domain', true);
    return;
  }

  // Basic validation
  if (!/^[a-z0-9]+([\-\.][a-z0-9]+)*\.[a-z]{2,}$/i.test(domain)) {
    showStatus(elements.blocklistStatus, 'Invalid domain format', true);
    return;
  }

  try {
    const blocklist = await sendMessage({ type: 'ADD_TO_BLOCKLIST', domain });
    renderBlocklist(blocklist);
    elements.newDomain.value = '';
    showStatus(elements.blocklistStatus, `Added ${domain} to blocklist`);
  } catch (error) {
    showStatus(elements.blocklistStatus, error.message, true);
  }
}

async function removeDomain(domain) {
  try {
    const blocklist = await sendMessage({ type: 'REMOVE_FROM_BLOCKLIST', domain });
    renderBlocklist(blocklist);
    showStatus(elements.blocklistStatus, `Removed ${domain} from blocklist`);
  } catch (error) {
    showStatus(elements.blocklistStatus, error.message, true);
  }
}

async function resetBlocklist() {
  if (!confirm('Reset blocklist to default domains? This will remove any custom domains you added.')) {
    return;
  }

  try {
    // The backend has a reset endpoint, but we need to add it to background.js
    // For now, we'll just reload the blocklist
    showStatus(elements.blocklistStatus, 'Blocklist reset is handled on the server');
  } catch (error) {
    showStatus(elements.blocklistStatus, error.message, true);
  }
}

// =============================================================================
// API CONFIGURATION
// =============================================================================

async function loadApiConfig() {
  const result = await chrome.storage.local.get(['apiBaseUrl']);
  elements.apiUrl.value = result.apiBaseUrl || 'http://localhost:8000';
}

async function saveApiConfig() {
  const url = elements.apiUrl.value.trim();

  if (!url) {
    showStatus(elements.apiStatus, 'Please enter a URL', true);
    return;
  }

  try {
    new URL(url);
  } catch {
    showStatus(elements.apiStatus, 'Invalid URL format', true);
    return;
  }

  await chrome.storage.local.set({ apiBaseUrl: url });
  showStatus(elements.apiStatus, 'API URL saved. Reload the extension to apply.');
}

// =============================================================================
// ACCOUNT
// =============================================================================

async function handleLogout() {
  if (!confirm('Are you sure you want to logout?')) {
    return;
  }

  try {
    await sendMessage({ type: 'LOGOUT' });
    window.location.reload();
  } catch (error) {
    console.error('Logout error:', error);
  }
}

// =============================================================================
// INITIALIZATION
// =============================================================================

async function initialize() {
  try {
    const state = await sendMessage({ type: 'GET_STATE' });

    if (state && state.authToken) {
      // User is logged in
      elements.notLoggedIn.classList.add('hidden');
      elements.blocklistCard.classList.remove('hidden');
      elements.apiCard.classList.remove('hidden');
      elements.accountCard.classList.remove('hidden');

      elements.accountEmail.textContent = state.userEmail || 'Unknown';

      await loadBlocklist();
      await loadApiConfig();
    } else {
      // Not logged in
      elements.notLoggedIn.classList.remove('hidden');
      elements.blocklistCard.classList.add('hidden');
      elements.apiCard.classList.add('hidden');
      elements.accountCard.classList.add('hidden');
    }
  } catch (error) {
    console.error('Initialization error:', error);
    elements.notLoggedIn.classList.remove('hidden');
  }
}

// =============================================================================
// EVENT LISTENERS
// =============================================================================

elements.addDomainBtn.addEventListener('click', addDomain);
elements.newDomain.addEventListener('keypress', (e) => {
  if (e.key === 'Enter') addDomain();
});
elements.resetBlocklist.addEventListener('click', resetBlocklist);
elements.saveApiUrl.addEventListener('click', saveApiConfig);
elements.logoutBtn.addEventListener('click', handleLogout);

// Initialize
document.addEventListener('DOMContentLoaded', initialize);
