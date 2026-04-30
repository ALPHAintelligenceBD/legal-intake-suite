"""
test_llm_client.py - LLM Client Tests
=========================================
All 6 placeholder responses, safe wrapper behavior.
"""

import json
import pytest
from unittest.mock import patch
from app.llm.client import call_llm, call_llm_safe, LLMError


class TestPlaceholderMode:

    def test_field_extraction_placeholder(self):
        result = call_llm("Extract fields", purpose="field_extraction")
        data = json.loads(result)
        assert "current_status" in data
        assert "situation_description" in data

    def test_question_polish_placeholder(self):
        result = call_llm("Polish question", purpose="question_polish")
        assert len(result) > 10

    def test_memo_summary_placeholder(self):
        result = call_llm("Write summary", purpose="memo_summary")
        assert "immigration" in result.lower() or "intake" in result.lower()

    def test_doc_extraction_placeholder(self):
        result = call_llm("Extract doc", purpose="doc_extraction")
        data = json.loads(result)
        assert "doc_type_guess" in data

    def test_skip_detection_placeholder(self):
        result = call_llm("Detect skip", purpose="skip_detection")
        # Placeholder returns "NO" (not JSON)
        assert result == "NO"

    def test_enrichment_analysis_placeholder(self):
        result = call_llm("Analyze enrichment", purpose="enrichment_analysis")
        data = json.loads(result)
        assert "summary" in data
        assert "relevance_score" in data

    def test_unknown_purpose_returns_default(self):
        # Unknown purpose returns empty JSON in placeholder mode (no error)
        result = call_llm("test", purpose="unknown_purpose")
        assert result == "{}"


class TestSafeWrapper:

    def test_safe_returns_result_on_success(self):
        result = call_llm_safe("test", purpose="question_polish", fallback="fallback")
        assert result != "fallback"
        assert len(result) > 0

    def test_safe_returns_fallback_on_error(self):
        with patch("app.llm.client.call_llm", side_effect=LLMError("test error")):
            result = call_llm_safe("test", purpose="field_extraction", fallback="safe_value")
            assert result == "safe_value"

    def test_safe_with_empty_fallback(self):
        with patch("app.llm.client.call_llm", side_effect=LLMError("test error")):
            result = call_llm_safe("test", purpose="field_extraction", fallback="")
            assert result == ""
