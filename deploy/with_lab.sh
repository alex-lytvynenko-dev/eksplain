#!/usr/bin/env bash
# Run one command that touches the live mock lab, with three guards:
#   1. LIVE=1 must be set. The lab host is shared, so nothing reaches it by accident.
#   2. The saved kubeconfig must point at the same host as VM_HOST. Otherwise kubectl
#      and ssh/moto would silently act on two different machines.
#   3. One command at a time, through a lock. Scenarios save the "original" shared state
#      (CoreDNS replicas, aws-auth, node label) before breaking it, so two overlapping
#      runs could save the broken state and later restore that.
#
# The lock is local to this machine and shared by all of its worktrees. Nested calls
# (verify-all -> verify-deploy -> deploy) reuse the lock their parent holds.
#
# Usage: with_lab.sh <host> <label> <command...>
set -euo pipefail

HOST="$1"
LABEL="$2"
shift 2

LOCK_DIR="${EKSPLAIN_LAB_LOCK_DIR:-/tmp/eksplain-lab.lock}"

if [[ -n "${EKSPLAIN_LAB_LOCK_PID:-}" && "$(cat "${LOCK_DIR}/pid" 2>/dev/null || true)" == "${EKSPLAIN_LAB_LOCK_PID}" ]]; then
  exec "$@"
fi

if [[ "${LIVE:-}" != "1" ]]; then
  echo "[lab] '${LABEL}' changes the live lab on '${HOST}', which is shared with other services." >&2
  echo "[lab] Get the owner's OK, then run: make ${LABEL} LIVE=1" >&2
  exit 3
fi

# These two targets write the kubeconfig, so it may not match yet.
if [[ "${LABEL}" != "vm-provision" && "${LABEL}" != "kubeconfig" ]]; then
  KUBECONFIG_FILE="${KUBECONFIG:-$HOME/.kube/eksplain-config}"
  host_ip="$(ssh -G "${HOST}" | awk '/^hostname /{print $2}')"
  kube_ip="$(sed -n 's#^ *server: https://\([^:/]*\).*#\1#p' "${KUBECONFIG_FILE}" 2>/dev/null | head -1 || true)"
  if [[ "${host_ip}" != "${kube_ip}" ]]; then
    echo "[lab] host mismatch: VM_HOST=${HOST} is ${host_ip}, but ${KUBECONFIG_FILE} points at '${kube_ip}'." >&2
    echo "[lab] Pass the right VM_HOST, or run 'make kubeconfig VM_HOST=${HOST} LIVE=1' to switch." >&2
    exit 4
  fi
fi

if ! mkdir "${LOCK_DIR}" 2>/dev/null; then
  holder="$(cat "${LOCK_DIR}/pid" 2>/dev/null || true)"
  # Stale only if the system says that process does not exist. Any other answer, such as
  # "not permitted" inside a sandbox, counts as still running.
  if [[ -z "${holder}" || "$(LC_ALL=C kill -0 "${holder}" 2>&1 || true)" != *"No such process"* ]]; then
    echo "[lab] busy: '$(cat "${LOCK_DIR}/label" 2>/dev/null || echo unknown)' (pid ${holder:-unknown}) holds ${LOCK_DIR}." >&2
    exit 5
  fi
  echo "[lab] removing a stale lock left by pid ${holder}" >&2
  rm -rf "${LOCK_DIR}"
  mkdir "${LOCK_DIR}" || { echo "[lab] busy: another run took the lock first" >&2; exit 5; }
fi
trap 'rm -rf "${LOCK_DIR}"' EXIT
echo "${LABEL}" > "${LOCK_DIR}/label"
echo "$$" > "${LOCK_DIR}/pid"
export EKSPLAIN_LAB_LOCK_PID="$$"

"$@"
