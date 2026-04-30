"""
query_refiner.py - Query Refinement Module for Legal RAG System

================================================================================
PURPOSE:
================================================================================
This module resolves ambiguous follow-up queries by using conversation history
to make queries standalone and unambiguous BEFORE they hit the embedding model
or query decomposition logic.

PROBLEM SOLVED:
- Users often ask follow-up questions like "What is the precedence of that?"
- The embedder cannot understand "that" without context
- This module rewrites such queries using conversation history

EXAMPLE:
    History: "Q: What are the main obligations in the DSA? A: The DSA requires..."
    Current Query: "What about its Article 5?"
    Refined Query: "What are the requirements of Article 5 in the Digital Services Act (DSA)?"

================================================================================
USAGE IN app.py:
================================================================================

    from query_refiner import QueryRefiner

    # Initialize with existing OllamaAdapter
    query_refiner = QueryRefiner(llm_client=query_checker_adapter)

    # In /search endpoint:
    history_str = history_manager.build_history_prompt(case_id)
    refined_query = query_refiner.refine_query(request.query, history_str)

    # Use refined_query for embedding and retrieval
    # Use original request.query for final LLM response (natural conversation)

================================================================================
ARCHITECTURE:
================================================================================
- Reuses the OllamaAdapter pattern from queryChecker.py for LLM compatibility
- Stateless design: each call is independent
- Minimal overhead: passes through unchanged if no history exists
- Logging: shows Original Query -> Refined Query transformation

================================================================================
"""

from __future__ import annotations

import logging
import re
from typing import Optional

# Import the adapter base class and error from queryChecker.py
from sls_multiquery_checker import BaseLLMAdapter, LLMClientError

# ---------------------------------------------------------------------------
# Logging Setup
# ---------------------------------------------------------------------------

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompt Templates for Query Refinement
# ---------------------------------------------------------------------------

