"""
state_machine.py - Template-Agnostic Intake State Machine
===========================================================
Controls the flow of an intake session. Does NOT know about
specific practice areas -- it reads the template and advances.

The database is the master. This module:
1. Reads the template definition
2. Given current state + input, returns the next action
3. Does NOT call any LLM. LLM calls happen in intake_engine.py.
4. Does NOT touch the database. Database writes happen in intake_engine.py.

State-first: this is pure logic.

Author: Privacce Labs
Version: 1.0.0
"""

from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field


@dataclass
class StepResult:
    """What the state machine tells the caller to do next."""
    action: str                     # 'show_step', 'start_chat', 'ask_question', 'finish', 'already_complete'
    step_id: Optional[str] = None
    step_definition: Optional[Dict] = None
    question_id: Optional[str] = None
    question_definition: Optional[Dict] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class IntakeStateMachine:
    """
    Template-agnostic state machine for intake flow.

    Usage:
        sm = IntakeStateMachine(template_config, chat_pool_config)

        # Phase 1: Form
        first_step = sm.get_initial_step()
        next_step = sm.advance_form(current_step_id, submitted_fields, all_lead_fields)

        # Phase 2: Chat
        questions = sm.select_chat_questions(all_lead_fields)
        next_q = sm.advance_chat(current_question_id, answered_ids)
    """

    def __init__(
        self,
        template_config: Dict[str, Any],
        chat_pool_config: Dict[str, Any],
    ):
        self.template = template_config
        self.chat_pool = chat_pool_config
        self.steps = template_config["steps"]
        self.step_index = {s["id"]: i for i, s in enumerate(self.steps)}
        self.essential_fields = template_config.get("essential_fields", [])

    def get_initial_step(self) -> StepResult:
        """Return the first step of the form phase."""
        if not self.steps:
            return StepResult(action="finish", metadata={"reason": "no_steps"})

        first = self.steps[0]
        return StepResult(
            action="show_step",
            step_id=first["id"],
            step_definition=first,
        )

    def advance_form(
        self,
        current_step_id: str,
        submitted_fields: Dict[str, Any],
        all_lead_fields: Dict[str, Any],
    ) -> StepResult:
        """
        Process a form step submission and determine the next step.

        Handles:
        - Simple 'next' transitions
        - Conditional routing based on field values
        - Template switching (when routing to __template:xxx:step_id)
        - Transition to chat phase (__phase:chat)

        Returns:
            StepResult with action='show_step' or action='start_chat'
        """
        if current_step_id not in self.step_index:
            return StepResult(action="finish", metadata={"error": f"Unknown step: {current_step_id}"})

        step = self.steps[self.step_index[current_step_id]]

        # Determine next destination
        next_target = self._resolve_next(step, submitted_fields, all_lead_fields)

        if next_target is None:
            # Last step, move to chat
            return StepResult(action="start_chat")

        if next_target == "__phase:chat":
            return StepResult(action="start_chat")

        if next_target.startswith("__template:"):
            # Route to a different template
            # Format: __template:template_slug:step_id
            parts = next_target.split(":")
            return StepResult(
                action="switch_template",
                metadata={
                    "target_template": parts[1],
                    "target_step": parts[2] if len(parts) > 2 else None,
                },
            )

        # Normal step within this template
        if next_target in self.step_index:
            next_step = self.steps[self.step_index[next_target]]
            return StepResult(
                action="show_step",
                step_id=next_step["id"],
                step_definition=next_step,
            )

        return StepResult(action="finish", metadata={"error": f"Unknown target: {next_target}"})

    def _resolve_next(
        self,
        step: Dict[str, Any],
        submitted_fields: Dict[str, Any],
        all_lead_fields: Dict[str, Any],
    ) -> Optional[str]:
        """
        Resolve the next step/phase from a step definition.
        Checks routing first (conditional), then falls back to 'next' (linear).
        """
        # Check routing (conditional branching based on field values)
        if "routing" in step:
            routing = step["routing"]
            route_field = routing["field"]
            # Check submitted fields first, then all fields
            value = submitted_fields.get(route_field) or all_lead_fields.get(route_field)
            routes = routing.get("routes", {})
            if value and value in routes:
                return routes[value]

        # Linear next
        if "next" in step:
            return step["next"]

        # No next defined = last step
        return None

    def get_step_by_id(self, step_id: str) -> Optional[Dict[str, Any]]:
        """Look up a step by its ID."""
        if step_id in self.step_index:
            return self.steps[self.step_index[step_id]]
        return None

    def evaluate_condition(
        self,
        condition: Dict[str, Any],
        all_lead_fields: Dict[str, Any],
    ) -> bool:
        """
        Evaluate a conditional expression from a template.

        Supports:
        - {"field": "x", "op": "eq", "value": "y"}
        - {"field": "x", "op": "neq", "value": "y"}
        - {"field": "x", "op": "in", "value": ["a", "b"]}
        - {"op": "and", "conditions": [...]}
        - {"op": "or", "conditions": [...]}
        """
        op = condition.get("op", "eq")

        if op == "and":
            return all(
                self.evaluate_condition(c, all_lead_fields)
                for c in condition.get("conditions", [])
            )

        if op == "or":
            return any(
                self.evaluate_condition(c, all_lead_fields)
                for c in condition.get("conditions", [])
            )

        field_key = condition.get("field", "")
        expected = condition.get("value")
        actual = all_lead_fields.get(field_key)

        if op == "eq":
            return actual == expected
        elif op == "neq":
            return actual != expected
        elif op == "in":
            return actual in (expected if isinstance(expected, list) else [expected])
        elif op == "not_in":
            return actual not in (expected if isinstance(expected, list) else [expected])
        elif op == "exists":
            return actual is not None and actual != ""
        elif op == "not_exists":
            return actual is None or actual == ""

        return False

    def get_form_step_count(self) -> int:
        """Number of steps in the form phase (excluding the shared step_1 if routing away)."""
        return len(self.steps)

    def get_completion_percentage(
        self,
        phase: str,
        current_step_id: Optional[str],
        answered_question_ids: List[str],
        total_questions_selected: int,
    ) -> int:
        """
        Calculate 0-100 completion percentage for progress indicator.

        Form phase: based on step position.
        Chat phase: based on questions answered vs total selected.
        """
        total_steps = len(self.steps)

        if phase == "form":
            if current_step_id and current_step_id in self.step_index:
                completed = self.step_index[current_step_id] + 1
                # Form is first 60%, chat is last 40%
                return min(int((completed / total_steps) * 60), 60)
            return 0

        elif phase == "chat":
            if total_questions_selected == 0:
                return 100
            chat_progress = len(answered_question_ids) / total_questions_selected
            # Chat goes from 60% to 100%
            return min(int(60 + chat_progress * 40), 100)

        return 100  # complete

    def get_missing_essentials(
        self,
        all_lead_fields: Dict[str, Any],
    ) -> List[str]:
        """Return list of essential field keys that are still missing."""
        missing = []
        for key in self.essential_fields:
            val = all_lead_fields.get(key)
            if val is None or val == "":
                missing.append(key)
        return missing
