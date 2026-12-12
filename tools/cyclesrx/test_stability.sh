#!/usr/bin/env bash
# Cycles render stability on gfx803 through Blender: N consecutive runs.
#
#   bash tools/cyclesrx/test_stability.sh [N] [--json FILE]
#
# Environment: CYCLESRX_BLENDER (Blender directory), CYCLESRX_HIP_* (shim settings).
# Counts how many runs produced an image and how many crashed in the driver.
#
# With --json a machine-readable summary is also written:
#   {n, ok, crash, fail, times[], config{COMPAT,SERIALIZE,SINGLE_STREAM,NO_HOSTMAP},
#    started, finished, scenes[]}
# Without --json the behavior is unchanged: human-readable output and exit code 0 if crash=fail=0.
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
BLENDER_DIR="${CYCLESRX_BLENDER:-C:/Program Files (x86)/Steam/steamapps/common/Blender}"
BLENDER_EXE="$BLENDER_DIR/blender.exe"
OUTDIR="$ROOT/build/tmp/stab"

usage() {
  echo "usage: $(basename "$0") [N] [--json FILE]"
}

# Argument parsing: N may be given before or after --json.
N=""
JSON=""
while [ $# -gt 0 ]; do
  case "$1" in
    --json)
      if [ $# -lt 2 ]; then
        echo "error: --json requires a file name" >&2
        usage >&2
        exit 2
      fi
      JSON="$2"
      shift 2
      ;;
    --json=*)
      JSON="${1#--json=}"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      case "$1" in
        ''|*[!0-9]*)
          echo "error: unknown argument: $1" >&2
          usage >&2
          exit 2
          ;;
      esac
      if [ -n "$N" ]; then
        echo "error: N given twice" >&2
        usage >&2
        exit 2
      fi
      N="$1"
      shift
      ;;
  esac
done
N="${N:-8}"
# 10# so that "08" is not treated as octal.
N=$((10#$N))

mkdir -p "$OUTDIR"
SELFTEST="$(cygpath -w "$HERE/selftest.py" 2>/dev/null || echo "$HERE/selftest.py")"

if [ ! -x "$BLENDER_EXE" ]; then
  echo "blender.exe not found: $BLENDER_EXE"
  exit 2
fi

export CYCLESRX_SELFTEST_SAMPLES="${CYCLESRX_SELFTEST_SAMPLES:-16}"
ok=0
fail=0
crash=0
exit_bad=0
times=""
times_json=""
started="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
start_all=$(date +%s)

for i in $(seq 1 "$N"); do
  out="$OUTDIR/run_${i}.png"
  log="$OUTDIR/run_${i}.log"
  rm -f "$out"
  start=$(date +%s)
  CYCLESRX_SELFTEST_OUT="$(cygpath -w "$out" 2>/dev/null || echo "$out")" \
    "timeout" 240 "$BLENDER_EXE" -b --factory-startup --python "$SELFTEST" >"$log" 2>&1
  rc=$?
  took=$(( $(date +%s) - start ))
  times="$times $took"
  # times[] for JSON: numbers without a leading space.
  if [ -n "$times_json" ]; then
    times_json="$times_json, $took"
  else
    times_json="$took"
  fi
  if grep -q "CYCLESRX_RESULT: OK" "$log"; then
    ok=$((ok+1))
    # The image exists, but the process may have crashed on exit (rc != 0). That is a
    # separate defect: the render succeeded, but the driver teardown did not.
    if [ "$rc" -ne 0 ]; then
      exit_bad=$((exit_bad+1))
      printf '  %2d: OK   %3d c  (but rc=%d on exit) %s\n' "$i" "$took" "$rc" "$(grep -o 'CYCLESRX_RESULT: OK.*' "$log" | head -1)"
      continue
    fi
    printf '  %2d: OK   %3d c  %s\n' "$i" "$took" "$(grep -o 'CYCLESRX_RESULT: OK.*' "$log" | head -1)"
  else
    if grep -q "EXCEPTION_ACCESS_VIOLATION" "$log"; then
      crash=$((crash+1))
      printf '  %2d: CRASH %2d c (driver) - %s\n' "$i" "$took" \
        "$(grep -m1 'Module  :' "$log" | tr -d '\r')"
    else
      fail=$((fail+1))
      printf '  %2d: FAIL  %3d c (rc=%d) - %s\n' "$i" "$took" "$rc" \
        "$(grep -m1 'CYCLESRX_RESULT' "$log" | tr -d '\r')"
    fi
  fi
done

total=$(( $(date +%s) - start_all ))
finished="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# JSON string escaping: we only have simple values, but escape quotes
# and backslashes from the environment anyway.
json_escape() {
  local s="$1"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  printf '%s' "$s"
}

write_json() {
  local dir
  dir="$(dirname "$JSON")"
  [ -d "$dir" ] || mkdir -p "$dir" || return 1
  {
    printf '{\n'
    printf '  "n": %d,\n' "$N"
    printf '  "ok": %d,\n' "$ok"
    printf '  "crash": %d,\n' "$crash"
    printf '  "fail": %d,\n' "$fail"
    printf '  "exit_bad": %d,\n' "$exit_bad"
    printf '  "times": [%s],\n' "$times_json"
    printf '  "config": {"COMPAT": "%s", "SERIALIZE": "%s", "SINGLE_STREAM": "%s", "NO_HOSTMAP": "%s"},\n' \
      "$(json_escape "${CYCLESRX_HIP_COMPAT:-1}")" \
      "$(json_escape "${CYCLESRX_HIP_SERIALIZE:-0}")" \
      "$(json_escape "${CYCLESRX_HIP_SINGLE_STREAM:-0}")" \
      "$(json_escape "${CYCLESRX_HIP_NO_HOSTMAP:-0}")"
    printf '  "started": "%s",\n' "$started"
    printf '  "finished": "%s",\n' "$finished"
    # selftest has one built-in scene (factory-startup); once there is a choice of
    # scenes, the list of scenes actually run will go here.
    printf '  "scenes": ["selftest"]\n'
    printf '}\n'
  } >"$JSON" || return 1
  return 0
}

echo "---"
echo "configuration: COMPAT=${CYCLESRX_HIP_COMPAT:-1} SERIALIZE=${CYCLESRX_HIP_SERIALIZE:-0} SINGLE_STREAM=${CYCLESRX_HIP_SINGLE_STREAM:-0} NO_HOSTMAP=${CYCLESRX_HIP_NO_HOSTMAP:-0}"
echo "total: ok=$ok crash=$crash fail=$fail exit_bad=$exit_bad out of $N, ${total} s overall, attempts:${times}"

if [ -n "$JSON" ]; then
  if ! write_json; then
    echo "error: failed to write JSON: $JSON" >&2
    exit 2
  fi
  echo "json: $JSON"
fi

[ "$crash" -eq 0 ] && [ "$fail" -eq 0 ] && [ "$exit_bad" -eq 0 ] && exit 0 || exit 1
