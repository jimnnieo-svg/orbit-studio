#!/bin/sh
# Schedule only after operator approval. Uses separate private backup bucket.
set -eu
stamp=$(date -u +%Y%m%dT%H%M%SZ)
python -m app.operations backup --output "/tmp/orbit-backup-${stamp}.zip" --upload
# Provider retention policy, monitoring and recovery drills are configured separately.
