#!/usr/bin/env bash
# Scheduled wrapper around env_status.sh, run by the bb automation "Lab health".
# Silent when healthy or while a lab command holds the lock. On a problem that is still
# there a minute later, it notifies once per outage and exits 1. It never repairs.
#
# Usage: env_watch.sh [host]     Optional: KEEPER_THREAD=<bb thread to open on click>
set -euo pipefail

export PATH="${PATH}:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOST="${1:-pi}"
LOCK_DIR="${EKSPLAIN_LAB_LOCK_DIR:-/tmp/eksplain-lab.lock}"
ALERTED="${EKSPLAIN_WATCH_STATE:-/tmp/eksplain-env-watch.alerted}"

busy() {
  local pid
  pid="$(cat "${LOCK_DIR}/pid" 2>/dev/null || true)"
  [[ -n "${pid}" && "$(LC_ALL=C kill -0 "${pid}" 2>&1 || true)" != *"No such process"* ]]
}
check() { report="$(bash "${ROOT_DIR}/deploy/env_status.sh" "${HOST}" 2>&1)"; }

if busy; then exit 0; fi
if check; then rm -f "${ALERTED}"; exit 0; fi
sleep "${EKSPLAIN_WATCH_RECHECK_S:-60}"
if busy; then exit 0; fi
if check; then rm -f "${ALERTED}"; exit 0; fi

echo "${report}"
echo "eksplain lab on ${HOST} has a problem" >&2
if [[ ! -e "${ALERTED}" ]]; then
  body="$(grep PROBLEM <<<"${report}" | head -1 | sed 's/^.*PROBLEM: //' || true)"
  if "${BB_CLI:-bb}" push-notifications send --title "eksplain lab: problem on ${HOST}" \
    --body "${body:-see the run output}" ${KEEPER_THREAD:+--thread "${KEEPER_THREAD}"} >&2; then
    touch "${ALERTED}"
  fi
fi
exit 1
