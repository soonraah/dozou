import pytest


@pytest.fixture(autouse=True)
def no_dlt_telemetry(monkeypatch) -> None:
    """Keep telemetry off as the repo's .dlt/config.toml does.

    That file is not read here: lake_env moves the working directory to an empty
    folder, and dlt looks for .dlt/ in the working directory.
    """
    monkeypatch.setenv("RUNTIME__DLTHUB_TELEMETRY", "false")
