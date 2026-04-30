"""
test_enrichment.py - Enrichment Module Tests
================================================
Placeholder search, query building, analysis, scoring, orchestration.
"""

import json
import pytest
from app.enrichment.crawler import (
    PlaceholderSearchProvider, build_search_queries,
    crawl_for_dimension, SearchResult,
)
from app.enrichment.analyzer import (
    analyze_search_results, _fallback_keyword_analysis, _empty_analysis,
)
from app.enrichment.scorer import (
    score_country_conditions, score_occupation_analysis,
    score_financial_profile, score_case_success_likelihood,
    score_dimension, apply_firm_weights,
)
from app.enrichment.engine import run_enrichment, get_enrichment_results, EnrichmentResult
from tests.conftest import set_lead_fields


class TestPlaceholderSearch:

    def test_placeholder_returns_results(self):
        provider = PlaceholderSearchProvider()
        results = provider.search("country conditions test")
        assert len(results) > 0
        assert isinstance(results[0], SearchResult)

    def test_placeholder_returns_correct_dimension(self):
        provider = PlaceholderSearchProvider()
        results = provider.search("occupation analysis demand")
        assert len(results) > 0
        assert any("occupation" in r.title.lower() or "labor" in r.title.lower()
                    or "stem" in r.title.lower() for r in results)


class TestQueryBuilding:

    def test_country_conditions_queries(self):
        context = {"country_of_origin": "Venezuela", "case_type": "asylum_refugee"}
        queries = build_search_queries("country_conditions", context)
        assert len(queries) >= 2
        assert any("Venezuela" in q for q in queries)

    def test_occupation_queries(self):
        context = {"occupation": "Software Engineer", "visa_type": "h1b", "case_type": "employment_based"}
        queries = build_search_queries("occupation_analysis", context)
        assert len(queries) >= 2
        assert any("Software Engineer" in q for q in queries)

    def test_financial_queries(self):
        context = {"country_of_origin": "Mexico", "case_type": "family_based"}
        queries = build_search_queries("financial_profile", context)
        assert len(queries) >= 1
        assert any("poverty" in q.lower() for q in queries)

    def test_case_success_queries(self):
        context = {"case_type": "asylum_refugee", "visa_type": ""}
        queries = build_search_queries("case_success_likelihood", context)
        assert len(queries) >= 1


class TestCrawlForDimension:

    def test_crawl_returns_results(self):
        context = {"case_type": "asylum_refugee", "country_of_origin": "Venezuela"}
        results = crawl_for_dimension("country_conditions", context)
        assert len(results) > 0

    def test_crawl_deduplicates_urls(self):
        context = {"case_type": "employment_based", "occupation": "Engineer"}
        results = crawl_for_dimension("occupation_analysis", context)
        urls = [r.url for r in results]
        assert len(urls) == len(set(urls))


class TestAnalyzer:

    def test_analyze_with_placeholder_llm(self):
        results = [SearchResult("Test", "http://test.com", "High demand STEM occupation")]
        context = {"case_type": "employment_based"}
        analysis = analyze_search_results("occupation_analysis", results, context)
        assert "summary" in analysis
        assert "relevance_score" in analysis

    def test_empty_results_returns_empty_analysis(self):
        analysis = _empty_analysis("country_conditions")
        assert analysis["relevance_score"] == 0
        assert analysis["confidence"] == 0.0

    def test_fallback_keyword_analysis(self):
        results = [
            SearchResult("Test", "http://test.com",
                         "STEM field with high demand and shortage of workers"),
        ]
        analysis = _fallback_keyword_analysis("occupation_analysis", results)
        assert analysis["relevance_score"] > 0
        assert len(analysis["key_findings"]) > 0
        assert analysis["confidence"] == 0.3

    def test_fallback_negative_keywords(self):
        results = [
            SearchResult("Test", "http://test.com",
                         "Declining demand in this occupation, low demand outlook"),
        ]
        analysis = _fallback_keyword_analysis("occupation_analysis", results)
        assert any("concern" in f.lower() or "declining" in f.lower()
                    for f in analysis["key_findings"])


