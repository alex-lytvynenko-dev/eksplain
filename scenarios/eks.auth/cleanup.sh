#!/usr/bin/env bash
# Restore aws-auth's mapRoles to the value captured by apply.sh. Rebuilds the full
# ConfigMap via `kubectl create ... --from-file --dry-run=client -o yaml | kubectl
# apply -f -` (not a `kubectl patch` merge-patch JSON string), so the restored
# multi-line mapRoles content never needs JSON/YAML escaping -- the file's bytes go
# straight into the ConfigMap's data value. Falls back to the known-good baseline
# content (deploy/eks_mock_objects.yaml) if the capture file is missing (e.g.
# cleanup run without apply having run first).
set -euo pipefail

CAPTURE_FILE="/tmp/eksplain-aws-auth-maproles-original"

if [[ ! -s "${CAPTURE_FILE}" ]]; then
  echo "[eks.auth] no capture file found, writing known-good baseline mapRoles"
  cat > "${CAPTURE_FILE}" <<'ROLES_EOF'
- rolearn: arn:aws:iam::123456789012:role/eksplain-demo-nodegroup-role
  username: system:node:{{EC2PrivateDNSName}}
  groups:
    - system:bootstrappers
    - system:nodes
ROLES_EOF
fi

echo "[eks.auth] restoring aws-auth mapRoles from ${CAPTURE_FILE}"
kubectl -n kube-system create configmap aws-auth \
  --from-file="mapRoles=${CAPTURE_FILE}" \
  --from-literal="mapUsers=[]" \
  --dry-run=client -o yaml | kubectl apply -f -

rm -f "${CAPTURE_FILE}"
echo "[eks.auth] aws-auth mapRoles restored"
