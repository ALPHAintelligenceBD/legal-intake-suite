# RAG System Analysis Report

## Executive Summary

This report analyzes the RAG (Retrieval-Augmented Generation) system in `app.py`, identifying issues that affect output quality and recommending improvements.

**Critical Finding**: The system stores rich metadata from CSV columns but never shows it to the LLM, severely limiting answer quality.

---

## Part 1: Expected System Output

### What the System Should Do

1. **Ingest** EUR-Lex legal documents (CSV with CELEX IDs and full text)
2. **Chunk** documents into searchable segments (~1000 chars)
3. **Embed** chunks using `nomic-embed-text` for semantic search
4. **Retrieve** relevant chunks based on user queries
5. **Generate** answers using `llama3.1:8b` with retrieved context

### Expected Query Flow

```
User Query → Embed Query → Search ChromaDB → Retrieve Top-K Chunks → Build Context → LLM Generation → Answer
```

### Example Expected Output

**Query**: "What are the main obligations in regulation 32024R1689?"

**Expected Answer**:
```
Based on the AI Act (Regulation 32024R1689), the main obligations include:

1. Risk classification of AI systems (Article 6)
2. Conformity assessment for high-risk AI (Article 43)
3. Transparency requirements for AI systems (Article 52)
...

[Sources: CELEX 32024R1689, Articles 6, 43, 52]
```

---

## Part 2: Critical Issues Affecting Output Quality

### Issue #1: Metadata Not Passed to LLM (HIGH IMPACT)

**Location**: `app.py` lines 665-671

**Problem**: CSV columns like `title`, `document_type`, `date`, `subject_matter`, etc. are stored as metadata but NEVER shown to the LLM.

**Current Code**:
```python
context_blocks = []
for ctx in contexts:
    celex = ctx["metadata"].get("celex_id") or ctx["metadata"].get("CELEX")
    citation = f"[{celex}]" if celex else ""
    context_blocks.append(f"{citation}\n{ctx['text']}")  # Only text!
```

**What LLM Sees**:
```
[32024R1689]
Article 3 definitions... (raw text only)
```

**What LLM Should See**:
```
[CELEX: 32024R1689]
Title: Artificial Intelligence Act
Document Type: Regulation
Date: 2024-06-13
Subject Matter: Artificial intelligence, Consumer protection

Article 3 definitions...
```

**Impact**:
- LLM cannot reference document titles in answers
- Cannot provide proper citations with dates
- Cannot understand document type (Regulation vs Directive vs Decision)
- Loses important context about what the document covers

---

### Issue #2: No Chunk Overlap in CSV Processing (MEDIUM IMPACT)

**Location**: `app.py` lines 264-288 (`chunk_at_celex_boundary`)

**Problem**: CSV chunking splits text at exactly 1000 characters with NO overlap.

**Comparison**:
| File Type | Chunk Size | Overlap |
|-----------|------------|---------|
| PDF/TXT | 1000 chars | 150 chars |
| CSV | 1000 chars | **0 chars** |

**Example of Problem**:
```
Original: "...the obligation to ensure transparency shall apply to all providers..."

Chunk 1: "...the obligation to ensure trans"
Chunk 2: "parency shall apply to all providers..."
```

**Impact**:
- Words/sentences split mid-way
- Semantic meaning lost at chunk boundaries
- Retrieval misses relevant content

---

### Issue #3: Weak System Prompt (MEDIUM IMPACT)

**Location**: `app.py` lines 66-70

**Current Prompt**:
```python
SYSTEM_PROMPT = (
    "Answer strictly from the provided CONTEXT. "
    "If the answer isn't in context, say you don't have enough information. "
    "Include CELEX identifiers when present."
)
```

**Problems**:
- No instruction on answer format
- No guidance on legal terminology
- No instruction to cite specific articles
- No guidance on handling multiple documents
- No instruction on confidence levels

**Better Prompt Example**:
```python
SYSTEM_PROMPT = """You are a legal research assistant specializing in EU law.

Instructions:
1. Answer ONLY from the provided CONTEXT - never use external knowledge
2. Structure answers with clear sections when appropriate
3. Always cite specific articles (e.g., "Article 3(1)")
4. Include CELEX identifiers for traceability
5. If information is incomplete, state what's missing
6. Use precise legal terminology from the source documents
7. When multiple documents are relevant, compare/contrast them

If the context doesn't contain the answer, respond:
"The provided documents do not contain sufficient information to answer this question."
"""
```

---

### Issue #4: No Source Attribution in Context (MEDIUM IMPACT)

**Problem**: When multiple chunks are retrieved, the LLM doesn't know which text came from which source.

**Current Context Format**:
```
[32024R1689]
Article 3 defines AI systems as...

---

[32024R1689]
Article 6 establishes risk categories...

---

[32019R0881]
Cybersecurity requirements include...
```

**Better Format**:
```
=== Source 1 ===
CELEX: 32024R1689
Title: Artificial Intelligence Act
Chunk: 3 of 245 (Beginning of document)

Article 3 defines AI systems as...

=== Source 2 ===
CELEX: 32024R1689
Title: Artificial Intelligence Act
Chunk: 45 of 245 (Middle of document)

Article 6 establishes risk categories...
```

**Impact**: LLM can better synthesize information and provide accurate citations.

---

### Issue #5: Simplistic Answer Guardrail (LOW-MEDIUM IMPACT)

**Location**: `app.py` lines 674-692

**Problem**: The guardrail checks for specific keywords to determine if content is "substantive":

