#!/usr/bin/env bash
# Стабильность рендера Cycles на gfx803 через Blender: N запусков подряд.
#
#   bash tools/cyclesrx/test_stability.sh [N] [--json ФАЙЛ]
#
# Окружение: CYCLESRX_BLENDER (каталог Blender), CYCLESRX_HIP_* (настройки шима).
# Считает, сколько запусков дошло до картинки, сколько упало в драйвере.
#
# С --json дополнительно пишется машинная сводка:
#   {n, ok, crash, fail, times[], config{COMPAT,SERIALIZE,SINGLE_STREAM,NO_HOSTMAP},
#    started, finished, scenes[]}
# Без --json поведение прежнее: человекочитаемый вывод и код 0, если crash=fail=0.
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
BLENDER_DIR="${CYCLESRX_BLENDER:-C:/Program Files (x86)/Steam/steamapps/common/Blender}"
BLENDER_EXE="$BLENDER_DIR/blender.exe"
OUTDIR="$ROOT/build/tmp/stab"

usage() {
  echo "использование: $(basename "$0") [N] [--json ФАЙЛ]"
}

# Разбор аргументов: N можно ставить до или после --json.
N=""
JSON=""
while [ $# -gt 0 ]; do
  case "$1" in
    --json)
      if [ $# -lt 2 ]; then
        echo "ошибка: --json требует имя файла" >&2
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
          echo "ошибка: неизвестный аргумент: $1" >&2
          usage >&2
          exit 2
          ;;
      esac
      if [ -n "$N" ]; then
        echo "ошибка: N задан дважды" >&2
        usage >&2
        exit 2
      fi
      N="$1"
      shift
      ;;
  esac
done
N="${N:-8}"
# 10# — чтобы «08» не считалось восьмеричным.
N=$((10#$N))

mkdir -p "$OUTDIR"
SELFTEST="$(cygpath -w "$HERE/selftest.py" 2>/dev/null || echo "$HERE/selftest.py")"

if [ ! -x "$BLENDER_EXE" ]; then
  echo "не найден blender.exe: $BLENDER_EXE"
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
  # times[] для JSON — числа без ведущего пробела.
  if [ -n "$times_json" ]; then
    times_json="$times_json, $took"
  else
    times_json="$took"
  fi
  if grep -q "CYCLESRX_RESULT: OK" "$log"; then
    ok=$((ok+1))
    # Картинка есть, но процесс мог упасть на выходе (rc != 0). Это отдельный
    # дефект: рендер удался, а teardown драйвера — нет.
    if [ "$rc" -ne 0 ]; then
      exit_bad=$((exit_bad+1))
      printf '  %2d: OK   %3d c  (но rc=%d на выходе) %s\n' "$i" "$took" "$rc" "$(grep -o 'CYCLESRX_RESULT: OK.*' "$log" | head -1)"
      continue
    fi
    printf '  %2d: OK   %3d c  %s\n' "$i" "$took" "$(grep -o 'CYCLESRX_RESULT: OK.*' "$log" | head -1)"
  else
    if grep -q "EXCEPTION_ACCESS_VIOLATION" "$log"; then
      crash=$((crash+1))
      printf '  %2d: CRASH %2d c (драйвер) — %s\n' "$i" "$took" \
        "$(grep -m1 'Module  :' "$log" | tr -d '\r')"
    else
      fail=$((fail+1))
      printf '  %2d: FAIL  %3d c (rc=%d) — %s\n' "$i" "$took" "$rc" \
        "$(grep -m1 'CYCLESRX_RESULT' "$log" | tr -d '\r')"
    fi
  fi
done

total=$(( $(date +%s) - start_all ))
finished="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# Экранирование строки для JSON: у нас только простые значения, но кавычки
# и обратные слэши из окружения подстрахуем.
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
    # Сцена у selftest одна встроенная (factory-startup); когда появится
    # выбор сцен, сюда пойдёт список реально прогнанных.
    printf '  "scenes": ["selftest"]\n'
    printf '}\n'
  } >"$JSON" || return 1
  return 0
}

echo "---"
echo "конфигурация: COMPAT=${CYCLESRX_HIP_COMPAT:-1} SERIALIZE=${CYCLESRX_HIP_SERIALIZE:-0} SINGLE_STREAM=${CYCLESRX_HIP_SINGLE_STREAM:-0} NO_HOSTMAP=${CYCLESRX_HIP_NO_HOSTMAP:-0}"
echo "итог: ok=$ok crash=$crash fail=$fail exit_bad=$exit_bad из $N, суммарно ${total} c, попытки:${times}"

if [ -n "$JSON" ]; then
  if ! write_json; then
    echo "ошибка: не удалось записать JSON: $JSON" >&2
    exit 2
  fi
  echo "json: $JSON"
fi

[ "$crash" -eq 0 ] && [ "$fail" -eq 0 ] && [ "$exit_bad" -eq 0 ] && exit 0 || exit 1
