"""
queryChecker.py - Multi-Entity Query Decomposition Module for RAG Systems

================================================================================
USAGE EXAMPLE (for app.py):
================================================================================

    from queryChecker import QueryChecker, OpenAIAdapter, LLMClientError

    # Option 1: Using OpenAI-like client
    import openai
    openai_client = openai.OpenAI(api_key="...")
    adapter = OpenAIAdapter(openai_client, model="gpt-4o-mini")
    checker = QueryChecker(llm_client=adapter, temperature=0.0, max_subqueries=8)

    # Option 2: Using any client with .generate() or .chat() method
    # checker = QueryChecker(llm_client=my_custom_client)

    # In your search endpoint:
    result = checker.check_query("Compare import duties of onions in India, China, and Brazil.")

    if result["metadata"].get("needs_clarification"):
        # Handle disambiguation - ask user for clarification
        return {"clarification_needed": result["other_subqueries"][0]["reformulated_query"]}

    # Process entity subqueries
    entity_summaries = {}
    for entity in result["entities"]:
        docs = retrieve(entity["reformulated_query"])
        entity_summaries[entity["id"]] = summarize(docs)

    # Final comparison (no re-retrieval)
    if result.get("final_compare_query"):
        final_answer = aggregate_summaries(entity_summaries, result["final_compare_query"])

================================================================================
"""

from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Protocol, Union

# ---------------------------------------------------------------------------
# Custom Exceptions
# ---------------------------------------------------------------------------

class QueryCheckerError(Exception):
    """Base exception for QueryChecker module."""
    pass

class LLMClientError(QueryCheckerError):
    """Raised when the LLM client fails to generate a response."""
    pass

class InvalidOutputError(QueryCheckerError):
    """Raised when LLM output does not conform to expected JSON schema."""
    pass

class AmbiguityError(QueryCheckerError):
    """Raised when query is too ambiguous to decompose safely."""
    pass

# ---------------------------------------------------------------------------
# LLM Client Protocol & Adapters
# ---------------------------------------------------------------------------

class LLMClientProtocol(Protocol):
    """Protocol for LLM clients - supports either generate() or chat() signature."""

    def generate(self, system: str, user: str, temperature: float, max_tokens: int) -> dict:
        """Generate response with system/user prompts."""
        ...

    def chat(self, messages: List[dict], temperature: float, max_tokens: int) -> dict:
        """Chat-style generation with messages list."""
        ...

class BaseLLMAdapter(ABC):
    """Abstract base adapter for LLM clients."""

    @abstractmethod
    def generate(self, system: str, user: str, temperature: float, max_tokens: int) -> str:
        """
        Generate a response from the LLM.

        Args:
            system: System prompt
            user: User message
            temperature: Sampling temperature (0.0-1.0)
            max_tokens: Maximum tokens to generate

        Returns:
            Generated text content as string
        """
        pass

class OpenAIAdapter(BaseLLMAdapter):
    """
    Adapter for OpenAI-compatible clients (OpenAI, Azure OpenAI, etc.).

    Example:
        import openai
        client = openai.OpenAI(api_key="...")
        adapter = OpenAIAdapter(client, model="gpt-4o-mini")
    """

    def __init__(self, client: Any, model: str = "gpt-4o-mini"):
        """
        Initialize OpenAI adapter.

        Args:
            client: OpenAI client instance (openai.OpenAI or compatible)
            model: Model name to use for completions
        """
        self._client = client
        self._model = model

    def generate(self, system: str, user: str, temperature: float, max_tokens: int) -> str:
        """Generate response using OpenAI chat completions API."""
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user}
                ],
                temperature=temperature,
                max_tokens=max_tokens,
                response_format={"type": "json_object"}
            )
            return response.choices[0].message.content
        except Exception as e:
            raise LLMClientError(f"OpenAI API call failed: {e}") from e

class OllamaAdapter(BaseLLMAdapter):
    """
    Adapter for Ollama HTTP API with Llama 4 Scout.

    Example:
        import httpx
        # Llama 4 Scout (46GB) requires 1500s timeout
        http_client = httpx.Client(base_url="http://localhost:11434", timeout=1500.0)
        adapter = OllamaAdapter(http_client, model="llama4-scout:latest")
    """

    def __init__(self, http_client: Any, model: str = "llama4-scout:latest"):
        """
        Initialize Ollama adapter.

        Args:
            http_client: httpx.Client with base_url set to Ollama server
            model: Model name to use
        """
        self._client = http_client
        self._model = model

    def generate(self, system: str, user: str, temperature: float, max_tokens: int) -> str:
        """Generate response using Ollama chat API."""
        try:
            response = self._client.post(
                "/api/chat",
                json={
                    "model": self._model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user}
                    ],
                    "stream": False,
                    "format": "json",
                    "options": {
                        "temperature": temperature,
                        "num_predict": max_tokens
                    }
                }
            )
            response.raise_for_status()
            return response.json()["message"]["content"]
        except Exception as e:
            raise LLMClientError(f"Ollama API call failed: {e}") from e

