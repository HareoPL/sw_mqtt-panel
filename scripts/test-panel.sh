#!/bin/sh
# Uruchamia testy panel/tests z przypiętymi zależnościami z docker/test-requirements.txt.
# Jeśli bieżący interpreter ma wszystkie wymagane wersje (np. w obrazie testowym),
# uruchamia pytest bez instalacji. W przeciwnym razie jednorazowo instaluje zależności
# do katalogu pamięci podręcznej poza repozytorium (atomowo przez katalog tymczasowy).
set -eu

SCRIPT_DIR="$(dirname "$0")"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

if ! command -v node >/dev/null 2>&1; then
  printf 'test-panel.sh: brak Node.js (wymagany Node 18); uruchom testy przez: sh docker/run-tests.sh\n' >&2
  exit 1
fi

node --test panel/tests/*.test.js

REQ_FILE="${REPO_ROOT}/docker/test-requirements.txt"
if [ ! -f "${REQ_FILE}" ]; then
  printf 'test-panel.sh: brak pliku wymagań %s\n' "${REQ_FILE}" >&2
  exit 1
fi

if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  printf 'test-panel.sh: brak interpretera Python; uruchom testy przez: sh docker/run-tests.sh\n' >&2
  exit 1
fi

check_requirements() {
  "${PY}" - "${REQ_FILE}" <<'PYEOF'
import importlib.metadata
import pathlib
import sys

req_path = pathlib.Path(sys.argv[1])
for raw in req_path.read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    if "==" not in line:
        sys.exit(1)
    pkg, expected = line.split("==", 1)
    try:
        actual = importlib.metadata.version(pkg.strip())
    except importlib.metadata.PackageNotFoundError:
        sys.exit(1)
    if actual != expected.strip():
        sys.exit(1)
PYEOF
}

if check_requirements; then
  exec "${PY}" -m pytest panel/tests -q
fi

CACHE_BASE="${XDG_CACHE_HOME:-${HOME}/.cache}/mqtt-panel"
CACHE_KEY="$("${PY}" - "${REQ_FILE}" <<'PYEOF'
import hashlib
import pathlib
import sys

digest = hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest()[:16]
print(f"py{sys.version_info.major}.{sys.version_info.minor}-{digest}")
PYEOF
)"
TARGET_DIR="${CACHE_BASE}/${CACHE_KEY}"

if [ -d "${TARGET_DIR}" ]; then
  if PYTHONPATH="${TARGET_DIR}${PYTHONPATH:+:${PYTHONPATH}}" check_requirements; then
    PYTHONPATH="${TARGET_DIR}${PYTHONPATH:+:${PYTHONPATH}}" exec "${PY}" -m pytest panel/tests -q
  fi
fi

mkdir -p "${CACHE_BASE}"
TMP_DIR="${TARGET_DIR}.tmp.$$"
cleanup() {
  rm -rf "${TMP_DIR}"
}
trap cleanup EXIT INT TERM

if ! "${PY}" -m pip install --no-deps --disable-pip-version-check --quiet --target "${TMP_DIR}" -r "${REQ_FILE}"; then
  printf 'test-panel.sh: nie udało się zainstalować zależności testowych; uruchom: sh docker/run-tests.sh\n' >&2
  exit 1
fi

if [ -d "${TARGET_DIR}" ]; then
  rm -rf "${TMP_DIR}"
else
  mv "${TMP_DIR}" "${TARGET_DIR}"
fi
trap - EXIT INT TERM

if ! PYTHONPATH="${TARGET_DIR}${PYTHONPATH:+:${PYTHONPATH}}" check_requirements; then
  printf 'test-panel.sh: katalog pamięci podręcznej %s nie zawiera wymaganych wersji; uruchom: sh docker/run-tests.sh\n' "${TARGET_DIR}" >&2
  exit 1
fi

PYTHONPATH="${TARGET_DIR}${PYTHONPATH:+:${PYTHONPATH}}" exec "${PY}" -m pytest panel/tests -q
