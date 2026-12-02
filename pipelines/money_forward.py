"""Load MoneyForward ME CSV exports into the bronze layer of the local DuckLake.

Two kinds of files are read from one directory (or, later, an S3 prefix):

- ``収入・支出詳細_YYYY-MM-01_YYYY-MM-DD.csv``: one calendar month of transactions.
- ``資産推移月次.csv``: the whole history of asset snapshots.

Every run reads and validates all files before anything is loaded, so a bad file
fails the run without touching the tables. See
``docs/superpowers/specs/2026-12-02-mf-csv-ingest-design.md``.
"""

from __future__ import annotations

import calendar
import csv
import datetime as dt
import io
import re
from collections.abc import Callable, Iterable
from typing import Any

ENCODING = "cp932"
ASSET_FILE_NAME = "資産推移月次.csv"
_TRANSACTIONS_FILE = re.compile(
    r"収入・支出詳細_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.csv"
)


class MoneyForwardFormatError(ValueError):
    """A file does not look like the MoneyForward export this pipeline expects."""


def _parse_date(value: str) -> dt.date:
    return dt.datetime.strptime(value, "%Y/%m/%d").date()


def _parse_int(value: str) -> int:
    if not re.fullmatch(r"-?\d+", value):
        raise ValueError(f"not an integer: {value!r}")
    return int(value)


def _parse_flag(value: str) -> bool:
    if value not in ("0", "1"):
        raise ValueError(f"not 0 or 1: {value!r}")
    return value == "1"


def _parse_text(value: str) -> str | None:
    return value or None


# Source header -> (column name, converter). Order must match the export exactly.
_Columns = list[tuple[str, str, Callable[[str], Any]]]
TRANSACTION_COLUMNS: _Columns = [
    ("計算対象", "is_calculation_target", _parse_flag),
    ("日付", "date", _parse_date),
    ("内容", "description", _parse_text),
    ("金額（円）", "amount_yen", _parse_int),
    ("保有金融機関", "financial_institution", _parse_text),
    ("大項目", "major_category", _parse_text),
    ("中項目", "minor_category", _parse_text),
    ("メモ", "memo", _parse_text),
    ("振替", "is_transfer", _parse_flag),
    ("ID", "id", _parse_text),
]
ASSET_COLUMNS: _Columns = [
    ("日付", "date", _parse_date),
    ("合計（円）", "total_yen", _parse_int),
    ("預金・現金（円）", "cash_and_deposits_yen", _parse_int),
    ("株式(現物)（円）", "stocks_yen", _parse_int),
    ("投資信託（円）", "investment_trusts_yen", _parse_int),
    ("債券（円）", "bonds_yen", _parse_int),
    ("暗号資産（円）", "crypto_yen", _parse_int),
    ("年金（円）", "pension_yen", _parse_int),
    ("ポイント（円）", "points_yen", _parse_int),
]


def classify_file(file_name: str) -> tuple[str, dt.date | None]:
    """Return the target table and, for transactions, the first day of the month."""
    name = file_name
    if name == ASSET_FILE_NAME:
        return "asset_snapshots", None
    match = _TRANSACTIONS_FILE.fullmatch(name)
    if not match:
        raise MoneyForwardFormatError(f"{name}: unknown MoneyForward file name")
    start, end = (dt.date.fromisoformat(g) for g in match.groups())
    last_day = calendar.monthrange(start.year, start.month)[1]
    if start.day != 1 or end != start.replace(day=last_day):
        raise MoneyForwardFormatError(
            f"{name}: period must be exactly 1 か月 (one calendar month)"
        )
    return "transactions", start


def _parse_rows(name: str, data: bytes, columns: _Columns) -> list[dict[str, Any]]:
    try:
        text = data.decode(ENCODING)
    except UnicodeDecodeError as e:
        raise MoneyForwardFormatError(f"{name}: not {ENCODING}: {e}") from e
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    expected = [source for source, _, _ in columns]
    if header != expected:
        raise MoneyForwardFormatError(
            f"{name}: unexpected header {header!r}, expected {expected!r}"
        )
    rows = []
    for line_no, values in enumerate(reader, start=2):
        if len(values) != len(columns):
            raise MoneyForwardFormatError(
                f"{name}: line {line_no}: {len(values)} values, "
                f"expected {len(columns)}"
            )
        row: dict[str, Any] = {}
        for (source, column, convert), value in zip(columns, values):
            try:
                row[column] = convert(value)
            except ValueError as e:
                raise MoneyForwardFormatError(
                    f"{name}: line {line_no}: column {source}: {e}"
                ) from e
        row["_source_file_name"] = name
        rows.append(row)
    return rows


def parse_files(files: Iterable[tuple[str, bytes]]) -> dict[str, list[dict[str, Any]]]:
    """Validate and convert all files. Raise before returning anything on error."""
    tables: dict[str, list[dict[str, Any]]] = {
        "transactions": [],
        "asset_snapshots": [],
    }
    seen_months: dict[dt.date, str] = {}
    for name, data in files:
        table, month = classify_file(name)
        if month is None:
            tables[table].extend(_parse_rows(name, data, ASSET_COLUMNS))
            continue
        if month in seen_months:
            raise MoneyForwardFormatError(
                f"{name}: same month as {seen_months[month]}; keep only the newest"
            )
        seen_months[month] = name
        rows = _parse_rows(name, data, TRANSACTION_COLUMNS)
        for line_no, row in enumerate(rows, start=2):
            if (row["date"].year, row["date"].month) != (month.year, month.month):
                raise MoneyForwardFormatError(
                    f"{name}: line {line_no}: date {row['date']} is outside the "
                    f"period of the file name"
                )
            row["source_month"] = month
        tables[table].extend(rows)
    return tables
