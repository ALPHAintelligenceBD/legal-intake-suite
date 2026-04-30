"""
checker.py - Source Verification Module for RAG Legal Assistant
Version: 1.0.0

PURPOSE:
    This module provides source verification functionality for AI-generated legal responses.
    It parses LLM responses to extract citations, coordinates document fetching, and generates
    highlighted HTML output for lawyer verification.

DESIGN PRINCIPLES:
    1. The AI is NOT trusted - the source document IS trusted
    2. Every claim must be traceable to its source in one click
    3. The lawyer's judgment is final - system provides traceability only

INTEGRATION:
    - Works with SLSMAIN.py RAG engine
    - Coordinates with BHR browser extension for live document fetching
    - Frontend displays highlighted results in right-side panel

FLOW:
    1. POST /checker/verify - Parse response, return URLs to fetch
    2. Extension fetches EUR-Lex documents (live)
    3. POST /checker/highlight - Generate highlighted HTML output

EXTENSIBILITY:
    - Currently supports EUR-Lex (CELEX IDs)
    - TODO: Add support for other legal databases (marked with # EXTENSIBILITY comments)

Author: [Your Company]
Created: 2026-01-02
"""

import re
import logging
from datetime import datetime, timezone
from typing import List, Dict, Optional, Tuple, Any
from dataclasses import dataclass, field
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from bs4 import BeautifulSoup
import html

# =============================================================================
# LOGGING CONFIGURATION
# =============================================================================

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("checker")

# =============================================================================
# CONSTANTS AND CONFIGURATION
# =============================================================================

# Context window size (characters before/after matched text)
CONTEXT_WINDOW_SIZE = 2000

# Citation pattern: [SOURCE:celex_id]
# Example: [SOURCE:32016R0679]
CITATION_PATTERN = re.compile(
    r'\[SOURCE:([A-Za-z0-9]+)\]',
    re.IGNORECASE
)

# EXTENSIBILITY: Add patterns for other legal databases here
# Example for US Code:
# US_CODE_PATTERN = re.compile(r'\[SOURCE:USC:(\d+)\]')
# Example for UK Legislation:
# UK_LEG_PATTERN = re.compile(r'\[SOURCE:UKPGA:(\d{4})\]')

# EUR-Lex URL template
# EXTENSIBILITY: Add URL templates for other databases
EURLEX_URL_TEMPLATE = "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:{celex_id}"

# =============================================================================
# DATA MODELS (Pydantic)
# =============================================================================

class ChunkContext(BaseModel):
    """
    Represents a retrieved chunk from the RAG system.
    This matches the structure returned by SLSMAIN.py /search endpoint.
    """
    text: str = Field(..., description="The chunk text content")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Chunk metadata including celex_id, title, etc.")
    distance: Optional[float] = Field(None, description="Similarity distance from query")


class VerifyRequest(BaseModel):
    """
    Request body for /checker/verify endpoint.
    Frontend sends the LLM response and retrieved contexts.
    """
    response_text: str = Field(..., description="The full LLM-generated response text")
    contexts: List[ChunkContext] = Field(..., description="Retrieved chunks used to generate the response")


class ChunkToHighlight(BaseModel):
    """
    Information about a chunk that needs to be highlighted in the source document.
    """
    celex_id: str = Field(..., description="EUR-Lex CELEX identifier (e.g., 32016R0679)")
    chunk_text: str = Field(..., description="The actual text content to find and highlight")
    title: Optional[str] = Field(None, description="Document title (e.g., GDPR)")


class UrlToFetch(BaseModel):
    """
    A URL that the frontend/extension needs to fetch.
    """
    url: str = Field(..., description="Full URL to fetch")
    celex_id: str = Field(..., description="CELEX ID for this document")
    # EXTENSIBILITY: Add fields for other database identifiers
    # us_code_title: Optional[str] = None
    # uk_legislation_id: Optional[str] = None


