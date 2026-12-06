# Throwaway lake for init.sh (step 6), dbt_yaml.sh and sqlfluff.sh: never the real lake.
# Source this file from the repo root, then:
#
#   throwaway_lake_create <prefix>     # make tmp/<prefix>.XXXXXX, export DOZOU_LAKE_DIR, set $lake
#   throwaway_lake_build <dbt args>    # load the fixture bronze, build every model with 0 rows
#
# The lake is removed however the calling script ends. dlt's pipeline state stays in the lake.

throwaway_lake_create() {
  mkdir -p tmp
  lake="$(mktemp -d "$PWD/tmp/$1.XXXXXX")"
  trap 'rm -rf "$lake"' EXIT
  # On a signal, exit only after the running command ends: otherwise the EXIT trap removes the
  # lake while the command (the fixture loader) still runs and writes it again.
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  export DOZOU_LAKE_DIR="$lake"
}

throwaway_lake_build() {
  uv run --frozen python tests/transformation/load_fixture_bronze.py "$lake"
  uv run --frozen dbt run --empty "$@"
}
