/**
 * Billable Hours Tracker - Content Script
 * ========================================
 * Extracts DOM data from web pages for activity tracking.
 * Runs in the context of web pages.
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
// DOM EXTRACTION FUNCTIONS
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
// MESSAGE HANDLER
// =============================================================================

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === 'GET_DOM_DATA') {
    const data = getDomData();
    sendResponse(data);
  }
  return true;
});

// Log that content script is loaded (for debugging)
console.log('[BHT] Content script loaded');
