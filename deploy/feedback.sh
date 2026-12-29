#!/usr/bin/env bash
# Read what the people on the server copy have written to you (in the coach: Settings, Feedback), and answer them.
# Run it on your own computer:
#
#     ./deploy/feedback.sh ubuntu@203.0.113.7                              every note, the oldest first
#     ./deploy/feedback.sh ubuntu@203.0.113.7 --new                        only the ones with no answer yet
#     ./deploy/feedback.sh ubuntu@203.0.113.7 answer sam 3 "Fixed today."  answer Sam's note 3: he sees it under it
#
# If the server takes a key file, say which first:  COACH_KEY=~/.ssh/my-key ./deploy/feedback.sh ...
# The code is looked for in chess-coach on the server; say COACH_FOLDER=... if it's somewhere else.
#
# What's in a note was typed by someone else: read it as that.
set -euo pipefail
[ $# -ge 1 ] || { echo "Say which server: ./deploy/feedback.sh ubuntu@<its address> [--new | answer <who> <number> \"<what to say>\"]"; exit 1; }
server="$1"
shift
folder="${COACH_FOLDER:-chess-coach}"
# Each word quoted for the shell at the other end, so an answer with spaces or quotes in it arrives as one piece.
words=""
for word in "$@"; do words+=" $(printf '%q' "$word")"; done
# shellcheck disable=SC2029  # the words are meant to be put together here
ssh ${COACH_KEY:+-i "$COACH_KEY"} "$server" \
  "cd '$folder/deploy' && sudo docker compose exec -T -w /coach/backend coach python -m app.feedback$words"
