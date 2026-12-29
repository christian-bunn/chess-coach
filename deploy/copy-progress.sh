#!/usr/bin/env bash
# Bring a copy of the progress kept on the server back to this computer, as one file. Run it on your own computer:
#
#     ./deploy/copy-progress.sh ubuntu@203.0.113.7  [the folder the code is in on the server; chess-coach by default]
#
# A free server can be taken back by its owner (deploy/README.md), so do this now and then. To put a copy back on a
# new server, see "Putting progress back" in deploy/README.md.
# If the server takes a key file, say which first:  COACH_KEY=~/.ssh/my-key ./deploy/copy-progress.sh ...
set -euo pipefail
[ $# -ge 1 ] || { echo "Say which server: ./deploy/copy-progress.sh ubuntu@<its address>"; exit 1; }
server="$1"
folder="${2:-chess-coach}"
file="coach-progress-$(date +%Y-%m-%d).tar.gz"
ssh ${COACH_KEY:+-i "$COACH_KEY"} "$server" "cd '$folder/deploy' && sudo docker compose exec -T coach tar -C /data -czf - ." >"$file"
# An empty file means nothing came back, which is worse than no file.
[ -s "$file" ] || { rm -f "$file"; echo "Nothing came back from $server."; exit 1; }
echo "Kept as $file ($(du -h "$file" | cut -f1))."