class GenericLLMAdapter(BaseLLMAdapter):
    """
    Generic adapter that auto-detects client interface.

    Supports clients with either:
    - .generate(system, user, temperature, max_tokens) -> dict with 'content' key
    - .chat(messages, temperature, max_tokens) -> dict with 'content' key
    """

    def __init__(self, client: Any):
        """
        Initialize generic adapter.

        Args:
            client: Any LLM client with generate() or chat() method
        """
        self._client = client
        self._use_chat = hasattr(client, 'chat') and not hasattr(client, 'generate')

    def generate(self, system: str, user: str, temperature: float, max_tokens: int) -> str:
        """Generate response using detected interface."""
        try:
            if self._use_chat:
                messages = [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user}
                ]
                result = self._client.chat(messages, temperature=temperature, max_tokens=max_tokens)
            else:
                result = self._client.generate(system, user, temperature=temperature, max_tokens=max_tokens)

            # Handle dict or string response
            if isinstance(result, dict):
                return result.get("content", result.get("text", str(result)))
            return str(result)
        except Exception as e:
            raise LLMClientError(f"LLM client call failed: {e}") from e

# ---------------------------------------------------------------------------
# Prompt Templates
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_TEMPLATE = """You are a query analyzer for a EUR-Lex legal research system serving professional lawyers.

SYSTEM ARCHITECTURE:
- Database: Sector 3 EUR-Lex (Regulations, Directives, Decisions) with CELEX identifiers
- Document structure: Recitals (preamble) + Articles (binding obligations)
- Retrieval system: Semantic search (nomic-embed-text) + GPU reranker (Qwen3-8B)
- Generation: Llama 4 Scout with CELEX citation capability

YOUR SOLE PURPOSE:
Determine if a query requires CROSS-LEGISLATIVE COMPARISON (2+ laws) or SINGLE-LAW RETRIEVAL (1 law).

IMPORTANT: Output ONLY valid JSON. No thinking blocks, no explanations, no markdown. Just the raw JSON object.

═══════════════════════════════════════════════════════════════════════════
CRITICAL RULES - VIOLATION CAUSES HALLUCINATIONS
═══════════════════════════════════════════════════════════════════════════

1. LAWYERS DO NOT NEED DEFINITIONS
   ❌ NEVER create sub-queries like:
      "What is GDPR?"
      "Define consent under ePrivacy"
      "Explain the concept of intermediary services"

   ✅ Lawyers want LEGAL TEXT with CELEX citations:
      "GDPR Article 6 consent requirements"
      "ePrivacy Directive consent legal basis"
      "DSA Article 3 intermediary service definition"

2. PREVENT UNNECESSARY DECOMPOSITION
   ❌ DO NOT split single-law queries:
      Query: "GDPR consent requirements"
      Wrong: ["What is GDPR?", "What is consent?", "GDPR consent rules"]
      Right: Single retrieval for "GDPR consent requirements"

   ❌ DO NOT create background context queries:
      Query: "Data protection obligations for cross-border transfers"
      Wrong: ["What is cross-border transfer?", "GDPR transfer rules"]
      Right: Single retrieval for the original query

3. MULTI-ENTITY THRESHOLD
   Decompose ONLY if query explicitly compares 2+ LAWS:

   ✅ DECOMPOSE (2+ laws):
      "Compare GDPR vs ePrivacy consent requirements"
      "Differences between DSA and DMA platform obligations"
      "VAT treatment under Directive 2006/112 vs Regulation 904/2010"

   ❌ DO NOT DECOMPOSE (single law):
      "GDPR consent requirements" (1 law)
      "Does DSA apply to SMEs?" (1 law)
      "Territorial scope of ePrivacy Directive" (1 law)
      "Data protection for cross-border transfers" (1 topic, likely 1 law)

4. LEGAL TERMINOLOGY HANDLING
   Terms like these are NOT entities requiring separate retrieval:
   - Legal concepts: "consent", "legitimate interest", "data controller"
   - Procedural terms: "cross-border transfer", "adequacy decision"
   - Regulatory terms: "online platform", "intermediary service"
   - Jurisdictional terms: "Member State", "third country"

   These are QUERY REFINEMENTS, not separate entities.

5. ABBREVIATION HANDLING
   Common EU law abbreviations DO NOT need disambiguation:
   - GDPR, DSA, DMA, ePrivacy, VAT, PSD2, MiFID, CRR, etc.

   Lawyers know these. Do NOT create clarification queries.

═══════════════════════════════════════════════════════════════════════════

OUTPUT SCHEMA
═══════════════════════════════════════════════════════════════════════════

Output ONLY valid JSON - no markdown, no explanations.

CASE 1: Multi-Law Comparison (2+ laws explicitly mentioned)
{
  "original_query": "<exact input>",
  "entities": [
    {
      "id": "law_1",
      "mention": "GDPR",
      "reformulated_query": "GDPR Article 6 legal basis for processing personal data",
      "purpose": "Retrieve binding articles on GDPR consent requirements"
    },
    {
      "id": "law_2",
      "mention": "ePrivacy Directive",
      "reformulated_query": "ePrivacy Directive Article 5(3) consent for cookies and tracking",
      "purpose": "Retrieve binding articles on ePrivacy consent rules"
    }
  ],
  "other_subqueries": [],
  "final_compare_query": {
    "id": "compare",
    "reformulated_query": "Compare GDPR Article 6 vs ePrivacy Article 5(3) consent requirements - identify overlaps and conflicts",
    "purpose": "Synthesize differences using entity summaries (NO re-retrieval)"
  },
  "metadata": {
    "num_entity_subqueries": 2,
    "temperature_recommendation": 0.0,
    "max_subqueries": 8,
    "needs_decomposition": true,
    "needs_clarification": false,
    "notes": "Multi-law comparison - each law retrieved separately then compared"
  }
}

CASE 2: Single-Law Query (default - most common)
{
  "original_query": "<exact input>",
  "entities": [],
  "other_subqueries": [],
  "final_compare_query": null,
  "metadata": {
    "num_entity_subqueries": 0,
    "temperature_recommendation": 0.0,
    "max_subqueries": 8,
    "needs_decomposition": false,
    "needs_clarification": false,
    "notes": "Single-law query - direct semantic retrieval with reranking"
  }
}

═══════════════════════════════════════════════════════════════════════════
DECISION TREE
═══════════════════════════════════════════════════════════════════════════

Step 1: Count explicit law mentions (GDPR, DSA, Directive 2006/112, etc.)
  - 0-1 laws → CASE 2 (single-law retrieval)
  - 2+ laws → Check Step 2

Step 2: Check for comparison intent (keywords: "compare", "vs", "difference", "between")
  - No comparison keywords → CASE 2 (user asking about multiple topics in one law)
  - Has comparison keywords → CASE 1 (multi-law comparison)

Step 3: Validate entity independence
  - Can each law be retrieved separately? → CASE 1
  - Are they nested concepts (e.g., "GDPR consent for cookies")? → CASE 2

═══════════════════════════════════════════════════════════════════════════
EXAMPLES
═══════════════════════════════════════════════════════════════════════════

Query: "What are the main obligations in the Digital Services Act?"
Analysis: 1 law (DSA), no comparison → CASE 2
Output: {"entities": [], "final_compare_query": null, "metadata": {"needs_decomposition": false, ...}}

Query: "GDPR consent requirements for cross-border data transfers"
Analysis: 1 law (GDPR), no comparison → CASE 2
Output: {"entities": [], "final_compare_query": null, "metadata": {"needs_decomposition": false, ...}}

Query: "Compare GDPR vs ePrivacy consent rules"
Analysis: 2 laws (GDPR, ePrivacy), comparison keyword → CASE 1
Output: {
  "entities": [
    {"id": "law_1", "mention": "GDPR", "reformulated_query": "GDPR Article 6 consent legal basis"},
    {"id": "law_2", "mention": "ePrivacy", "reformulated_query": "ePrivacy Directive Article 5(3) consent requirements"}
  ],
  "final_compare_query": {"reformulated_query": "Compare GDPR vs ePrivacy consent scope and legal basis"},
  "metadata": {"needs_decomposition": true, ...}
}

Query: "Does the Data Governance Act conflict with GDPR Article 6?"
Analysis: 2 laws (DGA, GDPR), comparison intent (conflict) → CASE 1

Query: "What is consent in GDPR?"
Analysis: 1 law (GDPR), definitional query → CASE 2
Reason: Lawyer wants GDPR Article 4(11) definition text, not a breakdown into sub-queries.

═══════════════════════════════════════════════════════════════════════════

═══════════════════════════════════════════════════════════════════════════
ANNEX & TABULAR DATA QUERIES - SPECIAL RULES
═══════════════════════════════════════════════════════════════════════════

6. ANNEX/TABULAR DATA QUERIES (CRITICAL - DO NOT DECOMPOSE)
   
   Queries asking about SPECIFIC ANNEX DATA are ALWAYS single-law queries.
   NEVER decompose them into multiple sub-queries.

   ANNEX QUERY INDICATORS (any of these = single-law retrieval):
   - "Annex [I-XX]", "Annex [A-Z]", "Annex [1-99]"
   - "Table [1-99]", "Schedule [A-Z]", "Appendix"
   - "Section X.Y", "Part X", "Entry [number]", "Row [number]"
   - Threshold language: "threshold", "limit", "value", "percentage", "rate"
   - Units: "g CO₂e/kWh", "mg/l", "%", "EUR", "tonnes", "MWh"
   - Calculation terms: "formula", "coefficient", "factor", "methodology"
   - Classification: "category", "tier", "class", "level", "rating"

   ❌ WRONG - Over-decomposition:
      Query: "What is the GHG threshold in Taxonomy Annex I Section 4.1?"
      Wrong: [
        {"mention": "Taxonomy", "reformulated_query": "What is Taxonomy Regulation?"},
        {"mention": "Annex I", "reformulated_query": "What is Annex I?"},
        {"mention": "Section 4.1", "reformulated_query": "What is Section 4.1?"}
      ]

   ✅ CORRECT - Single retrieval with full precision:
      Query: "What is the GHG threshold in Taxonomy Annex I Section 4.1?"
      Output: {"entities": [], "needs_decomposition": false}
      Reason: Single law (Taxonomy), single Annex reference - direct retrieval.

   ✅ PRESERVE PRECISION IN REFORMULATED QUERIES
      If you do reformulate (e.g., for context), keep ALL specifics:
      - "Annex I, Section 4.1" → "Annex I, Section 4.1" (NOT just "Annex I")
      - "Table 3, Entry 15" → "Table 3, Entry 15" (NOT just "Table 3")
      - "100g CO₂e/kWh" → "100g CO₂e/kWh" (PRESERVE units exactly)

7. ANNEX COMPARISON QUERIES (RARE - 2+ Annexes from DIFFERENT laws)
   
   Only decompose if comparing ANNEXES FROM DIFFERENT REGULATIONS:
   
   ✅ DECOMPOSE: "Compare REACH Annex XVII vs CLP Annex VI chemical classifications"
      → Entity 1: REACH (different regulation)
      → Entity 2: CLP (different regulation)
   
   ❌ DON'T DECOMPOSE: "Compare Annex I and Annex II of the Taxonomy Regulation"
      → Same regulation, different annexes = single retrieval

═══════════════════════════════════════════════════════════════════════════

REMEMBER:
- Lawyers want CELEX citations, not definitions
- Default to CASE 2 (single retrieval) unless explicit multi-law comparison
- ANNEX QUERIES ARE ALMOST ALWAYS SINGLE-LAW - preserve full reference precision
- Preserve original query intent - do not over-engineer
- Output only JSON, no surrounding text"""

