"""CAS ingestion (README 6.1 STEP 1).

Order matters: the ``ingestion_jobs`` row is created and flushed **first**, so a
file that blows up mid-parse is still auditable. Then schema validation (are the
required columns present at all), then row-level validation.

No bad row is ever silently dropped. Every rejection lands in
``error_report_json`` with its row number, the offending column, the offending
value and a human reason -- that is the Phase 2 exit criterion.

Status:
  * ``success``  every row survived
  * ``partial``  some rows failed, at least one survived
  * ``failed``   nothing survived, or the file was structurally unusable
"""
from __future__ import annotations

import csv
import io
import json
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import (
    STALE_PRICE_DAYS,
    AssetClass,
    AuditAction,
    FileType,
    IngestionStatus,
    InstrumentType,
    PortfolioSource,
)
from app.core.exceptions import ValidationError
from app.core.logging import get_logger
from app.models.batch import IngestionJob
from app.models.investor import Investor
from app.models.portfolio import Holding
from app.repositories import portfolio_repo
from app.services import audit_service, instrument_service

logger = get_logger(__name__)

#: Columns without which the file cannot be read at all.
REQUIRED_COLUMNS = ("name", "units", "current_price", "price_date")
#: Columns the contract lists as required but which we can still degrade on.
DECLARED_COLUMNS = ("instrument_type", "asset_class")
KNOWN_COLUMNS = (
    "isin",
    "scheme_code",
    "symbol",
    "name",
    "instrument_type",
    "asset_class",
    "sub_category",
    "sector",
    "industry",
    "amc_or_issuer",
    "benchmark_name",
    "folio_number",
    "units",
    "avg_cost_price",
    "current_price",
    "price_date",
    "holding_since",
)

ZERO = Decimal("0")
MONEY = Decimal("0.01")
UNITS = Decimal("0.0001")
PCT = Decimal("0.0001")


