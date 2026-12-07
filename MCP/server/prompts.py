"""MCP prompts — Phase 12.

Each prompt assembles **real data** (fetched through the same tool
handlers the MCP tools use) into a prompt template for the AI
client. The data is embedded verbatim with its source IDs, and every
prompt carries the same guardrails the master prompt requires:

- a detection signal is not proof of manipulation or a legal
  violation — findings need human review;
- a TRS / BPS score is a proposed academic model, not a legal or
  industry standard;
- the AI must not invent numbers, and must cite the IDs it was
  given;
- business decisions (approving a recommendation, declaring a site
  non-compliant) stay with a human.
"""

from __future__ import annotations

import json

from .context import McpContext, McpError
from .tools import (
    get_customer_journey_summary,
    get_finding_evidence,
    get_process_mining_summary,
    get_risk_assessment,
    get_website_details,
    list_dark_pattern_findings,
    list_recommendations,
)

_GUARDRAILS = (
    "Guardrails: use only the data quoted below — do not invent numbers, "
    "findings or recommendations, and cite the IDs given. A dark-pattern "
    "finding is an automated signal, not proof of manipulation or a legal "
    "violation. A TRS/BPS score is a proposed academic model (TRS-1.1 / "
    "BPS-1.0), not a legal or industry standard. Do not declare a website "
    "non-compliant and do not approve any recommendation — a human decides."
)


def _dump(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


async def explain_website_audit(
    ctx: McpContext, *, organization_id: str, website_id: str, audit_id: str | None = None
) -> str:
    """Explain a website audit — what was scanned, what was found."""
    details = await get_website_details(ctx, organization_id=organization_id, website_id=website_id)
    findings = await list_dark_pattern_findings(
        ctx, organization_id=organization_id, website_id=website_id, page_size=20
    )
    audit_line = f"audit {audit_id}" if audit_id else "the latest audit"
    return (
        f"Explain the website audit ({audit_line}) for "
        f"{details['website']['name']} ({details['website']['url']}, "
        f"website id {website_id}, status {details['website']['status']}).\n\n"
        f"Website details and counts:\n{_dump(details)}\n\n"
        f"Dark-pattern findings (first {len(findings['findings'])} of "
        f"{findings['total']}):\n{_dump(findings)}\n\n"
        "Explain in plain language: which pages were scanned, what each "
        "finding means, which findings a human reviewer should look at "
        "first and why, and what evidence supports each finding. "
        f"{_GUARDRAILS}"
    )


async def summarize_checkout_abandonment(
    ctx: McpContext, *, organization_id: str, website_id: str
) -> str:
    """Summarize checkout abandonment from the real funnel + process mining."""
    journey = await get_customer_journey_summary(
        ctx, organization_id=organization_id, website_id=website_id
    )
    mining = await get_process_mining_summary(
        ctx, organization_id=organization_id, website_id=website_id
    )
    return (
        f"Summarize checkout abandonment for website {website_id} from the "
        "real funnel and process-mining data below.\n\n"
        f"Customer journey (funnel, sessions, drop-off):\n{_dump(journey)}\n\n"
        "Process mining (directly-follows graph, variants, bottlenecks, "
        f"conformance vs the canonical funnel):\n{_dump(mining)}\n\n"
        "Explain: at which funnel step do most sessions drop off, how "
        "long do sessions take between steps, and where does the observed "
        "process deviate from the canonical checkout funnel? Name the "
        "slowest transition and its waiting-time statistics. "
        f"{_GUARDRAILS}"
    )


async def explain_dark_pattern_finding(
    ctx: McpContext, *, organization_id: str, finding_id: str
) -> str:
    """Explain one dark-pattern finding with its evidence."""
    bundle = await get_finding_evidence(ctx, organization_id=organization_id, finding_id=finding_id)
    return (
        f"Explain this dark-pattern finding (id {finding_id}) in plain "
        "language.\n\n"
        f"Finding and its stored evidence:\n{_dump(bundle)}\n\n"
        "Explain: what the detection rule matched, why the matched text "
        "and page context triggered it, how confident the system is and "
        "what that confidence score actually is (a documented heuristic, "
        "not a probability), and what a human reviewer should check on "
        "the live page before confirming or dismissing it. "
        f"{_GUARDRAILS}"
    )


async def prioritize_recommendations(
    ctx: McpContext, *, organization_id: str, website_id: str
) -> str:
    """Prioritise the open recommendations for a website by BPS."""
    details = await get_website_details(ctx, organization_id=organization_id, website_id=website_id)
    recs = await list_recommendations(
        ctx, organization_id=organization_id, website_id=website_id, page_size=20
    )
    risk = None
    try:
        risk = await get_risk_assessment(
            ctx, organization_id=organization_id, website_id=website_id
        )
    except McpError as exc:
        # No assessment computed yet is a normal state, not a failure
        # of this prompt; any other error still propagates.
        if exc.code != "not_found":
            raise
        risk = {"latest": None, "total_assessments": 0}
    return (
        f"Prioritise the open recommendations for "
        f"{details['website']['name']} ({details['website']['url']}, "
        f"website id {website_id}).\n\n"
        f"Latest risk assessment:\n{_dump(risk)}\n\n"
        f"Recommendations (highest BPS first, {recs['total']} total):\n"
        f"{_dump(recs)}\n\n"
        "Rank the recommendations by Business Priority Score (BPS-1.0) "
        "and explain each one's evidence, expected outcome and feasibility. "
        "Say clearly which ones still need a human to approve them before "
        "any work starts, and which ones are blocked because their "
        "evidence (a confirmed finding, a funnel drop-off, a bottleneck) "
        "is missing. "
        f"{_GUARDRAILS}"
    )


# name → builder, used by mcp_app.py to register prompts.
PROMPT_BUILDERS = {
    "explain_website_audit": explain_website_audit,
    "summarize_checkout_abandonment": summarize_checkout_abandonment,
    "explain_dark_pattern_finding": explain_dark_pattern_finding,
    "prioritize_recommendations": prioritize_recommendations,
}
