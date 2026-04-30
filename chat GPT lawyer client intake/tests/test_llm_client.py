"""
test_llm_client.py - LLM Client Tests
=========================================
Tests the placeholder LLM client and safe wrapper.

Author: Privacce Labs
"""

import pytest
from app.llm.client import call_llm, call_llm_safe, LLMError, PLACEHOLDER_RESPONSES


class TestPlaceholderMode:

    def test_field_extraction_returns_json(self):
        result = call_llm("test prompt", "field_extraction")
        assert "fault_description" in result
        assert "liability_indicator" in result

    def test_question_polish_returns_string(self):
        result = call_llm("test prompt", "question_polish")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_memo_summary_returns_summary(self):
        result = call_llm("test prompt", "memo_summary")
        assert "personal injury" in result.lower() or "case" in result.lower()

    def test_doc_extraction_returns_json(self):
        result = call_llm("test prompt", "doc_extraction")
        assert "doc_type_guess" in result

    def test_skip_detection_returns_no(self):
        result = call_llm("test prompt", "skip_detection")
        assert result in ("YES", "NO")

    def test_unknown_purpose_returns_empty(self):
        result = call_llm("test prompt", "nonexistent_purpose")
        assert result == "{}"


class TestSafeWrapper:

    def test_safe_returns_normal_response(self):
        result = call_llm_safe("test", "question_polish", fallback="fallback")
        assert result != "fallback"

    def test_safe_all_purposes_have_responses(self):
        for purpose in PLACEHOLDER_RESPONSES:
            result = call_llm_safe("test", purpose, fallback="FAIL")
            assert result != "FAIL", f"No response for purpose: {purpose}"