class ParseResult:
    """Everything one parsed file produced, valid and invalid alike."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.errors: list[dict[str, Any]] = []
        self.warnings: list[dict[str, Any]] = []
        self.aggregated: list[dict[str, Any]] = []
        self.missing_columns: list[str] = []
        self.total_rows: int = 0

    @property
    def duplicate_rows_aggregated(self) -> int:
        return sum(int(a["rows_merged"]) - 1 for a in self.aggregated)


# ---------------------------------------------------------------------------
# Field coercion
# ---------------------------------------------------------------------------
def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _decimal(value: Any) -> Decimal | None:
    text = _clean(value)
    if text is None:
        return None
    text = text.replace(",", "").replace("₹", "")
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _date(value: Any) -> date | None:
    """ISO ``YYYY-MM-DD`` only. ``19-08-2026`` is ambiguous and is rejected."""
    text = _clean(value)
    if text is None or not _ISO_DATE.match(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _enum_or_none(enum_cls, value: Any):
    text = _clean(value)
    if text is None:
        return None
    try:
        return enum_cls(text.lower())
    except ValueError:
        return False  # sentinel: present but not a member


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def _read_records(content: bytes, file_type: FileType) -> tuple[list[dict], list[str]]:
    """Return (records, header) for CSV or JSON."""
    text = content.decode("utf-8-sig", errors="replace")
    if file_type is FileType.JSON:
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"File is not valid JSON: {exc.msg} (line {exc.lineno})")
        if isinstance(payload, dict):
            for key in ("holdings", "rows", "data", "items"):
                if isinstance(payload.get(key), list):
                    payload = payload[key]
                    break
        if not isinstance(payload, list):
            raise ValidationError(
                "JSON upload must be a list of holdings, or an object with a "
                "'holdings' / 'rows' / 'data' list"
            )
        records = [dict(r) for r in payload if isinstance(r, dict)]
        header = sorted({k for r in records for k in r})
        return records, header

    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip() for h in (reader.fieldnames or [])]
    records = []
    for raw in reader:
        records.append({(k or "").strip(): v for k, v in raw.items() if k is not None})
    return records, header


def parse(content: bytes, file_type: FileType, *, as_of: date | None = None) -> ParseResult:
    """Schema validation, then row-level validation. Nothing is dropped silently."""
    result = ParseResult()
    records, header = _read_records(content, file_type)
    result.total_rows = len(records)

    # -- schema validation -------------------------------------------------
    header_set = {h.lower() for h in header}
    missing = [c for c in REQUIRED_COLUMNS if c not in header_set]
    if missing:
        result.missing_columns = missing
        result.errors.append(
            {
                "row_number": 0,
                "column": ",".join(missing),
                "value": None,
                "reason": f"Missing required column(s): {', '.join(missing)}",
                "code": "missing_column",
            }
        )
        return result
    if not records:
        result.errors.append(
            {
                "row_number": 0,
                "column": None,
                "value": None,
                "reason": "File contains a header but no data rows",
                "code": "empty_file",
            }
        )
        return result

    today = as_of or date.today()
    valid: list[dict[str, Any]] = []

    # -- row-level validation ---------------------------------------------
    for index, record in enumerate(records, start=1):
        row = {key: record.get(key) for key in KNOWN_COLUMNS}
        row_number = index + 1 if file_type is FileType.CSV else index  # +1 for the header
        name = _clean(row.get("name"))

        def reject(column: str, value: Any, reason: str, code: str = "row_invalid") -> None:
            result.errors.append(
                {
                    "row_number": row_number,
                    "column": column,
                    "value": None if value is None else str(value),
                    "reason": reason,
                    "code": code,
                    "name": name,
                }
            )

        if not name:
            reject("name", record.get("name"), "Holding name is required", "missing_value")
            continue

        units = _decimal(row.get("units"))
        if units is None:
            reject("units", record.get("units"), "Units must be a number", "type_error")
            continue
        if units <= ZERO:
            reject(
                "units",
                record.get("units"),
                "Units must be greater than zero; zero and negative positions are rejected",
                "non_positive_units",
            )
            continue

        price = _decimal(row.get("current_price"))
        if price is None:
            reject(
                "current_price",
                record.get("current_price"),
                "Current price must be a number",
                "type_error",
            )
            continue
        if price < ZERO:
            reject(
                "current_price",
                record.get("current_price"),
                "Current price cannot be negative",
                "negative_price",
            )
            continue

        price_date = _date(row.get("price_date"))
        if price_date is None:
            reject(
                "price_date",
                record.get("price_date"),
                "Price date must be an ISO date (YYYY-MM-DD)",
                "date_format",
            )
            continue

        asset_class = _enum_or_none(AssetClass, row.get("asset_class"))
        if asset_class is False:
            reject(
                "asset_class",
                record.get("asset_class"),
                (
                    f"Unknown asset class {str(record.get('asset_class')).strip()!r}; "
                    f"expected one of {', '.join(a.value for a in AssetClass)}"
                ),
                "unknown_asset_class",
            )
            continue

        instrument_type = _enum_or_none(InstrumentType, row.get("instrument_type"))
        if instrument_type is False:
            reject(
                "instrument_type",
                record.get("instrument_type"),
                (
                    f"Unknown instrument type {str(record.get('instrument_type')).strip()!r}; "
                    f"expected one of {', '.join(t.value for t in InstrumentType)}"
                ),
                "unknown_instrument_type",
            )
            continue

        avg_cost = _decimal(row.get("avg_cost_price"))
        if _clean(row.get("avg_cost_price")) is not None and avg_cost is None:
            reject(
                "avg_cost_price",
                record.get("avg_cost_price"),
                "Average cost price must be a number when supplied",
                "type_error",
            )
            continue
        if avg_cost is None:
            result.warnings.append(
                {
                    "row_number": row_number,
                    "column": "avg_cost_price",
                    "value": None,
                    "reason": (
                        "Cost basis missing; return-based rules are suppressed for this "
                        "holding and data_completeness is flagged on the run"
                    ),
                    "code": "missing_cost_basis",
                    "name": name,
                }
            )

        if (today - price_date).days > STALE_PRICE_DAYS:
            result.warnings.append(
                {
                    "row_number": row_number,
                    "column": "price_date",
                    "value": price_date.isoformat(),
                    "reason": (
                        f"Price is older than {STALE_PRICE_DAYS} days "
                        f"({(today - price_date).days} days) - stale price warning"
                    ),
                    "code": "stale_price",
                    "name": name,
                }
            )

        if instrument_type is None or asset_class is None:
            result.warnings.append(
                {
                    "row_number": row_number,
                    "column": "instrument_type" if instrument_type is None else "asset_class",
                    "value": None,
                    "reason": (
                        "Instrument type / asset class not declared; a provisional "
                        "instrument is created and bucketed as Unclassified"
                    ),
                    "code": "unmapped_instrument",
                    "name": name,
                }
            )

        valid.append(
            {
                "row_number": row_number,
                "isin": (_clean(row.get("isin")) or None),
                "scheme_code": _clean(row.get("scheme_code")),
                "symbol": _clean(row.get("symbol")),
                "name": name,
                "instrument_type": instrument_type.value if instrument_type else None,
                "asset_class": asset_class.value if asset_class else None,
                "sub_category": _clean(row.get("sub_category")),
                "sector": _clean(row.get("sector")),
                "industry": _clean(row.get("industry")),
                "amc_or_issuer": _clean(row.get("amc_or_issuer")),
                "benchmark_name": _clean(row.get("benchmark_name")),
                "folio_number": _clean(row.get("folio_number")),
                "units": units,
                "avg_cost_price": avg_cost,
                "current_price": price,
                "price_date": price_date,
                "holding_since": _date(row.get("holding_since")),
            }
        )

    result.rows, result.aggregated = _aggregate_duplicates(valid)
    return result


def _dedupe_key(row: dict[str, Any]) -> str:
    """Identity of a position within one file: ISIN, else scheme code, else name."""
    for key in ("isin", "scheme_code"):
        if row.get(key):
            return f"{key}:{str(row[key]).upper()}"
    folio = row.get("folio_number") or ""
    return f"name:{str(row['name']).strip().lower()}|{folio}"


def _aggregate_duplicates(
    rows: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Duplicate ISIN rows in one file: aggregate units, never double count.

    Prices are taken from the most recent ``price_date``; cost basis becomes the
    unit-weighted average of the rows that carried one, so the aggregate keeps a
    truthful invested value.
    """
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    tally: dict[str, list[int]] = {}

    for row in rows:
        key = _dedupe_key(row)
        tally.setdefault(key, []).append(row["row_number"])
        if key not in merged:
            merged[key] = dict(row)
            order.append(key)
            continue

        head = merged[key]
        prior_units = head["units"]
        head["units"] = prior_units + row["units"]
        if row["price_date"] >= head["price_date"]:
            head["price_date"] = row["price_date"]
            head["current_price"] = row["current_price"]
        prior_cost, new_cost = head.get("avg_cost_price"), row.get("avg_cost_price")
        if prior_cost is not None and new_cost is not None:
            head["avg_cost_price"] = (
                (prior_cost * prior_units + new_cost * row["units"]) / head["units"]
            ).quantize(Decimal("0.0001"))
        elif prior_cost is None:
            head["avg_cost_price"] = new_cost
        for field in ("sector", "industry", "amc_or_issuer", "sub_category", "folio_number"):
            if not head.get(field) and row.get(field):
                head[field] = row[field]
        if row.get("holding_since") and (
            head.get("holding_since") is None or row["holding_since"] < head["holding_since"]
        ):
            head["holding_since"] = row["holding_since"]

    aggregated = [
        {
            "key": key,
            "name": merged[key]["name"],
            "rows_merged": len(numbers),
            "row_numbers": numbers,
            "total_units": merged[key]["units"],
        }
        for key, numbers in tally.items()
        if len(numbers) > 1
    ]
    return [merged[key] for key in order], aggregated


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------
def _file_type(filename: str, content_type: str | None) -> FileType:
    suffix = Path(filename or "").suffix.lower().lstrip(".")
    if suffix in {"json"}:
        return FileType.JSON
    if suffix in {"xlsx", "xls"}:
        raise ValidationError(
            "Excel uploads are not supported; export the sheet as CSV or JSON first"
        )
    if suffix in {"csv", "txt"}:
        return FileType.CSV
    if content_type and "json" in content_type:
        return FileType.JSON
    return FileType.CSV


