#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p logs
# Tee both streams to a timestamped log file so commit errors are recoverable.
# Latest run is always reachable at logs/uvicorn.log (symlink).
ts=$(date +%Y%m%d-%H%M%S)
logfile="logs/uvicorn-${ts}.log"
ln -sf "uvicorn-${ts}.log" logs/uvicorn.log
exec uvicorn app.main:app --reload --port "${BACKEND_PORT:-8000}" 2>&1 | tee "${logfile}"
