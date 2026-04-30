"""
voice_intent_parser.py - Voice Command Intent Parser
=====================================================
Parses natural language voice commands into structured intents and entities
using Ollama Llama 3.1:8b (local LLM).

Intent Categories:
- ACCOUNTING_*: Invoice, payment, reminder operations
- CRM_*: Client, contact, engagement operations
- QUERY_*: Read-only queries for information

Design Decisions:
- Confidence threshold: 70% (below = ask for confirmation)
- Financial operations require pending approval
- Fuzzy name matching shows disambiguation list

Target Users: New York Solo Lawyers
Author: BHR Receipt Agent
Version: 2.0.0
"""

import os
import json
import logging
import re
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone

# Try to import httpx for Ollama API calls
try:
    import httpx
    HTTPX_AVAILABLE = True
except ImportError:
    HTTPX_AVAILABLE = False

from accounting_db import get_accounting_db

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("VoiceIntentParser")

# Ollama configuration
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")

# Confidence threshold (design decision: 70%)
CONFIDENCE_THRESHOLD = 0.70

# Intent definitions
ACCOUNTING_INTENTS = [
    "generate_invoice",
    "send_reminder",
    "mark_paid",
    "add_hours",
    "query_invoice",
    "query_payments",
    "query_outstanding",
]

CRM_INTENTS = [
    "create_client",
    "schedule_followup",
    "log_contact",
    "draft_email",
    "query_client",
    "query_engagement",
]

QUERY_INTENTS = [
    "query_analytics",
    "query_health",
    "query_reminders",
]

ALL_INTENTS = ACCOUNTING_INTENTS + CRM_INTENTS + QUERY_INTENTS

# Intents that require pending approval (financial operations only - per design decision)
REQUIRES_APPROVAL_INTENTS = [
    "generate_invoice",
    "send_reminder",
    "mark_paid",
    "add_hours",
]


# =============================================================================
# LLM INTENT PARSING
# =============================================================================

INTENT_PARSING_PROMPT = """You are an intent parser for a legal billing and CRM system. Parse the user's voice command and extract the intent and entities.

Available intents:
ACCOUNTING:
- generate_invoice: Create an invoice for a case/client
- send_reminder: Send a payment reminder for an invoice
- mark_paid: Record a payment received
- add_hours: Add billable hours to a case
- query_invoice: Ask about invoice status/details
- query_payments: Ask about payment history
- query_outstanding: Ask about unpaid amounts

CRM:
- create_client: Add a new client
- schedule_followup: Schedule a follow-up task
- log_contact: Record a client interaction (call, meeting, email)
- draft_email: Draft an email to a client
- query_client: Ask about client information
- query_engagement: Ask about client engagement/health

QUERIES:
- query_analytics: Ask about business analytics/trends
- query_health: Ask about client health scores
- query_reminders: Ask about pending reminders

Extract these entities when present:
- client_name: Name of the client
- case_name: Name of the case/matter
- invoice_number: Invoice number (e.g., "1", "INV-001")
- amount: Dollar amount
- date: Date mentioned
- contact_type: Type of contact (call, email, meeting)
- notes: Any additional notes/description

Respond ONLY with a JSON object in this exact format:
{
    "intent": "<intent_name>",
    "confidence": <0.0-1.0>,
    "entities": {
        "client_name": "<name or null>",
        "case_name": "<name or null>",
        "invoice_number": "<number or null>",
        "amount": <number or null>,
        "date": "<date string or null>",
        "contact_type": "<type or null>",
        "notes": "<notes or null>"
    },
    "clarification_needed": "<question to ask if ambiguous, or null>"
}

User command: "{command}"

JSON response:"""


