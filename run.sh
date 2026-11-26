#!/bin/sh
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-lock.txt
# app.config loads .env without evaluating shell expressions.
python launch.py
