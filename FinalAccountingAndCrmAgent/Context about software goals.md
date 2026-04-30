# RAG System - Comprehensive Technical Documentation

> **Version**: 3.2.0  
> **Last Updated**: 2026-01-05  
> **Purpose**: This document serves as the authoritative technical reference for the RAG (Retrieval-Augmented Generation) legal research system. It is designed to provide full context for LLMs when building new features.

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Core Architecture](#2-core-architecture)
3. [Feature Modules](#3-feature-modules)
   - [SLS Search](#31-sls-search-semantic-law-search)
   - [Billable Hour Report](#32-billable-hour-report-bhr)
   - [Context Aggregator](#33-context-aggregator-long-term-context)
   - [Document Assistant](#34-document-assistant-future)
4. [Backend Components](#4-backend-components)
5. [Frontend Components](#5-frontend-components)
6. [Chrome Extension](#6-chrome-extension-billable-hours-tracker)
7. [Database Architecture](#7-database-architecture)
8. [API Reference](#8-api-reference)
9. [Query Processing Pipeline](#9-query-processing-pipeline)
10. [Models and ML Components](#10-models-and-ml-components)
11. [Configuration Reference](#11-configuration-reference)
12. [Inter-Component Communication](#12-inter-component-communication)

---

## 1. System Overview

The RAG System is a comprehensive legal research platform designed for EU law practitioners. It combines semantic search over legal documents with conversational AI capabilities, activity tracking for billing, and personalized context management.

### Core Capabilities

| Feature | Status | Description |
|---------|--------|-------------|
| **SLS Search** | ✅ Active | Semantic search over EU legal corpus with LLM-powered answer generation |
| **Billable Hour Report** | ✅ Active | Chrome extension-based activity tracking with automated report generation |
| **Context Aggregator** | ✅ Active | Per-user long-term memory (profile, rules, facts) for personalized responses |
| **Document Assistant** | 🔮 Planned | General-purpose legal assistant with custom system prompts |

### Technology Stack

- **Backend Framework**: FastAPI (Python)
- **Vector Database**: ChromaDB (lawDB for legal corpus, lawyerDB for user documents)
- **LLM Inference**: Ollama with Llama 3.1:8b
- **Embeddings**: BGE-M3 (GGUF format via llama-cpp-python)
- **Speech-to-Text**: Whisper large-v3 (pywhispercpp with CUDA)
- **Relational Database**: SQLite (conversation history, billable hours, user data)
- **Frontend**: Next.js with TypeScript
- **Browser Extension**: Chrome Manifest V3

---

## 2. Core Architecture

### High-Level Component Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              FRONTEND LAYER                                  │
├─────────────────────────────────────────────────────────────────────────────┤
│  ┌──────────────────────┐    ┌────────────────────────────────────────┐     │
│  │   Next.js Frontend   │    │      Chrome Extension (BHR)            │     │
│  │   (rag-frontend/)    │    │      (billable-hours-extension/)       │     │
│  │                      │    │                                        │     │
│  │  - Chat Interface    │    │  - Activity Snapshots                  │     │
│  │  - Context Settings  │    │  - Case Selection                      │     │
│  │  - ASR Microphone    │    │  - Blocklist Management                │     │
│  │  - Auth UI           │    │  - Auth (synced with frontend)         │     │
│  └──────────┬───────────┘    └───────────────────┬────────────────────┘     │
└─────────────┼────────────────────────────────────┼──────────────────────────┘
              │                                    │
              │              HTTP/REST             │
              ▼                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              SLSMAIN.py - FastAPI Server                     │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────┐ │
│  │ auth_router │  │ bhr_router  │  │checker_router│  │  Core Endpoints    │ │
│  │ /auth/*     │  │ /bhr/*      │  │ /checker/*  │  │  /search, /ingest  │ │
│  └─────────────┘  └─────────────┘  └─────────────┘  │  /asr/*, /context/*│ │
│                                                      └─────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────┘
              │                                    │
              ▼                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           DATA & MODEL LAYER                                 │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌───────────────────┐  ┌───────────────────┐  ┌───────────────────────────┐│
│  │     ChromaDB      │  │      SQLite       │  │        Ollama             ││
│  │                   │  │                   │  │                           ││
│  │ • lawDB           │  │ • conversation_   │  │ • Llama 3.1:8b (LLM)      ││
│  │   (legal corpus)  │  │   history.db      │  └───────────────────────────┘│
│  │                   │  │                   │                                │
│  │ • lawyerDB        │  │ • lg5_billable_   │  ┌───────────────────────────┐│
│  │   (user facts)    │  │   tracker.db      │  │   BGE-M3 Embedder         ││
│  │                   │  │                   │  │   (llama-cpp-python)      ││
│  │ • per-user        │  │ • per-user        │  └───────────────────────────┘│
│  │   context DBs     │  │   sqlite files    │                                │
│  └───────────────────┘  └───────────────────┘  ┌───────────────────────────┐│
│                                                 │   Whisper ASR             ││
│                                                 │   (pywhispercpp GPU)      ││
│                                                 └───────────────────────────┘│
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Feature Modules

### 3.1 SLS Search (Semantic Law Search)

**Purpose**: Answer legal queries from lawyers by retrieving relevant chunks from the lawDB vector database and generating comprehensive answers using LLM inference.

#### Workflow Overview

1. **Query Reception**: User submits query via frontend or API
2. **Query Refinement**: Ambiguous follow-up queries are rewritten using conversation history
3. **Query Decomposition**: Multi-entity comparison queries are split into sub-queries
4. **Retrieval**: Relevant chunks are retrieved from ChromaDB (lawDB)
5. **Context Assembly**: Long-term user context is merged with retrieved chunks
6. **LLM Generation**: Llama 3.1:8b generates answer with source citations
7. **History Save**: Q&A pair is saved to conversation history

#### Key Components

| Component | File | Responsibility |
|-----------|------|----------------|
| Main API | `SLSMAIN.py` | FastAPI endpoints, orchestration |
| Query Refiner | `sls_shortcontext_checker.py` | Resolves pronouns/demonstratives using history |
| Query Decomposer | `sls_multiquery_checker.py` | Splits multi-entity comparison queries |
| History Manager | `history_manager.py` | SQLite-based conversation storage |
| Long-Term Context | `LngCntxt.py` | 3-tier user context (profile, rules, facts) |

#### Law Pattern Matching

The system includes regex patterns to map query mentions to CELEX identifiers for scoped retrieval:

- **GDPR**: `gdpr|general data protection|regulation 2016/679` → `32016R0679`
- **DSA**: `digital services act|dsa` → `32022R2065`
- **DMA**: `digital markets act|dma` → `32022R1925`
- **AI Act**: `ai act|artificial intelligence act` → `32024R1689`
- Plus 30+ additional regulations covering sustainability, finance, products, IP, etc.

#### Retrieval Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `k` | 64 | Number of chunks to retrieve |
| General distance threshold | 0.4 | Reject if best chunk distance > 0.4 |
| Annex query threshold | 0.35 | Stricter threshold for tabular data queries |

#### Query Boosting

Queries are automatically boosted based on content type:
- **Obligation queries**: Append `Article Articles obligations shall scope objective purpose requirements`
- **Annex/Table queries**: Append `Annex Table threshold value limit Section entry criteria specification`

---

### 3.2 Billable Hour Report (BHR)

**Purpose**: Automatically track lawyer activity in the browser and generate professional billing reports using LLM summarization.

#### Core Functionality

1. **Activity Tracking**: Chrome extension captures snapshots of open tabs every 5 minutes
2. **Case Assignment**: Activities are assigned to specific legal cases/matters
3. **Blocklist Filtering**: Personal/non-work sites are excluded from tracking
4. **Report Generation**: LLM summarizes activities into professional billing narratives

#### Components

| Component | File | Responsibility |
|-----------|------|----------------|
| Backend Router | `bhr_router.py` | Authentication, case CRUD, activity storage, report generation |
| Chrome Extension | `billable-hours-extension/` | Tab capture, API communication, local state |
| Frontend API Client | `ragApi.ts` | TypeScript client for all BHR endpoints |

#### Data Flow

```
Chrome Extension                 Backend (bhr_router.py)                Database
      │                                    │                                │
      │  ── POST /auth/login ──────────►  │                                │
      │  ◄── JWT Token ─────────────────  │                                │
      │                                    │                                │
      │  ── POST /bhr/activity ─────────► │ ── INSERT activity_snapshots ─►│
      │  (every 5 min snapshot)           │                                │
      │                                    │                                │
      │  ── POST /bhr/reports/generate ─► │ ── Query snapshots ────────────│
      │                                    │ ── Call Ollama for summary     │
      │  ◄── Report JSON ────────────────  │ ── INSERT billable_reports ──►│
```

#### Activity Snapshot Structure

Each snapshot captured by the extension contains:
- `timestamp`: ISO format timestamp
- `case_id`: Currently selected case or "UNASSIGNED"
- `snapshot_interval_seconds`: Default 300 (5 minutes)
- `open_tabs`: Array of tab data:
  - `url`: Page URL
  - `title`: Page title
  - `main_headings`: H1/H2 headings extracted via content script
  - `meta_description`: Page meta description
  - `snippet`: First 500 chars of visible text

#### Default Blocklist Domains

Personal sites excluded from tracking:
`gmail.com`, `outlook.com`, `yahoo.com`, `facebook.com`, `twitter.com`, `instagram.com`, `youtube.com`, `netflix.com`, `spotify.com`, `amazon.com`, `ebay.com`, `linkedin.com`, `reddit.com`, `tiktok.com`, `twitch.tv`, `pinterest.com`, `whatsapp.com`, etc.

---

### 3.3 Context Aggregator (Long-Term Context)

**Purpose**: Allow users to personalize their experience with custom instructions, profile information, and uploaded documents that persist across sessions.

#### 3-Tier Architecture

| Tier | Type | Storage | Description |
|------|------|---------|-------------|
| **Tier 1** | Profile | SQLite | User identity: role, jurisdiction, preferred tone |
| **Tier 2** | Standing Orders | SQLite | Behavioral rules (e.g., "Always cite recitals") |
| **Tier 3** | Global Facts | ChromaDB (lawyerDB) | Semantic memory from uploaded documents |

#### Storage Structure

Each user gets isolated storage:
```
long_term_data/
└── {user_id}/
    ├── user_data.db          # SQLite: profile + standing orders
    └── facts_chroma/         # ChromaDB: embedded fact chunks
```

#### Context Assembly Process

When processing a search request:

1. **Profile Retrieval**: Load user's role, jurisdiction, tone from SQLite
2. **Rules Retrieval**: Load all standing orders (fixed behavioral rules)
3. **Facts Retrieval**: Semantic search over user's ChromaDB collection using query
4. **Context String**: Format all tiers into a single context block for LLM prompt

#### Fact Ingestion

Users can add facts via:
- **Text Input**: Direct text notes via API
- **File Upload**: PDF, DOCX, TXT documents (chunked and embedded)

Files are processed through `ingestion_qwen3.py` for text extraction, then chunked with overlap and embedded into the user's personal ChromaDB collection.

---

### 3.4 Document Assistant (Future)

**Purpose**: General-purpose legal assistant for broad Q&A with custom system prompts.

#### Planned Features

- Standalone chat interface (not requiring legal corpus)
- Custom system prompt configuration per user
- Integration with long-term context (profile, rules)
- Uses Llama 3.1:8b for inference
- Separate from SLS Search workflow

#### Implementation Notes

- Will leverage existing `LngCntxt.py` for user context
- System prompts stored in user profile or separate table
- May share authentication with existing auth_router

---

## 4. Backend Components

### 4.1 SLSMAIN.py - Main Application

The central FastAPI application that orchestrates all system components.

#### Mounted Routers

| Router | Prefix | Purpose |
|--------|--------|---------|
| `auth_router` | `/auth` | User authentication (JWT-based) |
| `bhr_router` | `/bhr` | Billable hours features |
| `checker_router` | `/checker` | Source verification |

#### Core Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/search` | POST | Main RAG search with context injection |
| `/ingest` | POST | Upload files to lawDB |
| `/ingest-html-dir` | POST | Batch ingest HTML directory (background) |
| `/asr/transcribe` | POST | Speech-to-text via Whisper |
| `/asr/status` | GET | ASR service status |
| `/health` | GET | System health check |

#### Context CRUD Endpoints

| Endpoint | Methods | Description |
|----------|---------|-------------|
| `/context/profile` | GET/POST/DELETE | User profile management |
| `/context/rules` | GET/POST | Standing orders |
| `/context/rules/{rule_id}` | PUT/DELETE | Individual rule operations |
| `/context/facts/text` | POST | Ingest text fact |
| `/context/facts/file` | POST | Upload file as facts |
| `/context/facts` | GET | List user facts |
| `/context/facts/{chunk_id}` | DELETE | Delete specific fact |
| `/context/assemble` | POST | Assemble full context |
| `/context/stats` | GET | Context statistics |

---

### 4.2 bhr_router.py - Billable Hours Router

Handles authentication and billable hours tracking.

#### Authentication Endpoints (/auth/*)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/auth/register` | POST | Create new account |
| `/auth/login` | POST | Authenticate and get JWT |
| `/auth/logout` | POST | Clear auth cookies |
| `/auth/refresh` | POST | Refresh access token |
| `/auth/me` | GET | Get current user profile |
| `/auth/check` | GET | Check authentication status |

#### BHR Endpoints (/bhr/*)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/bhr/health` | GET | BHR service health |
| `/bhr/cases` | GET/POST | List/create cases |
| `/bhr/cases/{case_id}` | GET/PUT/DELETE | Case CRUD |
| `/bhr/extension/cases` | GET | Active cases for extension dropdown |
| `/bhr/activity` | GET/POST | List/record activity snapshots |
| `/bhr/activity/{id}` | DELETE | Delete snapshot |
| `/bhr/activity/{id}/reassign` | PUT | Reassign to different case |
| `/bhr/blocklist` | GET | Get user's blocklist |
| `/bhr/blocklist/add` | POST | Add domain to blocklist |
| `/bhr/blocklist/remove` | POST | Remove domain from blocklist |
| `/bhr/blocklist/reset` | POST | Reset to default blocklist |
| `/bhr/reports/generate` | POST | Generate billing report |
| `/bhr/reports` | GET | List generated reports |
| `/bhr/reports/{id}` | GET | Get specific report |

---

### 4.3 sls_shortcontext_checker.py - Query Refiner

Resolves ambiguous follow-up queries using conversation history.

#### Problem Solved

Users often ask follow-ups like:
- "What about its Article 5?" → Needs: "What are the requirements of Article 5 in the Digital Services Act?"
- "The second one" → Needs to identify the second item from a previous list

#### Detection Patterns

The module detects when refinement is needed by matching:
- Pronouns: `it`, `its`, `this`, `that`, `these`, `those`
- Relative references: `the same`, `the previous`, `the above`
- Ordinal references: `the first/second/third one`, `number 2`, `the latter`
- Short queries (<5 words) with existing history

#### Processing Flow

1. **Fast-path check**: If no history or query is clearly standalone, return unchanged
2. **LLM refinement**: Call Llama 3.1:8b with specialized prompt to rewrite query
3. **Output cleaning**: Remove LLM artifacts, prefixes, quotes

---

### 4.4 sls_multiquery_checker.py - Query Decomposer

Handles multi-entity comparison queries by splitting them into sub-queries.

#### Use Cases

- "Compare GDPR and DSA consent requirements" → Two separate retrieval queries
- "What are the differences between MiFID II and MiFIR?" → Parallel retrieval

#### LLM Adapters

The module provides adapters for different LLM backends:
- `OllamaAdapter`: For local Ollama server
- `OpenAIAdapter`: For OpenAI-compatible APIs
- `GenericLLMAdapter`: Auto-detects client interface

#### Output Structure

```python
{
    "metadata": {"needs_decomposition": True, "entity_count": 2},
    "entities": [
        {"id": "entity_0", "mention": "GDPR", "reformulated_query": "..."},
        {"id": "entity_1", "mention": "DSA", "reformulated_query": "..."}
    ],
    "final_compare_query": {"reformulated_query": "Compare the following..."}
}
```

---

### 4.5 history_manager.py - Conversation History

SQLite-based storage for conversation Q&A pairs.

#### Database Schema

```sql
CREATE TABLE conversation_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    turn_number INTEGER NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

#### Key Features

- **Per-case isolation**: Each legal case has separate history
- **Sliding window**: Returns most recent N turns (default 15)
- **Turn numbering**: Auto-incrementing within each case
- **Formatted output**: Builds history string for LLM prompts

---

### 4.6 LngCntxt.py - Long-Term Context Manager

Manages the 3-tier user context system.

#### Classes

| Class | Description |
|-------|-------------|
| `UserProfile` | Profile data (role, jurisdiction, tone) |
| `StandingOrder` | Behavioral rule with ID and text |
| `GlobalFact` | Retrieved fact chunk from ChromaDB |
| `LongTermContextManager` | Per-user manager with all operations |
| `LongTermContextManagerFactory` | Creates/caches managers for users |

#### Key Operations

- `upsert_profile()`: Create/update user profile
- `add_standing_order()`: Add behavioral rule
- `ingest_fact_text()` / `ingest_fact_file()`: Add facts to semantic memory
- `assemble_context()`: Combine all tiers for LLM prompt

---

### 4.7 asr_whisper.py - Speech-to-Text

GPU-accelerated Whisper ASR for voice input.

#### Configuration

- **Model**: Whisper large-v3 (GGUF format)
- **Library**: pywhispercpp (whisper.cpp CUDA bindings)
- **Sample rate**: 16kHz mono (required by Whisper)

#### Processing Flow

1. Receive audio bytes (WebM, MP3, WAV, etc.)
2. Save to temp file
3. Convert to 16kHz mono WAV using FFmpeg
4. Transcribe with Whisper
5. Combine segments and return text

---

### 4.8 checker.py - Source Verification

Enables one-click source verification for LLM-generated answers, allowing lawyers to verify that cited legal texts actually contain the information referenced.

#### Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/checker/verify` | POST | Parse response for citations, match to contexts, return URLs |
| `/checker/highlight` | POST | Generate HTML with highlighted source text (optional) |
| `/checker/health` | GET | Checker module health |
| `/checker/info` | GET | Module capabilities |

#### Citation Format

The LLM is instructed (via SYSTEM_PROMPT) to cite sources using:
```
[SOURCE:celex_id]
```
Example: `[SOURCE:32016R0679]` for GDPR

The checker extracts these citations, matches them to retrieved chunks by CELEX ID, and coordinates with the browser extension to open and highlight sources.

#### Verification Workflow

```
Frontend (Message.tsx)                  Backend (checker.py)                     Extension
        │                                       │                                    │
        │ User clicks "Verify"                  │                                    │
        │ ─────────────────────────────►        │                                    │
        │    POST /checker/verify               │                                    │
        │    {response_text, contexts}          │                                    │
        │                                       │                                    │
        │                                       │ 1. parse_citations(response_text)  │
        │                                       │    → ["32016R0679", "32022R2065"]  │
        │                                       │                                    │
        │                                       │ 2. match_citations_to_chunks()     │
        │                                       │    → Filter to chunks where        │
        │                                       │      celex_id matches              │
        │                                       │                                    │
        │                                       │ 3. Build EUR-Lex URLs              │
        │ ◄─────────────────────────────        │                                    │
        │    {urls_to_fetch,                    │                                    │
        │     chunks_to_highlight}              │                                    │
        │                                       │                                    │
        │ window.postMessage(                   │                                    │
        │   'RAG_VERIFY_SOURCE', verifications) │                                    │
        │ ─────────────────────────────────────────────────────────────────────────► │
        │                                       │                                    │
        │                                       │         content.js forwards to     │
        │                                       │         background.js              │
        │                                       │                                    │
        │                                       │         For each verification:     │
        │                                       │         1. chrome.tabs.create(url) │
        │                                       │         2. Wait for page load      │
        │                                       │         3. window.find(chunkText)  │
        │                                       │         4. Show overlay result     │
        │                                       │                                    │
        │ ◄─────────────────────────────────────────────────────────────────────────│
        │   'RAG_VERIFY_COMPLETE'               │                                    │
        │   {results: [{celexId, found}]}       │                                    │
        │                                       │                                    │
        │ Update button: "Found" / "Not Found"  │                                    │
```

#### Key Functions

| Function | Purpose |
|----------|---------|
| `parse_citations(response_text)` | Regex to extract `[SOURCE:xxx]` patterns |
| `match_citations_to_chunks(citations, contexts)` | Match citations to context CELEX IDs |
| `build_eurlex_url(celex_id)` | Generate EUR-Lex HTML URL |
| `get_unique_documents(chunks)` | Deduplicate URLs for same CELEX |
| `process_document_for_highlighting(doc, chunks)` | Generate highlighted HTML (optional) |

#### Verification States (Frontend UI)

| State | Button Color | Icon | Description |
|-------|--------------|------|-------------|
| Ready | Purple | ✓ | Not yet verified |
| Verifying | Purple | Spinner | Waiting for extension |
| Found | Green | ✓ | Text located on EUR-Lex |
| Not Found | Orange | ! | Text not found on page |
| Error | Red | ! | Extension timeout or failure |

#### Anti-Hallucination Measures

The SYSTEM_PROMPT includes strict citation rules:
1. Only cite CELEX IDs that appear in chunk headers
2. Never invent or guess CELEX IDs
3. If a chunk mentions a regulation but is FROM a different CELEX, cite the chunk's CELEX
4. If no source found, state without citation or note it's not in provided contexts

---


## 5. Frontend Components

### 5.1 Architecture

The frontend is a Next.js application with TypeScript.

#### Directory Structure

```
rag-frontend/
├── app/
│   ├── layout.tsx              # Root layout with providers
│   ├── page.tsx                # Main chat page
│   └── globals.css             # Global styles
├── components/
│   ├── auth/                   # Authentication components
│   ├── chat/                   # Chat interface components
│   ├── layout/                 # Layout components
│   ├── ui/                     # Reusable UI components
│   └── views/                  # Page-level views
├── lib/
│   ├── constants/              # App constants
│   └── hooks/                  # Custom React hooks
├── types/                      # TypeScript type definitions
├── ragApi.ts                   # API client service
└── utils.ts                    # Utility functions
```

### 5.2 ragApi.ts - API Client

TypeScript service class that handles all backend communication.

#### Service Categories

| Category | Methods |
|----------|---------|
| **RAG Core** | `search()`, `health()`, `ingest()` |
| **ASR** | `transcribeAudio()`, `getASRStatus()` |
| **Profile (Tier 1)** | `getProfile()`, `upsertProfile()`, `deleteProfile()` |
| **Rules (Tier 2)** | `getRules()`, `addRule()`, `updateRule()`, `deleteRule()` |
| **Facts (Tier 3)** | `getFacts()`, `addFactText()`, `uploadFactFile()`, `deleteFact()` |
| **Auth** | `login()`, `register()`, `logout()`, `checkAuth()`, `getMe()`, `refreshToken()` |
| **Cases** | `getCases()`, `createCase()`, `updateCase()`, `archiveCase()` |
| **Reports** | `generateReport()`, `getReports()`, `getReport()` |
| **Activity** | `getActivity()`, `reassignActivity()`, `deleteActivity()` |

#### Authentication

All authenticated requests use `credentials: 'include'` to send HTTP-only cookies set by the backend.

---

## 6. Chrome Extension (Billable Hours Tracker)

### 6.1 Architecture

Chrome Manifest V3 extension for activity tracking.

#### Files

| File | Purpose |
|------|---------|
| `manifest.json` | Extension configuration |
| `background.js` | Service worker (main logic) |
| `content.js` | DOM data extraction script |
| `popup.html/js/css` | Extension popup UI |
| `options.html/js` | Settings page |

### 6.2 State Management

Extension state stored in `chrome.storage.local`:
- `authToken`: JWT access token
- `userEmail`, `userId`: User identity
- `isTracking`: Tracking enabled flag
- `selectedCaseId`: Currently selected case
- `blocklist`: Array of blocked domains

### 6.3 Message Types

Extension uses message passing between popup and background:

| Message | Direction | Purpose |
|---------|-----------|---------|
| `LOGIN` | Popup → Background | Authenticate user |
| `LOGOUT` | Popup → Background | Clear auth state |
| `GET_STATE` | Popup → Background | Get current state |
| `START_TRACKING` / `STOP_TRACKING` | Popup → Background | Toggle tracking |
| `SET_CASE` | Popup → Background | Select active case |
| `CAPTURE_SNAPSHOT` | Popup → Background | Force immediate snapshot |
| `VERIFY_AUTH` | Popup → Background | Check auth with backend |
| `SNAPSHOT_CAPTURED` | Background → Popup | Notify successful capture |
| `AUTH_EXPIRED` | Background → Popup | Token invalid |

### 6.4 Snapshot Capture Flow

1. Alarm fires every N minutes (configurable, default 1 minute for testing)
2. Query all open browser tabs
3. Filter out incognito, chrome://, and blocked domains
4. For each valid tab, extract DOM data via content script
5. Build snapshot payload
6. POST to `/bhr/activity` endpoint
7. Notify popup of success/failure

### 6.5 Source Verification (Extension Integration)

The extension also handles source verification for the RAG system, enabling one-click verification of LLM-cited sources.

#### Message Flow

```
Frontend                     content.js                    background.js               EUR-Lex Tab
   │                             │                              │                           │
   │ window.postMessage(         │                              │                           │
   │   'RAG_VERIFY_SOURCE',      │                              │                           │
   │   {verifications:[...]})    │                              │                           │
   │ ───────────────────────────►│                              │                           │
   │                             │ chrome.runtime.sendMessage(  │                           │
   │                             │   'source_link_generator',   │                           │
   │                             │   {verifications})           │                           │
   │                             │─────────────────────────────►│                           │
   │                             │                              │                           │
   │                             │                              │ chrome.tabs.create(url)   │
   │                             │                              │──────────────────────────►│
   │                             │                              │                           │
   │                             │                              │ Wait for load + 2s delay  │
   │                             │                              │                           │
   │                             │                              │ chrome.tabs.sendMessage(  │
   │                             │                              │   'SEARCH_TEXT', chunkText)│
   │                             │                              │──────────────────────────►│
   │                             │                              │                           │
   │                             │                              │   window.find(chunkText)  │
   │                             │                              │   Show overlay result     │
   │                             │                              │◄──────────────────────────│
   │                             │                              │                           │
   │                             │ chrome.tabs.sendMessage(     │                           │
   │                             │   'VERIFY_COMPLETE', results)│                           │
   │                             │◄─────────────────────────────│                           │
   │                             │                              │                           │
   │ window.postMessage(         │                              │                           │
   │   'RAG_VERIFY_COMPLETE',    │                              │                           │
   │   {results})                │                              │                           │
   │◄───────────────────────────│                              │                           │
```

#### Content Script Handlers (content.js)

| Message Type | Handler | Description |
|--------------|---------|-------------|
| `RAG_VERIFY_SOURCE` | window.message listener | Receives from frontend, forwards to background |
| `SEARCH_TEXT` | chrome.runtime.onMessage | Runs `window.find()` on EUR-Lex page |
| `VERIFY_COMPLETE` | chrome.runtime.onMessage | Forwards results back to frontend via postMessage |

#### Background Script Handlers (background.js)

| Message Type | Handler Function | Description |
|--------------|------------------|-------------|
| `source_link_generator` | `handleSourceLinkGenerator()` | Opens EUR-Lex tabs and coordinates search |

#### Text Search Flow (in EUR-Lex tab)

The `searchAndHighlight()` function in content.js:
1. Normalize whitespace in chunk text
2. Try `window.find(fullText)` for exact match
3. If not found, try progressively shorter substrings (200, 100, 50 chars)
4. If found: inject green "Source Verified" overlay
5. If not found: inject orange "Could not verify" overlay

#### Overlay Styles

| Overlay Type | Color | Auto-dismiss |
|--------------|-------|--------------|
| Success | Green gradient | After 10 seconds |
| Failure | Orange gradient | Manual dismiss only |

---


## 7. Database Architecture

### 7.1 ChromaDB Collections

#### lawDB (Legal Corpus)

- **Collection name**: `documents`
- **Similarity metric**: Cosine
- **Source**: EUR-Lex legal documents
- **Metadata fields**:
  - `CELEX`: CELEX identifier
  - `title`: Document title
  - `section_title`: Section/article name
  - `chunk_id`: Unique chunk identifier

#### lawyerDB (User Facts)

- **Location**: `long_term_data/{user_id}/facts_chroma/`
- **Per-user isolation**: Each user has separate collection
- **Metadata fields**:
  - `source_type`: `text_input` or `file`
  - `source_name`: Original filename or `direct_input`
  - `timestamp`: Ingestion time

### 7.2 SQLite Databases

#### conversation_history.db

| Table | Columns |
|-------|---------|
| `conversation_history` | id, case_id, user_id, turn_number, question, answer, created_at |

#### lg5_billable_tracker.db

| Table | Purpose |
|-------|---------|
| `users` | User accounts with password hashes |
| `cases` | Legal cases/matters |
| `activity_snapshots` | Raw activity data from extension |
| `user_blocklist` | Per-user blocked domains |
| `billable_reports` | Generated LLM report summaries |
| `refresh_tokens` | JWT refresh token tracking |

#### Per-user SQLite: user_data.db

| Table | Purpose |
|-------|---------|
| `user_profiles` | Profile data (role, jurisdiction, tone) |
| `standing_orders` | Behavioral rules |

---

## 8. API Reference

### 8.1 Search Request/Response

#### Request: POST /search
```json
{
    "query": "What are the GDPR consent requirements?",
    "k": 64,
    "user_id": "user_123",
    "case_id": "case_456"
}
```

#### Response
```json
{
    "answer": "The GDPR establishes several consent requirements...",
    "contexts": [
        {
            "id": "chunk_1",
            "text": "Article 7 - Conditions for consent...",
            "metadata": {"CELEX": "32016R0679", "section_title": "Article 7"},
            "distance": 0.15
        }
    ],
    "long_term_context": {
        "profile_exists": true,
        "rules_count": 3,
        "facts_count": 12
    },
    "usage": {"k": 64, "elapsed_ms": 2341}
}
```

### 8.2 Activity Snapshot

#### Request: POST /bhr/activity
```json
{
    "timestamp": "2026-01-04T12:00:00Z",
    "case_id": "CASE-2024-001",
    "snapshot_interval_seconds": 300,
    "open_tabs": [
        {
            "url": "https://eur-lex.europa.eu/...",
            "title": "GDPR - Article 6",
            "main_headings": ["Lawfulness of processing"],
            "meta_description": "...",
            "snippet": "..."
        }
    ]
}
```

### 8.3 Report Generation

#### Request: POST /bhr/reports/generate
```json
{
    "case_id": "CASE-2024-001",
    "period_start": "2026-01-01T00:00:00Z",
    "period_end": "2026-01-31T23:59:59Z"
}
```

#### Response
```json
{
    "case_id": "CASE-2024-001",
    "total_hours": 45.5,
    "period_start": "2026-01-01T00:00:00Z",
    "period_end": "2026-01-31T23:59:59Z",
    "activity_summary": "Professional legal research and drafting...",
    "detailed_breakdown": [
        {"date": "2026-01-05", "hours": 3.5, "sessions": 7}
    ]
}
```

---

## 9. Query Processing Pipeline

### 9.1 Full Pipeline Flow

```
User Query
    │
    ▼
┌─────────────────────────────────────┐
│ 1. HISTORY RETRIEVAL                │
│    - Load last 15 Q&A turns         │
│    - Format as history prompt string│
└────────────────┬────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────┐
│ 2. QUERY REFINEMENT                 │
│    (sls_shortcontext_checker.py)    │
│                                     │
│    - Detect reference patterns      │
│    - LLM rewrite if needed          │
│    - "its Art 5" → "DSA Article 5"  │
└────────────────┬────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────┐
│ 3. QUERY DECOMPOSITION              │
│    (sls_multiquery_checker.py)      │
│                                     │
│    - Detect multi-entity queries    │
│    - Split into sub-queries         │
│    - "Compare A and B" → [A, B]     │
└────────────────┬────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────┐
│ 4. LONG-TERM CONTEXT                │
│    (LngCntxt.py)                    │
│                                     │
│    - Load user profile              │
│    - Load standing orders           │
│    - Semantic search user facts     │
└────────────────┬────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────┐
│ 5. LAW PATTERN MATCHING             │
│                                     │
│    - Match query to CELEX IDs       │
│    - Set ChromaDB where_filter      │
│    - Apply query boosting           │
└────────────────┬────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────┐
│ 6. EMBEDDING & RETRIEVAL            │
│                                     │
│    - Embed query with BGE-M3        │
│    - Query ChromaDB (lawDB)         │
│    - Filter by CELEX if matched     │
│    - Return top-k chunks            │
└────────────────┬────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────┐
│ 7. CONFIDENCE CHECK                 │
│                                     │
│    - Check best chunk distance      │
│    - General: reject if > 0.4       │
│    - Annex queries: reject if > 0.35│
└────────────────┬────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────┐
│ 8. LLM GENERATION                   │
│                                     │
│    Messages array:                  │
│    - System prompt                  │
│    - Long-term context              │
│    - Law context (chunks)           │
│    - Conversation history           │
│    - User question                  │
│                                     │
│    → Llama 3.1:8b via Ollama        │
└────────────────┬────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────┐
│ 9. HISTORY SAVE                     │
│                                     │
│    - Save Q&A to SQLite             │
│    - Auto-increment turn number     │
└────────────────┬────────────────────┘
                 │
                 ▼
            JSON Response
```

---

## 10. Models and ML Components

### 10.1 Model Inventory

| Model | Type | File/Path | Library |
|-------|------|-----------|---------|
| **Llama 3.1:8b** | LLM | Ollama managed | Ollama HTTP API |
| **BGE-M3** | Embedder | `D:\models\BGE m3 embedder gguf f16\bge-m3.gguf` | llama-cpp-python |
| **Whisper large-v3** | ASR | `D:\models\Whisper large v3 f16\whisper-large-v3-f16.gguf` | pywhispercpp |

### 10.2 BGE-M3 Embedder Configuration

- **Format**: GGUF (quantized)
- **Context length**: 1024 tokens
- **GPU layers**: 40 (offloaded to NVIDIA RTX 4070)
- **Threading**: 1 thread (GPU handles compute)
- **Initialization**: Loaded at application startup

### 10.3 LLM Configuration

- **Temperature**: 0.0 (deterministic output)
- **Context window**: 8192 tokens
- **Timeout**: 1500 seconds
- **Streaming**: Disabled (full response)

### 10.4 Whisper Configuration

- **Model size**: Large-v3
- **GPU acceleration**: CUDA via whisper.cpp
- **Audio requirements**: 16kHz mono WAV
- **Language**: Auto-detect
- **Translation**: Disabled (preserves original language)

---

## 11. Configuration Reference

### 11.1 Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server URL |
| `CHROMA_PATH` | `./chroma` | ChromaDB storage path |
| `MAX_CHUNK_CHARS` | `1000` | Maximum characters per chunk |
| `CHUNK_OVERLAP` | `150` | Overlap between chunks |
| `RAG_API_KEY` | `privacce-secret-key-123` | API key for authentication |
| `JWT_SECRET_KEY` | Random | JWT signing secret |
| `LG5_DATABASE_PATH` | `lg5_billable_tracker.db` | BHR database path |
| `LONG_TERM_DATA_PATH` | `./long_term_data` | User context storage |
| `COOKIE_SECURE` | `false` | Set `true` in production |
| `NEXT_PUBLIC_RAG_API_URL` | `http://localhost:8000` | Frontend API URL |

### 11.2 Hardcoded Configurations

These are defined in code rather than environment:

| Setting | Location | Value |
|---------|----------|-------|
| LLM Model | `SLSMAIN.py` | `llama3.1:8b` |
| Embedder Path | `SLSMAIN.py` | Model path constant |
| Whisper Path | `asr_whisper.py` | Model path constant |
| Snapshot Interval | Chrome Extension | 1 minute (testing) / 5 minutes (production) |
| JWT Token Expiry | `bhr_router.py` | 1 hour (access) / 7 days (refresh) |

---

## 12. Inter-Component Communication

### 12.1 Authentication Flow

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   Frontend   │     │   Extension  │     │   Backend    │
└──────┬───────┘     └──────┬───────┘     └──────┬───────┘
       │                    │                    │
       │ POST /auth/login   │                    │
       │────────────────────┼───────────────────►│
       │                    │                    │ Verify password
       │◄───────────────────┼────────────────────│ Set cookies
       │ (cookies set)      │                    │ Return JWT
       │                    │                    │
       │                    │ POST /auth/login   │
       │                    │───────────────────►│
       │                    │◄───────────────────│ Return JWT
       │                    │ (store in storage) │
       │                    │                    │
       │                    │ VERIFY_AUTH        │
       │◄───────────────────│ (check cookies)    │
       │ (refresh frontend) │                    │
```

### 12.2 Search Flow with Context

```
Frontend                    SLSMAIN.py               Other Modules
    │                           │                          │
    │ POST /search              │                          │
    │──────────────────────────►│                          │
    │                           │                          │
    │                           │ get_history()            │
    │                           │─────────────────────────►│ history_manager.py
    │                           │◄─────────────────────────│
    │                           │                          │
    │                           │ refine_query()           │
    │                           │─────────────────────────►│ sls_shortcontext_checker.py
    │                           │◄─────────────────────────│
    │                           │                          │
    │                           │ check_query()            │
    │                           │─────────────────────────►│ sls_multiquery_checker.py
    │                           │◄─────────────────────────│
    │                           │                          │
    │                           │ assemble_context()       │
    │                           │─────────────────────────►│ LngCntxt.py
    │                           │◄─────────────────────────│
    │                           │                          │
    │                           │ embed_text()             │
    │                           │─────────────────────────►│ BGE-M3 (local)
    │                           │◄─────────────────────────│
    │                           │                          │
    │                           │ ChromaDB.query()         │
    │                           │─────────────────────────►│ lawDB
    │                           │◄─────────────────────────│
    │                           │                          │
    │                           │ chat_llm()               │
    │                           │─────────────────────────►│ Ollama (Llama 3.1:8b)
    │                           │◄─────────────────────────│
    │                           │                          │
    │◄──────────────────────────│                          │
    │         JSON Response     │                          │
```

---

## Appendix A: System Prompt (SLS Search)

The system prompt instructs the LLM on response formatting and citation requirements:

**Key Instructions:**
1. Synthesize answers using ONLY provided context chunks
2. Cite CELEX numbers for each reference
3. For Annex/Table queries: extract exact values and quote precisely
4. Use citation format: `[SOURCE:celex_id:section_id]`
5. Distinguish between binding Articles and non-binding Recitals
6. Never invent numerical values not in chunks

---

## Appendix B: Supported File Types

### Ingestion (lawDB)
- HTML (EUR-Lex documents)
- PDF (via text extraction)
- TXT, DOCX
- CSV (structured data)

### User Facts (lawyerDB)
- PDF, DOCX, TXT
- Direct text input
- Images with OCR (via external preprocessor, integration point defined)

---

## Appendix C: Extension Permissions

Chrome extension requires:
- `tabs`: Access tab URLs and titles
- `alarms`: Schedule periodic snapshots
- `storage`: Persist local state
- `activeTab`: Access current tab DOM
- Host permissions for API communication

---

*This document should be updated whenever new features are integrated or existing components are modified.*
