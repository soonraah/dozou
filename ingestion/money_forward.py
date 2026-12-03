"""Load MoneyForward ME CSV exports into the bronze layer of the local DuckLake.

Two kinds of files are read from one directory (or, later, an S3 prefix):

- ``収入・支出詳細_YYYY-MM-01_YYYY-MM-DD.csv``: one calendar month of transactions.
- ``資産推移月次.csv``: the whole history of asset snapshots.

Every run reads and validates all files before anything is loaded, so a bad file
fails the run without touching the tables. See
``docs/superpowers/specs/2026-12-02-mf-csv-ingest-design.md``.

Usage (run by a human; agents do not read the real exports or the lake)::

    export SOURCES__MONEY_FORWARD__BUCKET_URL="file://$HOME/path/to/exports"
    uv run python ingestion/money_forward.py

The lake goes to ``~/.local/share/dozou`` unless ``DOZOU_LAKE_DIR`` is set.
"""

from __future__ import annotations

import calendar
import csv
import datetime as dt
import io
import os
import re
import sys
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

import dlt
from dlt.destinations import ducklake
from dlt.destinations.exceptions import DatabaseUndefinedRelation
from dlt.destinations.impl.ducklake.configuration import DuckLakeCredentials
from dlt.sources.filesystem import filesystem

PIPELINE_NAME = "dozou_money_forward"
DATASET_NAME = "brz_money_forward"
DUCKLAKE_NAME = "dozou"
ENCODING = "cp932"
BUCKET_URL_KEY = "sources.money_forward.bucket_url"
LAKE_DIR_ENV = "DOZOU_LAKE_DIR"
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


_MERGE = {"disposition": "merge", "strategy": "delete-insert"}


def _column_hints(columns: _Columns, extra: dict[str, str]) -> dict[str, Any]:
    """Fix every column type so that, e.g., an all-empty memo column still exists."""
    types = {
        _parse_flag: "bool",
        _parse_date: "date",
        _parse_int: "bigint",
        _parse_text: "text",
    }
    hints = {name: {"data_type": types[convert]} for _, name, convert in columns}
    hints.update({name: {"data_type": dtype} for name, dtype in extra.items()})
    return hints


def _read_files(bucket_url: str) -> Iterator[tuple[str, bytes]]:
    """Yield (file name, content) for every CSV directly under ``bucket_url``."""
    for item in filesystem(bucket_url=bucket_url, file_glob="*.csv"):
        yield item["file_name"], item.read_bytes()


@dlt.source(name="money_forward")
def money_forward(bucket_url: str = dlt.config.value) -> Any:
    # Parse everything before yielding resources: a bad file raises here, before
    # dlt extracts or loads anything.
    files = list(_read_files(bucket_url))
    if not files:
        # The filesystem source lists a missing directory as empty; a typo in the
        # path would otherwise "succeed" with nothing loaded.
        raise MoneyForwardFormatError(
            f"{bucket_url}: no CSV files found; check that the directory exists"
        )
    tables = parse_files(files)
    yield dlt.resource(
        tables["transactions"],
        name="transactions",
        primary_key="id",
        # Replacing whole months makes rows deleted in MoneyForward disappear.
        merge_key="source_month",
        write_disposition=_MERGE,
        columns=_column_hints(
            TRANSACTION_COLUMNS,
            {"source_month": "date", "_source_file_name": "text"},
        ),
    )
    yield dlt.resource(
        tables["asset_snapshots"],
        name="asset_snapshots",
        # Older daily rows vanish from the export; merging keeps them in bronze.
        primary_key="date",
        write_disposition=_MERGE,
        columns=_column_hints(ASSET_COLUMNS, {"_source_file_name": "text"}),
    )


def lake_destination(lake_dir: Path) -> Any:
    """DuckLake with a sqlite catalog and local data files, both under lake_dir."""
    lake_dir = Path(lake_dir).resolve()
    lake_dir.mkdir(parents=True, exist_ok=True)
    # Pass a credentials object: a plain dict silently ignored `storage` in dlt
    # 1.32.0 and wrote the data files to the working directory.
    credentials = DuckLakeCredentials(
        DUCKLAKE_NAME,
        catalog=f"sqlite:///{lake_dir / (DUCKLAKE_NAME + '.sqlite')}",
        storage=(lake_dir / f"{DUCKLAKE_NAME}.files").as_uri(),
    )
    return ducklake(credentials=credentials)


def run(
    bucket_url: str, lake_dir: Path, pipelines_dir: Path | None = None
) -> dlt.Pipeline:
    """Load every MoneyForward CSV under bucket_url into the lake in lake_dir."""
    source = money_forward(bucket_url=bucket_url)
    pipeline = dlt.pipeline(
        pipeline_name=PIPELINE_NAME,
        destination=lake_destination(lake_dir),
        dataset_name=DATASET_NAME,
        pipelines_dir=str(pipelines_dir) if pipelines_dir else None,
    )
    pipeline.run(source).raise_on_failed_jobs()
    return pipeline


def table_counts(pipeline: dlt.Pipeline) -> dict[str, int | None]:
    """Row count of each table, or None for a table not created yet.

    A table is only created once it gets rows, e.g. transactions stays missing when
    the directory holds only the asset file.
    """
    counts: dict[str, int | None] = {}
    with pipeline.sql_client() as client:
        for table in ("transactions", "asset_snapshots"):
            try:
                (n,) = client.execute_sql(f"SELECT count(*) FROM {table}")[0]
            except DatabaseUndefinedRelation:
                n = None
            counts[table] = n
    return counts


def default_lake_dir() -> Path:
    return Path(os.environ.get(LAKE_DIR_ENV) or Path.home() / ".local/share/dozou")


def main() -> int:
    # Read the key explicitly: run as a script, the source's own config section
    # would be derived from "__main__" rather than "money_forward".
    bucket_url = dlt.config.get(BUCKET_URL_KEY)
    if not bucket_url:
        print(
            f"{BUCKET_URL_KEY} is not set. Set SOURCES__MONEY_FORWARD__BUCKET_URL, "
            'e.g. "file:///Users/<you>/path/to/exports", or add bucket_url under '
            "[sources.money_forward] in ~/.dlt/config.toml (not the repo's).",
            file=sys.stderr,
        )
        return 2
    lake_dir = default_lake_dir()
    pipeline = run(bucket_url, lake_dir)
    for table, n in table_counts(pipeline).items():
        shown = "no table yet" if n is None else f"{n} rows"
        print(f"{DATASET_NAME}.{table}: {shown}")
    print(f"lake: {lake_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