class VerifyResponse(BaseModel):
    """
    Response from /checker/verify endpoint.
    Contains URLs to fetch and chunks to highlight.
    """
    urls_to_fetch: List[UrlToFetch] = Field(..., description="URLs that extension needs to fetch")
    chunks_to_highlight: List[ChunkToHighlight] = Field(..., description="Chunks to find and highlight in fetched documents")
    citations_found: int = Field(..., description="Number of citations found in response")


class FetchedDocument(BaseModel):
    """
    A document fetched by the extension.
    """
    url: str = Field(..., description="The URL that was fetched")
    html: str = Field(..., description="Raw HTML content of the page")
    timestamp: str = Field(..., description="ISO timestamp of when document was fetched")
    celex_id: str = Field(..., description="CELEX ID for this document")


class HighlightRequest(BaseModel):
    """
    Request body for /checker/highlight endpoint.
    Frontend sends fetched documents and chunks to highlight.
    """
    fetched_documents: List[FetchedDocument] = Field(..., description="Documents fetched by extension")
    chunks_to_highlight: List[ChunkToHighlight] = Field(..., description="Chunks to find and highlight")


class VerificationBlock(BaseModel):
    """
    A single verification block in the response.
    One block per unique document, may contain multiple highlighted chunks.
    """
    celex_id: str = Field(..., description="EUR-Lex CELEX identifier")
    sections: List[str] = Field(default_factory=list, description="Deprecated - kept for API compatibility")
    title: Optional[str] = Field(None, description="Document title")
    source_url: str = Field(..., description="Original EUR-Lex URL")
    retrieved_at: str = Field(..., description="ISO timestamp of document retrieval")
    html_with_highlights: str = Field(..., description="HTML content with <mark> tags around matched text")
    match_count: int = Field(..., description="Number of text matches found and highlighted")


class HighlightResponse(BaseModel):
    """
    Response from /checker/highlight endpoint.
    Contains verification blocks ready for frontend display.
    """
    verification_blocks: List[VerificationBlock] = Field(..., description="Highlighted document blocks")
    total_documents: int = Field(..., description="Number of unique documents")
    total_highlights: int = Field(..., description="Total number of highlighted sections")


# =============================================================================
# CORE LOGIC FUNCTIONS
# =============================================================================

def parse_citations(response_text: str) -> List[str]:
    """
    Parse LLM response text to extract all citations.

    Citations are expected in format: [SOURCE:celex_id]
    Example: [SOURCE:32016R0679]

    Args:
        response_text: The full LLM-generated response

    Returns:
        List of CELEX IDs: ["32016R0679", "32022R2065", ...]

    EXTENSIBILITY:
        To add support for other citation formats:
        1. Define a new regex pattern (see CITATION_PATTERN)
        2. Add pattern matching here
        3. Return normalized identifiers
    """
    citations = []

    # Find all EUR-Lex citations
    matches = CITATION_PATTERN.findall(response_text)
    for celex_id in matches:
        citations.append(celex_id.upper())
        logger.info(f"Found citation: CELEX:{celex_id}")

    # EXTENSIBILITY: Add parsing for other databases here
    # us_matches = US_CODE_PATTERN.findall(response_text)
    # for title in us_matches:
    #     citations.append(('USC', title))

    # Remove duplicates while preserving order
    seen = set()
    unique_citations = []
    for citation in citations:
        if citation not in seen:
            seen.add(citation)
            unique_citations.append(citation)

    return unique_citations


