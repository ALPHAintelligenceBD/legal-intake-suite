"""
engine.py - Enrichment Orchestrator
=====================================
Coordinates the full enrichment pipeline: crawl → analyze → score → store.

Enrichment scores are SEPARATE from the core 100-point intake score.
They appear as supplementary intelligence in the attorney memo.

Author: Privacce Labs
Version: 1.0.0
"""

import json
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from dataclasses import dataclass

from app.config import settings
from app.db.connection import get_db
from app.enrichment.crawler import crawl_for_dimension, SearchResult
from app.enrichment.analyzer import analyze_search_results
from app.enrichment.scorer import score_dimension, apply_firm_weights
from app.models.enums import EnrichmentDimension

logger = logging.getLogger("EnrichmentEngine")

ALL_DIMENSIONS = [d.value for d in EnrichmentDimension]


@dataclass
class DimensionResult:
    """Result for a single enrichment dimension."""
    dimension: str
    score: int
    max_score: int
    confidence: float
    summary: str
    key_findings: List[str]
    status: str  # "completed", "failed", "skipped"


@dataclass
class EnrichmentResult:
    """Complete enrichment result for a lead."""
    lead_id: str
    dimensions: List[DimensionResult]
    total_score: int
    max_total: int


def run_enrichment(
    lead_id: str,
    all_fields: Dict[str, Any],
    case_type: str,
    firm_weights: Dict[str, int] = None,
    db_path: str = None,
) -> EnrichmentResult:
    """
    Run the full enrichment pipeline for a lead.

    Steps:
    1. Build case context from fields
    2. For each dimension: crawl → analyze → score
    3. Store results in DB
    4. Return combined result

    Args:
        lead_id: The lead's external ID.
        all_fields: All collected lead fields.
        case_type: The case type.
        firm_weights: Optional per-firm dimension weights (0-100).
        db_path: Override DB path (for tests).

    Returns:
        EnrichmentResult with all dimension scores.
    """
    if not settings.enrichment_enabled:
        logger.info("Enrichment disabled, skipping")
        return EnrichmentResult(
            lead_id=lead_id, dimensions=[], total_score=0, max_total=100,
        )

    case_context = _build_case_context(all_fields, case_type)
    dimensions = []
    now = datetime.now(timezone.utc).isoformat()

    for dim in ALL_DIMENSIONS:
        try:
            # Step 1: Crawl
            search_results = crawl_for_dimension(dim, case_context)

            # Step 2: Analyze
            analysis = analyze_search_results(dim, search_results, case_context)

            # Step 3: Score
            score = score_dimension(dim, analysis, case_context)

            dim_result = DimensionResult(
                dimension=dim,
                score=score,
                max_score=25,
                confidence=analysis.get("confidence", 0.0),
                summary=analysis.get("summary", ""),
                key_findings=analysis.get("key_findings", []),
                status="completed",
            )

            # Store in DB
            _store_dimension_result(
                lead_id, dim, search_results, analysis, score,
                dim_result.confidence, now, db_path,
            )

        except Exception as e:
            logger.error(f"Enrichment failed for {dim}: {e}")
            dim_result = DimensionResult(
                dimension=dim, score=0, max_score=25,
                confidence=0.0, summary=f"Error: {str(e)}",
                key_findings=[], status="failed",
            )

        dimensions.append(dim_result)

    total = sum(d.score for d in dimensions)

    logger.info(
        f"Enrichment complete for {lead_id}: "
        f"total={total}/100, "
        f"dimensions={[(d.dimension, d.score) for d in dimensions]}"
    )

    return EnrichmentResult(
        lead_id=lead_id,
        dimensions=dimensions,
        total_score=total,
        max_total=100,
    )