async def parse_intent_with_llm(command: str) -> Dict[str, Any]:
    """
    Parse a voice command using the local LLM (Ollama).

    Args:
        command: The transcribed voice command

    Returns:
        Dict with intent, confidence, entities, and clarification_needed
    """
    if not HTTPX_AVAILABLE:
        logger.warning("httpx not available, using fallback parser")
        return parse_intent_fallback(command)

    prompt = INTENT_PARSING_PROMPT.format(command=command)

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{OLLAMA_HOST}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.1,  # Low temperature for consistent parsing
                        "num_predict": 500,
                    }
                }
            )

            if response.status_code != 200:
                logger.error(f"Ollama API error: {response.status_code}")
                return parse_intent_fallback(command)

            result = response.json()
            response_text = result.get("response", "")

            # Extract JSON from response
            parsed = extract_json_from_response(response_text)

            if parsed:
                # Validate intent is in our list
                if parsed.get("intent") not in ALL_INTENTS:
                    parsed["intent"] = "unknown"
                    parsed["confidence"] = 0.5

                return parsed

            return parse_intent_fallback(command)

    except Exception as e:
        logger.error(f"LLM parsing error: {e}")
        return parse_intent_fallback(command)


def parse_intent_with_llm_sync(command: str) -> Dict[str, Any]:
    """
    Synchronous version of intent parsing (for non-async contexts).

    Args:
        command: The transcribed voice command

    Returns:
        Dict with intent, confidence, entities
    """
    if not HTTPX_AVAILABLE:
        return parse_intent_fallback(command)

    prompt = INTENT_PARSING_PROMPT.format(command=command)

    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                f"{OLLAMA_HOST}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.1,
                        "num_predict": 500,
                    }
                }
            )

            if response.status_code != 200:
                return parse_intent_fallback(command)

            result = response.json()
            response_text = result.get("response", "")
            parsed = extract_json_from_response(response_text)

            if parsed and parsed.get("intent") in ALL_INTENTS:
                return parsed

            return parse_intent_fallback(command)

    except Exception as e:
        logger.error(f"LLM parsing error: {e}")
        return parse_intent_fallback(command)


