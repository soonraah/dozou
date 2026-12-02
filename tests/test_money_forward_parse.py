"""Tests for the pure parsing and validation functions of the MoneyForward pipeline."""

import datetime as dt
from pathlib import Path

import pytest

from pipelines.money_forward import (
    ASSET_FILE_NAME,
    MoneyForwardFormatError,
    classify_file,
    parse_files,
)

FIXTURES = Path(__file__).parent / "fixtures" / "money_forward"
JAN = "収入・支出詳細_2026-01-01_2026-01-31.csv"
FEB = "収入・支出詳細_2026-02-01_2026-02-28.csv"


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def edit(name: str, old: str, new: str) -> bytes:
    text = read(name).decode("cp932")
    assert old in text
    return text.replace(old, new, 1).encode("cp932")


def all_fixtures() -> list[tuple[str, bytes]]:
    return [(n, read(n)) for n in (JAN, FEB, ASSET_FILE_NAME)]


class TestClassifyFile:
    def test_transactions_file_gives_period_start(self):
        assert classify_file(JAN) == ("transactions", dt.date(2026, 1, 1))

    def test_duplicate_download_name_is_rejected(self):
        # Browsers save a second download of the same month as "... (1).csv".
        with pytest.raises(MoneyForwardFormatError, match="unknown"):
            classify_file("収入・支出詳細_2026-01-01_2026-01-31 (1).csv")

    def test_asset_file(self):
        assert classify_file(ASSET_FILE_NAME) == ("asset_snapshots", None)

    @pytest.mark.parametrize(
        "name",
        [
            "収入・支出詳細_2026-01-01_2026-01-30.csv",  # not the whole month
            "収入・支出詳細_2026-01-02_2026-01-31.csv",  # does not start on day 1
            "収入・支出詳細_2026-01-01_2026-02-28.csv",  # two months
        ],
    )
    def test_period_must_be_one_calendar_month(self, name):
        with pytest.raises(MoneyForwardFormatError, match="1 か月"):
            classify_file(name)

    def test_unknown_csv_is_rejected(self):
        with pytest.raises(MoneyForwardFormatError, match="unknown"):
            classify_file("something_else.csv")


class TestParseFiles:
    def test_rows_and_types(self):
        tables = parse_files(all_fixtures())
        tx = tables["transactions"]
        assets = tables["asset_snapshots"]
        assert len(tx) == 7
        assert len(assets) == 6

        first = tx[0]
        assert first == {
            "is_calculation_target": True,
            "date": dt.date(2026, 1, 28),
            "description": "架空ストア①",
            "amount_yen": -1200,
            "financial_institution": "テスト銀行",
            "major_category": "食費",
            "minor_category": "食料品",
            "memo": None,
            "is_transfer": False,
            "id": "fixtureJan0000000000000000000000000000000001",
            "source_month": dt.date(2026, 1, 1),
            "_source_file_name": JAN,
        }
        assert assets[0] == {
            "date": dt.date(2026, 3, 3),
            "total_yen": 1110000,
            "cash_and_deposits_yen": 500000,
            "stocks_yen": 200000,
            "investment_trusts_yen": 300000,
            "bonds_yen": 0,
            "crypto_yen": 10000,
            "pension_yen": 95000,
            "points_yen": 5000,
            "_source_file_name": ASSET_FILE_NAME,
        }

    def test_extra_column_is_rejected(self):
        text = read(ASSET_FILE_NAME).decode("cp932").splitlines()
        text = [line + ',"0"' for line in text]
        data = ("\n".join(text) + "\n").encode("cp932")
        with pytest.raises(MoneyForwardFormatError, match="header"):
            parse_files([(ASSET_FILE_NAME, data)])

    def test_renamed_column_is_rejected(self):
        data = edit(JAN, '"保有金融機関"', '"金融機関"')
        with pytest.raises(MoneyForwardFormatError, match="header"):
            parse_files([(JAN, data)])

    @pytest.mark.parametrize(
        "old,new",
        [
            ('"2026/01/28"', '"2026-01-28"'),  # unexpected date format
            ('"-1200"', '"-1,200"'),  # not a plain integer
            ('"1","2026/01/28"', '"2","2026/01/28"'),  # flag must be 0 or 1
        ],
    )
    def test_bad_values_name_file_and_line(self, old, new):
        with pytest.raises(MoneyForwardFormatError, match=rf"{JAN}.*line 2"):
            parse_files([(JAN, edit(JAN, old, new))])

    def test_date_outside_period_is_rejected(self):
        data = edit(JAN, '"2026/01/28"', '"2026/02/01"')
        with pytest.raises(MoneyForwardFormatError, match="period"):
            parse_files([(JAN, data)])

    def test_two_files_for_the_same_month_are_rejected(self):
        # Two directories under the bucket could hold the same month.
        with pytest.raises(MoneyForwardFormatError, match="same month"):
            parse_files([(JAN, read(JAN)), (JAN, read(JAN))])

    def test_cp932_only_characters_are_decoded(self):
        tables = parse_files([(JAN, read(JAN))])
        assert tables["transactions"][0]["description"] == "架空ストア①"
