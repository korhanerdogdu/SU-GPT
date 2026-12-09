#!/bin/bash
# Serialize heavy jobs on this 8 GB Mac: one at a time, others wait for the lock.
# usage: heavy.sh <cmd...>
lock=/tmp/advisu-heavy.lock
until mkdir "$lock" 2>/dev/null; do
  holder=$(cat "$lock/pid" 2>/dev/null)
  if [ -n "$holder" ] && ! kill -0 "$holder" 2>/dev/null; then rm -rf "$lock"; continue; fi
  sleep 2
done
echo $$ > "$lock/pid"
trap 'rm -rf "$lock"' EXIT INT TERM
"$@"
