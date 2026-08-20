"""Report generation.

**Format decision.** README section 15 asks for a PDF via WeasyPrint. WeasyPrint
needs GTK/Pango/Cairo native libraries that are not installed on the demo
machine and cannot be pip-installed, so the deliverable here is a
**self-contained HTML document** -- no external CSS, fonts or images -- which the
browser prints to PDF identically. Nothing else about the pipeline changes: the
``reports`` row, ``file_path`` and status transitions are exactly as specified,
and swapping the renderer for WeasyPrint later is a one-function change.

``explanation_text`` and ``suggested_action`` are copied **verbatim** from the
insight rows. The document and the screen therefore cannot drift, which is the
whole reason those strings are stored rather than re-rendered.
"""
from __future__ import annotations

import html
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import DISCLAIMER, InsightStatus, ReportStatus, ReportType
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.models.bonus import Report
from app.models.config import RuleDefinition
from app.models.insight import Insight
from app.models.investor import Investor
from app.repositories import analysis_repo, insight_repo, investor_repo, portfolio_repo
from app.utils.money import format_compact_rupees, format_pct, format_rupees

logger = get_logger(__name__)

SEVERITY_COLOURS = {
    "critical": "#b3261e",
    "high": "#c2410c",
    "medium": "#a16207",
    "low": "#15803d",
}


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "-", value or "report")[:60]


def _severity_chip(severity: str) -> str:
    colour = SEVERITY_COLOURS.get(severity.lower(), "#475569")
    return (
        f'<span class="chip" style="background:{colour}1a;color:{colour};'
        f'border-color:{colour}55">{_e(severity.upper())}</span>'
    )


def _render_html(context: dict[str, Any]) -> str:
    investor = context["investor"]
    run = context.get("run")
    insights = context["insights"]
    allocation = context.get("allocation", [])

    cards = []
    for item in insights:
        contributors = "".join(
            f"<li>{_e(c['name'])} &middot; {format_rupees(c['value'])} "
            f"({format_pct(c['weight_pct'])})</li>"
            for c in item.get("contributing_holdings", [])[:5]
        )
        cards.append(
            f"""
        <article class="card">
          <header>
            {_severity_chip(item['severity'])}
            <h3>{_e(item['title'])}</h3>
            <p class="meta">{_e(item['rule_code'])} &middot; {_e(item['dimension'])}:
               {_e(item['dimension_value'])} &middot; threshold source
               {_e(item['threshold_source_scope'])}</p>
          </header>
          <p class="explanation">{_e(item['explanation_text'])}</p>
          <p class="action"><strong>Conversation prompt:</strong>
             {_e(item['suggested_action'])}</p>
          <table class="facts">
            <tr><th>Observed</th><td>{_e(item['observed_display'])}</td>
                <th>Threshold</th><td>{_e(item['threshold_display'])}</td></tr>
            <tr><th>Affected amount</th><td>{format_rupees(item['affected_amount'])}</td>
                <th>Priority score</th><td>{_e(item['priority_score'])}</td></tr>
          </table>
          {f'<ul class="contributors">{contributors}</ul>' if contributors else ''}
        </article>"""
        )

    allocation_rows = "".join(
        f"<tr><td>{_e(row['dimension_value'])}</td>"
        f"<td class='num'>{format_rupees(row['current_value'])}</td>"
        f"<td class='num'>{format_pct(row['weight_pct'])}</td>"
        f"<td class='num'>{row['holdings_count']}</td></tr>"
        for row in allocation
    )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_e(context['title'])}</title>
