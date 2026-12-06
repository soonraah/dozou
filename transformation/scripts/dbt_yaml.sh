#!/usr/bin/env bash
# Keep the dbt YAML in step with the models, with dbt-osmosis.
#
#   bash transformation/scripts/dbt_yaml.sh check   # fail if the YAML differs from the models
#   bash transformation/scripts/dbt_yaml.sh apply   # rewrite the YAML to match the models
#
# dbt-osmosis reads the columns from the lake, so this builds a throwaway lake
# (throwaway_lake.sh). `check` also fails on an empty silver or gold description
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

source transformation/scripts/throwaway_lake.sh
throwaway_lake_create dbt-yaml-lake
export DBT_TARGET_PATH="$lake/target"
export DBT_LOG_PATH="$lake/logs"
# Absolute: dbt-osmosis resolves YAML paths against a relative project dir twice
# (transformation/transformation/...) and then waits for a prompt to move them.
dbt_args=(--project-dir "$PWD/transformation" --profiles-dir "$PWD/transformation")

throwaway_lake_build "${dbt_args[@]}"

# dbt-osmosis runs in its own venv: its dependency dbt-core-interface registers a SQLFluff
# templater named dbt, which would replace sqlfluff-templater-dbt in the main .venv.
# See docs/superpowers/specs/2026-12-06-sqlfluff-design.md.
osmosis() {
  UV_PROJECT_ENVIRONMENT=.venv-yaml uv run --frozen --no-default-groups --group yaml dbt-osmosis "$@" </dev/null
}

if [ "$mode" = check ]; then
  # Run both checks every time, so one run shows every problem.
  status=0
  osmosis yaml refactor "${dbt_args[@]}" --dry-run --check || status=1
  uv run --frozen python transformation/scripts/check_descriptions.py "$DBT_TARGET_PATH/manifest.json" || status=1
  exit "$status"
else
  osmosis yaml refactor "${dbt_args[@]}" --auto-apply
fi
