"""Constants and helpers shared by the MoneyForward tests and their conftest.

The helpers build changed inputs from the fictional fixtures, so the tests do not
need a fixture file for every bad case.
"""

from pathlib import Path

FIXTURES = Path(__file__).parent.parent / "fixtures" / "money_forward"
JAN = "収入・支出詳細_2026-01-01_2026-01-31.csv"
FEB = "収入・支出詳細_2026-02-01_2026-02-28.csv"


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def edit(name: str, old: str, new: str) -> bytes:
    text = read(name).decode("cp932")
    assert old in text
    return text.replace(old, new, 1).encode("cp932")


def rewrite(path, old: str, new: str) -> None:
    text = path.read_bytes().decode("cp932")
    assert old in text
    path.write_bytes(text.replace(old, new, 1).encode("cp932"))


def drop_line(path, needle: str) -> None:
    lines = path.read_bytes().decode("cp932").splitlines(keepends=True)
    kept = [line for line in lines if needle not in line]
    assert len(kept) == len(lines) - 1
    path.write_bytes("".join(kept).encode("cp932"))