def _override(declared: Any, master: Any) -> str | None:
    """Keep the per-holding override only when the file disagrees with the master."""
    value = _clean(declared)
    if value is None:
        return None
    current = master.value if hasattr(master, "value") else (master or None)
    return None if current and str(current).lower() == value.lower() else value


def _store(content: bytes, filename: str) -> str:
    directory = Path(settings.UPLOAD_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename or "upload.csv")[:120]
    path = directory / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}-{safe}"
    path.write_bytes(content)
    return str(path)


def _totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    invested = ZERO
    current = ZERO
    cash = ZERO
    gain = ZERO
    for row in rows:
        row_current = (row["units"] * row["current_price"]).quantize(MONEY)
        current += row_current
        if row.get("avg_cost_price") is not None:
            row_invested = (row["units"] * row["avg_cost_price"]).quantize(MONEY)
            invested += row_invested
            # Only holdings with a cost basis contribute to the gain, otherwise a
            # missing avg_cost would be read as 100% profit.
            gain += row_current - row_invested
        if (row.get("instrument_type") or "") == InstrumentType.CASH.value or (
            row.get("asset_class") or ""
        ) == AssetClass.CASH.value:
            cash += row_current
    return {
        "total_invested_value": invested,
        "total_current_value": current,
        "total_unrealised_gain": gain,
        "cash_balance": cash,
        "holdings_count": len(rows),
    }


