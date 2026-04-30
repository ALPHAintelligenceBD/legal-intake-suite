# Source Verification (Checker) - Issues & Improvements

> **Purpose:** Reference document for resuming work on the source verification feature.  
> **Last Updated:** 2026-01-05

---

## Current Status

The checker module (`checker.py`) is functional with the browser extension. The flow works:
1. Frontend calls `/checker/verify` with response text + contexts
2. Backend parses `[SOURCE:celex_id]` citations from response
3. Backend matches citations to context CELEX IDs
4. Extension opens EUR-Lex tabs and uses `window.find()` to highlight text
5. Overlays show success/failure

**Note:** The `/checker/highlight` endpoint exists but is NOT currently used. The extension handles highlighting directly via `window.find()`.

---

## Known Issues

### 1. LLM Citation Hallucination (HIGH PRIORITY)

**Problem:** LLM cites `[SOURCE:32006R1907]` when the actual context chunks are from different CELEX IDs (e.g., `32009L164`). This causes:
- `chunks_to_highlight` returns empty
- No tabs open for verification
- User sees "No citations found to verify"

**Potential Fixes:**
- [ ] Updated `SYSTEM_PROMPT` with anti-hallucination rules (done 2026-01-05)
- [ ] Add fuzzy matching for CELEX IDs (Levenshtein distance)
- [ ] Add percentage scoring for textual similarity between cited ID and available IDs
- [ ] Post-validation: strip invalid citations before returning to user
- [ ] Inject explicit "AVAILABLE SOURCES" list into the user message

**Related Files:** `SLSMAIN.py` (lines 120-162), `checker.py` (lines 217-262)

---

### 2. PDF Documents Not Supported

**Problem:** Some EUR-Lex content is only available in PDF format. `window.find()` only works on HTML pages.

**Symptoms:**
- Tab opens but shows PDF viewer
- `window.find()` fails, orange overlay appears
- Text exists but cannot be located programmatically

**Potential Fixes:**
- [ ] Detect PDF content-type before opening tab
- [ ] Use EUR-Lex's HTML version when available (add `&format=HTML` param)
- [ ] Fall back to showing PDF with manual search instructions
- [ ] Future: Use PDF.js to extract text and highlight in custom viewer

**Related Files:** `background.js` (lines 690-768), `content.js` (lines 277-321)

---

### 3. Lawyer Must Read Too Much Text (UX)

**Problem:** If 7 citations used, lawyer must potentially read 7 full chunks (~7000 chars) to verify. Inefficient.

**Potential Fixes:**
- [ ] Update `SYSTEM_PROMPT` to require LLM to quote exact sentences used
- [ ] Extract only the specific sentences/phrases the LLM referenced
- [ ] Highlight only the quoted portions, not the full chunk
- [ ] Show a "key quote" preview before opening full document

**Example Prompt Addition:**
```
When citing a source, include the specific sentence or phrase you relied upon:
"Consent must be freely given [SOURCE:32016R0679, Quote: 'The data subject has given consent to the processing']"
```

**Related Files:** `SLSMAIN.py` (SYSTEM_PROMPT), `checker.py` (parse_citations)

---

### 4. Ingestion CELEX ID Errors

**Problem:** Some chunks have incorrect CELEX IDs in metadata due to ingestion script bugs. This causes invalid EUR-Lex URLs.

**Symptoms:**
- Valid chunk text but wrong CELEX ID
- EUR-Lex returns 404 or different document
- Orange "Could not verify" overlay even though text exists elsewhere

**Potential Fixes:**
- [ ] Audit ingestion scripts for CELEX extraction logic
- [ ] Add CELEX validation during ingestion (format check)
- [ ] Add CELEX verification check (HTTP HEAD request to EUR-Lex)
- [ ] Create re-ingestion workflow for corrupted metadata

**Related Files:** `ingestion_html.py`, `ingestion_qwen3.py`

---

### 5. Extension Installation Required

**Problem:** Verification requires the browser extension. If not installed, `window.postMessage` fails silently.