def extract_json_from_response(text: str) -> Optional[Dict[str, Any]]:
    """
    Extract JSON object from LLM response text.

    Args:
        text: Raw LLM response

    Returns:
        Parsed JSON dict or None
    """
    # Try to find JSON in the response
    try:
        # First, try parsing the whole response
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass

    # Try to find JSON block in the text
    json_match = re.search(r'\{[^{}]*\}', text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass

    # Try to find nested JSON (with entities)
    json_match = re.search(r'\{.*?"entities".*?\{.*?\}.*?\}', text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass

    return None


# =============================================================================
# FALLBACK PATTERN-BASED PARSER
# =============================================================================

def parse_intent_fallback(command: str) -> Dict[str, Any]:
    """
    Fallback pattern-based intent parser when LLM is unavailable.

    Args:
        command: Voice command text

    Returns:
        Dict with intent, confidence, entities
    """
    command_lower = command.lower()

    # Default result
    result = {
        "intent": "unknown",
        "confidence": 0.5,
        "entities": {
            "client_name": None,
            "case_name": None,
            "invoice_number": None,
            "amount": None,
            "date": None,
            "contact_type": None,
            "notes": None,
        },
        "clarification_needed": None,
    }

    # Pattern matching for intents
    if any(word in command_lower for word in ["invoice", "bill", "generate invoice"]):
        if any(word in command_lower for word in ["create", "generate", "make", "send"]):
            result["intent"] = "generate_invoice"
            result["confidence"] = 0.75
        else:
            result["intent"] = "query_invoice"
            result["confidence"] = 0.7

    elif any(word in command_lower for word in ["remind", "reminder", "follow up on payment"]):
        result["intent"] = "send_reminder"
        result["confidence"] = 0.75

    elif any(word in command_lower for word in ["paid", "payment", "received", "mark paid"]):
        if any(word in command_lower for word in ["mark", "record", "received"]):
            result["intent"] = "mark_paid"
            result["confidence"] = 0.75
        else:
            result["intent"] = "query_payments"
            result["confidence"] = 0.7

    elif any(word in command_lower for word in ["add hours", "log hours", "billable"]):
        result["intent"] = "add_hours"
        result["confidence"] = 0.75

    elif any(word in command_lower for word in ["new client", "add client", "create client"]):
        result["intent"] = "create_client"
        result["confidence"] = 0.75

    elif any(word in command_lower for word in ["follow up", "followup", "schedule"]):
        result["intent"] = "schedule_followup"
        result["confidence"] = 0.7

    elif any(word in command_lower for word in ["called", "met with", "emailed", "log contact"]):
        result["intent"] = "log_contact"
        result["confidence"] = 0.7

    elif any(word in command_lower for word in ["draft email", "write email", "compose"]):
        result["intent"] = "draft_email"
        result["confidence"] = 0.75

    elif any(word in command_lower for word in ["outstanding", "unpaid", "owed"]):
        result["intent"] = "query_outstanding"
        result["confidence"] = 0.7

    elif any(word in command_lower for word in ["health", "score", "client health"]):
        result["intent"] = "query_health"
        result["confidence"] = 0.7

    elif any(word in command_lower for word in ["analytics", "trend", "revenue"]):
        result["intent"] = "query_analytics"
        result["confidence"] = 0.7

    # Extract entities using patterns
    result["entities"] = extract_entities_fallback(command)

    return result


def extract_entities_fallback(command: str) -> Dict[str, Any]:
    """
    Extract entities from command using regex patterns.

    Args:
        command: Voice command text

    Returns:
        Dict of extracted entities
    """
    entities = {
        "client_name": None,
        "case_name": None,
        "invoice_number": None,
        "amount": None,
        "date": None,
        "contact_type": None,
        "notes": None,
    }

    # Extract invoice number
    inv_match = re.search(r'invoice\s*#?\s*(\d+|INV-\d+)', command, re.IGNORECASE)
    if inv_match:
        entities["invoice_number"] = inv_match.group(1)

    # Extract amount
    amount_match = re.search(r'\$\s*([\d,]+(?:\.\d{2})?)', command)
    if amount_match:
        entities["amount"] = float(amount_match.group(1).replace(',', ''))

    # Extract names (heuristic: capitalized words after "for" or "to" or "from")
    name_match = re.search(r'(?:for|to|from|client)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', command)
    if name_match:
        entities["client_name"] = name_match.group(1)

    # Extract case name (after "case" or "matter")
    case_match = re.search(r'(?:case|matter)\s+([A-Z][a-z]+(?:\s+[A-Za-z]+)*)', command)
    if case_match:
        entities["case_name"] = case_match.group(1)

    # Extract contact type
    if "call" in command.lower():
        entities["contact_type"] = "call"
    elif "email" in command.lower():
        entities["contact_type"] = "email"
    elif "meeting" in command.lower() or "met" in command.lower():
        entities["contact_type"] = "meeting"

    return entities


# =============================================================================
# DISAMBIGUATION
# =============================================================================

def find_matching_clients(name_query: str, user_id: int) -> List[Dict[str, Any]]:
    """
    Find clients matching a name query (fuzzy matching).

    Design Decision: Return all matches for disambiguation list.

    Args:
        name_query: Name to search for
        user_id: User ID

    Returns:
        List of matching clients
    """
    if not name_query:
        return []

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        # Simple LIKE search for now
        search_term = f"%{name_query}%"
        cursor.execute("""
            SELECT client_id, client_name, email, phone
            FROM clients
            WHERE user_id = ? AND client_name LIKE ?
            ORDER BY client_name
            LIMIT 10
        """, (user_id, search_term))

        matches = []
        for row in cursor.fetchall():
            matches.append({
                "client_id": row["client_id"],
                "client_name": row["client_name"],
                "email": row["email"],
                "phone": row["phone"],
            })

        return matches


def find_matching_cases(case_query: str, user_id: int) -> List[Dict[str, Any]]:
    """
    Find cases matching a name/title query.

    Args:
        case_query: Case name to search for
        user_id: User ID

    Returns:
        List of matching cases
    """
    if not case_query:
        return []

    # Note: This would query the BHR cases table
    # For now, search invoices which have case info
    with get_accounting_db() as conn:
        cursor = conn.cursor()

        search_term = f"%{case_query}%"
        cursor.execute("""
            SELECT DISTINCT case_id, case_name, client_name
            FROM invoices
            WHERE user_id = ? AND (case_id LIKE ? OR case_name LIKE ?)
            ORDER BY case_name
            LIMIT 10
        """, (user_id, search_term, search_term))

        matches = []
        for row in cursor.fetchall():
            matches.append({
                "case_id": row["case_id"],
                "case_name": row["case_name"],
                "client_name": row["client_name"],
            })

        return matches


def create_disambiguation_response(
    matches: List[Dict[str, Any]],
    entity_type: str,
    original_query: str
) -> Dict[str, Any]:
    """
    Create a disambiguation response when multiple matches are found.

    Design Decision: Show disambiguation list for user to choose.

    Args:
        matches: List of matching entities
        entity_type: "client" or "case"
        original_query: The original search query

    Returns:
        Dict with disambiguation options
    """
    if len(matches) == 0:
        return {
            "requires_disambiguation": False,
            "no_matches": True,
            "message": f"No {entity_type}s found matching '{original_query}'",
        }

    if len(matches) == 1:
        return {
            "requires_disambiguation": False,
            "match": matches[0],
        }

    # Multiple matches - need disambiguation
    options = []
    for i, match in enumerate(matches, 1):
        if entity_type == "client":
            label = f"[{i}] {match['client_name']}"
            if match.get("email"):
                label += f" ({match['email']})"
        else:
            label = f"[{i}] {match.get('case_name', match.get('case_id', 'Unknown'))}"
            if match.get("client_name"):
                label += f" - {match['client_name']}"
        options.append({"index": i, "label": label, "data": match})

    return {
        "requires_disambiguation": True,
        "entity_type": entity_type,
        "query": original_query,
        "options": options,
        "message": f"Found {len(matches)} {entity_type}s matching '{original_query}'. Please specify which one:",
    }


# =============================================================================
# CONFIDENCE HANDLING
# =============================================================================

def check_confidence_threshold(parsed_result: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """
    Check if the parsed result meets the confidence threshold.

    Design Decision: 70% threshold, below = ask for confirmation.

    Args:
        parsed_result: Result from intent parsing

    Returns:
        Tuple of (meets_threshold, confirmation_message)
    """
    confidence = parsed_result.get("confidence", 0)

    if confidence >= CONFIDENCE_THRESHOLD:
        return True, None

    # Below threshold - need confirmation
    intent = parsed_result.get("intent", "unknown")
    entities = parsed_result.get("entities", {})

    # Build confirmation message
    entity_desc = []
    if entities.get("client_name"):
        entity_desc.append(f"client '{entities['client_name']}'")
    if entities.get("case_name"):
        entity_desc.append(f"case '{entities['case_name']}'")
    if entities.get("amount"):
        entity_desc.append(f"${entities['amount']:.2f}")

    entity_str = " for " + ", ".join(entity_desc) if entity_desc else ""

    confirmation_msg = f"Did you say '{intent.replace('_', ' ')}'{entity_str}? Please confirm or repeat your command."

    return False, confirmation_msg


# =============================================================================
# INTENT REQUIRES APPROVAL CHECK
# =============================================================================

def intent_requires_approval(intent: str) -> bool:
    """
    Check if an intent requires pending approval.

    Design Decision: Financial operations only require approval.

    Args:
        intent: Intent name

    Returns:
        bool: True if requires approval
    """
    return intent in REQUIRES_APPROVAL_INTENTS


# =============================================================================
# TESTING / DEBUG
# =============================================================================

if __name__ == "__main__":
    print("Voice Intent Parser Module")
    print("==========================")
    print(f"LLM: {OLLAMA_MODEL} @ {OLLAMA_HOST}")
    print(f"Confidence threshold: {CONFIDENCE_THRESHOLD * 100}%")
    print(f"\nAll intents: {ALL_INTENTS}")
    print(f"\nRequires approval: {REQUIRES_APPROVAL_INTENTS}")

    # Test fallback parser
    test_commands = [
        "Generate an invoice for the Johnson case",
        "Send a reminder for invoice 3",
        "Mark invoice 5 as paid, they paid $1,500",
        "I just called John Smith about the contract review",
        "What's the total outstanding for all clients?",
        "Check the health score for Thompson",
    ]

    print("\n\nFallback Parser Tests:")
    print("-" * 50)
    for cmd in test_commands:
        result = parse_intent_fallback(cmd)
        print(f"\nCommand: {cmd}")
        print(f"  Intent: {result['intent']}")
        print(f"  Confidence: {result['confidence']}")
        print(f"  Entities: {result['entities']}")