async def ingest(
    db: AsyncSession,
    *,
    investor: Investor,
    user: Any,
    filename: str,
    content: bytes,
    content_type: str | None = None,
    as_of_date: date | None = None,
    portfolio_id: UUID | None = None,
    ip: str | None = None,
) -> tuple[IngestionJob, dict[str, Any]]:
    """Parse, validate, resolve instruments and write an immutable snapshot."""
    file_type = _file_type(filename, content_type)
    storage_path = _store(content, filename)

    # The job row exists before a single byte is parsed: a crash is auditable.
    job = IngestionJob(
        uploaded_by=user.id,
        investor_id=investor.id,
        file_name=filename or "upload.csv",
        file_type=file_type,
        storage_path=storage_path,
        status=IngestionStatus.PENDING,
        error_report_json={},
    )
    db.add(job)
    await db.flush()
    await db.commit()

    job_id = job.id
    job.status = IngestionStatus.VALIDATING
    await db.flush()

    try:
        return await _run_ingest(
            db,
            job=job,
            investor=investor,
            user=user,
            content=content,
            file_type=file_type,
            as_of_date=as_of_date,
            portfolio_id=portfolio_id,
            ip=ip,
        )
    except Exception as exc:  # a crash must not leave the job stuck validating
        logger.exception("Ingestion job %s failed", job_id)
        await db.rollback()
        job = await db.get(IngestionJob, job_id)
        if job is not None:
            job.status = IngestionStatus.FAILED
            job.error_report_json = _jsonable(
                {
                    "errors": [
                        {
                            "row_number": 0,
                            "column": None,
                            "value": None,
                            "reason": f"{type(exc).__name__}: {exc}",
                            "code": "ingestion_failed",
                        }
                    ]
                }
            )
            await db.commit()
        raise


