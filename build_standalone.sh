#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_ROOT"

VENV_DIR="$PROJECT_ROOT/.build-venv"
VENV_PYTHON="$VENV_DIR/bin/python"
DIST_DIR="$PROJECT_ROOT/dist/hoi4lobby"

if [[ ! -x "$VENV_PYTHON" ]]; then
    echo "Creating isolated build environment..."
    python3 -m venv "$VENV_DIR"
fi

if [[ -n "${HOI4LOBBY_TARGET_ARCH:-}" ]]; then
    TARGET_ARCH="$HOI4LOBBY_TARGET_ARCH"
else
    TARGET_ARCH="$("$VENV_PYTHON" -c 'import platform; print(platform.machine())')"
fi
case "$TARGET_ARCH" in
    arm64|x86_64|universal2) ;;
    *)
        echo "Unsupported macOS build architecture: $TARGET_ARCH" >&2
        exit 2
        ;;
esac

if ! "$VENV_PYTHON" -c \
    'import PyInstaller; raise SystemExit(int(PyInstaller.__version__.split(".")[0]) < 6)' \
    >/dev/null 2>&1; then
    echo "Installing PyInstaller 6 or newer in build environment..."
    "$VENV_PYTHON" -m pip install --upgrade pip "pyinstaller>=6"
fi

echo "Building $TARGET_ARCH standalone monitor with PyInstaller..."
"$VENV_PYTHON" -m PyInstaller --clean --noconfirm \
    --target-architecture "$TARGET_ARCH" \
    "$PROJECT_ROOT/hoi4lobby.spec"

cp "$PROJECT_ROOT/steam_appid.txt" "$DIST_DIR/steam_appid.txt"
cp "$PROJECT_ROOT/game_name.txt" "$DIST_DIR/game_name.txt"
cp "$PROJECT_ROOT/README.md" "$DIST_DIR/README.md"
cp "$PROJECT_ROOT/TODO.md" "$DIST_DIR/TODO.md"
cp "$PROJECT_ROOT/LICENSE" "$DIST_DIR/LICENSE"

echo "Building $TARGET_ARCH local Steam companion..."
"$VENV_PYTHON" -m PyInstaller --clean --noconfirm \
    --target-architecture "$TARGET_ARCH" \
    --distpath "$DIST_DIR" \
    "$PROJECT_ROOT/companion.spec"

if [[ -f "$PROJECT_ROOT/libsteam_api.dylib" ]]; then
    cp "$PROJECT_ROOT/libsteam_api.dylib" "$DIST_DIR/libsteam_api.dylib"
    echo "Copied local libsteam_api.dylib into $DIST_DIR (for local use; do not redistribute without Valve SDK permission)."
else
    echo "libsteam_api.dylib not found in project root; copy redistributable_bin/osx/libsteam_api.dylib into $DIST_DIR before running either executable." >&2
fi

echo "Standalone build complete: $DIST_DIR/hoi4lobby"
echo "Companion build complete: $DIST_DIR/hoi4lobby-companion"