def match_citations_to_chunks(
    citations: List[str],
    contexts: List[ChunkContext]
) -> List[ChunkToHighlight]:
    """
    Match parsed citations to their corresponding chunks in the contexts array.

    Args:
        citations: List of CELEX IDs from parse_citations()
        contexts: List of retrieved chunks from RAG system

    Returns:
        List of ChunkToHighlight objects with full chunk text

    Note:
        If a citation doesn't match any chunk, it's logged as a warning
        but not included in the output (can't highlight what we don't have).
        All chunks matching the celex_id are included for highlighting.
    """
    chunks_to_highlight = []
    matched_celex_ids = set()

    for celex_id in citations:
        # Find all matching chunks in contexts for this celex_id
        found_any = False
        for ctx in contexts:
            meta = ctx.metadata
            ctx_celex = meta.get('celex_id', '').upper()

            if ctx_celex == celex_id:
                # Avoid duplicate chunks (same celex_id + same text)
                chunk_key = (celex_id, ctx.text[:100])
                if chunk_key not in matched_celex_ids:
                    matched_celex_ids.add(chunk_key)
                    chunks_to_highlight.append(ChunkToHighlight(
                        celex_id=celex_id,
                        chunk_text=ctx.text,
                        title=meta.get('title')
                    ))
                    found_any = True
                    logger.info(f"Matched citation {celex_id} to chunk")

        if not found_any:
            logger.warning(f"Citation {celex_id} not found in contexts")

    return chunks_to_highlight


def build_eurlex_url(celex_id: str) -> str:
    """
    Construct EUR-Lex URL from CELEX ID.

    Args:
        celex_id: EUR-Lex CELEX identifier (e.g., 32016R0679)

    Returns:
        Full EUR-Lex URL

    EXTENSIBILITY:
        Add similar functions for other databases:
        - build_us_code_url(title, section)
        - build_uk_legislation_url(year, chapter)
    """
    return EURLEX_URL_TEMPLATE.format(celex_id=celex_id)


def get_unique_documents(chunks: List[ChunkToHighlight]) -> Dict[str, List[ChunkToHighlight]]:
    """
    Group chunks by their source document (celex_id).

    This ensures we only fetch each document once, even if multiple
    sections from the same document are cited.

    Args:
        chunks: List of chunks to highlight

    Returns:
        Dict mapping celex_id -> list of chunks from that document
    """
    doc_map: Dict[str, List[ChunkToHighlight]] = {}

    for chunk in chunks:
        if chunk.celex_id not in doc_map:
            doc_map[chunk.celex_id] = []
        doc_map[chunk.celex_id].append(chunk)

    return doc_map


def extract_text_from_html(html_content: str) -> str:
    """
    Extract plain text from HTML content.

    Uses BeautifulSoup to parse HTML and extract text while
    preserving some structure (paragraphs become newlines).

    Args:
        html_content: Raw HTML string

    Returns:
        Plain text content
    """
    soup = BeautifulSoup(html_content, 'html.parser')

    # Remove script and style elements
    for element in soup(['script', 'style', 'nav', 'header', 'footer']):
        element.decompose()

    # Get text with newlines for block elements
    text = soup.get_text(separator='\n', strip=True)

    # Normalize whitespace
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text


def find_text_in_document(document_text: str, chunk_text: str) -> List[Tuple[int, int]]:
    """
    Find all occurrences of chunk text within the full document.

    Uses fuzzy matching to handle minor whitespace/formatting differences
    between the stored chunk and the live document.

    Args:
        document_text: Full text of the source document
        chunk_text: Text to find (from stored chunk)

    Returns:
        List of (start_index, end_index) tuples for each match

    Note:
        Normalizes whitespace before matching to handle formatting differences.
    """
    matches = []

    # Normalize both texts for matching
    def normalize(text: str) -> str:
        # Collapse whitespace
        return re.sub(r'\s+', ' ', text.strip())

    norm_doc = normalize(document_text)
    norm_chunk = normalize(chunk_text)

    # Find exact matches first
    start = 0
    while True:
        idx = norm_doc.find(norm_chunk, start)
        if idx == -1:
            break
        matches.append((idx, idx + len(norm_chunk)))
        start = idx + 1

    if matches:
        logger.info(f"Found {len(matches)} exact match(es) for chunk")
        return matches

    # If no exact match, try matching first 100 chars (in case chunk was truncated differently)
    if len(norm_chunk) > 100:
        short_chunk = norm_chunk[:100]
        idx = norm_doc.find(short_chunk)
        if idx != -1:
            # Found partial match, extend to reasonable length
            end_idx = min(idx + len(norm_chunk), len(norm_doc))
            matches.append((idx, end_idx))
            logger.info(f"Found partial match for chunk (first 100 chars)")
            return matches

    logger.warning(f"No match found for chunk text (first 50 chars): {norm_chunk[:50]}...")
    return matches


