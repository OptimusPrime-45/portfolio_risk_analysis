import csv
import io
import json
import math
import uuid

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from fastapi import UploadFile
from openpyxl import load_workbook
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis import PortfolioMetric
from app.models.batch import IngestionJob
from app.models.instrument import Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot
from app.models.user import User
from app.services.analysis_service import AnalysisService
from app.services.cas_image_parser import CasImageParser


class IngestionService:

    # ============================================================
    # PUBLIC ENTRY POINT
    # ============================================================

    @staticmethod
    async def process_cas_upload(
        db: AsyncSession,
        investor: Investor,
        file: UploadFile,
        current_user: User,
    ) -> Tuple[IngestionJob, Optional[PortfolioSnapshot]]:
        """
        Process a CAS portfolio upload.

        Flow:

        1. Read uploaded file
        2. Detect file type
        3. Create ingestion job
        4. Parse rows
        5. Validate rows
        6. Resolve/create instruments
        7. Find/create primary portfolio
        8. Create latest portfolio snapshot
        9. Create normalized holdings
        10. Create portfolio metrics
        11. Finalize ingestion job
        """

        # --------------------------------------------------------
        # 1. Read file
        # --------------------------------------------------------

        content = await file.read()

        file_name = (file.filename or "upload.csv").strip()

        if not content:
            raise ValueError("Uploaded file is empty")

        file_type = IngestionService._detect_file_type(
            file_name
        )

        # --------------------------------------------------------
        # 2. Create ingestion job
        # --------------------------------------------------------

        job = IngestionJob(
            uploaded_by=current_user.id,
            investor_id=investor.id,
            file_name=file_name,
            file_type=file_type,
            storage_path=f"memory://{file_name}",
            status="validating",
            total_rows=0,
            valid_rows=0,
            error_rows=0,
            error_report_json={},
        )

        db.add(job)
        await db.flush()

        # --------------------------------------------------------
        # 3. Parse raw rows
        # --------------------------------------------------------

        rows: List[Dict[str, Any]] = []
        parse_errors: List[Dict[str, Any]] = []

        try:
            rows = IngestionService._parse_file(
                content=content,
                file_type=file_type,
            )

        except Exception as exc:
            job.status = "failed"
            job.error_report_json = {
                "fatal": f"File parse error: {str(exc)}"
            }

            await db.commit()
            await db.refresh(job)

            return job, None

        job.total_rows = len(rows)

        # --------------------------------------------------------
        # Empty file / no records
        # --------------------------------------------------------

        if not rows:
            job.status = "failed"
            job.error_report_json = {
                "fatal": "No data rows found in uploaded file"
            }

            await db.commit()
            await db.refresh(job)

            return job, None

        # --------------------------------------------------------
        # 4. Validate rows
        # --------------------------------------------------------

        valid_holdings_data: List[Dict[str, Any]] = []

        for row in rows:

            is_valid, parsed_data, error_message = (
                IngestionService._validate_row(row)
            )

            if not is_valid:
                parse_errors.append(
                    {
                        "row": row.get("_row_number"),
                        "error": error_message,
                        "raw": row,
                    }
                )
            else:
                valid_holdings_data.append(parsed_data)

        job.error_rows = len(parse_errors)
        job.valid_rows = len(valid_holdings_data)

        if parse_errors:
            job.error_report_json = {
                "errors": parse_errors
            }
        else:
            job.error_report_json = {}

        # --------------------------------------------------------
        # No valid records
        # --------------------------------------------------------

        if job.valid_rows == 0:
            job.status = "failed"

            await db.commit()
            await db.refresh(job)

            return job, None

        # --------------------------------------------------------
        # 5. Resolve instruments
        # --------------------------------------------------------

        await IngestionService._resolve_instruments(
            db=db,
            holdings=valid_holdings_data,
        )

        # --------------------------------------------------------
        # 6. Find or create primary portfolio
        # --------------------------------------------------------

        portfolio_stmt = select(Portfolio).where(
            Portfolio.investor_id == investor.id,
            Portfolio.is_primary.is_(True),
        )

        portfolio_result = await db.execute(
            portfolio_stmt
        )

        portfolio = (
            portfolio_result.scalar_one_or_none()
        )

        if portfolio is None:

            portfolio = Portfolio(
                investor_id=investor.id,
                name="Primary Portfolio",
                base_currency="INR",
                source="cas_upload",
                is_primary=True,
            )

            db.add(portfolio)

            await db.flush()

        # --------------------------------------------------------
        # 7. Mark previous snapshot as not latest
        # --------------------------------------------------------

        await db.execute(
            update(PortfolioSnapshot)
            .where(
                PortfolioSnapshot.portfolio_id
                == portfolio.id
            )
            .values(is_latest=False)
        )

        # --------------------------------------------------------
        # 8. Calculate totals
        # --------------------------------------------------------

        total_invested = sum(
            (
                h["invested_value"]
                for h in valid_holdings_data
            ),
            Decimal("0.00"),
        )

        total_current = sum(
            (
                h["current_value"]
                for h in valid_holdings_data
            ),
            Decimal("0.00"),
        )

        total_unrealised = (
            total_current - total_invested
        )

        # Cash holdings are represented separately
        # in the portfolio snapshot.
        cash_balance = sum(
            (
                h["current_value"]
                for h in valid_holdings_data
                if h["asset_class"] == "cash"
            ),
            Decimal("0.00"),
        )

        # --------------------------------------------------------
        # 9. Create portfolio snapshot
        # --------------------------------------------------------

        snapshot = PortfolioSnapshot(
            portfolio_id=portfolio.id,
            ingestion_job_id=job.id,
            as_of_date=date.today(),
            total_invested_value=total_invested,
            total_current_value=total_current,
            total_unrealised_gain=total_unrealised,
            cash_balance=cash_balance,
            holdings_count=len(valid_holdings_data),
            is_latest=True,
        )

        db.add(snapshot)

        await db.flush()

        # --------------------------------------------------------
        # 10. Create normalized holdings
        # --------------------------------------------------------

        for holding_data in valid_holdings_data:

            current_value = holding_data[
                "current_value"
            ]

            invested_value = holding_data[
                "invested_value"
            ]

            # Portfolio weight
            if total_current > Decimal("0.00"):
                weight_pct = (
                    current_value
                    / total_current
                    * Decimal("100.00")
                )
            else:
                weight_pct = Decimal("0.00")

            # Holding absolute return
            if invested_value > Decimal("0.00"):
                absolute_return_pct = (
                    (
                        current_value
                        - invested_value
                    )
                    / invested_value
                    * Decimal("100.00")
                )
            else:
                absolute_return_pct = Decimal("0.00")

            holding_row = Holding(
                snapshot_id=snapshot.id,
                instrument_id=holding_data[
                    "instrument_id"
                ],
                folio_number=holding_data.get(
                    "folio_number"
                ),
                units=holding_data["units"],
                avg_cost_price=holding_data.get(
                    "avg_cost_price"
                ),
                current_price=holding_data[
                    "current_price"
                ],
                price_date=holding_data.get(
                    "price_date",
                    date.today(),
                ),
                invested_value=invested_value,
                current_value=current_value,
                unrealised_gain=(
                    current_value
                    - invested_value
                ),
                absolute_return_pct=(
                    absolute_return_pct
                ),
                weight_pct=weight_pct,
                asset_class_override=holding_data.get(
                    "asset_class"
                ),
                sector_override=holding_data.get(
                    "sector"
                ),
            )

            db.add(holding_row)

        # --------------------------------------------------------
        # 11. Persist portfolio metrics
        # --------------------------------------------------------

        await IngestionService._build_and_persist_metrics(
            db=db,
            snapshot_id=snapshot.id,
            holdings=valid_holdings_data,
            total_current=total_current,
        )

        # --------------------------------------------------------
        # 12. Finalize ingestion job
        # --------------------------------------------------------

        job.status = (
            "success"
            if job.error_rows == 0
            else "partial"
        )

        try:
            await db.commit()

        except Exception:
            await db.rollback()
            raise

        await db.refresh(job)

        # --------------------------------------------------------
        # 13. Auto-trigger portfolio analysis
        # --------------------------------------------------------
        try:
            analysis_service = AnalysisService(db)
            await analysis_service.run_analysis(
                portfolio_id=str(portfolio.id),
                advisor_id=str(investor.advisor_id or current_user.id),
                trigger_type="cas_upload",
            )
        except Exception:
            # Non-fatal if analysis fails, snapshot and ingestion job still succeed
            pass

        return job, snapshot

    # ============================================================
    # FILE TYPE
    # ============================================================

    @staticmethod
    def _detect_file_type(
        file_name: str,
    ) -> str:
        """
        Detect supported file type from file extension.
        """

        extension = (
            file_name.rsplit(".", 1)[-1].lower()
            if "." in file_name
            else ""
        )

        supported_types = {
            "csv": "csv",
            "json": "json",
            "xlsx": "xlsx",
            "png": "image",
            "jpg": "image",
            "jpeg": "image",
            "webp": "image",
            "pdf": "image",
        }

        file_type = supported_types.get(
            extension
        )

        if file_type is None:
            raise ValueError(
                "Unsupported file type. "
                "Only CAS Statements (.png, .jpg, .jpeg, .webp, .pdf, .csv, .json, .xlsx) are supported."
            )

        return file_type

    # ============================================================
    # FILE PARSER
    # ============================================================

    @staticmethod
    def _parse_file(
        content: bytes,
        file_type: str,
    ) -> List[Dict[str, Any]]:
        """
        Parse CAS Image, CSV, JSON or XLSX into normalized dictionaries.
        """

        rows: List[Dict[str, Any]] = []

        # --------------------------------------------------------
        # CAS Image / Statement Document
        # --------------------------------------------------------

        if file_type == "image":
            return CasImageParser.parse_image_content(content, "cas_statement")

        # --------------------------------------------------------
        # CSV
        # --------------------------------------------------------

        if file_type == "csv":

            try:
                text = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = content.decode("latin-1")

            text_stream = io.StringIO(text)

            reader = csv.DictReader(
                text_stream
            )

            if not reader.fieldnames:
                raise ValueError(
                    "CSV file does not contain headers"
                )

            for row_number, row in enumerate(
                reader,
                start=1,
            ):

                normalized_row = {
                    str(key).strip(): value
                    for key, value in row.items()
                    if key is not None
                }

                normalized_row[
                    "_row_number"
                ] = row_number

                rows.append(normalized_row)

            return rows

        # --------------------------------------------------------
        # JSON
        # --------------------------------------------------------

        if file_type == "json":

            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError:
                text = content.decode("latin-1")

            data = json.loads(text)

            if isinstance(data, dict):
                data = (
                    data.get("holdings")
                    or data.get("records")
                    or data.get("data")
                    or data.get("rows")
                    or [data]
                )

            if not isinstance(data, list):
                raise ValueError(
                    "JSON root must be an array of records"
                )

            for row_number, row in enumerate(
                data,
                start=1,
            ):

                if not isinstance(row, dict):
                    raise ValueError(
                        f"JSON row {row_number} "
                        "must be an object"
                    )

                normalized_row = dict(row)

                normalized_row[
                    "_row_number"
                ] = row_number

                rows.append(normalized_row)

            return rows

        # --------------------------------------------------------
        # XLSX
        # --------------------------------------------------------

        if file_type == "xlsx":

            workbook = load_workbook(
                filename=io.BytesIO(content),
                read_only=True,
                data_only=True,
            )

            try:
                worksheet = workbook.active

                row_iterator = worksheet.iter_rows(
                    values_only=True
                )

                try:
                    headers = next(
                        row_iterator
                    )
                except StopIteration:
                    return []

                if not headers:
                    raise ValueError(
                        "XLSX file does not contain headers"
                    )

                normalized_headers = []

                for header in headers:
                    if header is None:
                        normalized_headers.append(
                            None
                        )
                    else:
                        normalized_headers.append(
                            str(header).strip()
                        )

                for row_number, values in enumerate(
                    row_iterator,
                    start=2,
                ):

                    row = {}

                    for index, value in enumerate(
                        values
                    ):
                        if index >= len(
                            normalized_headers
                        ):
                            continue

                        header = normalized_headers[
                            index
                        ]

                        if header:
                            row[header] = value

                    row["_row_number"] = (
                        row_number
                    )

                    rows.append(row)

                return rows

            finally:
                workbook.close()

        raise ValueError(
            f"Unsupported file type: {file_type}"
        )

    # ============================================================
    # ROW VALIDATION
    # ============================================================

    @staticmethod
    def _validate_row(
        row: Dict[str, Any],
    ) -> Tuple[
        bool,
        Dict[str, Any],
        str,
    ]:
        """
        Validate and normalize one holding row.
        """

        # --------------------------------------------------------
        # Extract fields
        # --------------------------------------------------------

        isin = (
            row.get("isin")
            or row.get("ISIN")
        )

        name = (
            row.get("scheme_name")
            or row.get("name")
            or row.get("instrument_name")
        )

        units_raw = (
            row.get("units")
            if row.get("units") is not None
            else row.get("quantity")
        )

        price_raw = (
            row.get("current_price")
            if row.get("current_price") is not None
            else (
                row.get("nav")
                if row.get("nav") is not None
                else row.get("price")
            )
        )

        cost_raw = (
            row.get("avg_cost_price")
            if row.get("avg_cost_price") is not None
            else (
                row.get("cost_price")
                if row.get("cost_price") is not None
                else price_raw
            )
        )

        # --------------------------------------------------------
        # Required name
        # --------------------------------------------------------

        if name is None or not str(name).strip():
            return (
                False,
                {},
                "Missing instrument name",
            )

        # --------------------------------------------------------
        # Required numeric fields
        # --------------------------------------------------------

        if units_raw is None:
            return (
                False,
                {},
                "Missing units/quantity",
            )

        if price_raw is None:
            return (
                False,
                {},
                "Missing current price/NAV",
            )

        try:
            units = IngestionService._to_decimal(
                units_raw
            )

            current_price = (
                IngestionService._to_decimal(
                    price_raw
                )
            )

            avg_cost = (
                IngestionService._to_decimal(
                    cost_raw
                )
            )

        except (InvalidOperation, ValueError):
            return (
                False,
                {},
                "Invalid numeric format for "
                "units, price or cost",
            )

        # --------------------------------------------------------
        # Numeric validation
        # --------------------------------------------------------

        if units <= Decimal("0.00"):
            return (
                False,
                {},
                "Units must be greater than zero",
            )

        if current_price < Decimal("0.00"):
            return (
                False,
                {},
                "Current price cannot be negative",
            )

        if avg_cost < Decimal("0.00"):
            return (
                False,
                {},
                "Average cost cannot be negative",
            )

        # --------------------------------------------------------
        # Asset class
        # --------------------------------------------------------

        asset_class_raw = (
            row.get("asset_class")
            or "equity"
        )

        asset_class = (
            str(asset_class_raw)
            .strip()
            .lower()
        )

        allowed_asset_classes = {
            "equity",
            "debt",
            "hybrid",
            "cash",
            "alternate",
            "commodity",
        }

        if asset_class not in allowed_asset_classes:
            return (
                False,
                {},
                (
                    f"Invalid asset_class: "
                    f"{asset_class}. "
                    f"Allowed values: "
                    f"{', '.join(sorted(allowed_asset_classes))}"
                ),
            )

        # --------------------------------------------------------
        # Instrument type
        # --------------------------------------------------------

        instrument_type = (
            row.get("instrument_type")
            or "mutual_fund"
        )

        instrument_type = (
            str(instrument_type)
            .strip()
            .lower()
        )

        # --------------------------------------------------------
        # Optional text normalization
        # --------------------------------------------------------

        normalized_isin = (
            str(isin).strip().upper()
            if isin is not None
            and str(isin).strip()
            else None
        )

        scheme_code = (
            str(row.get("scheme_code")).strip()
            if row.get("scheme_code") is not None
            else None
        )

        symbol = (
            str(row.get("symbol")).strip()
            if row.get("symbol") is not None
            else None
        )

        sub_category = (
            str(
                row.get(
                    "sub_category",
                    "Large Cap",
                )
            ).strip()
            if row.get(
                "sub_category",
                "Large Cap",
            ) is not None
            else None
        )

        sector = (
            str(row.get("sector")).strip()
            if row.get("sector") is not None
            else None
        )

        amc_or_issuer = (
            str(
                row.get("amc_or_issuer")
            ).strip()
            if row.get("amc_or_issuer")
            is not None
            else None
        )

        folio_number = (
            str(
                row.get("folio_number")
            ).strip()
            if row.get("folio_number")
            is not None
            else None
        )

        # --------------------------------------------------------
        # Return normalized row
        # --------------------------------------------------------

        current_value = (
            units * current_price
        )

        invested_value = (
            units * avg_cost
        )

        return (
            True,
            {
                "isin": normalized_isin,
                "scheme_code": scheme_code,
                "symbol": symbol,
                "name": str(name).strip(),
                "instrument_type": instrument_type,
                "asset_class": asset_class,
                "sub_category": sub_category,
                "sector": sector,
                "amc_or_issuer": amc_or_issuer,
                "folio_number": folio_number,
                "units": units,
                "avg_cost_price": avg_cost,
                "current_price": current_price,
                "price_date": date.today(),
                "invested_value": invested_value,
                "current_value": current_value,
            },
            "",
        )

    # ============================================================
    # DECIMAL CONVERSION
    # ============================================================

    @staticmethod
    def _to_decimal(
        value: Any,
    ) -> Decimal:
        """
        Convert uploaded numeric values into Decimal safely.
        """

        if isinstance(value, Decimal):
            result = value

        elif isinstance(value, (int, float)):
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(
                    "Numeric value must be finite"
                )

            result = Decimal(
                str(value)
            )

        else:
            text = str(value).strip()

            if not text:
                raise ValueError(
                    "Numeric value cannot be empty"
                )

            text = (
                text.replace(",", "")
                .replace("₹", "")
                .replace("$", "")
                .replace("%", "")
                .replace("\u20b9", "")
                .strip()
            )

            result = Decimal(text)

        if not result.is_finite():
            raise ValueError(
                "Numeric value must be finite"
            )

        return result

    # ============================================================
    # INSTRUMENT RESOLUTION
    # ============================================================

    @staticmethod
    async def _resolve_instruments(
        db: AsyncSession,
        holdings: List[Dict[str, Any]],
    ) -> None:
        """
        Resolve each holding to an instrument master record.

        Matching priority:

        1. ISIN
        2. Exact instrument name

        If no match is found, create an unmapped instrument.
        """

        for holding in holdings:

            normalized_isin = holding.get(
                "isin"
            )

            instrument = None

            # ----------------------------------------------------
            # First priority: ISIN
            # ----------------------------------------------------

            if normalized_isin:

                stmt = select(Instrument).where(
                    Instrument.isin
                    == normalized_isin
                )

                result = await db.execute(
                    stmt
                )

                instrument = (
                    result.scalars().first()
                )

            # ----------------------------------------------------
            # Second priority: exact name
            # ----------------------------------------------------

            if instrument is None:

                stmt = select(Instrument).where(
                    Instrument.name
                    == holding["name"]
                )

                result = await db.execute(
                    stmt
                )

                instrument = (
                    result.scalars().first()
                )

            # ----------------------------------------------------
            # Create instrument if not found
            # ----------------------------------------------------

            if instrument is None:

                instrument = Instrument(
                    isin=normalized_isin,
                    scheme_code=holding.get(
                        "scheme_code"
                    ),
                    symbol=holding.get(
                        "symbol"
                    ),
                    name=holding["name"],
                    instrument_type=holding[
                        "instrument_type"
                    ],
                    asset_class=holding[
                        "asset_class"
                    ],
                    sub_category=holding.get(
                        "sub_category"
                    ),
                    sector=holding.get(
                        "sector"
                    ),
                    amc_or_issuer=holding.get(
                        "amc_or_issuer"
                    ),
                    is_unmapped=(
                        normalized_isin is None
                    ),
                )

                db.add(instrument)

                await db.flush()

            holding["instrument_id"] = (
                instrument.id
            )

    # ============================================================
    # PORTFOLIO METRICS
    # ============================================================

    @staticmethod
    async def _build_and_persist_metrics(
        db: AsyncSession,
        snapshot_id: uuid.UUID,
        holdings: List[Dict[str, Any]],
        total_current: Decimal,
    ) -> None:
        """
        Build portfolio metrics by:

        - Asset class
        - Sector
        - Sub-category
        """

        def aggregate(
            dimension_key: str,
        ) -> Dict[
            str,
            Dict[str, Any],
        ]:

            aggregation: Dict[
                str,
                Dict[str, Any],
            ] = {}

            for holding in holdings:

                value = (
                    holding.get(
                        dimension_key
                    )
                    or "Unclassified"
                )

                key = str(value).strip()

                if not key:
                    key = "Unclassified"

                if key not in aggregation:

                    aggregation[key] = {
                        "invested": Decimal(
                            "0.00"
                        ),
                        "current": Decimal(
                            "0.00"
                        ),
                        "count": 0,
                    }

                aggregation[key][
                    "invested"
                ] += holding[
                    "invested_value"
                ]

                aggregation[key][
                    "current"
                ] += holding[
                    "current_value"
                ]

                aggregation[key][
                    "count"
                ] += 1

            return aggregation

        dimensions = [
            (
                "asset_class",
                "asset_class",
            ),
            (
                "sector",
                "sector",
            ),
            (
                "sub_category",
                "sub_category",
            ),
        ]

        for dimension_key, dimension_type in dimensions:

            grouped = aggregate(
                dimension_key
            )

            for (
                dimension_value,
                data,
            ) in grouped.items():

                if total_current > Decimal(
                    "0.00"
                ):

                    weight_pct = (
                        data["current"]
                        / total_current
                        * Decimal("100.00")
                    )

                else:
                    weight_pct = Decimal(
                        "0.00"
                    )

                metric = PortfolioMetric(
                    snapshot_id=snapshot_id,
                    dimension_type=dimension_type,
                    dimension_value=dimension_value,
                    invested_value=data[
                        "invested"
                    ],
                    current_value=data[
                        "current"
                    ],
                    weight_pct=weight_pct,
                    holdings_count=data[
                        "count"
                    ],
                )

                db.add(metric)