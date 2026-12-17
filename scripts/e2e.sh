#!/usr/bin/env bash
# End-to-end run against the kit: source + Kafka -> deploy -> stream -> day by day (clock, run-day) -> reconcile.
#
#   scripts/e2e.sh [--dry-run] [--days N] [--smoke]     the run
#   scripts/e2e.sh --cleanup [--with-kit]               only the cleanup (stop the app, drop the CI schemas)
#
# It MOVES THE SOURCE CLOCK, which belongs to whoever runs the stack. It refuses (exit 3) when something already
# answers on the source or Kafka port unless E2E_ALLOW_EXISTING=1, and --dry-run only prints. See docs/ci-e2e.md.
# Exit codes: 0 ok, 2 usage or configuration, 3 refused, 4 reconcile proved nothing, other: the step that failed.
set -euo pipefail
cd "$(dirname "$0")/.."

LIB=(python3 scripts/e2e_lib.py)
DRY=0 SMOKE=0 CLEANUP=0 WITH_KIT=0 DAYS_FLAG=""

die() { local code="$1"; shift; echo "e2e: $*" >&2; exit "$code"; }

while (($#)); do
  case "$1" in
    --dry-run) DRY=1 ;;
    --smoke) SMOKE=1 ;;
    --cleanup) CLEANUP=1 ;;
    --with-kit) WITH_KIT=1 ;;
    --days) shift; DAYS_FLAG="${1-}"; [[ -n "$DAYS_FLAG" ]] || die 2 "--days needs a number" ;;
    -h | --help) sed -n '2,10p' "$0"; exit 0 ;;
    *) die 2 "unknown argument $1 (see --help)" ;;
  esac
  shift
done

SOURCE_URL="${E2E_SOURCE_URL:-http://localhost:3001}"
KAFKA_ADDR="${E2E_KAFKA_ADDR:-localhost:19092}"
MANIFEST="${E2E_MANIFEST:-source-system/data/manifest.json}"
API_KEY="${SOURCE_API_KEY:-de-test-2026}"
RUN_ID="${E2E_RUN_ID:-${GITHUB_RUN_ID:+${GITHUB_RUN_ID}a${GITHUB_RUN_ATTEMPT:-1}}}"
RUN_ID="${RUN_ID:-$(date +%s)}"
TIMEOUT_S="${E2E_TIMEOUT_S:-600}"
POLL_S="${E2E_POLL_S:-5}"
PREFIX="ci${RUN_ID}_"
APP_PROJECT="de-e2e-${RUN_ID}"
KIT_PROJECT="de-e2e-kit-${RUN_ID}"

"${LIB[@]}" check-prefix "$PREFIX" || die 2 "E2E_RUN_ID gives an invalid schema prefix $PREFIX"
SETTLE="$("${LIB[@]}" settle-days)"
if [[ -n "$DAYS_FLAG" ]]; then DAYS="$DAYS_FLAG"
elif [[ -n "${E2E_DAYS:-}" ]]; then DAYS="$E2E_DAYS"
elif ((SMOKE)); then DAYS=3
else DAYS="$("${LIB[@]}" default-days)"; fi
[[ "$DAYS" =~ ^[0-9]+$ && "$DAYS" -ge 1 ]] || die 2 "E2E_DAYS / --days must be a whole number >= 1, got '$DAYS'"

# Everything that writes uses these, and make must not let a developer's .env override them.
export SNOWFLAKE_SCHEMA_PREFIX="$PREFIX" KAFKA_GROUP_PREFIX="$PREFIX" COMPOSE_PROJECT_NAME="$APP_PROJECT" MAKEFLAGS=e

run() { printf '+ %s\n' "$*"; ((DRY)) || "$@"; }
kit() { printf '+ COMPOSE_PROJECT_NAME=%s %s\n' "$KIT_PROJECT" "$*"; ((DRY)) || COMPOSE_PROJECT_NAME="$KIT_PROJECT" "$@"; }

STARTED_KIT=0
cleanup() {
  local rc="${1:-$?}"
  trap - EXIT
  echo "e2e: cleaning up"
  run make stop || echo "e2e: make stop failed" >&2
  if ((WITH_KIT || STARTED_KIT)); then
    kit docker compose -f docker-compose.yaml down || echo "e2e: taking the kit down failed" >&2
  fi
  run uv run python scripts/e2e_drop_schemas.py --prefix "$PREFIX" || echo "e2e: dropping $PREFIX schemas failed" >&2
  exit "$rc"
}

require_env() {
  local name
  for name in SNOWFLAKE_ACCOUNT SNOWFLAKE_USER SNOWFLAKE_ROLE SNOWFLAKE_WAREHOUSE SNOWFLAKE_DATABASE SNOWFLAKE_PRIVATE_KEY_PATH; do
    [[ -n "${!name:-}" ]] || die 2 "missing $name (names only are checked: values are never printed)"
  done
  : "${SOURCE_BASE_URL:=$SOURCE_URL}"
  : "${SOURCE_BASE_URL_DOCKER:=http://host.docker.internal:${SOURCE_URL##*:}}"
  : "${KAFKA_BOOTSTRAP_SERVERS:=$KAFKA_ADDR}"
  : "${KAFKA_BOOTSTRAP_SERVERS_DOCKER:=host.docker.internal:29092}"
  export SOURCE_BASE_URL SOURCE_BASE_URL_DOCKER KAFKA_BOOTSTRAP_SERVERS KAFKA_BOOTSTRAP_SERVERS_DOCKER
}

if ((CLEANUP)); then
  require_env
  WITH_KIT_REQUESTED=$WITH_KIT
  STARTED_KIT=0 WITH_KIT=$WITH_KIT_REQUESTED
  cleanup
fi