class TestScorer:

    def test_score_country_asylum(self):
        analysis = {"relevance_score": 10,
                     "key_findings": ["Reports of persecution and violence in the region"]}
        context = {"case_type": "asylum_refugee"}
        score = score_country_conditions(analysis, context)
        assert 0 <= score <= 25
        assert score >= 10  # Bad conditions = higher score for asylum

    def test_score_country_non_asylum(self):
        analysis = {"relevance_score": 15, "key_findings": []}
        context = {"case_type": "family_based"}
        score = score_country_conditions(analysis, context)
        assert 0 <= score <= 25

    def test_score_occupation_stem(self):
        analysis = {"relevance_score": 12,
                     "key_findings": ["STEM classified occupation with high demand"]}
        score = score_occupation_analysis(analysis, {})
        assert score >= 20

    def test_score_occupation_declining(self):
        analysis = {"relevance_score": 10,
                     "key_findings": ["Declining demand in this field"]}
        score = score_occupation_analysis(analysis, {})
        assert score < 10

    def test_score_financial_above_poverty(self):
        analysis = {"relevance_score": 15,
                     "key_findings": ["Income above poverty guidelines, sufficient for sponsorship"]}
        score = score_financial_profile(analysis, {})
        assert score >= 15

    def test_score_financial_below_poverty(self):
        analysis = {"relevance_score": 10,
                     "key_findings": ["Income below poverty level, insufficient"]}
        score = score_financial_profile(analysis, {})
        assert score < 5

    def test_score_case_success_high_approval(self):
        analysis = {"relevance_score": 12,
                     "key_findings": ["High approval rate for this petition type"]}
        score = score_case_success_likelihood(analysis, {})
        assert score >= 15

    def test_score_dimension_dispatcher(self):
        analysis = {"relevance_score": 10, "key_findings": []}
        for dim in ["country_conditions", "occupation_analysis",
                     "financial_profile", "case_success_likelihood"]:
            score = score_dimension(dim, analysis, {})
            assert 0 <= score <= 25

    def test_score_dimension_unknown(self):
        analysis = {"relevance_score": 7}
        score = score_dimension("unknown_dim", analysis, {})
        assert score == 7


class TestFirmWeights:

    def test_neutral_weight_no_change(self):
        scores = {"country_conditions": 20, "occupation_analysis": 15}
        weights = {"country_conditions": 50, "occupation_analysis": 50}
        result = apply_firm_weights(scores, weights)
        assert result["country_conditions"] == 20.0
        assert result["occupation_analysis"] == 15.0

    def test_double_weight(self):
        scores = {"country_conditions": 10}
        weights = {"country_conditions": 100}
        result = apply_firm_weights(scores, weights)
        assert result["country_conditions"] == 20.0

    def test_zero_weight(self):
        scores = {"country_conditions": 20}
        weights = {"country_conditions": 0}
        result = apply_firm_weights(scores, weights)
        assert result["country_conditions"] == 0.0

    def test_cap_at_25(self):
        scores = {"country_conditions": 20}
        weights = {"country_conditions": 100}
        result = apply_firm_weights(scores, weights)
        assert result["country_conditions"] <= 25.0

    def test_default_weight_50(self):
        scores = {"country_conditions": 20}
        weights = {}  # No weights specified
        result = apply_firm_weights(scores, weights)
        assert result["country_conditions"] == 20.0


class TestEnrichmentOrchestration:

    def test_run_enrichment(self, db_path, lead_id, family_based_qualified_fields):
        set_lead_fields(db_path, lead_id, family_based_qualified_fields)
        result = run_enrichment(
            lead_id="lead_test123456",
            all_fields=family_based_qualified_fields,
            case_type="family_based",
            db_path=db_path,
        )
        assert isinstance(result, EnrichmentResult)
        assert result.lead_id == "lead_test123456"
        assert len(result.dimensions) == 4
        assert result.total_score >= 0
        assert result.max_total == 100

    def test_enrichment_stored_in_db(self, db_path, lead_id, family_based_qualified_fields):
        set_lead_fields(db_path, lead_id, family_based_qualified_fields)
        run_enrichment("lead_test123456", family_based_qualified_fields,
                       "family_based", db_path=db_path)
        result = get_enrichment_results("lead_test123456", db_path)
        assert result is not None
        assert len(result.dimensions) == 4

    def test_enrichment_disabled(self, db_path, monkeypatch):
        from app.config import settings
        monkeypatch.setattr(settings, "enrichment_enabled", False)
        result = run_enrichment("lead_test123456", {}, "family_based", db_path=db_path)
        assert len(result.dimensions) == 0
        assert result.total_score == 0
