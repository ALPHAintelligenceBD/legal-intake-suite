"""
crawler.py - Web Search Abstraction for Enrichment
====================================================
Provides search providers (placeholder, Google, Bing) and query builders
for each enrichment dimension.

In placeholder mode, returns deterministic test results.

Author: Privacce Labs
Version: 1.0.0
"""

import logging
from typing import List, Dict, Any
from dataclasses import dataclass

from app.config import settings

logger = logging.getLogger("EnrichmentCrawler")


@dataclass
class SearchResult:
    """A single web search result."""
    title: str
    url: str
    snippet: str


# =====================================================================
# PLACEHOLDER SEARCH RESULTS
# =====================================================================

PLACEHOLDER_RESULTS = {
    "country_conditions": [
        SearchResult(
            title="Country Conditions Report - State Department",
            url="https://example.com/country-report",
            snippet="The human rights situation remains concerning with reports of political persecution and restricted freedoms.",
        ),
        SearchResult(
            title="UNHCR Country Assessment",
            url="https://example.com/unhcr-assessment",
            snippet="Internal displacement and cross-border refugee flows continue. Protection needs remain significant.",
        ),
    ],
    "occupation_analysis": [
        SearchResult(
            title="Bureau of Labor Statistics - Occupation Outlook",
            url="https://example.com/bls-outlook",
            snippet="Employment in this occupation is projected to grow 8% from 2024 to 2034, about as fast as the average.",
        ),
        SearchResult(
            title="STEM Occupation Classification",
            url="https://example.com/stem-classification",
            snippet="This occupation is classified as a STEM field under DHS designation. H-1B cap exemption may apply.",
        ),
    ],
    "financial_profile": [
        SearchResult(
            title="Federal Poverty Guidelines 2026",
            url="https://example.com/poverty-guidelines",
            snippet="The 2026 federal poverty guidelines for a household of 4 in the 48 contiguous states is $31,800.",
        ),
        SearchResult(
            title="Affidavit of Support Income Requirements",
            url="https://example.com/i864-requirements",
            snippet="Sponsors must demonstrate income at or above 125% of the federal poverty guidelines for household size.",
        ),
    ],
    "case_success_likelihood": [
        SearchResult(
            title="USCIS Processing Times and Approval Rates",
            url="https://example.com/uscis-stats",
            snippet="The approval rate for this petition type was approximately 82% in fiscal year 2025.",
        ),
        SearchResult(
            title="Immigration Court Statistics",
            url="https://example.com/court-stats",
            snippet="Denial rates vary significantly by immigration court location and judge assignment.",
        ),
    ],
}


# =====================================================================
# SEARCH PROVIDERS
# =====================================================================

class PlaceholderSearchProvider:
    """Returns deterministic test results. No API calls."""

    def search(self, query: str, max_results: int = 5) -> List[SearchResult]:
        logger.debug(f"Placeholder search: {query}")
        # Return results based on which dimension keywords appear in query
        for dimension, results in PLACEHOLDER_RESULTS.items():
            if dimension.replace("_", " ") in query.lower():
                return results[:max_results]
        # Default fallback
        return PLACEHOLDER_RESULTS.get("case_success_likelihood", [])[:max_results]


