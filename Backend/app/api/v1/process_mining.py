"""Process Mining API — Phase 8, Workflow 7.

Read-only routes, organization-scoped and role-checked
(``process_mining.read`` — every role, including Viewer).

These existing views are available on every plan — they are NOT
gated by ``plans.process_mining_premium_enabled`` (batch 26.45:
that switch gates only the NEW premium features in
``app.api.v1.process_premium``).

- GET .../websites/{website_id}/process-mining/summary — every
  section below from one computation (the web page uses this).
- GET .../websites/{website_id}/process-mining/dfg — directly-follows
  graph (PM4Py) over the website's events.
- GET .../websites/{website_id}/process-mining/variants — process
  variants (PM4Py) with case counts.
- GET .../websites/{website_id}/process-mining/bottlenecks — waiting
  time per transition, slowest first.
- GET .../websites/{website_id}/process-mining/conformance — token-
  based replay fitness against the canonical checkout funnel, with
  per-case deviations, per-step skip counts and the repeat summary.
- GET .../websites/{website_id}/process-mining/case-times — case
  durations (first → last event) with a histogram and the average
  for cases that reach Order Completed.
- GET .../websites/{website_id}/process-mining/compare — before/after
  comparison of two datasets on the website: the full mining
  computation for each side plus headline-metric diffs with a
  better/worse flag.
- GET .../datasets/{dataset_id}/process-mining/{dfg,variants,
  bottlenecks,conformance,case-times} — the same computation scoped to one
  dataset (the website is the dataset's).

Filters (same as Phase 7 journey): ``dataset_id``, ``start``/``end``
(inclusive, applied to events), ``session_timeout_minutes`` (1–1440;
when omitted a case is one trace, however long it spans — see
``docs/phase8/DECISIONS.md``). An inverted date range is 422.

Session gap (batch #14): an explicit query value wins, otherwise
the org's saved setting is used. Unlike journey, there is NO
global-default fallback here — with neither a query value nor a
saved org setting, a case stays one trace (the Phase 8 default).
Wiring the global 30-minute default in would silently split traces
and change every process-mining number, so the chain ends at None
on purpose.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_permission
from app.schemas.process_mining import (
    BottlenecksEndpointResponse,
    CaseTimesEndpointResponse,
    ComparisonEndpointResponse,
    ConformanceEndpointResponse,
    DfgEndpointResponse,
    InsightsEndpointResponse,
    SummaryEndpointResponse,
    VariantsEndpointResponse,
)
from app.services import data_service, process_mining_service, settings_service

router = APIRouter(prefix="/organizations/{org_id}", tags=["process-mining"])

TimeoutQuery = Annotated[int | None, Query(ge=1, le=1440)]


async def _resolve_timeout(
    db: AsyncSession,
    org_id: uuid.UUID,
    session_timeout_minutes: int | None,
) -> int | None:
    """Session-gap fallback chain (batch #14): an explicit query
    value wins, then the org's saved setting. No global fallback —
    None keeps the Phase 8 no-split default (see the module
    docstring)."""
    if session_timeout_minutes is not None:
        return session_timeout_minutes
    return await settings_service.org_session_timeout(db, org_id)


def _section(body: dict, key: str) -> dict:
    """One endpoint's slice of the full computation, with the shared
    scope/totals/method header."""
    return {
        "organization_id": body["organization_id"],
        "website_id": body["website_id"],
        "dataset_id": body["dataset_id"],
        "scope": body["scope"],
        "method": body["method"],
        "totals": body["totals"],
        key: body[key],
        "computed_at": body["computed_at"],
    }


async def _website_body(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: tuple,
    db: AsyncSession,
    dataset_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
    timeout_minutes: int | None,
) -> dict:
    org, _ = org_and_member
    return await process_mining_service.compute_process_mining(
        db,
        org.id,
        website_id,
        dataset_id,
        start,
        end,
        await _resolve_timeout(db, org.id, timeout_minutes),
    )


async def _dataset_body(
    org_id: uuid.UUID,
    dataset_id: uuid.UUID,
    org_and_member: tuple,
    db: AsyncSession,
    start: datetime | None,
    end: datetime | None,
    timeout_minutes: int | None,
) -> dict:
    org, _ = org_and_member
    dataset = await data_service.get_dataset(db, org.id, dataset_id)
    return await process_mining_service.compute_process_mining(
        db,
        org.id,
        dataset.website_id,
        dataset.id,
        start,
        end,
        await _resolve_timeout(db, org.id, timeout_minutes),
    )


@router.get(
    "/websites/{website_id}/process-mining/summary",
    response_model=SummaryEndpointResponse,
)
async def get_summary(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    """One full computation for the whole page (batch 26.47).

    The section endpoints below each call compute_process_mining,
    so opening the page used to run the same PM4Py/conformance
    work six times in parallel. Values are identical; only the
    number of computations/requests changes.
    """
    return await _website_body(
        org_id, website_id, org_and_member, db, dataset_id, start, end, session_timeout_minutes
    )

@router.get("/websites/{website_id}/process-mining/dfg", response_model=DfgEndpointResponse)
async def get_dfg(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _website_body(
            org_id, website_id, org_and_member, db, dataset_id, start, end, session_timeout_minutes
        ),
        "dfg",
    )


@router.get(
    "/websites/{website_id}/process-mining/variants", response_model=VariantsEndpointResponse
)
async def get_variants(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _website_body(
            org_id, website_id, org_and_member, db, dataset_id, start, end, session_timeout_minutes
        ),
        "variants",
    )


@router.get(
    "/websites/{website_id}/process-mining/bottlenecks",
    response_model=BottlenecksEndpointResponse,
)
async def get_bottlenecks(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _website_body(
            org_id,
            website_id,
            org_and_member,
            db,
            dataset_id,
            start,
            end,
            session_timeout_minutes,
        ),
        "bottlenecks",
    )


@router.get(
    "/websites/{website_id}/process-mining/conformance",
    response_model=ConformanceEndpointResponse,
)
async def get_conformance(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _website_body(
            org_id,
            website_id,
            org_and_member,
            db,
            dataset_id,
            start,
            end,
            session_timeout_minutes,
        ),
        "conformance",
    )


@router.get(
    "/websites/{website_id}/process-mining/case-times",
    response_model=CaseTimesEndpointResponse,
)
async def get_case_times(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _website_body(
            org_id,
            website_id,
            org_and_member,
            db,
            dataset_id,
            start,
            end,
            session_timeout_minutes,
        ),
        "case_times",
    )


@router.get(
    "/websites/{website_id}/process-mining/insights",
    response_model=InsightsEndpointResponse,
)
async def get_insights(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _website_body(
            org_id,
            website_id,
            org_and_member,
            db,
            dataset_id,
            start,
            end,
            session_timeout_minutes,
        ),
        "insights",
    )


@router.get(
    "/websites/{website_id}/process-mining/compare",
    response_model=ComparisonEndpointResponse,
)
async def compare_datasets(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dataset_a_id: Annotated[uuid.UUID, Query()],
    dataset_b_id: Annotated[uuid.UUID, Query()],
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    org, _ = org_and_member
    return await process_mining_service.compare_process_mining(
        db,
        org.id,
        website_id,
        dataset_a_id,
        dataset_b_id,
        start,
        end,
        await _resolve_timeout(db, org.id, session_timeout_minutes),
    )


@router.get("/datasets/{dataset_id}/process-mining/dfg", response_model=DfgEndpointResponse)
async def get_dataset_dfg(
    org_id: uuid.UUID,
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _dataset_body(
            org_id, dataset_id, org_and_member, db, start, end, session_timeout_minutes
        ),
        "dfg",
    )


@router.get(
    "/datasets/{dataset_id}/process-mining/variants", response_model=VariantsEndpointResponse
)
async def get_dataset_variants(
    org_id: uuid.UUID,
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _dataset_body(
            org_id, dataset_id, org_and_member, db, start, end, session_timeout_minutes
        ),
        "variants",
    )


@router.get(
    "/datasets/{dataset_id}/process-mining/bottlenecks",
    response_model=BottlenecksEndpointResponse,
)
async def get_dataset_bottlenecks(
    org_id: uuid.UUID,
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _dataset_body(
            org_id, dataset_id, org_and_member, db, start, end, session_timeout_minutes
        ),
        "bottlenecks",
    )


@router.get(
    "/datasets/{dataset_id}/process-mining/case-times",
    response_model=CaseTimesEndpointResponse,
)
async def get_dataset_case_times(
    org_id: uuid.UUID,
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _dataset_body(
            org_id, dataset_id, org_and_member, db, start, end, session_timeout_minutes
        ),
        "case_times",
    )


@router.get(
    "/datasets/{dataset_id}/process-mining/conformance",
    response_model=ConformanceEndpointResponse,
)
async def get_dataset_conformance(
    org_id: uuid.UUID,
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _dataset_body(
            org_id, dataset_id, org_and_member, db, start, end, session_timeout_minutes
        ),
        "conformance",
    )


@router.get(
    "/datasets/{dataset_id}/process-mining/insights",
    response_model=InsightsEndpointResponse,
)
async def get_dataset_insights(
    org_id: uuid.UUID,
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: TimeoutQuery = None,
):
    return _section(
        await _dataset_body(
            org_id, dataset_id, org_and_member, db, start, end, session_timeout_minutes
        ),
        "insights",
    )