<style>
  :root {{ --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --bg:#ffffff; }}
  * {{ box-sizing:border-box; }}
  body {{ font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,
         "Helvetica Neue",Arial,sans-serif; color:var(--ink);
         background:var(--bg); margin:0; padding:32px; line-height:1.5; }}
  .sheet {{ max-width:900px; margin:0 auto; }}
  h1 {{ font-size:24px; margin:0 0 4px; }}
  h2 {{ font-size:16px; margin:32px 0 12px; text-transform:uppercase;
        letter-spacing:.08em; color:var(--muted); }}
  h3 {{ font-size:16px; margin:6px 0 2px; }}
  .meta {{ color:var(--muted); font-size:12px; margin:0; }}
  .kpis {{ display:flex; flex-wrap:wrap; gap:12px; margin-top:16px; }}
  .kpi {{ flex:1 1 160px; border:1px solid var(--line); border-radius:10px;
          padding:12px 14px; }}
  .kpi span {{ display:block; color:var(--muted); font-size:11px;
               text-transform:uppercase; letter-spacing:.06em; }}
  .kpi strong {{ font-size:20px; }}
  .card {{ border:1px solid var(--line); border-radius:10px; padding:16px;
           margin-bottom:14px; page-break-inside:avoid; }}
  .chip {{ display:inline-block; font-size:11px; font-weight:700;
           padding:2px 8px; border-radius:999px; border:1px solid; }}
  .explanation {{ margin:10px 0 6px; }}
  .action {{ margin:0 0 10px; color:#1e3a8a; }}
  table {{ border-collapse:collapse; width:100%; font-size:13px; }}
  .facts th {{ text-align:left; color:var(--muted); font-weight:600;
               padding:4px 10px 4px 0; width:110px; }}
  .facts td {{ padding:4px 16px 4px 0; }}
  .grid th, .grid td {{ border-bottom:1px solid var(--line);
                        padding:6px 8px; text-align:left; }}
  .grid th {{ color:var(--muted); font-size:11px; text-transform:uppercase; }}
  .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  .contributors {{ margin:8px 0 0 18px; padding:0; font-size:13px;
                   color:var(--muted); }}
  footer {{ margin-top:32px; padding-top:14px; border-top:1px solid var(--line);
            color:var(--muted); font-size:12px; }}
  @media print {{ body {{ padding:0; }} .card {{ break-inside:avoid; }} }}
</style></head>
<body><div class="sheet">
  <h1>{_e(context['title'])}</h1>
  <p class="meta">{_e(investor['full_name'])} ({_e(investor['client_code'])}) &middot;
     {_e(investor['risk_category'])} &middot; {_e(investor['segment'])} &middot;
     generated {_e(context['generated_at'])}</p>

  <div class="kpis">
    <div class="kpi"><span>Portfolio value</span>
      <strong>{format_compact_rupees(context['total_current_value'])}</strong></div>
    <div class="kpi"><span>Health score</span>
      <strong>{_e(context['health_score'])}</strong></div>
    <div class="kpi"><span>Amount at risk</span>
      <strong>{format_compact_rupees(context['total_amount_at_risk'])}</strong></div>
    <div class="kpi"><span>Opportunity</span>
      <strong>{format_compact_rupees(context['total_opportunity_amount'])}</strong></div>
    <div class="kpi"><span>Insights</span><strong>{len(insights)}</strong></div>
  </div>

  <h2>Allocation</h2>
  <table class="grid"><thead><tr><th>Asset class</th><th class="num">Value</th>
    <th class="num">Weight</th><th class="num">Holdings</th></tr></thead>
    <tbody>{allocation_rows or '<tr><td colspan="4">No allocation data</td></tr>'}</tbody>
  </table>

  <h2>Insights for discussion</h2>
  {''.join(cards) if cards else '<p>No open insights for this client.</p>'}

  <footer>
    <p><strong>Analysis basis:</strong> config fingerprint
       {_e(context.get('config_fingerprint') or 'n/a')}
       {(' &middot; run ' + _e(run['id'])) if run else ''}</p>
    <p>{_e(DISCLAIMER)}</p>
  </footer>
</div></body></html>
"""


def _observed_display(insight: Insight) -> str:
    unit = (
        insight.observed_unit.value
        if hasattr(insight.observed_unit, "value")
        else str(insight.observed_unit)
    )
    if unit == "pct":
        return format_pct(insight.observed_value)
    if unit == "amount":
        return format_rupees(insight.observed_value)
    return str(insight.observed_value)


def _threshold_display(insight: Insight) -> str:
    unit = (
        insight.observed_unit.value
        if hasattr(insight.observed_unit, "value")
        else str(insight.observed_unit)
    )
    operator = (
        insight.threshold_operator.value
        if hasattr(insight.threshold_operator, "value")
        else str(insight.threshold_operator)
    )
    value = (
        format_pct(insight.threshold_value)
        if unit == "pct"
        else format_rupees(insight.threshold_value)
        if unit == "amount"
        else str(insight.threshold_value)
    )
    return f"{operator} {value}"


async def generate(
    db: AsyncSession,
    *,
    investor: Investor,
    user: Any,
    report_type: ReportType = ReportType.CLIENT_SUMMARY,
    analysis_run_id: UUID | None = None,
    include_dismissed: bool = False,
) -> Report:
    """Create the row, render, write to ``settings.REPORT_DIR``, set the status."""
    directory = Path(settings.REPORT_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    file_name = (
        f"{_slug(investor.client_code)}-{report_type.value}-"
        f"{datetime.now(timezone.utc):%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}.html"
    )
    path = directory / file_name

    report = Report(
        investor_id=investor.id,
        analysis_run_id=analysis_run_id,
        report_type=report_type,
        file_path=str(path),
        status=ReportStatus.GENERATING,
        generated_by=user.id,
    )
    db.add(report)
    await db.flush()
    await db.commit()

    try:
        run = None
        if analysis_run_id:
            run = await analysis_repo.get(db, analysis_run_id)
        else:
            snapshot = await portfolio_repo.latest_snapshot_for_investor(db, investor.id)
            if snapshot is not None:
                run = await analysis_repo.latest_for_portfolio(db, snapshot.portfolio_id)

        statuses = [InsightStatus.OPEN, InsightStatus.ACKNOWLEDGED, InsightStatus.SNOOZED]
        if include_dismissed:
            statuses.append(InsightStatus.DISMISSED)

        stmt = select(Insight).where(
            Insight.investor_id == investor.id, Insight.status.in_(statuses)
        )
        if run is not None:
            stmt = stmt.where(Insight.analysis_run_id == run.id)
        stmt = stmt.order_by(
            insight_repo.SEVERITY_ORDER.desc(), Insight.priority_score.desc()
        )
        insights = list((await db.execute(stmt)).scalars().unique().all())

        codes = {
            d.id: d.code
            for d in (await db.execute(select(RuleDefinition))).scalars().all()
        }

        holdings_by_insight: dict[UUID, list[dict[str, Any]]] = {}
        for insight in insights:
            detail = await insight_repo.get_scoped(db, insight.id, user)
            holdings_by_insight[insight.id] = [
                {
                    "name": link.holding.instrument.name
                    if link.holding and link.holding.instrument
                    else "",
                    "value": link.contribution_amount,
                    "weight_pct": link.contribution_weight_pct,
                }
                for link in detail.insight_holdings
                if link.holding is not None
            ]

        snapshot = await portfolio_repo.latest_snapshot_for_investor(db, investor.id)
        allocation = []
        total_value = Decimal("0")
        if snapshot is not None:
            total_value = Decimal(str(snapshot.total_current_value or 0))
            allocation = [
                {
                    "dimension_value": m.dimension_value,
                    "current_value": m.current_value,
                    "weight_pct": m.weight_pct,
                    "holdings_count": m.holdings_count,
                }
                for m in await portfolio_repo.metrics_for_snapshot(
                    db, snapshot.id, "asset_class"
                )
            ]

        context = {
            "title": {
                ReportType.CLIENT_SUMMARY: "Portfolio review summary",
                ReportType.ADVISOR_ACTION_PACK: "Advisor action pack",
                ReportType.BATCH_ROLLUP: "Book roll-up",
            }.get(report_type, "Portfolio report"),
            "generated_at": datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC"),
            "investor": {
                "full_name": investor.full_name,
                "client_code": investor.client_code,
                "risk_category": str(investor.risk_category).title(),
                "segment": str(investor.segment),
            },
            "run": {"id": str(run.id)} if run else None,
            "config_fingerprint": run.config_fingerprint[:16] if run else None,
            "health_score": (
                str(run.health_score) if run and run.health_score is not None else "n/a"
            ),
            "total_amount_at_risk": run.total_amount_at_risk if run else Decimal("0"),
            "total_opportunity_amount": (
                run.total_opportunity_amount if run else Decimal("0")
            ),
            "total_current_value": total_value,
            "allocation": allocation,
            "insights": [
                {
                    "title": i.title,
                    "rule_code": codes.get(i.rule_definition_id, ""),
                    "dimension": str(i.dimension),
                    "dimension_value": i.dimension_value,
                    "severity": str(i.severity),
                    # Verbatim: the PDF and the screen read the same sentence.
                    "explanation_text": i.explanation_text,
                    "suggested_action": i.suggested_action,
                    "observed_display": _observed_display(i),
                    "threshold_display": _threshold_display(i),
                    "threshold_source_scope": i.threshold_source_scope,
                    "affected_amount": i.affected_amount,
                    "priority_score": i.priority_score,
                    "contributing_holdings": holdings_by_insight.get(i.id, []),
                }
                for i in insights
            ],
        }

        path.write_text(_render_html(context), encoding="utf-8")
        report = await db.get(Report, report.id)
        report.status = ReportStatus.READY
        report.generated_at = datetime.now(timezone.utc)
        await db.commit()
    except Exception as exc:
        logger.exception("Report %s failed", report.id)
        await db.rollback()
        report = await db.get(Report, report.id)
        if report is not None:
            report.status = ReportStatus.FAILED
            await db.commit()
        raise
    return report


async def get_scoped(db: AsyncSession, report_id: UUID, user: Any) -> Report:
    report = await db.get(Report, report_id)
    if report is None:
        raise NotFoundError(f"Report {report_id} not found")
    await investor_repo.get_scoped(db, report.investor_id, user)
    return report
