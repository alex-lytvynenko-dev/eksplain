#!/usr/bin/env bash
# Restore kube-system/coredns to its original replica count (captured by apply.sh),
# defaulting to 1 if the capture file is missing, and wait/poll for it to become
# Available again before exiting, so this scenario never leaves the shared cluster's
# DNS broken for whatever runs after it.
set -euo pipefail

REPLICAS_FILE="/tmp/eksplain-coredns-original-replicas"

original_replicas=1
if [[ -f "${REPLICAS_FILE}" ]]; then
  original_replicas="$(cat "${REPLICAS_FILE}")"
  if [[ -z "${original_replicas}" || "${original_replicas}" == "0" ]]; then
    original_replicas=1
  fi
fi

echo "[dns.coredns] restoring kube-system/coredns to ${original_replicas} replica(s)"
kubectl -n kube-system scale deployment coredns --replicas="${original_replicas}"

echo "[dns.coredns] waiting for coredns to become Available again"
kubectl -n kube-system wait deployment/coredns --for=condition=Available --timeout=180s

rm -f "${REPLICAS_FILE}"
echo "[dns.coredns] coredns restored and Available"
