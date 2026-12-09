#!/bin/bash
# Run a command and kill it if system free memory (kern.memorystatus_level, percent) drops
# below a floor. Protects an 8 GB Mac from the swap death spiral that crashed it once.
# usage: memguard.sh <floor_percent> <logfile> cmd args...
floor=$1; log=$2; shift 2
"$@" >>"$log" 2>&1 &
pid=$!
min=100
while kill -0 $pid 2>/dev/null; do
  lvl=$(sysctl -n kern.memorystatus_level)
  [ "$lvl" -lt "$min" ] && min=$lvl
  if [ "$lvl" -lt "$floor" ]; then
    echo "[memguard] free memory ${lvl}% < ${floor}%: killing pid $pid" >>"$log"
    kill -TERM $pid; sleep 3; kill -KILL $pid 2>/dev/null
    exit 99
  fi
  sleep 1
done
wait $pid; rc=$?
echo "[memguard] exit $rc (min free ${min}%)" >>"$log"
exit $rc