def extract_context_window(
    document_text: str,
    match_start: int,
    match_end: int,
    window_size: int = CONTEXT_WINDOW_SIZE
) -> Tuple[str, int, int]:
    """
    Extract a context window around a matched text section.

    Args:
        document_text: Full document text
        match_start: Start index of matched text
        match_end: End index of matched text
        window_size: Number of characters before/after to include

    Returns:
        Tuple of (context_text, relative_match_start, relative_match_end)
        The relative indices are within the returned context_text.
    """
    # Calculate window boundaries
    window_start = max(0, match_start - window_size)
    window_end = min(len(document_text), match_end + window_size)

    # Adjust to word boundaries
    if window_start > 0:
        # Find next space after window_start
        space_idx = document_text.find(' ', window_start)
        if space_idx != -1 and space_idx < match_start:
            window_start = space_idx + 1

    if window_end < len(document_text):
        # Find previous space before window_end
        space_idx = document_text.rfind(' ', match_end, window_end)
        if space_idx != -1:
            window_end = space_idx

    # Extract context
    context_text = document_text[window_start:window_end]

    # Calculate relative indices
    relative_start = match_start - window_start
    relative_end = match_end - window_start

    return context_text, relative_start, relative_end


def create_highlighted_html(
    context_text: str,
    highlights: List[Tuple[int, int]]
) -> str:
    """
    Create HTML with <mark> tags around highlighted sections.

    Args:
        context_text: The text content to display
        highlights: List of (start, end) tuples for sections to highlight

    Returns:
        HTML string with highlights wrapped in <mark> tags

    Note:
        - Escapes HTML entities in the text
        - Sorts highlights to process from end to start (preserves indices)
        - Handles overlapping highlights by merging them
    """
    if not highlights:
        return f"<div class='verification-content'>{html.escape(context_text)}</div>"

    # Sort highlights by start position (ascending) for proper merge
    sorted_highlights = sorted(highlights, key=lambda x: x[0])

    # Merge overlapping highlights (process in ascending order)
    merged = []
    for start, end in sorted_highlights:
        if merged and start <= merged[-1][1]:
            # Overlapping or adjacent, merge with previous
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))

    # Build HTML by inserting mark tags
    result_parts = []
    last_end = 0

    for start, end in merged:
        # Add text before this highlight
        if start > last_end:
            result_parts.append(html.escape(context_text[last_end:start]))

        # Add highlighted text
        highlighted_text = html.escape(context_text[start:end])
        result_parts.append(f'<mark class="verification-highlight">{highlighted_text}</mark>')

        last_end = end

    # Add remaining text after last highlight
    if last_end < len(context_text):
        result_parts.append(html.escape(context_text[last_end:]))

    # Wrap in container div
    content = ''.join(result_parts)

    # Convert newlines to <br> for HTML display
    content = content.replace('\n', '<br>\n')

    return f"<div class='verification-content'>{content}</div>"