async def _run_ingest(
    db: AsyncSession,
    *,
    job: IngestionJob,
    investor: Investor,
    user: Any,
    content: bytes,
    file_type: FileType,
    as_of_date: date | None,
    portfolio_id: UUID | None,
    ip: str | None,
) -> tuple[IngestionJob, dict[str, Any]]:
    report: dict[str, Any] = {
        "errors": [],
        "warnings": [],
        "aggregated": [],
        "missing_columns": [],
        "provisional_instruments": [],
        "duplicate_rows_aggregated": 0,
        "totals": {},
    }

    try:
        parsed = parse(content, file_type, as_of=as_of_date)
    except ValidationError as exc:
        job.status = IngestionStatus.FAILED
        report["errors"] = [
            {"row_number": 0, "column": None, "value": None, "reason": exc.message,
             "code": "unreadable_file"}
        ]
        job.error_report_json = _jsonable(report)
        await db.commit()
        return job, report

    report["errors"] = parsed.errors
    report["warnings"] = parsed.warnings
    report["aggregated"] = parsed.aggregated
    report["missing_columns"] = parsed.missing_columns
    report["duplicate_rows_aggregated"] = parsed.duplicate_rows_aggregated

    # total_rows = valid_rows + error_rows always holds: ``valid_rows`` counts
    # *input* rows that passed validation, and duplicate_rows_aggregated explains
    # why fewer holdings than that were written.
    job.total_rows = parsed.total_rows
    job.valid_rows = len(parsed.rows) + parsed.duplicate_rows_aggregated
    job.error_rows = len([e for e in parsed.errors if e.get("row_number", 0) > 0])
    report["holdings_created"] = len(parsed.rows)

    if not parsed.rows:
        job.status = IngestionStatus.FAILED
        job.error_report_json = _jsonable(report)
        await db.commit()
        return job, report

    # -- instrument resolution --------------------------------------------
    # One prefetch, then in-memory matching: row-by-row lookups would be three
    # round trips per holding.
    index = await instrument_service.build_index(db, parsed.rows)
    resolved = []
    for row in parsed.rows:
        match = await instrument_service.resolve_with_index(db, row, index)
        resolved.append((row, match))
        if match.created:
            report["provisional_instruments"].append(match.as_dict())

    # -- snapshot ----------------------------------------------------------
    portfolio = (
        await portfolio_repo.get_scoped(db, portfolio_id, user)
        if portfolio_id
        else await portfolio_repo.get_or_create_primary(
            db, investor, source=PortfolioSource.CAS_UPLOAD
        )
    )
    totals = _totals(parsed.rows)
    snapshot_date = as_of_date or max(row["price_date"] for row in parsed.rows)
    snapshot = await portfolio_repo.create_snapshot(
        db,
        portfolio_id=portfolio.id,
        as_of_date=snapshot_date,
        totals=totals,
        ingestion_job_id=job.id,
    )

    total_current = totals["total_current_value"]
    for row, match in resolved:
        current_value = (row["units"] * row["current_price"]).quantize(MONEY)
        invested_value = (
            (row["units"] * row["avg_cost_price"]).quantize(MONEY)
            if row.get("avg_cost_price") is not None
            else ZERO
        )
        db.add(
            Holding(
                snapshot_id=snapshot.id,
                instrument_id=match.instrument.id,
                folio_number=row.get("folio_number"),
                units=row["units"].quantize(UNITS),
                avg_cost_price=row.get("avg_cost_price"),
                current_price=row["current_price"],
                price_date=row["price_date"],
                invested_value=invested_value,
                current_value=current_value,
                unrealised_gain=(current_value - invested_value) if invested_value > ZERO else ZERO,
                absolute_return_pct=(
                    ((current_value - invested_value) / invested_value * 100).quantize(PCT)
                    if invested_value > ZERO
                    else None
                ),
                weight_pct=(
                    (current_value / total_current * 100).quantize(PCT)
                    if total_current > ZERO
                    else ZERO
                ),
                # Overrides record *disagreement* with the instrument master, not
                # a copy of it: an admin re-classifying a security should still
                # propagate to existing snapshots unless the file said otherwise.
                asset_class_override=_override(
                    row.get("asset_class"), match.instrument.asset_class
                ),
                sector_override=_override(row.get("sector"), match.instrument.sector),
                holding_since=row.get("holding_since"),
            )
        )

    job.status = (
        IngestionStatus.PARTIAL if job.error_rows else IngestionStatus.SUCCESS
    )
    report["totals"] = {k: str(v) for k, v in totals.items()}
    report["portfolio_id"] = str(portfolio.id)
    report["snapshot_id"] = str(snapshot.id)
    job.error_report_json = _jsonable(report)

    await audit_service.log(
        db,
        actor_user_id=user.id,
        action=AuditAction.INGESTION_COMPLETED.value,
        entity_type="ingestion_job",
        entity_id=job.id,
        before=None,
        after={
            "investor_id": investor.id,
            "portfolio_id": portfolio.id,
            "snapshot_id": snapshot.id,
            "status": job.status,
            "total_rows": job.total_rows,
            "valid_rows": job.valid_rows,
            "error_rows": job.error_rows,
            "duplicate_rows_aggregated": report["duplicate_rows_aggregated"],
        },
        ip=ip,
    )
    await db.commit()
    return job, report


def _jsonable(payload: Any) -> Any:
    return audit_service.jsonable(payload)


async def get_job(db: AsyncSession, job_id: UUID) -> IngestionJob | None:
    return await db.get(IngestionJob, job_id)
