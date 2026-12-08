#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVER_URL="${1:-${SYNTH_SERVER:-http://127.0.0.1:8000}}"
OUT_DIR="$ROOT_DIR/assets/generated"

# Build viewer if not built yet
if [[ ! -x "$ROOT_DIR/build/AskYourTexture" ]]; then
    cmake --build "$ROOT_DIR/build" --target AskYourTexture
fi

# Seed assets/generated so PBRMaterial always starts with valid textures and can reload via 'R'
mkdir -p "$OUT_DIR"
if [[ ! -f "$OUT_DIR/albedo.png" ]]; then
    if [[ -f "$ROOT_DIR/Ground108_4K-PNG/Ground108_4K-PNG_Color.png" ]]; then
        cp "$ROOT_DIR/Ground108_4K-PNG/Ground108_4K-PNG_Color.png" "$OUT_DIR/albedo.png"
        cp "$ROOT_DIR/Ground108_4K-PNG/Ground108_4K-PNG_NormalGL.png" "$OUT_DIR/normal.png"
        cp "$ROOT_DIR/Ground108_4K-PNG/Ground108_4K-PNG_Roughness.png" "$OUT_DIR/roughness.png"
        cp "$ROOT_DIR/Ground108_4K-PNG/Ground108_4K-PNG_AmbientOcclusion.png" "$OUT_DIR/ao.png"
    else
        echo "Warning: assets/generated is empty and Ground108 fallback was not found."
    fi
fi

# Launch the C++ 3D showcase viewer in the background (working dir = build/ for relative asset paths)
(
    cd "$ROOT_DIR/build"
    ./AskYourTexture "../assets/generated"
) &
VIEWER_PID=$!

cleanup() {
    if kill -0 "$VIEWER_PID" 2>/dev/null; then
        kill "$VIEWER_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT

cd "$ROOT_DIR"
python3 -m synth.client --chat --server "$SERVER_URL" --out "assets/generated"