def process_document_for_highlighting(
    fetched_doc: FetchedDocument,
    chunks: List[ChunkToHighlight]
) -> Optional[VerificationBlock]:
    """
    Process a fetched document and generate highlighted output.

    This is the main function that:
    1. Extracts text from HTML
    2. Finds all chunk matches
    3. Extracts context windows
    4. Generates highlighted HTML

    Args:
        fetched_doc: Document fetched by extension
        chunks: Chunks from this document to highlight

    Returns:
        VerificationBlock with highlighted HTML, or None if no matches found
    """
    # Extract plain text from HTML
    document_text = extract_text_from_html(fetched_doc.html)

    if not document_text:
        logger.error(f"Failed to extract text from document {fetched_doc.celex_id}")
        return None

    # Find all chunk matches and their positions
    all_matches: List[Tuple[int, int]] = []
    sections_found: List[str] = []
    title = None

    for chunk in chunks:
        matches = find_text_in_document(document_text, chunk.chunk_text)
        all_matches.extend(matches)
        if matches:
            if chunk.title:
                title = chunk.title

    if not all_matches:
        logger.warning(f"No matches found in document {fetched_doc.celex_id}")
        # Return block with full context but no highlights
        context_text = document_text[:CONTEXT_WINDOW_SIZE * 2]
        return VerificationBlock(
            celex_id=fetched_doc.celex_id,
            sections=[],
            title=title,
            source_url=fetched_doc.url,
            retrieved_at=fetched_doc.timestamp,
            html_with_highlights=f"<div class='verification-content verification-no-match'>"
                                f"<p><em>Warning: Could not locate exact text in source document. "
                                f"Please verify manually.</em></p><hr>"
                                f"{html.escape(context_text)}...</div>",
            match_count=0
        )

    # Sort matches by position
    all_matches.sort(key=lambda x: x[0])

    # Calculate combined context window that includes all matches
    first_match_start = all_matches[0][0]
    last_match_end = all_matches[-1][1]

    # Extract context around all matches
    context_text, _, _ = extract_context_window(
        document_text,
        first_match_start,
        last_match_end,
        CONTEXT_WINDOW_SIZE
    )

    # Recalculate match positions relative to context window
    context_start = max(0, first_match_start - CONTEXT_WINDOW_SIZE)
    relative_matches = [
        (start - context_start, end - context_start)
        for start, end in all_matches
        if start - context_start >= 0 and end - context_start <= len(context_text)
    ]

    # Generate highlighted HTML
    highlighted_html = create_highlighted_html(context_text, relative_matches)

    return VerificationBlock(
        celex_id=fetched_doc.celex_id,
        sections=[],  # Section tracking removed - matching by celex_id only
        title=title,
        source_url=fetched_doc.url,
        retrieved_at=fetched_doc.timestamp,
        html_with_highlights=highlighted_html,
        match_count=len(all_matches)
    )


# =============================================================================
# FASTAPI ROUTER
# =============================================================================

router = APIRouter(prefix="/checker", tags=["Source Verification"])


@router.post("/verify", response_model=VerifyResponse)
async def verify_response(request: VerifyRequest) -> VerifyResponse:
    """
    Parse LLM response to extract citations and determine URLs to fetch.

    This is the first step in the verification flow:
    1. Frontend sends the LLM response and contexts
    2. Backend parses citations and returns URLs for extension to fetch
    3. Frontend/extension fetches documents
    4. Frontend calls /checker/highlight with fetched content

    Args:
        request: Contains response_text and contexts array

    Returns:
        VerifyResponse with urls_to_fetch and chunks_to_highlight

    Example:
        POST /checker/verify
        {
            "response_text": "Under Article 6 [SOURCE:32016R0679:art_6], processing requires...",
            "contexts": [{"text": "Article 6 - Lawfulness...", "metadata": {"celex_id": "32016R0679"}}]
        }
    """
    logger.info(f"Verify request received. Response length: {len(request.response_text)}, Contexts: {len(request.contexts)}")

    # Step 1: Parse citations from response
    citations = parse_citations(request.response_text)
    logger.info(f"Found {len(citations)} unique citations")

    if not citations:
        # No citations found - return empty response
        return VerifyResponse(
            urls_to_fetch=[],
            chunks_to_highlight=[],
            citations_found=0
        )

    # Step 2: Match citations to chunks
    chunks_to_highlight = match_citations_to_chunks(citations, request.contexts)

    # Step 3: Determine unique documents to fetch
    doc_map = get_unique_documents(chunks_to_highlight)

    # Step 4: Build URLs to fetch
    urls_to_fetch = []
    for celex_id in doc_map.keys():
        url = build_eurlex_url(celex_id)
        urls_to_fetch.append(UrlToFetch(
            url=url,
            celex_id=celex_id
            # EXTENSIBILITY: Add other database fields here
        ))

    return VerifyResponse(
        urls_to_fetch=urls_to_fetch,
        chunks_to_highlight=chunks_to_highlight,
        citations_found=len(citations)
    )


