#!/bin/bash
# Harbor runs this in a fresh container after the agent has finished. The agent's /app
# arrives as an artifact; the hidden tests never enter the agent's container.
set -u
chmod 700 /tests 2>/dev/null || true
mkdir -p /logs/verifier
rm -f /logs/verifier/reward.txt /logs/verifier/reward.json
exec /usr/local/bin/python3 -I -B /tests/grade.py
