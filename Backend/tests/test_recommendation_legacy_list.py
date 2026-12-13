"""Batch 26.79 regression: live 500 on Recommendations after 26.78.

Root cause: recommendations.source_type was VARCHAR(10) (sized to
"bottleneck" in 0007); "premium_issue" is 13 chars. PostgreSQL
rejects the insert, SQLite ignores VARCHAR length, so only
production broke. These tests pin the column length and make sure
listing legacy-shaped rows can never 500.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.models.recommendations import (
    Recommendation,
    RecommendationSource,
    RecommendationStatus,
)
from app.schemas.recommendations import RecommendationResponse
from app.services.recommendation_service import recommendation_response


def test_source_type_column_fits_premium_issue():
    column_type = Recommendation.__table__.c.source_type.type
    assert column_type.length is not None
    assert column_type.length >= len(RecommendationSource.PREMIUM_ISSUE.value)
    # Headroom so the next source type does not repeat this bug.
    assert column_type.length >= 20


def _legacy_rec(**overrides) -> Recommendation:
    now = datetime.now(UTC)
    values = {
        "id": uuid.uuid4(),
        "created_at": now,
        "updated_at": now,
        "organization_id": uuid.uuid4(),
        "website_id": uuid.uuid4(),
        "risk_assessment_id": None,
        "source_type": RecommendationSource.BOTTLENECK,
        "source_key": "bottleneck:Order Packed -> Order Delivered",
        "title": "Fix the slowest bottleneck",
        "problem_description": "Slow.",
        "suggested_action": "Speed it up.",
        "expected_outcome": "Faster.",
        "status": RecommendationStatus.APPROVED,
        "priority": None,
        "bps_score": None,
        "formula_version": "BPS-1.0",
        "components": {},
        "evidence": {},
        "assignee_id": None,
        "due_date": None,
        "completed_at": None,
        "created_by_id": None,
    }
    values.update(overrides)
    return Recommendation(**values)


def test_list_serialisation_survives_legacy_shapes():
    # Remediation-task style row: no BPS, empty components/evidence.
    payload = recommendation_response(_legacy_rec(), "vi")
    response = RecommendationResponse(**payload)
    assert response.components.impact is None
    assert response.evidence == {}

    # Corrupt/partial legacy JSON shapes must not 500 the list.
    for components, evidence in [
        (None, None),
        ({"impact": 50.0}, {"premium_issue": "not-a-dict"}),
        ("junk", ["junk"]),
    ]:
        rec = _legacy_rec(
            source_type=RecommendationSource.PREMIUM_ISSUE,
            components=components,
            evidence=evidence,
        )
        payload = recommendation_response(rec, "vi")
        response = RecommendationResponse(**payload)
        assert isinstance(response.evidence, dict)