@router.post("/highlight", response_model=HighlightResponse)
async def highlight_documents(request: HighlightRequest) -> HighlightResponse:
    """
    Generate highlighted HTML from fetched documents.

    This is the second step in the verification flow:
    1. Frontend/extension has fetched the documents
    2. Frontend sends fetched HTML + chunks to highlight
    3. Backend performs text matching and generates highlighted output

    Args:
        request: Contains fetched_documents and chunks_to_highlight

    Returns:
        HighlightResponse with verification_blocks ready for display

    Example:
        POST /checker/highlight
        {
            "fetched_documents": [{
                "url": "https://eur-lex.europa.eu/...",
                "html": "<html>...",
                "timestamp": "2026-01-02T10:30:00Z",
                "celex_id": "32016R0679"
            }],
            "chunks_to_highlight": [{
                "celex_id": "32016R0679",
                "chunk_text": "Article 6 - Lawfulness of processing..."
            }]
        }
    """
    logger.info(f"Highlight request received. Documents: {len(request.fetched_documents)}, Chunks: {len(request.chunks_to_highlight)}")

    if not request.fetched_documents:
        raise HTTPException(status_code=400, detail="No documents provided")

    # Group chunks by document
    doc_map = get_unique_documents(request.chunks_to_highlight)

    # Process each document
    verification_blocks = []
    total_highlights = 0

    for fetched_doc in request.fetched_documents:
        # Get chunks for this document
        chunks = doc_map.get(fetched_doc.celex_id, [])

        if not chunks:
            logger.warning(f"No chunks to highlight for document {fetched_doc.celex_id}")
            continue

        # Generate highlighted block
        block = process_document_for_highlighting(fetched_doc, chunks)

        if block:
            verification_blocks.append(block)
            total_highlights += block.match_count

    return HighlightResponse(
        verification_blocks=verification_blocks,
        total_documents=len(verification_blocks),
        total_highlights=total_highlights
    )


# =============================================================================
# HEALTH CHECK AND INFO ENDPOINTS
# =============================================================================

