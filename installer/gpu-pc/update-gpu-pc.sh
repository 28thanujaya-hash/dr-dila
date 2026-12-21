#!/usr/bin/env bash
# DILAS GPU computer: update to the newest code. Installed as /opt/drdila/update.sh (root only).
# The service user may run it with sudo (and nothing else), so the laptop's Update can start it.
# It refuses while a run is going, so no run is ever interrupted.
set -euo pipefail
PREFIX=/opt/drdila
BRANCH=$(cat $PREFIX/BRANCH 2>/dev/null || echo main)
JOBS=/home/drdila/drdila-jobs
for s in "$JOBS"/*/status.json; do
  [ -f "$s" ] || continue
  if grep -qE '"state": *"(running|modelfinder|queued)"' "$s"; then
    echo "A run is going on the GPU computer. Update after it finishes."
    exit 3
  fi
done
cd $PREFIX/src
OLD=$(git rev-parse HEAD)
git fetch -q origin "$BRANCH"
NEW=$(git rev-parse "origin/$BRANCH")
if [ "$OLD" = "$NEW" ]; then
  echo "The GPU computer already has the newest DILAS."
  exit 0
fi
MB_CHANGED=$(git diff --name-only "$OLD" "$NEW" -- third_party/mrbayes | head -1 || true)
git checkout -q -B "$BRANCH" "$NEW"
$PREFIX/venv/bin/pip install -q "$PREFIX/src"
if [ -n "$MB_CHANGED" ]; then
  (cd third_party/mrbayes && ./configure --with-beagle=/usr/local --without-mpi >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
fi
install -m 644 deploy/drdila-server.service /etc/systemd/system/drdila-server.service
install -m 755 installer/gpu-pc/update-gpu-pc.sh $PREFIX/update.sh
git rev-parse HEAD > $PREFIX/VERSION
systemctl daemon-reload
systemctl restart drdila-server.service
echo "The GPU computer is updated to the newest DILAS."
