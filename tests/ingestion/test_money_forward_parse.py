"""Tests for the pure parsing and validation functions of the MoneyForward pipeline."""

import datetime as dt
import re

import pytest

from ingestion.money_forward import (
    ASSET_FILE_NAME,
    MoneyForwardFormatError,
    classify_file,
    parse_files,
)
from money_forward_helpers import FEB, JAN, edit, read


def all_fixtures() -> list[tuple[str, bytes]]:
    return [(n, read(n)) for n in (JAN, FEB, ASSET_FILE_NAME)]


class TestClassifyFile:
    def test_returns_the_period_start_when_given_a_transactions_file(self):
        # When / Then
        assert classify_file(JAN) == ("transactions", dt.date(2026, 1, 1))

    def test_rejects_a_duplicate_download_name(self):
        # When / Then
        # Browsers save a second download of the same month as "... (1).csv".
        with pytest.raises(MoneyForwardFormatError, match="unknown"):
            classify_file("収入・支出詳細_2026-01-01_2026-01-31 (1).csv")

    def test_returns_asset_snapshots_when_given_the_asset_file(self):
        # When / Then
        assert classify_file(ASSET_FILE_NAME) == ("asset_snapshots", None)

    @pytest.mark.parametrize(
        "name",
        [
            "収入・支出詳細_2026-01-01_2026-01-30.csv",  # not the whole month
            "収入・支出詳細_2026-01-02_2026-01-31.csv",  # does not start on day 1
            "収入・支出詳細_2026-01-01_2026-02-28.csv",  # two months
        ],
    )
    def test_rejects_a_period_that_is_not_one_calendar_month(self, name):
        # When / Then
        with pytest.raises(MoneyForwardFormatError, match="1 か月"):
            classify_file(name)

    def test_rejects_an_unknown_file_name(self):
        # When / Then
        with pytest.raises(MoneyForwardFormatError, match="unknown"):
            classify_file("something_else.csv")


class TestParseFiles:
    @pytest.mark.criterion("ponytail-audit", "2")
    def test_names_the_file_and_line_when_an_id_is_empty(self):
        # Given
        files = [(JAN, edit(JAN, '"fixtureJan0000000000000000000000000000000001"', '""'))]

        # When / Then
        with pytest.raises(MoneyForwardFormatError, match=re.escape(f"{JAN}: line 2: column ID: empty")):
            parse_files(files)

    def test_returns_rows_with_fixed_names_and_types(self):
        # When
        tables = parse_files(all_fixtures())

        # Then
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

    def test_rejects_a_header_with_an_extra_column(self):
        # Given
        text = read(ASSET_FILE_NAME).decode("cp932").splitlines()
        text = [line + ',"0"' for line in text]
        data = ("\n".join(text) + "\n").encode("cp932")

        # When / Then
        with pytest.raises(MoneyForwardFormatError, match="header"):
            parse_files([(ASSET_FILE_NAME, data)])

    def test_rejects_a_header_with_a_renamed_column(self):
        # Given
        data = edit(JAN, '"保有金融機関"', '"金融機関"')

        # When / Then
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
    def test_names_the_file_and_line_when_a_value_is_malformed(self, old, new):
        # When / Then
        with pytest.raises(MoneyForwardFormatError, match=rf"{JAN}.*line 2"):
            parse_files([(JAN, edit(JAN, old, new))])

    def test_rejects_a_date_outside_the_period(self):
        # Given
        data = edit(JAN, '"2026/01/28"', '"2026/02/01"')

        # When / Then
        with pytest.raises(MoneyForwardFormatError, match="period"):
            parse_files([(JAN, data)])

    def test_rejects_two_files_for_the_same_month(self):
        # When / Then
        # Two directories under the bucket could hold the same month.
        with pytest.raises(MoneyForwardFormatError, match="same month"):
            parse_files([(JAN, read(JAN)), (JAN, read(JAN))])

    def test_decodes_characters_that_exist_only_in_cp932(self):
        # When
        tables = parse_files([(JAN, read(JAN))])

        # Then
        assert tables["transactions"][0]["description"] == "架空ストア①"