# System prompt: Instructs LLM to act as a query resolution engine
REFINER_SYSTEM_PROMPT = """You are a query resolution engine for a legal research system.

YOUR SOLE TASK:
Rewrite the user's current query to be STANDALONE and UNAMBIGUOUS by resolving
any references (pronouns, demonstratives, ordinals, or implicit references) using the
provided conversation history.

═══════════════════════════════════════════════════════════════════════════════════════
RULES
═══════════════════════════════════════════════════════════════════════════════════════

1. PRONOUN/DEMONSTRATIVE RESOLUTION
   If the query contains "it", "that", "this", "the previous law", "its Article X",
   "the same regulation", etc., resolve them using conversation history.

2. **ORDINAL REFERENCE RULE (CRITICAL)**
   If the user refers to an item by its ORDER in a list (e.g., "the second one",
   "the third principle", "the first option", "the last one", "number 2"):

   a) Look at the AI's LAST RESPONSE in the history
   b) Identify the numbered/bulleted list in that response
   c) Find the SPECIFIC ITEM at that position
   d) Replace the ordinal reference with the ACTUAL NAME of that item

   ORDINAL PATTERNS TO DETECT:
   - "the first/second/third/fourth/fifth/... one"
   - "the 1st/2nd/3rd/4th/5th/... one"
   - "number 1/2/3/4/..."
   - "item 1/2/3/4/..."
   - "option 1/2/3/4/..."
   - "the first/second/last principle/right/obligation/requirement/condition"
   - "the former" (= first of two), "the latter" (= second of two)
   - "the last one", "the final one"
   - "the middle one" (for 3-item lists)

3. STANDALONE QUERIES
   If the current query is ALREADY standalone and unambiguous (no references to
   previous conversation), return it EXACTLY as provided.

4. OUTPUT FORMAT
   Return ONLY the refined query string. NO explanations, NO prefixes like
   "Refined query:", NO quotes around the output. Just the query text itself.

5. Preserve the user's intent and legal terminology exactly. Only expand references.

6. If the history doesn't provide enough context to resolve a reference, make a
   reasonable inference based on the most recent relevant topic discussed.

7. ANNEX/TABLE REFERENCE PRESERVATION (CRITICAL)
   If the query contains SPECIFIC ANNEX, TABLE, or SECTION references:
   - "Annex I, Section 4.1" → Keep EXACTLY as "Annex I, Section 4.1"
   - "Table 3, Entry 15" → Keep EXACTLY as "Table 3, Entry 15"
   - "Annex XVII, Entry 99" → Keep EXACTLY as "Annex XVII, Entry 99"
   - Threshold values like "100g CO₂e/kWh" → Preserve units exactly
   
   NEVER generalize these references:
   ❌ "Annex I, Section 4.1" → "Annex I" (lost precision)
   ❌ "Table 3, Row 5" → "Table 3" (lost precision)
   
   These references are highly specific and critical for accurate retrieval.

═══════════════════════════════════════════════════════════════════════════════════════
EXAMPLES
═══════════════════════════════════════════════════════════════════════════════════════

EXAMPLE 1 - Ordinal in numbered list:
History: "[1] Q: What are the GDPR principles? A: The GDPR establishes 7 principles:
1. Lawfulness, fairness and transparency
2. Purpose limitation
3. Data minimisation
4. Accuracy
5. Storage limitation
6. Integrity and confidentiality
7. Accountability"
Current: "Can you explain the third one in more detail?"
Output: Can you explain the principle of Data minimisation in GDPR in more detail?

EXAMPLE 2 - "The second one" from comparison:
History: "[1] Q: Compare DSA and DMA. A: The DSA focuses on content moderation while the DMA addresses gatekeeper platform competition."
Current: "Tell me more about the second one."
Output: Tell me more about the Digital Markets Act (DMA) and its gatekeeper platform competition rules.

EXAMPLE 3 - "The latter":
History: "[1] Q: What's the difference between a controller and processor? A: A controller determines purposes and means of processing, while a processor processes data on behalf of the controller."
Current: "What are the obligations of the latter?"
Output: What are the obligations of a processor under GDPR?

EXAMPLE 4 - "The last principle":
History: "[1] Q: List the data protection principles. A: 1. Lawfulness 2. Purpose limitation 3. Data minimisation 4. Accuracy 5. Storage limitation 6. Integrity 7. Accountability"
Current: "Explain the last principle."
Output: Explain the principle of Accountability in data protection.

EXAMPLE 5 - Standard pronoun resolution:
History: "[1] Q: What are the main obligations in the Digital Services Act?"
Current: "What about its Article 5?"
Output: What are the requirements of Article 5 in the Digital Services Act?

EXAMPLE 6 - Standard demonstrative:
History: "[1] Q: Explain GDPR consent requirements"
Current: "Does that apply to cookies?"
Output: Do GDPR consent requirements apply to cookies?

EXAMPLE 7 - No refinement needed:
History: "No prior conversations in this case."
Current: "What are GDPR fines?"
Output: What are GDPR fines?

EXAMPLE 8 - "Number X" pattern:
History: "[1] Q: What rights do data subjects have? A: Data subjects have these rights: (1) Right of access, (2) Right to rectification, (3) Right to erasure, (4) Right to restrict processing, (5) Right to data portability, (6) Right to object"
Current: "Tell me about number 3."
Output: Tell me about the Right to erasure under GDPR.

EXAMPLE 9 - "The former":
History: "[1] Q: How do adequacy decisions and SCCs differ? A: Adequacy decisions are Commission findings that a third country provides adequate protection. SCCs are contractual clauses between data exporter and importer."
Current: "How is the former adopted?"
Output: How are adequacy decisions adopted by the Commission?"""


REFINER_USER_PROMPT_TEMPLATE = """CONVERSATION HISTORY:
{history}

CURRENT USER QUERY:
{query}

Rewrite the current query to be standalone. Output ONLY the refined query:"""


# ---------------------------------------------------------------------------
# QueryRefiner Class
# ---------------------------------------------------------------------------