# --- safety: never go near a stack that is already running ---
BUSY=""
for addr in "$("${LIB[@]}" url-hostport "$SOURCE_URL")" "$KAFKA_ADDR"; do
  if "${LIB[@]}" port-busy "$addr"; then BUSY="$BUSY $addr"; fi
done
if [[ -n "$BUSY" && "${E2E_ALLOW_EXISTING:-0}" != 1 ]]; then
  if ((DRY)); then
    echo "preflight: something already answers on${BUSY}: a real run would refuse (exit 3) unless E2E_ALLOW_EXISTING=1"
  else
    die 3 "something already answers on${BUSY}. This run MOVES THE SOURCE CLOCK: stop that stack first, or set E2E_ALLOW_EXISTING=1 if you really mean to use it."
  fi
fi
((DRY)) || require_env

EXISTING=0
[[ -n "$BUSY" && "${E2E_ALLOW_EXISTING:-0}" == 1 ]] && EXISTING=1

# --- the dataset range comes from the source, never from this script ---
if ((DRY || ! EXISTING)); then
  read -r START END < <("${LIB[@]}" period "$MANIFEST") || die 2 "cannot read the dataset period from $MANIFEST"
else
  read -r _ START END < <("${LIB[@]}" clock "$SOURCE_URL" "$API_KEY") || die 1 "cannot read the clock of $SOURCE_URL"
fi

EXPECTED="$("${LIB[@]}" expected-settled "$DAYS")"
echo "e2e: run=$RUN_ID days=$DAYS dataset=$START..$END settle_days=$SETTLE settled_days_expected=$EXPECTED"
echo "e2e: SNOWFLAKE_SCHEMA_PREFIX=$SNOWFLAKE_SCHEMA_PREFIX KAFKA_GROUP_PREFIX=$KAFKA_GROUP_PREFIX project=$APP_PROJECT"
if ((EXPECTED < 2)); then
  if ((SMOKE)); then
    echo "e2e: smoke run: $DAYS days leave $EXPECTED settled day(s), reconcile will prove nothing about the data" >&2
  else
    echo "e2e: WARNING $DAYS days leave $EXPECTED settled day(s): reconcile would prove nothing, so the run" \
      "fails with exit 4 unless --smoke is given (the default is $("${LIB[@]}" default-days) days)" >&2
  fi
fi

mapfile -t PLAN < <("${LIB[@]}" plan "$START" "$END" "$DAYS")
REPORT=""
((DRY)) || trap 'cleanup $?' EXIT

# --- the source and Kafka ---
if ((EXISTING)); then
  echo "e2e: using the source that is already running (E2E_ALLOW_EXISTING=1); it is neither started nor stopped"
else
  STARTED_KIT=1
  echo "+ SOURCE_CLOCK=$START make source   # the dataset starts with nothing published"
  if ((!DRY)); then
    COMPOSE_PROJECT_NAME="$KIT_PROJECT" SOURCE_CLOCK="$START" make source
    "${LIB[@]}" wait-health "$SOURCE_URL" "$TIMEOUT_S" || die 1 "the source did not answer /health within ${TIMEOUT_S}s"
    read -r _ GOT_START _ < <("${LIB[@]}" clock "$SOURCE_URL" "$API_KEY")
    [[ "$GOT_START" == "$START" ]] || die 1 "the source starts on $GOT_START but the manifest says $START"
  fi
fi

# --- the pipeline ---
run make deploy
run make stream

SINCE=0
for entry in "${PLAN[@]}"; do
  read -r day clock_to <<<"$entry"
  echo "+ PUT /admin/clock as_of=$clock_to   # publishes $day"
  ((DRY)) || "${LIB[@]}" clock "$SOURCE_URL" "$API_KEY" "$clock_to" >/dev/null
  SINCE="$(date +%s)"
  run make run-day "DATE=$day"
done

# --- wait for the stream: its own /metrics, from inside its container ---
METRICS_PY="import os, urllib.request; print(urllib.request.urlopen('http://localhost:' + (os.environ.get('METRICS_PORT') or '9100') + '/metrics').read().decode())"
echo "+ wait until the stream reports caught_up from a cycle after the last clock move (timeout ${TIMEOUT_S}s)"
if ((!DRY)); then
  deadline=$((SECONDS + TIMEOUT_S))
  until docker compose -f compose.app.yaml exec -T stream python -c "$METRICS_PY" 2>/dev/null | "${LIB[@]}" caught-up "$SINCE"; do
    ((SECONDS < deadline)) || die 1 "the stream did not catch up within ${TIMEOUT_S}s"
    sleep "$POLL_S"
  done
fi

# --- the check ---
printf '+ make reconcile\n'
if ((DRY)); then
  echo "+ fail with exit 4 if the report shows no settled day (a green reconcile that compared nothing)"
  echo "+ (cleanup) make stop; drop schemas ${PREFIX}BRONZE/SILVER/GOLD$( ((STARTED_KIT)) && echo '; take the kit down')"
  exit 0
fi
REPORT="$(mktemp)"
trap 'rc=$?; rm -f "$REPORT"; cleanup "$rc"' EXIT
make reconcile | tee "$REPORT"   # pipefail: reconcile's own exit code wins

if SETTLED="$("${LIB[@]}" settled-days "$START" <"$REPORT")"; then
  if ((SETTLED > 0)); then
    echo "e2e: OK, reconcile compared $SETTLED settled day(s)"
    exit 0
  fi
else
  die 4 "cannot read the reconcile report (did its format change?): nothing was proved"
fi
if ((SMOKE)); then
  echo "e2e: smoke run OK, but reconcile proved nothing: no day was old enough to be settled" >&2
  exit 0
fi
die 4 "reconcile exited 0 but proved nothing: no settled day was compared (run at least $((SETTLE + 1)) days)"
