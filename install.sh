#!/usr/bin/env sh
set -eu

REPO="colony-technology/scribe"
PREFIX="${SCRIBE_PREFIX:-$HOME/.local}"
BIN_DIR="$PREFIX/bin"
LIB_DIR="$PREFIX/share/colony-scribe"
VERSION="${SCRIBE_VERSION:-main}"
FROM_SOURCE=0

for arg in "$@"; do
  case "$arg" in
    --from-source) FROM_SOURCE=1 ;;
    --prefix=*) PREFIX="${arg#--prefix=}"; BIN_DIR="$PREFIX/bin"; LIB_DIR="$PREFIX/share/colony-scribe" ;;
    -h|--help)
      printf "usage: install.sh [--from-source] [--prefix=DIR]\n"
      exit 0
      ;;
  esac
done

PYTHON_BIN="${SCRIBE_PYTHON:-python3}"
if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(sys.version_info < (3,10))'; then
  echo "scribe requires Python 3.10+; set SCRIBE_PYTHON to a compatible interpreter" >&2
  exit 1
fi
PYTHON_BIN="$(command -v "$PYTHON_BIN")"
mkdir -p "$BIN_DIR" "$LIB_DIR"

if [ "$FROM_SOURCE" -eq 1 ]; then
  SRC_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
  rm -rf "$LIB_DIR/scribe" "$LIB_DIR/bin"
  cp -R "$SRC_DIR/scribe" "$LIB_DIR/scribe"
  cp -R "$SRC_DIR/bin" "$LIB_DIR/bin"
else
  TMP_DIR="$(mktemp -d)"
  trap 'rm -rf "$TMP_DIR"' EXIT
  GH_HOST="github.com"
  if [ "$VERSION" = "main" ]; then
    TAR_URL="https://${GH_HOST}/${REPO}/archive/refs/heads/main.tar.gz"
  else
    TAR_URL="https://${GH_HOST}/${REPO}/archive/refs/tags/${VERSION}.tar.gz"
  fi
  curl -fsSL "$TAR_URL" -o "$TMP_DIR/scribe.tar.gz"
  tar -xzf "$TMP_DIR/scribe.tar.gz" -C "$TMP_DIR"
  UNPACKED="$(find "$TMP_DIR" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  rm -rf "$LIB_DIR/scribe" "$LIB_DIR/bin"
  cp -R "$UNPACKED/scribe" "$LIB_DIR/scribe"
  cp -R "$UNPACKED/bin" "$LIB_DIR/bin"
fi

cat > "$BIN_DIR/scribe" <<EOF
#!/usr/bin/env sh
export PYTHONPATH="$LIB_DIR:\${PYTHONPATH:-}"
exec "$PYTHON_BIN" -m scribe.cli "\$@"
EOF
chmod +x "$BIN_DIR/scribe"

printf "installed scribe -> %s/scribe\n" "$BIN_DIR"
printf "run: scribe doctor\n"
