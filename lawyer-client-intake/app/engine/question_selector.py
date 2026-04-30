"""
question_selector.py - Intelligent Question Selection for Phase 2
==================================================================
Analyzes gaps in collected data and selects 3-5 follow-up questions.

Rules:
1. ALWAYS questions are always included (A, B, E, G per config)
2. CONDITIONAL questions included based on selection_rule evaluation
3. Questions are skipped if skip_if_fields_present are already collected
4. G (open narrative) is always last
5. Min 3, max 5 questions

Author: Privacce Labs
Version: 1.0.0
"""

from typing import List, Dict, Any


def select_questions(
    chat_pool: Dict[str, Any],
    all_lead_fields: Dict[str, Any],
    template_config: Dict[str, Any] = None,
) -> List[Dict[str, Any]]:
    """
    Select 3-5 questions from the chat pool based on gaps in lead data.

    Args:
        chat_pool: Full chat pool config (from chat_pool.json)
        all_lead_fields: All fields collected so far (from Phase 1 form)
        template_config: Template config (for conditional evaluation, optional)

    Returns:
        Ordered list of question definitions to ask (3-5 questions)
    """
    questions = chat_pool.get("questions", [])
    always_include = set(chat_pool.get("always_include", []))
    always_last = chat_pool.get("always_last", "G")
    min_q = chat_pool.get("min_questions", 3)
    max_q = chat_pool.get("max_questions", 5)

    selected = []

    for q in questions:
        qid = q["id"]
        rule = q.get("selection_rule", "CONDITIONAL")

        # Always-include questions
        if rule == "ALWAYS" or qid in always_include:
            if not should_skip_question(q, all_lead_fields):
                selected.append(q)
            else:
                # Even if skip conditions met, always-include questions are still added
                # unless the data is truly redundant
                if qid in always_include:
                    selected.append(q)
            continue

        # Conditional questions - evaluate the rule
        if isinstance(rule, dict):
            if _evaluate_rule(rule, all_lead_fields):
                if not should_skip_question(q, all_lead_fields):
                    selected.append(q)
            continue

        # CONDITIONAL without specific rule - include if we need more questions
        if rule == "CONDITIONAL":
            if not should_skip_question(q, all_lead_fields):
                selected.append(q)

    # Enforce min/max bounds
    if len(selected) > max_q:
        # Keep always-include, then rule-matched conditionals, then generic conditionals
        always = [q for q in selected if q["id"] in always_include]
        rule_matched = [q for q in selected if q["id"] not in always_include
                        and isinstance(q.get("selection_rule"), dict)]
        generic = [q for q in selected if q["id"] not in always_include
                   and not isinstance(q.get("selection_rule"), dict)]
        rule_matched.sort(key=lambda q: q.get("order_priority", 50))
        generic.sort(key=lambda q: q.get("order_priority", 50))
        remaining_slots = max_q - len(always)
        extras = (rule_matched + generic)[:remaining_slots]
        selected = always + extras

    # Ensure minimum (unlikely to hit this given 4 ALWAYS questions)
    if len(selected) < min_q:
        # Add back skipped conditional questions
        for q in questions:
            if q not in selected and len(selected) < min_q:
                selected.append(q)

    # Reorder and ensure G is last
    selected = reorder_questions(selected, always_last)

    return selected


def should_skip_question(
    question: Dict[str, Any],
    all_lead_fields: Dict[str, Any],
) -> bool:
    """
    Check if a question should be skipped because its target data
    is already present in lead_fields.
    """
    skip_fields = question.get("skip_if_fields_present", [])
    if not skip_fields:
        return False

    # Skip only if ALL specified fields are already present and non-empty
    return all(
        all_lead_fields.get(f) is not None and all_lead_fields.get(f) != ""
        for f in skip_fields
    )


def reorder_questions(
    questions: List[Dict[str, Any]],
    always_last_id: str = "G",
) -> List[Dict[str, Any]]:
    """
    Sort questions by order_priority, with always_last_id guaranteed to be last.
    """
    last_q = None
    others = []

    for q in questions:
        if q["id"] == always_last_id:
            last_q = q
        else:
            others.append(q)

    others.sort(key=lambda q: q.get("order_priority", 50))

    if last_q:
        others.append(last_q)

    return others


def _evaluate_rule(
    rule: Dict[str, Any],
    all_lead_fields: Dict[str, Any],
) -> bool:
    """
    Evaluate a selection rule condition.
    Same format as state_machine.evaluate_condition.
    """
    op = rule.get("op", "eq")

    if op == "and":
        return all(
            _evaluate_rule(c, all_lead_fields)
            for c in rule.get("conditions", [])
        )

    if op == "or":
        return any(
            _evaluate_rule(c, all_lead_fields)
            for c in rule.get("conditions", [])
        )

    field_key = rule.get("field", "")
    expected = rule.get("value")
    actual = all_lead_fields.get(field_key)

    if op == "eq":
        return actual == expected
    elif op == "neq":
        return actual != expected
    elif op == "in":
        return actual in (expected if isinstance(expected, list) else [expected])
    elif op == "not_in":
        return actual not in (expected if isinstance(expected, list) else [expected])

    return False
