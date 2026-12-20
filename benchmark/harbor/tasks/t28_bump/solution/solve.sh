#!/bin/bash
# The oracle's solution. SOLUTION=reference (the default) copies the reference solution
# into /app and should score 1. SOLUTION=partial copies a plausible first attempt that
# passes the visible tests and fails hidden ones; SOLUTION=starter leaves the starter
# code as it is. Both should score 0.
set -euo pipefail
choice="${SOLUTION:-reference}"
case "$choice" in
  reference|partial)
    if [ ! -d "/solution/$choice" ]; then
      echo "This task has no $choice solution." >&2
      exit 1
    fi
    cp -R "/solution/$choice/." /app/
    ;;
  starter) ;;
  *)
    echo "Unknown SOLUTION: $choice" >&2
    exit 1
    ;;
esac
