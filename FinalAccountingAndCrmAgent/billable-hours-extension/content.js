/**
 * Billable Hours Tracker - Content Script
 * ========================================
 * Extracts DOM data from web pages for activity tracking.
 * Runs in the context of web pages.
 *
 * UPDATED: Added Source Verification functionality
 * - Listens for RAG_VERIFY_SOURCE from frontend via postMessage
 * - Handles SEARCH_TEXT from background to find and highlight text
 * - Injects success/failure overlays on EUR-Lex pages
 */

// =============================================================================
// CONFIGURATION
// =============================================================================

const CONFIG = {
  MAX_HEADINGS: 10,
  MAX_SNIPPET_LENGTH: 500,
  HEADING_SELECTORS: ['h1', 'h2', 'h3', '[role="heading"]', '.title', '.headline'],
  CONTENT_SELECTORS: [
    'article',
    'main',
    '.content',
    '.article',
    '.post-content',
    '#content',
    '[role="main"]',
  ],
};

// =============================================================================
// DOM EXTRACTION FUNCTIONS (Original BHR functionality)
// =============================================================================

/**
 * Extract headings from the page
 */
function extractHeadings() {
  const headings = [];
  const seen = new Set();

  for (const selector of CONFIG.HEADING_SELECTORS) {
    const elements = document.querySelectorAll(selector);

    for (const el of elements) {
      const text = el.textContent?.trim();

      if (text && text.length > 2 && text.length < 200 && !seen.has(text)) {
        seen.add(text);
        headings.push(text);

        if (headings.length >= CONFIG.MAX_HEADINGS) {
          return headings;
        }
      }
    }
  }

  return headings;
}

/**
 * Extract meta description
 */
function extractMetaDescription() {
  const metaDesc = document.querySelector('meta[name="description"]');
  if (metaDesc) {
    return metaDesc.getAttribute('content')?.trim() || null;
  }

  const ogDesc = document.querySelector('meta[property="og:description"]');
  if (ogDesc) {
    return ogDesc.getAttribute('content')?.trim() || null;
  }

  return null;
}

/**
 * Extract a text snippet from the main content area
 */
function extractSnippet() {
  // Try to find main content area
  let contentArea = null;

  for (const selector of CONFIG.CONTENT_SELECTORS) {
    contentArea = document.querySelector(selector);
    if (contentArea) break;
  }

  // Fallback to body
  if (!contentArea) {
    contentArea = document.body;
  }

  // Get text content, clean it up
  let text = contentArea.textContent || '';

  // Remove excessive whitespace
  text = text
    .replace(/\s+/g, ' ')
    .replace(/[\n\r\t]+/g, ' ')
    .trim();

  // Limit length
  if (text.length > CONFIG.MAX_SNIPPET_LENGTH) {
    text = text.substring(0, CONFIG.MAX_SNIPPET_LENGTH) + '...';
  }

  return text || null;
}

/**
 * Get all DOM data for the current page
 */
function getDomData() {
  try {
    return {
      headings: extractHeadings(),
      metaDescription: extractMetaDescription(),
      snippet: extractSnippet(),
    };
  } catch (error) {
    console.error('[BHT Content] Error extracting DOM data:', error);
    return {
      headings: [],
      metaDescription: null,
      snippet: null,
    };
  }
}

// =============================================================================
// SOURCE VERIFICATION - Overlay Injection
// =============================================================================

/**
 * Inject CSS styles for overlays (only once)
 */
