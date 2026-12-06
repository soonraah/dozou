#!/usr/bin/env bash
# Run SQLFluff on the dbt models with a throwaway lake: never the real lake.
#
#   bash transformation/scripts/sqlfluff.sh lint transformation/models
#   bash transformation/scripts/sqlfluff.sh fix transformation/models
#
# The dbt templater (sqlfluff-templater-dbt) compiles the models with the dbt profile, which
# attaches the lake at DOZOU_LAKE_DIR. The pre-commit hook sqlfluff runs `lint`.
# See docs/superpowers/specs/2026-12-06-sqlfluff-design.md.
set -euo pipefail

cd "$(dirname "$0")/../.."

source transformation/scripts/throwaway_lake.sh
throwaway_lake_create sqlfluff-lake
uv run --frozen sqlfluff "$@"