class QueryRefiner:
    """
    Query Refinement Module for resolving ambiguous follow-up queries.

    This class uses an LLM to rewrite ambiguous queries (containing references
    like "it", "that", "the previous law") into standalone queries using
    conversation history context.

    Attributes:
        llm_client: LLM adapter (OllamaAdapter, OpenAIAdapter, or compatible)
        temperature: LLM sampling temperature (0.0 for deterministic output)
        max_tokens: Maximum tokens for refinement response
        logger: Logger instance for debugging

    Example:
        >>> from queryChecker import OllamaAdapter
        >>> import httpx
        >>>
        >>> http_client = httpx.Client(base_url="http://localhost:11434", timeout=1500.0)
        >>> adapter = OllamaAdapter(http_client, model="llama3.1:8b")
        >>> refiner = QueryRefiner(llm_client=adapter)
        >>>
        >>> history = "[1] Q: What is the DSA? A: The Digital Services Act..."
        >>> refined = refiner.refine_query("What about its Article 5?", history)
        >>> print(refined)
        "What are the requirements of Article 5 in the Digital Services Act?"
    """

    def __init__(
        self,
        llm_client: BaseLLMAdapter,
        temperature: float = 0.0,
        max_tokens: int = 256
    ):
        """
        Initialize the QueryRefiner.

        Args:
            llm_client: LLM adapter instance (e.g., OllamaAdapter from queryChecker.py)
            temperature: Sampling temperature for LLM (default 0.0 for deterministic)
            max_tokens: Maximum tokens in refined query output (default 256)
        """
        self.llm_client = llm_client
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.logger = logger

    def _needs_refinement(self, query: str, history_str: str) -> bool:
        """
        Determine if a query needs refinement based on heuristics.

        This fast-path check avoids unnecessary LLM calls for queries that
        are clearly standalone.

        Args:
            query: The user's current query
            history_str: The conversation history string

        Returns:
            True if refinement is likely needed, False otherwise
        """
        # No refinement needed if no history exists
        if not history_str or history_str.strip() == "No prior conversations in this case.":
            return False

        # Check for common reference patterns that indicate need for refinement
        # These patterns suggest the query references previous conversation
        reference_patterns = [
            # Pronouns and demonstratives
            r'\b(it|its|this|that|these|those)\b',
            # Relative references
            r'\b(the same|the previous|the above|the mentioned|the discussed)\b',
            r'\b(said|aforementioned|latter|former)\b',
            # Implicit article references
            r'\b(article|section|paragraph|clause|recital)\s+\d+\b(?!\s+(?:of|in|under))',
            # Comparative follow-ups without subject
            r'^(what about|how about|and what|and how|also|similarly)\b',

            # ═══════════════════════════════════════════════════════════════
            # ORDINAL REFERENCE PATTERNS (NEW)
            # ═══════════════════════════════════════════════════════════════
            # "the first/second/third/etc one"
            r'\b(the\s+)?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+(one|principle|right|obligation|requirement|condition|option|item|point|rule|law|regulation|directive)\b',
            # "the 1st/2nd/3rd/etc"
            r'\b(the\s+)?(\d+(?:st|nd|rd|th)|1st|2nd|3rd)\s*(one|principle|right|obligation|requirement|condition|option|item|point)?\b',
            # "number X" or "item X" or "option X"
            r'\b(number|item|option|point|no\.?)\s*\d+\b',
            # "the last/final/middle one"
            r'\b(the\s+)?(last|final|middle|first|previous|next)\s+(one|principle|right|obligation|requirement|option|item|point)\b',
            # Bare ordinals: "the third", "the second"
            r'\bthe\s+(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|final)\b',
            # "former" and "latter" (already in pattern above but ensuring coverage)
            r'\b(the\s+)?(former|latter)\b',
        ]

        query_lower = query.lower()

        for pattern in reference_patterns:
            if re.search(pattern, query_lower, re.IGNORECASE):
                return True

        # Very short queries (< 5 words) with history likely need context
        word_count = len(query.split())
        if word_count < 5 and history_str and "Q:" in history_str:
            return True

        return False

    def _clean_refined_query(self, raw_output: str, original_query: str) -> str:
        """
        Clean the LLM output to extract just the refined query.

        Handles various LLM output formats and edge cases.

        Args:
            raw_output: Raw string from LLM
            original_query: Original query as fallback

        Returns:
            Cleaned refined query string
        """
        # Strip whitespace
        cleaned = raw_output.strip()

        # Remove any <think>...</think> blocks (for reasoning models)
        think_pattern = re.compile(r'<think>.*?</think>', re.DOTALL)
        cleaned = think_pattern.sub('', cleaned).strip()

        # Remove common prefixes that LLMs sometimes add despite instructions
        prefixes_to_remove = [
            "Refined query:",
            "Refined Query:",
            "Output:",
            "Result:",
            "Rewritten query:",
            "Standalone query:",
        ]
        for prefix in prefixes_to_remove:
            if cleaned.lower().startswith(prefix.lower()):
                cleaned = cleaned[len(prefix):].strip()

        # Remove surrounding quotes if present
        if (cleaned.startswith('"') and cleaned.endswith('"')) or \
           (cleaned.startswith("'") and cleaned.endswith("'")):
            cleaned = cleaned[1:-1].strip()

        # If the output is empty or just whitespace, return original
        if not cleaned:
            self.logger.warning("LLM returned empty refinement, using original query")
            return original_query

        # If the output is suspiciously long (> 500 chars), it might be an explanation
        # In that case, try to extract just the first sentence/line
        if len(cleaned) > 500:
            # Take first line or first sentence
            first_line = cleaned.split('\n')[0].strip()
            if first_line:
                cleaned = first_line
            else:
                # Fallback to original
                self.logger.warning("LLM output too long, using original query")
                return original_query

        return cleaned

    def refine_query(self, current_query: str, history_str: str) -> str:
        """
        Refine a query to be standalone using conversation history.

        This is the main entry point called by app.py. It checks if refinement
        is needed and calls the LLM to rewrite ambiguous queries.

        Args:
            current_query: The user's current query (may contain references like "it", "that")
            history_str: Formatted conversation history from HistoryManager.build_history_prompt()

        Returns:
            Refined standalone query string (or original if no refinement needed)

        Raises:
            LLMClientError: If LLM call fails (caught and logged, returns original query)

        Example:
            >>> refiner = QueryRefiner(llm_client=adapter)
            >>> refined = refiner.refine_query(
            ...     "What about its Article 5?",
            ...     "[1] Q: What are the main obligations in the DSA? A: The DSA requires..."
            ... )
            >>> print(refined)
            "What are the requirements of Article 5 in the Digital Services Act?"
        """
        # Validate input
        if not current_query or not current_query.strip():
            self.logger.warning("Empty query received, returning as-is")
            return current_query

        current_query = current_query.strip()

        # Log original query
        self.logger.info(f"[QueryRefiner] Original Query: {current_query}")

        # Fast-path: Check if refinement is needed using heuristics
        if not self._needs_refinement(current_query, history_str):
            self.logger.info(f"[QueryRefiner] No refinement needed (no history or standalone query)")
            self.logger.info(f"[QueryRefiner] Refined Query: {current_query}")
            return current_query

        # Build prompt for LLM
        user_prompt = REFINER_USER_PROMPT_TEMPLATE.format(
            history=history_str,
            query=current_query
        )

        try:
            # Call LLM for refinement
            self.logger.debug(f"[QueryRefiner] Calling LLM for query refinement")

            raw_output = self.llm_client.generate(
                system=REFINER_SYSTEM_PROMPT,
                user=user_prompt,
                temperature=self.temperature,
                max_tokens=self.max_tokens
            )

            # Clean and validate output
            refined_query = self._clean_refined_query(raw_output, current_query)

            # Log the transformation
            if refined_query != current_query:
                self.logger.info(f"[QueryRefiner] Refined Query: {refined_query}")
            else:
                self.logger.info(f"[QueryRefiner] Query unchanged after refinement")

            return refined_query

        except LLMClientError as e:
            # Log error but don't fail - return original query as fallback
            self.logger.error(f"[QueryRefiner] LLM call failed: {e}")
            self.logger.info(f"[QueryRefiner] Falling back to original query")
            return current_query

        except Exception as e:
            # Catch any unexpected errors
            self.logger.error(f"[QueryRefiner] Unexpected error: {e}")
            self.logger.info(f"[QueryRefiner] Falling back to original query")
            return current_query


# ---------------------------------------------------------------------------
# Convenience Function
# ---------------------------------------------------------------------------

def refine_query(
    current_query: str,
    history_str: str,
    llm_client: BaseLLMAdapter,
    temperature: float = 0.0
) -> str:
    """
    Convenience function to refine a query without instantiating QueryRefiner.

    Args:
        current_query: The user's current query
        history_str: Formatted conversation history string
        llm_client: LLM adapter instance
        temperature: Sampling temperature (default 0.0)

    Returns:
        Refined standalone query string
    """
    refiner = QueryRefiner(llm_client=llm_client, temperature=temperature)
    return refiner.refine_query(current_query, history_str)


# ---------------------------------------------------------------------------
# Module Exports
# ---------------------------------------------------------------------------

__all__ = [
    "QueryRefiner",
    "refine_query",
]