**Symptoms:**
- User clicks "Verify" → shows "Verified" → nothing happens
- No error message shown

**Potential Fixes:**
- [ ] Add extension detection in frontend
- [ ] Show "Install extension" prompt if not detected
- [ ] Add fallback: open URLs directly via `window.open()` (no highlighting)
- [ ] Consider extension-free mode using `/checker/highlight` endpoint

**Related Files:** `Message.tsx` (lines 85-88)

---

### 6. "Verified" Status Shown Prematurely

**Problem:** Frontend shows green "Verified" badge immediately after sending postMessage, before tabs actually open or text is found.

**Potential Fixes:**
- [ ] Wait for extension to respond with actual verification result
- [ ] Show "Verifying..." state until tabs complete
- [ ] Listen for `VERIFY_COMPLETE` message from extension
- [ ] Show per-source verification status (found/not found)

**Related Files:** `Message.tsx` (lines 90-91), `background.js` (lines 754-765)

---

### 7. Extension Content Script Loading

**Problem:** If extension is outdated, content script may lack `RAG_VERIFY_SOURCE` listener.

**Symptoms:**
- Console shows `[BHT] Content script loaded` (old version)
- Should show `[BHT] Content script loaded with Source Verification support`
- postMessage sent but never received

**Fix:** Reload extension in `chrome://extensions`

**Related Files:** `content.js` (line 407)

---

## Architecture Improvements

### A. Use Backend Highlighting (Original Design)

The `checker.py` has a `/checker/highlight` endpoint that generates HTML with `<mark>` tags. Currently unused.

**Benefits:**
- More precise highlighting (exact chunk text)
- Works with fetched HTML (extension fetches, backend processes)
- Doesn't depend on `window.find()` quirks

**Implementation Path:**
1. Extension fetches EUR-Lex HTML
2. Sends to `/checker/highlight` with chunks
3. Backend returns highlighted HTML
4. Extension injects or displays highlighted content

---

### B. Confidence-Based Citation Display

Show confidence score for each citation in the UI:
- **High:** CELEX in response matches CELEX in context exactly
- **Medium:** Similar CELEX (Levenshtein distance < 3)
- **Low:** No matching context found

---

### C. Citation Validation Pipeline

Before returning response to user:
1. Parse all citations
2. Validate each against contexts
3. Strip invalid citations
4. Add warning if any were removed
5. Log for analytics

---

## Testing Checklist

### Manual Test Commands

Paste in frontend console to test extension:

```javascript
// Test 1: Known-good GDPR text
window.postMessage({
    type: 'RAG_VERIFY_SOURCE',
    verifications: [{
        url: 'https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32016R0679',
        celexId: '32016R0679',
        chunkText: 'Processing shall be lawful only if and to the extent that at least one of the following applies'
    }]
}, '*')

// Test 2: Short text (should always work)
window.postMessage({
    type: 'RAG_VERIFY_SOURCE',
    verifications: [{
        url: 'https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32016R0679',
        celexId: '32016R0679',
        chunkText: 'Article 6'
    }]
}, '*')
```

### Expected Results
- Green overlay: "Source Verified" 
- Text scrolls into view and is selected
- Extension console shows `{found: true}`

---

## Files Reference

| File | Purpose |
|------|---------|
| `checker.py` | Backend verification logic, citation parsing |
| `SLSMAIN.py` | SYSTEM_PROMPT, search endpoint |
| `Message.tsx` | Frontend verify buttons, postMessage |
| `ragApi.ts` | API calls to /checker/verify |
| `content.js` | Extension: receives postMessage, window.find |
| `background.js` | Extension: opens tabs, coordinates flow |
| `manifest.json` | Extension configuration |

---

## Priority Order

1. ⚠️ Fix ingestion CELEX IDs (root cause of many failures)
2. ⚠️ Add extension detection + fallback
3. 🔵 Improve citation precision (quote extraction)
4. 🔵 Add fuzzy CELEX matching
5. 🟢 PDF support
6. 🟢 Use /checker/highlight endpoint