@router.get("/health")
async def health_check():
    """
    Health check endpoint for the checker module.
    """
    return {
        "status": "healthy",
        "module": "checker",
        "version": "1.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@router.get("/info")
async def checker_info():
    """
    Information about the checker module capabilities.

    EXTENSIBILITY: Update this when adding support for new databases.
    """
    return {
        "module": "Source Verification Checker",
        "version": "1.0.0",
        "supported_sources": [
            {
                "name": "EUR-Lex",
                "citation_format": "[SOURCE:celex_id]",
                "example": "[SOURCE:32016R0679]",
                "url_template": EURLEX_URL_TEMPLATE
            }
            # EXTENSIBILITY: Add entries for other supported databases
            # {
            #     "name": "US Code",
            #     "citation_format": "[SOURCE:USC:title:section]",
            #     "example": "[SOURCE:USC:17:107]"
            # }
        ],
        "context_window_size": CONTEXT_WINDOW_SIZE,
        "endpoints": {
            "/checker/verify": "Parse response and get URLs to fetch",
            "/checker/highlight": "Generate highlighted HTML from fetched documents",
            "/checker/health": "Health check",
            "/checker/info": "This endpoint"
        }
    }


# =============================================================================
# STANDALONE TESTING (when run directly)
# =============================================================================

if __name__ == "__main__":
    """
    Run standalone tests when executing this file directly.

    Usage: python checker.py

    This runs basic unit tests to verify the module works correctly.
    For full integration tests, see test_checker.py
    """
    print("=" * 60)
    print("CHECKER MODULE - STANDALONE TESTS")
    print("=" * 60)

    # Test 1: Citation parsing
    print("\n[TEST 1] Citation Parsing")
    test_response = """
    Under Article 6 of the GDPR [SOURCE:32016R0679], processing of personal data
    is only lawful if it meets one of the specified conditions. Additionally,
    Article 5 [SOURCE:32016R0679] outlines the core principles.
    The DSA [SOURCE:32022R2065] also has relevant provisions.
    """

    citations = parse_citations(test_response)
    print(f"  Input: Response with 3 citations (2 unique)")
    print(f"  Output: {citations}")
    assert len(citations) == 2, f"Expected 2 unique citations, got {len(citations)}"
    assert "32016R0679" in citations
    assert "32022R2065" in citations
    print("  PASSED")

    # Test 2: URL building
    print("\n[TEST 2] URL Building")
    url = build_eurlex_url("32016R0679")
    expected = "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32016R0679"
    print(f"  Input: 32016R0679")
    print(f"  Output: {url}")
    assert url == expected, f"URL mismatch"
    print("  PASSED")

    # Test 3: Text matching
    print("\n[TEST 3] Text Matching")
    doc_text = "This is a sample document. Article 6 - Lawfulness of processing. Personal data shall be processed lawfully."
    chunk_text = "Article 6 - Lawfulness of processing"
    matches = find_text_in_document(doc_text, chunk_text)
    print(f"  Document: {doc_text[:50]}...")
    print(f"  Chunk: {chunk_text}")
    print(f"  Matches: {matches}")
    assert len(matches) == 1, f"Expected 1 match, got {len(matches)}"
    assert matches[0] == (27, 63), f"Match position incorrect: {matches[0]}"
    print("  PASSED")

    # Test 4: HTML highlighting
    print("\n[TEST 4] HTML Highlighting")
    context = "Before text. HIGHLIGHT THIS. After text."
    highlights = [(13, 27)]
    html_output = create_highlighted_html(context, highlights)
    print(f"  Input: {context}")
    print(f"  Highlights: {highlights}")
    print(f"  Output: {html_output[:100]}...")
    assert '<mark class="verification-highlight">HIGHLIGHT THIS</mark>' in html_output
    print("  PASSED")

    # Test 5: Chunk to context matching
    print("\n[TEST 5] Citation to Chunk Matching")
    test_contexts = [
        ChunkContext(
            text="Article 6 - Lawfulness of processing...",
            metadata={"celex_id": "32016R0679", "title": "GDPR"}
        ),
        ChunkContext(
            text="Article 5 - Principles relating to processing...",
            metadata={"celex_id": "32016R0679", "title": "GDPR"}
        )
    ]
    test_citations = ["32016R0679", "32022R2065"]  # 32022R2065 doesn't exist in contexts

    chunks = match_citations_to_chunks(test_citations, test_contexts)
    print(f"  Citations: {test_citations}")
    print(f"  Available chunks: 2 GDPR chunks")
    print(f"  Matched: {len(chunks)} chunks")
    assert len(chunks) == 2, f"Expected 2 matches, got {len(chunks)}"
    assert all(c.celex_id == "32016R0679" for c in chunks)
    print("  PASSED")

    # Test 6: Document grouping
    print("\n[TEST 6] Document Grouping")
    test_chunks = [
        ChunkToHighlight(celex_id="32016R0679", chunk_text="Article 5...", title="GDPR"),
        ChunkToHighlight(celex_id="32016R0679", chunk_text="Article 6...", title="GDPR"),
        ChunkToHighlight(celex_id="32022R2065", chunk_text="Article 14...", title="DSA"),
    ]
    doc_map = get_unique_documents(test_chunks)
    print(f"  Input: 3 chunks from 2 documents")
    print(f"  Output: {list(doc_map.keys())}")
    assert len(doc_map) == 2, f"Expected 2 documents, got {len(doc_map)}"
    assert len(doc_map["32016R0679"]) == 2
    assert len(doc_map["32022R2065"]) == 1
    print("  PASSED")

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED")
    print("=" * 60)
    print("\nTo run with FastAPI:")
    print("  uvicorn checker:router --reload")
    print("\nOr import the router in your main app:")
    print("  from checker import router as checker_router")
    print("  app.include_router(checker_router)")
