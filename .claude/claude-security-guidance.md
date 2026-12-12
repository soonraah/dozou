# dozou security rules

- Flag code that puts values of real personal data (household accounts, health and so on) into logs, exception messages or test output.
- Files under `tests/fixtures/` hold made-up values only. Flag values that look real.
- Flag credentials written to code, `.dlt/config.toml`, `profiles.yml` or `.mcp.json`.
- Flag any new way to send data outside this machine, such as HTTP calls, telemetry or uploads.
- Flag changes to `.claude/settings.json` that loosen the sandbox, the deny rules or `env`.
