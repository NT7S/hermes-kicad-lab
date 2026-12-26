#!/bin/bash
set -u
BASE="$HOME/ho95-scratch/optimize"
LOG="$BASE/runs/series.log"
echo "$(date '+%F %T %Z') series start" >> "$LOG"
for n in 1 2 3; do
  echo "$(date '+%F %T %Z') begin S3-$n" >> "$LOG"
  "$BASE/driver.sh" S3 "S3-$n" 2700 >> "$LOG" 2>&1
  echo "$(date '+%F %T %Z') end S3-$n rc=$?" >> "$LOG"
done
echo "$(date '+%F %T %Z') S3 series done" >> "$LOG"
for n in 1 2 3; do
  echo "$(date '+%F %T %Z') begin S1-$n" >> "$LOG"
  "$BASE/driver.sh" S1 "S1-$n" 3000 >> "$LOG" 2>&1
  echo "$(date '+%F %T %Z') end S1-$n rc=$?" >> "$LOG"
done
echo "$(date '+%F %T %Z') series done" >> "$LOG"
