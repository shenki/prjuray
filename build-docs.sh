#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2020-2026 F4PGA Authors
#
# Build the Project U-Ray documentation in a rootless container.
#
# This script builds the Sphinx docs inside an isolated podman container so
# the host stays clean (no Sphinx/pip pollution) and the build is
# reproducible.  It requires only podman (or docker) and a rootless
# container runtime.
#
# Usage:
#   ./build-docs.sh              # build HTML docs into _build/html
#   ./build-docs.sh --serve      # build then serve on http://localhost:8000
#   ./build-docs.sh --clean      # remove _build and the image, then rebuild
#   ./build-docs.sh --image NAME # use a custom image name/tag
#
# Options are passed through to sphinx-build after a leading '--'.

set -euo pipefail

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

IMAGE_NAME="${IMAGE_NAME:-prjuray-docs}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
CONTAINERFILE="${CONTAINERFILE:-Containerfile.docs}"
BUILD_DIR="${BUILD_DIR:-_build}"
OUTPUT_DIR="$BUILD_DIR/html"

# Pick a container engine: prefer podman (rootless), fall back to docker.
if command -v podman >/dev/null 2>&1; then
    ENGINE=podman
elif command -v docker >/dev/null 2>&1; then
    ENGINE=docker
else
    echo "error: neither podman nor docker found; cannot build docs." >&2
    exit 1
fi

# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
SERVE=0
CLEAN=0
SPHINX_ARGS=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --serve) SERVE=1; shift ;;
        --clean) CLEAN=1; shift ;;
        --image) IMAGE_NAME="$2"; shift 2 ;;
        --tag)   IMAGE_TAG="$2"; shift 2 ;;
        -h|--help)
            sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        --) shift; SPHINX_ARGS+=("$@"); break ;;
        *)  SPHINX_ARGS+=("$1"); shift ;;
    esac
done

FULL_IMAGE="$IMAGE_NAME:$IMAGE_TAG"

# ---------------------------------------------------------------------------
# Clean
# ---------------------------------------------------------------------------
if [[ "$CLEAN" -eq 1 ]]; then
    echo "==> Removing $BUILD_DIR and image $FULL_IMAGE"
    rm -rf "$BUILD_DIR"
    "$ENGINE" rmi -f "$FULL_IMAGE" 2>/dev/null || true
fi

# ---------------------------------------------------------------------------
# Build the container image
# ---------------------------------------------------------------------------
echo "==> Building container image $FULL_IMAGE with $ENGINE (rootless)"
"$ENGINE" build \
    --tag "$FULL_IMAGE" \
    --file "$CONTAINERFILE" \
    .

# ---------------------------------------------------------------------------
# Run the build
# ---------------------------------------------------------------------------
mkdir -p "$BUILD_DIR"

# uid/gid mapping so the container-written files are owned by the host user.
RUN_OPTS=(
    --rm
    --volume "$SCRIPT_DIR:/work:Z"
    --workdir /work
)

# Rootless podman uses pasta/slirp; no special flags needed for a pure
# Python/Sphinx build (no network access required beyond the initial image
# build, which is cached).

echo "==> Running sphinx-build inside container"
if [[ ${#SPHINX_ARGS[@]} -gt 0 ]]; then
    "$ENGINE" run "${RUN_OPTS[@]}" "$FULL_IMAGE" \
        sphinx-build "${SPHINX_ARGS[@]}"
else
    "$ENGINE" run "${RUN_OPTS[@]}" "$FULL_IMAGE" \
        sphinx-build -b html docs "$OUTPUT_DIR"
fi

# Ensure host ownership of build output (rootless containers may write as
# a mapped uid).
if command -v chown >/dev/null 2>&1; then
    chown -R "$(id -u):$(id -g)" "$BUILD_DIR" 2>/dev/null || true
fi

echo "==> Docs built into $OUTPUT_DIR"

# ---------------------------------------------------------------------------
# Optional: serve
# ---------------------------------------------------------------------------
if [[ "$SERVE" -eq 1 ]]; then
    PORT="${PORT:-8000}"
    echo "==> Serving on http://localhost:$PORT  (Ctrl-C to stop)"
    cd "$OUTPUT_DIR"
    exec python3 -m http.server "$PORT"
fi