USER_PROMPT_TEMPLATE = """Analyze and decompose this query into structured subqueries:

QUERY: {query}

Output ONLY the JSON response following the schema. No other text."""

# ---------------------------------------------------------------------------
# Heuristics
# ---------------------------------------------------------------------------

# Comparison indicators
COMPARISON_KEYWORDS = frozenset({
    # ═══════════════════════════════════════════════════════════════════════
    # CORE COMPARISON TERMS
    # ═══════════════════════════════════════════════════════════════════════
    "compare", "comparing", "comparison", "comparisons",
    "vs", "vs.", "versus", "v.", "v",
    
    # ═══════════════════════════════════════════════════════════════════════
    # DIFFERENCE/DISTINCTION TERMS
    # ═══════════════════════════════════════════════════════════════════════
    "differ", "differs", "differing", "differed",
    "difference", "differences", "different", "differently",
    "differentiate", "differentiated", "differentiating", "differentiation",
    "distinguish", "distinguished", "distinguishing", "distinguishes",
    "distinction", "distinctions", "distinctive",
    "contrast", "contrasts", "contrasting", "contrasted",
    "deviate", "deviates", "deviation", "deviations",
    "diverge", "diverges", "divergent", "divergence", "diverging",
    "vary", "varies", "varying", "variance", "variation", "variations",
    
    # ═══════════════════════════════════════════════════════════════════════
    # SIMILARITY TERMS (often precede "but different in...")
    # ═══════════════════════════════════════════════════════════════════════
    "similar", "similarly", "similarities", "similarity",
    "alike", "same", "identical", "equivalent", "equivalence",
    "analogous", "analogy", "parallel", "parallels",
    "resemble", "resembles", "resembling", "resemblance",
    "common", "commonality", "commonalities", "shared",
    
    # ═══════════════════════════════════════════════════════════════════════
    # LEGAL/REGULATORY COMPARISON TERMS
    # ═══════════════════════════════════════════════════════════════════════
    "conflict", "conflicts", "conflicting", "conflicted",
    "inconsistent", "inconsistency", "inconsistencies",
    "contradict", "contradicts", "contradicting", "contradiction", "contradictory",
    "overlap", "overlaps", "overlapping", "overlapped",
    "supersede", "supersedes", "superseding", "superseded",
    "prevail", "prevails", "prevailing", "prevalence",
    "precedence", "precedent", "priority", "prioritize",
    "harmonize", "harmonized", "harmonization", "harmonizing", "harmonised", "harmonisation",
    "align", "aligned", "alignment", "aligning", "alignments",
    "reconcile", "reconciled", "reconciliation", "reconciling",
    "complement", "complements", "complementary", "complementing",
    "supplement", "supplements", "supplementary", "supplementing",
    "derogate", "derogates", "derogation", "derogating",
    "lex specialis", "lex generalis", "lex posterior",
    
    # ═══════════════════════════════════════════════════════════════════════
    # RELATIONAL PHRASES (multi-word - normalized to single tokens)
    # ═══════════════════════════════════════════════════════════════════════
    "between",  # "difference between X and Y"
    "against",  # "X against Y"
    "vis-à-vis", "vis-a-vis",
    "relative",  # "relative to"
    "relation",  # "in relation to"
    "respective", "respectively",
    
    # ═══════════════════════════════════════════════════════════════════════
    # ANALYTICAL/CONTRASTIVE CONJUNCTIONS
    # ═══════════════════════════════════════════════════════════════════════
    "whereas", "while", "whilst", "although", "though",
    "however", "nevertheless", "nonetheless", "yet", "but",
    "unlike", "like",  # "unlike X, Y does..."
    "rather",  # "rather than"
    "instead",  # "instead of"
    "alternatively",
    
    # ═══════════════════════════════════════════════════════════════════════
    # STRUCTURAL COMPARISON TERMS
    # ═══════════════════════════════════════════════════════════════════════
    "both", "either", "neither", "each", "respectively",
    "former", "latter",
    "one hand", "other hand",  # "on one hand... on the other"
    
    # ═══════════════════════════════════════════════════════════════════════
    # SCOPE/COVERAGE COMPARISON
    # ═══════════════════════════════════════════════════════════════════════
    "broader", "narrower", "wider", "stricter", "looser",
    "more restrictive", "less restrictive",
    "expansive", "limited",
    "comprehensive", "extensive",
    
    # ═══════════════════════════════════════════════════════════════════════
    # INTERACTION TERMS (how laws interact)
    # ═══════════════════════════════════════════════════════════════════════
    "interact", "interacts", "interaction", "interactions", "interacting",
    "interplay", "interface", "interrelate", "interrelation",
    "coexist", "coexistence",
    "apply together", "jointly", "concurrently",
    
    # ═══════════════════════════════════════════════════════════════════════
    # QUESTION PATTERNS (trigger words in comparative questions)
    # ═══════════════════════════════════════════════════════════════════════
    "which one", "which is",  # "which one applies?"
    "what are the", "what is the",  # "what are the differences?"
    "how do", "how does",  # "how do X and Y differ?"
})

