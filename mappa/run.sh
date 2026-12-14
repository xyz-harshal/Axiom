#!/usr/bin/env bash
# run.sh — Quick launcher for Mappa during development.
# Usage: ./run.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

OLLAMA_HOST_DEFAULT="http://localhost:11434"
OLLAMA_MODEL_DEFAULT="llama3.2:3b"

# Load .env if it exists
if [ -f ".env" ]; then
  # shellcheck disable=SC2046
  export $(grep -v '^#' .env | xargs)
fi

# Default Ollama runtime settings for local backend.
export MAPPA_OLLAMA_HOST="${MAPPA_OLLAMA_HOST:-$OLLAMA_HOST_DEFAULT}"
export MAPPA_OLLAMA_MODEL="${MAPPA_OLLAMA_MODEL:-$OLLAMA_MODEL_DEFAULT}"
export OLLAMA_HOST="${OLLAMA_HOST:-$MAPPA_OLLAMA_HOST}"

# Initialize Ollama by default so backend switching is ready immediately.
if [ "${MAPPA_INIT_OLLAMA:-1}" = "1" ]; then
  # Fast startup defaults: do not block TUI launch on model pull unless requested.
  MAPPA_OLLAMA_BLOCKING_INIT="${MAPPA_OLLAMA_BLOCKING_INIT:-0}"

  if ! command -v ollama >/dev/null 2>&1; then
    echo "[mappa] Warning: ollama CLI not found; skipping local model initialization."
  else
    OLLAMA_API="${MAPPA_OLLAMA_HOST%/}/api/tags"

    if ! curl -fsS --connect-timeout 1 --max-time 1 "$OLLAMA_API" >/dev/null 2>&1; then
      echo "[mappa] Starting Ollama daemon..."
      nohup ollama serve >/tmp/mappa-ollama.log 2>&1 &

      if [ "$MAPPA_OLLAMA_BLOCKING_INIT" = "1" ]; then
        ready=0
        for _ in $(seq 1 24); do
          if curl -fsS --connect-timeout 1 --max-time 1 "$OLLAMA_API" >/dev/null 2>&1; then
            ready=1
            break
          fi
          sleep 0.2
        done

        if [ "$ready" -ne 1 ]; then
          echo "[mappa] Warning: Ollama API did not become ready in time; continuing startup."
        fi
      fi
    fi

    if ! ollama show "$MAPPA_OLLAMA_MODEL" >/dev/null 2>&1; then
      if [ "$MAPPA_OLLAMA_BLOCKING_INIT" = "1" ]; then
        echo "[mappa] Pulling Ollama model $MAPPA_OLLAMA_MODEL ..."
        ollama pull "$MAPPA_OLLAMA_MODEL"
      else
        echo "[mappa] Pulling Ollama model $MAPPA_OLLAMA_MODEL in background..."
        nohup ollama pull "$MAPPA_OLLAMA_MODEL" >/tmp/mappa-ollama-pull.log 2>&1 &
      fi
    fi
  fi
fi

# Activate venv if present
if [ -d "../venv" ]; then
  source "../venv/bin/activate"
fi

python -m mappa.main "$@"
