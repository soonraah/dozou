#!/usr/bin/env bash
# Keep the dbt YAML in step with the models, with dbt-osmosis.
#
#   bash transformation/scripts/dbt_yaml.sh check   # fail if the YAML differs from the models
#   bash transformation/scripts/dbt_yaml.sh apply   # rewrite the YAML to match the models
#
# dbt-osmosis reads the columns from the lake, so this builds a throwaway lake under tmp/,
# never the real one: it loads the fixture bronze, builds every model with 0 rows, and
# removes the lake however it ends. `check` also fails on an empty silver or gold description
# (check_descriptions.py). The pre-commit hook dbt-yaml runs `check`.
# See docs/superpowers/specs/2026-12-06-dbt-osmosis-design.md.
set -euo pipefail

usage() {
  echo "usage: bash transformation/scripts/dbt_yaml.sh check|apply" >&2
  exit 2
}

[ "$#" -eq 1 ] || usage
mode="$1"
case "$mode" in
  check | apply) ;;
  *) usage ;;
esac

cd "$(dirname "$0")/../.."

mkdir -p tmp
lake="$(mktemp -d "$PWD/tmp/dbt-yaml-lake.XXXXXX")"
trap 'rm -rf "$lake"' EXIT
# On a signal, exit only after the running command ends: otherwise the EXIT trap removes the
# lake while the command (the fixture loader) still runs and writes it again.
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
export DOZOU_LAKE_DIR="$lake"
export DBT_TARGET_PATH="$lake/target"
export DBT_LOG_PATH="$lake/logs"
# Absolute: dbt-osmosis resolves YAML paths against a relative project dir twice
# (transformation/transformation/...) and then waits for a prompt to move them.
dbt_args=(--project-dir "$PWD/transformation" --profiles-dir "$PWD/transformation")

uv run --frozen python tests/transformation/load_fixture_bronze.py "$lake"
uv run --frozen dbt run --empty "${dbt_args[@]}"

if [ "$mode" = check ]; then
  # Run both checks every time, so one run shows every problem.
  status=0
  uv run --frozen dbt-osmosis yaml refactor "${dbt_args[@]}" --dry-run --check </dev/null || status=1
  uv run --frozen python transformation/scripts/check_descriptions.py "$DBT_TARGET_PATH/manifest.json" || status=1
  exit "$status"
else
  uv run --frozen dbt-osmosis yaml refactor "${dbt_args[@]}" --auto-apply </dev/null
fi
