#!/usr/bin/env bash
# Restore the node's eks.amazonaws.com/nodegroup label to the value captured by
# apply.sh (defaulting to the known baseline "ng-standard-1" if the capture file is
# missing). The node name is discovered dynamically either way, never hardcoded.
set -euo pipefail

CAPTURE_FILE="/tmp/eksplain-nodegroup-label-original"

node_name="$(kubectl get nodes -o jsonpath='{.items[0].metadata.name}')"
original_label="ng-standard-1"

if [[ -s "${CAPTURE_FILE}" ]]; then
  captured_node="$(sed -n '1p' "${CAPTURE_FILE}")"
  captured_label="$(sed -n '2p' "${CAPTURE_FILE}")"
  if [[ -n "${captured_label}" ]]; then
    original_label="${captured_label}"
  fi
  if [[ -n "${captured_node}" ]]; then
    node_name="${captured_node}"
  fi
fi

echo "[eks.nodegroup] restoring node ${node_name} eks.amazonaws.com/nodegroup=${original_label}"
kubectl label node "${node_name}" "eks.amazonaws.com/nodegroup=${original_label}" --overwrite

rm -f "${CAPTURE_FILE}"
echo "[eks.nodegroup] nodegroup label restored"