# Uncomment to enable real search providers:
#
# class GoogleSearchProvider:
#     """Google Custom Search API provider."""
#     def __init__(self, api_key: str, cx: str):
#         self.api_key = api_key
#         self.cx = cx
#
#     def search(self, query: str, max_results: int = 5) -> List[SearchResult]:
#         import httpx
#         response = httpx.get(
#             "https://www.googleapis.com/customsearch/v1",
#             params={"key": self.api_key, "cx": self.cx, "q": query, "num": max_results},
#             timeout=15,
#         )
#         response.raise_for_status()
#         results = []
#         for item in response.json().get("items", []):
#             results.append(SearchResult(
#                 title=item.get("title", ""),
#                 url=item.get("link", ""),
#                 snippet=item.get("snippet", ""),
#             ))
#         return results
#
# class BingSearchProvider:
#     """Bing Search API provider."""
#     def __init__(self, api_key: str):
#         self.api_key = api_key
#
#     def search(self, query: str, max_results: int = 5) -> List[SearchResult]:
#         import httpx
#         response = httpx.get(
#             "https://api.bing.microsoft.com/v7.0/search",
#             headers={"Ocp-Apim-Subscription-Key": self.api_key},
#             params={"q": query, "count": max_results},
#             timeout=15,
#         )
#         response.raise_for_status()
#         results = []
#         for item in response.json().get("webPages", {}).get("value", []):
#             results.append(SearchResult(
#                 title=item.get("name", ""),
#                 url=item.get("url", ""),
#                 snippet=item.get("snippet", ""),
#             ))
#         return results


def get_search_provider():
    """Factory: return the configured search provider."""
    provider = settings.search_api_provider

    if provider == "placeholder":
        return PlaceholderSearchProvider()

    # Uncomment to enable:
    # if provider == "google":
    #     return GoogleSearchProvider(settings.search_api_key, settings.search_cx)
    # if provider == "bing":
    #     return BingSearchProvider(settings.search_api_key)

    logger.warning(f"Unknown search provider '{provider}', using placeholder")
    return PlaceholderSearchProvider()


# =====================================================================
# QUERY BUILDERS
# =====================================================================

def build_search_queries(
    dimension: str,
    case_context: Dict[str, Any],
) -> List[str]:
    """
    Build 2-3 search queries for a given enrichment dimension.

    Args:
        dimension: The enrichment dimension name.
        case_context: Relevant case fields for query construction.

    Returns:
        List of search query strings.
    """
    country = case_context.get("country_of_origin", "")
    occupation = case_context.get("occupation", "")
    visa_type = case_context.get("visa_type", "")
    case_type = case_context.get("case_type", "")

    if dimension == "country_conditions":
        queries = [
            f"{country} human rights conditions {case_type.replace('_', ' ')}",
        ]
        if case_type == "asylum_refugee":
            queries.append(f"{country} persecution political situation")
        else:
            queries.append(f"{country} economic conditions immigration")
        return queries

    elif dimension == "occupation_analysis":
        queries = [
            f"{occupation} occupation outlook demand United States",
        ]
        if visa_type:
            queries.append(f"{visa_type} visa occupation requirements {occupation}")
        queries.append(f"{occupation} STEM classification labor market")
        return queries

    elif dimension == "financial_profile":
        queries = [
            "federal poverty guidelines affidavit of support income requirements",
            f"{country} average income economic indicators",
        ]
        return queries

    elif dimension == "case_success_likelihood":
        queries = [
            f"{case_type.replace('_', ' ')} approval rate USCIS statistics",
        ]
        if visa_type:
            queries.append(f"{visa_type} processing times approval rates")
        else:
            queries.append(f"{case_type.replace('_', ' ')} immigration case success rate")
        return queries

    return [f"{dimension.replace('_', ' ')} immigration {case_type.replace('_', ' ')}"]


def crawl_for_dimension(
    dimension: str,
    case_context: Dict[str, Any],
) -> List[SearchResult]:
    """
    Execute web searches for a single enrichment dimension.

    Args:
        dimension: The enrichment dimension.
        case_context: Case fields for query construction.

    Returns:
        Aggregated list of SearchResult objects.
    """
    provider = get_search_provider()
    queries = build_search_queries(dimension, case_context)
    max_per_query = settings.search_max_results

    all_results = []
    seen_urls = set()

    for query in queries:
        try:
            results = provider.search(query, max_per_query)
            for r in results:
                if r.url not in seen_urls:
                    all_results.append(r)
                    seen_urls.add(r.url)
        except Exception as e:
            logger.warning(f"Search failed for query '{query}': {e}")

    logger.info(f"Crawled {dimension}: {len(all_results)} results from {len(queries)} queries")
    return all_results