function injectOverlayStyles() {
  if (document.getElementById('rag-verify-styles')) return;

  const style = document.createElement('style');
  style.id = 'rag-verify-styles';
  style.textContent = `
    @keyframes ragSlideIn {
      from { transform: translateX(100px); opacity: 0; }
      to { transform: translateX(0); opacity: 1; }
    }

    .rag-verify-overlay {
      position: fixed;
      top: 20px;
      right: 20px;
      padding: 16px 24px;
      border-radius: 12px;
      box-shadow: 0 4px 20px rgba(0,0,0,0.3);
      z-index: 999999;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      font-size: 14px;
      display: flex;
      align-items: center;
      gap: 12px;
      animation: ragSlideIn 0.3s ease-out;
      color: white;
    }

    .rag-verify-success {
      background: linear-gradient(135deg, #10b981, #059669);
    }

    .rag-verify-failure {
      background: linear-gradient(135deg, #f59e0b, #d97706);
    }

    .rag-verify-overlay .icon {
      font-size: 24px;
    }

    .rag-verify-overlay .content strong {
      display: block;
      margin-bottom: 2px;
    }

    .rag-verify-overlay .content span {
      opacity: 0.9;
      font-size: 12px;
    }

    .rag-verify-overlay .close-btn {
      background: rgba(255,255,255,0.2);
      border: none;
      color: white;
      padding: 4px 8px;
      border-radius: 4px;
      cursor: pointer;
      margin-left: 8px;
      font-size: 16px;
    }

    .rag-verify-overlay .close-btn:hover {
      background: rgba(255,255,255,0.3);
    }
  `;
  document.head.appendChild(style);
}

/**
 * Remove any existing verification overlays
 */
function removeExistingOverlays() {
  const existing = document.querySelectorAll('.rag-verify-overlay');
  existing.forEach(el => el.remove());
}

/**
 * Inject success banner when text is found
 */
function injectSuccessOverlay() {
  injectOverlayStyles();
  removeExistingOverlays();

  const overlay = document.createElement('div');
  overlay.className = 'rag-verify-overlay rag-verify-success';
  overlay.innerHTML = `
    <span class="icon">&#10003;</span>
    <div class="content">
      <strong>Source Verified</strong>
      <span>Text found and highlighted on this page</span>
    </div>
    <button class="close-btn" onclick="this.parentElement.remove()">&times;</button>
  `;

  document.body.appendChild(overlay);

  // Auto-remove after 10 seconds
  setTimeout(() => {
    if (overlay.parentElement) {
      overlay.remove();
    }
  }, 10000);
}

/**
 * Inject failure banner when text is NOT found
 */
function injectFailureOverlay() {
  injectOverlayStyles();
  removeExistingOverlays();

  const overlay = document.createElement('div');
  overlay.className = 'rag-verify-overlay rag-verify-failure';
  overlay.innerHTML = `
    <span class="icon">&#9888;</span>
    <div class="content">
      <strong>Source text could not be automatically verified</strong>
      <span>Try Ctrl+F to search manually</span>
    </div>
    <button class="close-btn" onclick="this.parentElement.remove()">&times;</button>
  `;

  document.body.appendChild(overlay);

  // Keep visible until dismissed (no auto-remove for failures)
}

// =============================================================================
// SOURCE VERIFICATION - Text Search
// =============================================================================

/**
 * Search for text and show result overlay
 * @param {string} chunkText - The text to find on the page
 * @returns {Object} Result with found status and matched text
 */