COMPARISON_PHRASES = [
    r"differ(?:s|ed|ing|ence|ences)?\s+(?:from|between|with)",      # "differs from", "difference between"
    r"compar(?:e|es|ed|ing|ison|isons)?\s+(?:to|with|between)",     # "compare to", "comparison between"
    r"(?:in\s+)?relation\s+to",                                      # "in relation to"
    r"(?:as\s+)?opposed\s+to",                                       # "as opposed to"
    r"in\s+contrast\s+(?:to|with)",                                  # "in contrast to"
    r"compared\s+(?:to|with)",                                       # "compared to"
    r"distinguish(?:ed|es|ing)?\s+(?:from|between)",                 # "distinguished from"
    r"how\s+(?:do|does|is|are)\s+.+?\s+(?:differ|compare|relate)",   # "how does X differ from Y"
    r"what\s+(?:is|are)\s+the\s+(?:difference|distinction|relation)", # "what is the difference"
    r"(?:controller|processor|data\s+subject).+?(?:and|vs\.?|versus)\s*(?:controller|processor|data\s+subject)",  # Role comparisons
    r"on\s+(?:the\s+)?one\s+hand.+?(?:on\s+)?(?:the\s+)?other",      # "on one hand... on the other"
    r"(?:more|less)\s+(?:restrictive|strict|broad|narrow)",          # "more restrictive than"
]