def get_enrichment_results(
    lead_id: str,
    db_path: str = None,
) -> Optional[EnrichmentResult]:
    """
    Retrieve stored enrichment results for a lead.

    Args:
        lead_id: The lead's external ID.
        db_path: Override DB path.

    Returns:
        EnrichmentResult if found, None otherwise.
    """
    with get_db(db_path) as conn:
        # Get lead internal ID
        lead_row = conn.execute(
            "SELECT id FROM leads WHERE external_id = ?", (lead_id,)
        ).fetchone()
        if not lead_row:
            return None

        internal_id = lead_row[0]
        rows = conn.execute("""
            SELECT dimension, score, max_score, confidence,
                   analysis_json, status
            FROM enrichment_results
            WHERE lead_id = ?
            ORDER BY dimension
        """, (internal_id,)).fetchall()

    if not rows:
        return None

    dimensions = []
    for row in rows:
        analysis = json.loads(row[4]) if row[4] else {}
        dimensions.append(DimensionResult(
            dimension=row[0],
            score=row[1] or 0,
            max_score=row[2] or 25,
            confidence=row[3] or 0.0,
            summary=analysis.get("summary", ""),
            key_findings=analysis.get("key_findings", []),
            status=row[5] or "completed",
        ))

    total = sum(d.score for d in dimensions)
    return EnrichmentResult(
        lead_id=lead_id,
        dimensions=dimensions,
        total_score=total,
        max_total=100,
    )


def recalculate_enrichment_scores(
    lead_id: str,
    new_weights: Dict[str, int],
    db_path: str = None,
) -> Optional[EnrichmentResult]:
    """
    Re-score enrichment with new firm weights WITHOUT re-crawling.

    Reads stored raw analysis from DB, applies new weights, updates scores.

    Args:
        lead_id: The lead's external ID.
        new_weights: New dimension weights (0-100 per dimension).
        db_path: Override DB path.

    Returns:
        Updated EnrichmentResult.
    """
    with get_db(db_path) as conn:
        lead_row = conn.execute(
            "SELECT id FROM leads WHERE external_id = ?", (lead_id,)
        ).fetchone()
        if not lead_row:
            return None

        internal_id = lead_row[0]
        rows = conn.execute("""
            SELECT dimension, analysis_json, status
            FROM enrichment_results
            WHERE lead_id = ?
        """, (internal_id,)).fetchall()

    if not rows:
        return None

    # Re-score each dimension with new weights
    raw_scores = {}
    for row in rows:
        dim = row[0]
        analysis = json.loads(row[1]) if row[1] else {}
        raw_scores[dim] = analysis.get("relevance_score", 0)

    weighted = apply_firm_weights(raw_scores, new_weights)

    # Update DB
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        for dim, new_score in weighted.items():
            conn.execute("""
                UPDATE enrichment_results
                SET score = ?, updated_at = ?
                WHERE lead_id = ? AND dimension = ?
            """, (int(new_score), now, internal_id, dim))

    return get_enrichment_results(lead_id, db_path)


def _build_case_context(
    all_fields: Dict[str, Any],
    case_type: str,
) -> Dict[str, Any]:
    """Build a minimal case context dict for search query construction."""
    return {
        "case_type": case_type,
        "country_of_origin": all_fields.get("country_of_origin", ""),
        "country_of_birth": all_fields.get("country_of_birth", ""),
        "occupation": all_fields.get("occupation", ""),
        "visa_type": all_fields.get("visa_type", ""),
        "persecution_basis": all_fields.get("persecution_basis", ""),
        "education_level": all_fields.get("education_level", ""),
    }


def _store_dimension_result(
    lead_id: str,
    dimension: str,
    search_results: List[SearchResult],
    analysis: Dict[str, Any],
    score: int,
    confidence: float,
    now: str,
    db_path: str = None,
) -> None:
    """Store a single dimension's enrichment result in the DB."""
    with get_db(db_path) as conn:
        # Get lead internal ID
        lead_row = conn.execute(
            "SELECT id FROM leads WHERE external_id = ?", (lead_id,)
        ).fetchone()
        if not lead_row:
            logger.warning(f"Cannot store enrichment: lead {lead_id} not found")
            return

        internal_id = lead_row[0]
        raw_data = json.dumps([
            {"title": r.title, "url": r.url, "snippet": r.snippet}
            for r in search_results
        ])
        analysis_json = json.dumps(analysis)

        conn.execute("""
            INSERT OR REPLACE INTO enrichment_results
                (lead_id, dimension, raw_search_data, analysis_json,
                 score, confidence, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'completed', ?, ?)
        """, (internal_id, dimension, raw_data, analysis_json,
              score, confidence, now, now))