function searchAndHighlight(chunkText) {
  console.log('[RAG Verify] Searching for text:', chunkText.substring(0, 100) + '...');

  // Normalize whitespace in search text
  const normalizedChunk = chunkText.replace(/\s+/g, ' ').trim();

  // ================================================
  // PLACEHOLDER: Sliding window fallback goes here
  // Currently only tries exact match and progressively shorter substrings
  // ================================================

  // Try to find the text using window.find()
  // Parameters: string, caseSensitive, backwards, wrapAround, wholeWord, searchInFrames, showDialog
  let found = window.find(normalizedChunk, false, false, true, false, true, false);

  // If exact match fails, try with first 200 characters
  if (!found && normalizedChunk.length > 200) {
    const shorterText = normalizedChunk.substring(0, 200);
    console.log('[RAG Verify] Trying shorter text (200 chars):', shorterText.substring(0, 50) + '...');
    found = window.find(shorterText, false, false, true, false, true, false);
  }

  // If still not found, try with first 100 characters
  if (!found && normalizedChunk.length > 100) {
    const shorterText = normalizedChunk.substring(0, 100);
    console.log('[RAG Verify] Trying shorter text (100 chars):', shorterText.substring(0, 50) + '...');
    found = window.find(shorterText, false, false, true, false, true, false);
  }

  // If still not found, try with first 50 characters
  if (!found && normalizedChunk.length > 50) {
    const shorterText = normalizedChunk.substring(0, 50);
    console.log('[RAG Verify] Trying shorter text (50 chars):', shorterText);
    found = window.find(shorterText, false, false, true, false, true, false);
  }

  if (found) {
    console.log('[RAG Verify] Text FOUND!');
    injectSuccessOverlay();
    return { found: true, matchedText: normalizedChunk };
  } else {
    console.log('[RAG Verify] Text NOT FOUND');
    injectFailureOverlay();
    return { found: false, matchedText: null };
  }
}

// =============================================================================
// MESSAGE HANDLER
// =============================================================================

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  console.log('[BHT Content] Received message:', message.type);

  switch (message.type) {
    case 'GET_DOM_DATA':
      const data = getDomData();
      sendResponse(data);
      break;

    case 'SEARCH_TEXT':
      // Source verification - search for text on this page
      const result = searchAndHighlight(message.chunkText);
      sendResponse(result);
      break;

    case 'VERIFY_COMPLETE':
      // Forward verification results to the page (for frontend React app)
      console.log('[RAG Verify] Forwarding VERIFY_COMPLETE to page:', message.results);
      window.postMessage({
        type: 'RAG_VERIFY_COMPLETE',
        results: message.results
      }, '*');
      sendResponse({ forwarded: true });
      break;

    default:
      console.log('[BHT Content] Unknown message type:', message.type);
  }

  return true; // Keep channel open for async response
});

// =============================================================================
// SOURCE VERIFICATION - Listen for postMessage from Frontend
// =============================================================================

/**
 * Listen for messages from the frontend (same origin)
 * Frontend sends RAG_VERIFY_SOURCE to trigger verification
 */
window.addEventListener('message', (event) => {
  // Security: Only accept messages from same origin
  if (event.source !== window) return;

  if (event.data?.type === 'RAG_VERIFY_SOURCE') {
    console.log('[RAG Verify] Received verification request from frontend');
    console.log('[RAG Verify] Verifications:', event.data.verifications?.length || 0);

    // Forward to background script for tab management
    chrome.runtime.sendMessage({
      type: 'source_link_generator',
      verifications: event.data.verifications,
      sourceTabId: null // Will be filled by background script from sender
    }).then(response => {
      console.log('[RAG Verify] Background response:', response);
    }).catch(error => {
      console.error('[RAG Verify] Error sending to background:', error);
    });
  }
});

// =============================================================================
// LOGOUT SYNC - Listen for website logout events
// =============================================================================

/**
 * Listen for localStorage changes to detect when website logs out
 * This allows extension to sync its logout state with the website
 */
window.addEventListener('storage', (event) => {
  if (event.key === 'lexai-logout-event') {
    console.log('[BHT] Website logout detected, notifying extension...');
    chrome.runtime.sendMessage({ type: 'WEBSITE_LOGOUT' }).catch(() => {
      // Extension might not be listening, ignore
    });
  }
});

// Also listen for the logout event on the same tab (storage event only fires on other tabs)
const originalSetItem = localStorage.setItem;
localStorage.setItem = function (key, value) {
  originalSetItem.apply(this, arguments);
  if (key === 'lexai-logout-event') {
    console.log('[BHT] Website logout detected (same tab), notifying extension...');
    chrome.runtime.sendMessage({ type: 'WEBSITE_LOGOUT' }).catch(() => { });
  }
};

// Log that content script is loaded (for debugging)
console.log('[BHT] Content script loaded with Source Verification support');