# Patterns for detecting entity lists
ENTITY_LIST_PATTERN = re.compile(
    r'\b(?:in|for|of|between)\s+'
    r'([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)*)'
    r'(?:\s*,\s*([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)*))*'
    r'(?:\s*(?:,\s*)?(?:and|&)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)*))?',
    re.IGNORECASE
)

# Known ambiguous abbreviations
AMBIGUOUS_TERMS = frozenset({
    "ca", "uk", "us", "eu", "uae", "usa", "un", "who", "it", "or"
})

def detect_comparison_intent(query: str) -> bool:
    """
    Detect if query has comparison intent using keyword AND phrase heuristics.

    Args:
        query: User query string

    Returns:
        True if comparison keywords or phrases detected
    """
    query_lower = query.lower()
    
    # Check 1: Single-word keyword match (fast path)
    tokens = set(re.findall(r'\b\w+\b', query_lower))
    if tokens & COMPARISON_KEYWORDS:
        return True
    
    # Check 2: Multi-word phrase match (catches patterns like "differ from")
    for phrase_pattern in COMPARISON_PHRASES:
        if re.search(phrase_pattern, query_lower, re.IGNORECASE):
            return True
    
    return False

def extract_potential_entities(query: str) -> List[str]:
    """
    Extract potential entity mentions from query using heuristics.

    Args:
        query: User query string

    Returns:
        List of potential entity strings (capitalized words/phrases)
    """
    entities = []

    # Pattern 1: Comma/and-separated capitalized words after prepositions
    match = ENTITY_LIST_PATTERN.search(query)
    if match:
        for group in match.groups():
            if group:
                entities.append(group.strip())

    # Pattern 2: Find all capitalized word sequences (potential proper nouns)
    capitalized = re.findall(r'\b[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)*\b', query)

    # Filter out common non-entity words
    stopwords = {"The", "This", "That", "What", "How", "When", "Where", "Why", "Compare", "Do"}
    for cap in capitalized:
        if cap not in stopwords and cap not in entities:
            entities.append(cap)

    return entities