```python
has_legal_content = any(
    any(keyword in ctx["text"].lower()
        for keyword in ["shall", "obligation", "objective", "prohibit", "require", "must"])
    for ctx in contexts
)
```

**Issues**:
- Too restrictive - rejects valid queries about definitions, scope, exceptions
- Keyword-based approach misses semantic meaning
- Could reject questions about "Article 1 - Subject matter" (no "shall")

---

### Issue #6: Hardcoded Query Expansion (LOW IMPACT)

**Location**: `app.py` lines 574-577

**Current Code**:
```python
if any(term in query_lower for term in ["main obligation", "objectives", "summarize", "obligation in"]):
    query_boosted += " Article Articles obligations shall scope objective purpose requirements"
```

**Problems**:
- Only triggers on specific phrases
- Static keyword injection
- Doesn't adapt to query intent

---

## Part 3: Ingestion Issues (Brief Summary)

Already covered in detail in `INGESTION_REPORT.md`:

| Issue | Impact | Fix |
|-------|--------|-----|
| Batch size 718,385 > max 5,461 | Crashes on large files | Batch writes (5000/batch) |
| No progress logging | No feedback during ingestion | Log every 1000 rows |
| All data in memory | 3.3 GB RAM usage | Stream processing |

---

## Part 4: Missing Features

### Feature #1: No Conversation History

**Current**: Each query is independent
**Missing**: Follow-up questions, clarifications, "tell me more about Article 6"

### Feature #2: No Reranking

**Current**: Raw cosine distance ranking only
**Missing**: Cross-encoder reranking for better relevance

### Feature #3: No Hybrid Search

**Current**: Semantic search only (with CELEX filter)
**Missing**: BM25 keyword search combined with semantic

### Feature #4: No Chunk Position Context

**Current**: Chunks are anonymous text blocks
**Missing**: "This is from the beginning/middle/end of the document"

### Feature #5: No Answer Confidence Score

**Current**: Always returns an answer
**Missing**: Confidence score based on retrieval distance

---

## Part 5: Prioritized Recommendations

### Tier 1: Critical Fixes (Do First)

| # | Issue | Effort | Impact |
|---|-------|--------|--------|
| 1 | Pass metadata to LLM context | Low | **Very High** |
| 2 | Fix batch ingestion (already reported) | Medium | **Critical** |
| 3 | Add chunk overlap for CSV | Low | Medium |

### Tier 2: High-Value Improvements

| # | Issue | Effort | Impact |
|---|-------|--------|--------|
| 4 | Improve system prompt | Low | High |
| 5 | Better source attribution in context | Low | Medium |
| 6 | Add progress logging | Low | Medium |

### Tier 3: Advanced Enhancements

| # | Feature | Effort | Impact |
|---|---------|--------|--------|
| 7 | Add conversation history | Medium | High |
| 8 | Implement reranking | Medium | High |
| 9 | Add hybrid search (BM25 + semantic) | High | High |
| 10 | Async/parallel embedding | High | Medium |

---

## Part 6: Implementation Guide for Top Issue

### Fix #1: Pass Metadata to LLM Context

**Current Code** (`app.py` lines 665-671):
```python
context_blocks = []
for ctx in contexts:
    celex = ctx["metadata"].get("celex_id") or ctx["metadata"].get("CELEX")
    citation = f"[{celex}]" if celex else ""
    context_blocks.append(f"{citation}\n{ctx['text']}")
```

**Improved Code**:
```python
context_blocks = []
for idx, ctx in enumerate(contexts, 1):
    meta = ctx["metadata"]

    # Build rich header with available metadata
    header_parts = [f"=== Source {idx} ==="]

    if meta.get("CELEX"):
        header_parts.append(f"CELEX: {meta['CELEX']}")
    if meta.get("title"):
        header_parts.append(f"Title: {meta['title']}")
    if meta.get("document_type"):
        header_parts.append(f"Type: {meta['document_type']}")
    if meta.get("date"):
        header_parts.append(f"Date: {meta['date']}")
    if meta.get("subject_matter"):
        header_parts.append(f"Subject: {meta['subject_matter']}")

    # Add chunk position info
    chunk_idx = meta.get("chunk_index", 0)
    header_parts.append(f"Chunk: {chunk_idx + 1}")

    header = "\n".join(header_parts)
    context_blocks.append(f"{header}\n\n{ctx['text']}")
```

**Result**: LLM now sees document title, type, date, and subject for every chunk.

---

## Part 7: Quick Wins Summary

Changes that take <30 minutes but significantly improve output:

1. **Pass metadata to context** - LLM can cite titles and dates
2. **Improve system prompt** - Better structured answers
3. **Add 150-char overlap to CSV chunking** - No split words
4. **Log progress during ingestion** - User feedback

---

## Appendix: Code Quality Notes

### Good Practices Already Present

- ✅ CELEX detection and filtering
- ✅ Metadata storage per chunk
- ✅ Error handling with HTTPException
- ✅ Startup model validation
- ✅ Query expansion for legal terms

### Code Smells

- ❌ Magic numbers (1000, 150, 5461) should be constants
- ❌ Duplicate CELEX field names (`celex_id`, `CELEX`, `celex_raw`)
- ❌ Long functions (ingest_csv is 116 lines)
- ❌ No type hints for return values in some functions

---

## Conclusion

The most impactful improvement is **passing metadata to the LLM context**. This single change will dramatically improve answer quality by allowing the LLM to:

- Reference document titles ("The AI Act states...")
- Provide proper citations with dates
- Understand document types
- Give more contextual answers

Combined with fixing the ingestion batch limit and improving the system prompt, these three changes will transform the system's output quality.

---

*Report generated: 2025-11-20*