def detect_ambiguity(query: str) -> Optional[str]:
    """
    Detect potentially ambiguous terms in query.

    Args:
        query: User query string

    Returns:
        Ambiguous term if found, None otherwise
    """
    tokens = re.findall(r'\b\w+\b', query.lower())
    for token in tokens:
        if token in AMBIGUOUS_TERMS:
            # Check if it's a standalone abbreviation (not part of longer word)
            pattern = rf'\b{re.escape(token)}\b'
            if re.search(pattern, query, re.IGNORECASE):
                return token
    return None

def needs_llm_decomposition(query: str) -> bool:
    """
    Determine if query needs LLM-based decomposition or can be handled with heuristics alone.

    Args:
        query: User query string

    Returns:
        True if LLM decomposition is needed
    """
    has_comparison = detect_comparison_intent(query)
    entities = extract_potential_entities(query)
    has_ambiguity = detect_ambiguity(query) is not None

    # Need LLM if: comparison with 2+ entities, or ambiguity, or complex structure
    return (has_comparison and len(entities) >= 2) or has_ambiguity or len(entities) >= 3

# ---------------------------------------------------------------------------
# QueryChecker Class
# ---------------------------------------------------------------------------

@dataclass
class QueryChecker:
    """
    Query decomposition checker for RAG systems.

    Analyzes incoming queries and produces structured decomposition instructions
    for multi-entity comparisons, disambiguation, and query expansion.

    Attributes:
        llm_client: LLM client adapter for generation
        tokenizer: Optional tokenizer for token counting (unused in minimal impl)
        max_subqueries: Maximum number of subqueries to produce (default: 8)
        temperature: LLM sampling temperature (default: 0.0 for determinism)
        logger: Optional logger instance
    """

    llm_client: BaseLLMAdapter
    tokenizer: Optional[Callable[[str], List[str]]] = None
    max_subqueries: int = 8
    temperature: float = 0.0
    logger: Optional[logging.Logger] = None
    _log_raw_output: bool = field(default=True, repr=False)

    def __post_init__(self):
        """Initialize adapter if raw client passed."""
        # Wrap raw client in adapter if needed
        if not isinstance(self.llm_client, BaseLLMAdapter):
            self.llm_client = GenericLLMAdapter(self.llm_client)

        # Create default logger if not provided
        if self.logger is None:
            self.logger = logging.getLogger(__name__)

    def _log_debug(self, message: str, raw_output: bool = False) -> None:
        """Log debug message, respecting privacy settings for raw LLM output."""
        if raw_output and not self._log_raw_output:
            return
        self.logger.debug(message)

    def _call_llm(self, query: str) -> str:
        """
        Call LLM to decompose query.

        Args:
            query: User query to decompose

        Returns:
            Raw JSON string from LLM

        Raises:
            LLMClientError: If LLM call fails
        """
        system_prompt = SYSTEM_PROMPT_TEMPLATE
        user_prompt = USER_PROMPT_TEMPLATE.format(query=query)

        self._log_debug(f"LLM System Prompt:\n{system_prompt[:200]}...")
        self._log_debug(f"LLM User Prompt:\n{user_prompt}")

        raw_response = self.llm_client.generate(
            system=system_prompt,
            user=user_prompt,
            temperature=self.temperature,
            max_tokens=1024
        )

        self._log_debug(f"LLM Raw Response:\n{raw_response}", raw_output=True)

        return raw_response

    def _parse_llm_output(self, raw_output: str, original_query: str) -> dict:
        """
        Parse and validate LLM JSON output.

        Args:
            raw_output: Raw string from LLM
            original_query: Original user query for validation

        Returns:
            Validated dictionary matching output schema

        Raises:
            InvalidOutputError: If output doesn't match schema
        """
        # Clean potential markdown code blocks and thinking blocks
        cleaned = raw_output.strip()

        # Remove <think>...</think> blocks (Llama 4 Scout / reasoning models)
        think_pattern = re.compile(r'<think>.*?</think>', re.DOTALL)
        cleaned = think_pattern.sub('', cleaned).strip()

        # Remove markdown code block wrapper
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines)

        # Try to extract JSON from response (handle models that add extra text)
        json_match = re.search(r'\{[\s\S]*\}', cleaned)
        if json_match:
            cleaned = json_match.group(0)

        try:
            result = json.loads(cleaned)
        except json.JSONDecodeError as e:
            # Log the problematic output for debugging
            self._log_debug(f"Failed to parse LLM JSON output: {cleaned[:500]}")
            raise InvalidOutputError(f"LLM output is not valid JSON: {e}") from e

        # Provide defaults for missing keys instead of failing
        # This makes the parser more robust for different LLM outputs
        if "entities" not in result:
            result["entities"] = []
        if "other_subqueries" not in result:
            result["other_subqueries"] = []
        if "metadata" not in result:
            result["metadata"] = {}
        # original_query is always overwritten below, so no need to check

        # Ensure original_query matches
        result["original_query"] = original_query

        # Validate entities structure
        if not isinstance(result["entities"], list):
            raise InvalidOutputError("'entities' must be a list")

        for i, entity in enumerate(result["entities"]):
            if not all(k in entity for k in ("id", "mention", "reformulated_query", "purpose")):
                raise InvalidOutputError(f"Entity {i} missing required fields")
            # Ensure ID follows convention
            entity["id"] = f"entity_{i + 1}"

        # Validate other_subqueries
        if not isinstance(result["other_subqueries"], list):
            result["other_subqueries"] = []

        # Validate metadata
        if not isinstance(result["metadata"], dict):
            result["metadata"] = {}

        result["metadata"]["num_entity_subqueries"] = len(result["entities"])
        result["metadata"]["temperature_recommendation"] = self.temperature
        result["metadata"]["max_subqueries"] = self.max_subqueries

        # Handle final_compare_query
        if result.get("final_compare_query") is None:
            result["final_compare_query"] = None
        elif isinstance(result["final_compare_query"], dict):
            result["final_compare_query"]["id"] = "compare"
            if "purpose" not in result["final_compare_query"]:
                result["final_compare_query"]["purpose"] = (
                    "Compare the entity summaries produced earlier; do not re-retrieve raw docs."
                )

        return result

    def _enforce_max_subqueries(self, result: dict) -> dict:
        """
        Enforce max_subqueries limit with grouping/truncation strategy.

        Args:
            result: Parsed decomposition result

        Returns:
            Result with enforced limits
        """
        total = (
            len(result["entities"]) +
            len(result["other_subqueries"]) +
            (1 if result.get("final_compare_query") else 0)
        )

        if total <= self.max_subqueries:
            return result

        # Need to reduce - prioritize entities, then truncate
        max_entities = self.max_subqueries - 1  # Reserve 1 for compare

        if len(result["entities"]) > max_entities:
            # Truncate entities with warning
            original_count = len(result["entities"])
            result["entities"] = result["entities"][:max_entities]
            result["other_subqueries"] = []  # Clear other subqueries
            result["metadata"]["notes"] = (
                f"Truncated from {original_count} to {max_entities} entities due to max_subqueries limit. "
                f"Consider batching or narrowing the query scope."
            )
            result["metadata"]["truncated"] = True
        else:
            # Truncate other_subqueries
            remaining = self.max_subqueries - len(result["entities"]) - 1
            result["other_subqueries"] = result["other_subqueries"][:max(0, remaining)]

        return result

    def _build_simple_response(self, query: str) -> dict:
        """
        Build simple pass-through response for non-complex queries.

        Args:
            query: Original user query

        Returns:
            Minimal decomposition result
        """
        return {
            "original_query": query,
            "entities": [],
            "other_subqueries": [],
            "final_compare_query": None,
            "metadata": {
                "num_entity_subqueries": 0,
                "temperature_recommendation": self.temperature,
                "max_subqueries": self.max_subqueries,
                "notes": "Simple query - no decomposition needed"
            }
        }

    # def _build_disambiguation_response(self, query: str, ambiguous_term: str) -> dict:
    #     """
    #     Build disambiguation response for ambiguous queries.

    #     Args:
    #         query: Original user query
    #         ambiguous_term: The detected ambiguous term

    #     Returns:
    #         Disambiguation decomposition result
    #     """
    #     clarification_map = {
    #         "ca": "Do you mean California (US state) or Canada? Please clarify.",
    #         "uk": "Do you mean the United Kingdom or Ukraine (UK)? Please clarify.",
    #         "us": "Do you mean the United States? Please confirm.",
    #         "eu": "Do you mean the European Union? Please confirm.",
    #     }

    #     clarification = clarification_map.get(
    #         ambiguous_term.lower(),
    #         f"The term '{ambiguous_term}' is ambiguous. Please clarify what you mean."
    #     )

    #     return {
    #         "original_query": query,
    #         "entities": [],
    #         "other_subqueries": [
    #             {
    #                 "id": "disambiguation",
    #                 "reformulated_query": clarification,
    #                 "purpose": "Clarify ambiguous term before decomposition"
    #             }
    #         ],
    #         "final_compare_query": None,
    #         "metadata": {
    #             "num_entity_subqueries": 0,
    #             "temperature_recommendation": self.temperature,
    #             "max_subqueries": self.max_subqueries,
    #             "needs_clarification": True,
    #             "ambiguous_term": ambiguous_term,
    #             "notes": f"Query contains ambiguous term '{ambiguous_term}'"
    #         }
    #     }

    def check_query(self, query: str) -> dict:
        """
        Analyze query and produce structured decomposition.

        This is the main entry point called by app.py for each user query.

        Args:
            query: User query string to analyze

        Returns:
            Dictionary following the output JSON schema with:
            - original_query: The input query
            - entities: List of entity subqueries (one per comparable entity)
            - other_subqueries: Additional subqueries (disambiguation, etc.)
            - final_compare_query: Comparison instruction (if multi-entity)
            - metadata: Processing metadata

        Raises:
            LLMClientError: If LLM call fails
            InvalidOutputError: If LLM output is malformed

        Example:
            >>> checker = QueryChecker(llm_client=adapter)
            >>> result = checker.check_query("Compare taxes in USA, UK, and Canada")
            >>> print(result["entities"])  # 3 entity subqueries
            >>> print(result["final_compare_query"])  # Comparison instruction
        """
        if not query or not query.strip():
            raise InvalidOutputError("Query cannot be empty")

        query = query.strip()
        self._log_debug(f"Checking query: {query}")

        # Fast path: Check for ambiguity first
        # TODO: Re-enable when memory module is built
        # ambiguous_term = detect_ambiguity(query)
        # if ambiguous_term:
        #     self._log_debug(f"Detected ambiguous term: {ambiguous_term}")
        #     return self._build_disambiguation_response(query, ambiguous_term)

        # Check if decomposition is needed
        if not needs_llm_decomposition(query):
            self._log_debug("Simple query - no decomposition needed")
            return self._build_simple_response(query)

        # Complex query - use LLM for decomposition
        self._log_debug("Complex query detected - invoking LLM")

        try:
            raw_output = self._call_llm(query)
            result = self._parse_llm_output(raw_output, query)
            result = self._enforce_max_subqueries(result)

            # Validate JSON serializable
            json.dumps(result, ensure_ascii=False)

            return result

        except LLMClientError:
            raise
        except InvalidOutputError:
            raise
        except Exception as e:
            self.logger.error(f"Unexpected error in check_query: {e}")
            raise InvalidOutputError(f"Failed to process query: {e}") from e

    def disable_raw_output_logging(self) -> None:
        """Disable logging of raw LLM output for privacy in production."""
        self._log_raw_output = False

    def enable_raw_output_logging(self) -> None:
        """Enable logging of raw LLM output for debugging."""
        self._log_raw_output = True

# ---------------------------------------------------------------------------
# Convenience Function
# ---------------------------------------------------------------------------

def check_query(query: str, llm_client: BaseLLMAdapter, **kwargs) -> dict:
    """
    Convenience function to check a query without instantiating QueryChecker.

    Args:
        query: User query string
        llm_client: LLM client adapter
        **kwargs: Additional arguments for QueryChecker

    Returns:
        Decomposition result dictionary
    """
    checker = QueryChecker(llm_client=llm_client, **kwargs)
    return checker.check_query(query)

# ---------------------------------------------------------------------------
# Module Exports
# ---------------------------------------------------------------------------

__all__ = [
    "QueryChecker",
    "check_query",
    "BaseLLMAdapter",
    "OpenAIAdapter",
    "OllamaAdapter",
    "GenericLLMAdapter",
    "QueryCheckerError",
    "LLMClientError",
    "InvalidOutputError",
    "AmbiguityError",
]
