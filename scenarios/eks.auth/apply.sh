#!/usr/bin/env bash
# Scenario for check eks.auth: empty out the real kube-system/aws-auth ConfigMap's
# mapRoles so the ACTIVE nodegroups' IAM role (eksplain-demo-nodegroup-role) is no
# longer mapped -- eks.auth's "missing node role mapping" path. Like dns.coredns,
# this mutates shared cluster-wide state rather than an isolated namespace;
# cleanup.sh restores it.
#
# Captures the current mapRoles value to a file (not embedded in a shell string),
# so restoring it on cleanup never needs any JSON/YAML escaping.
set -euo pipefail

CAPTURE_FILE="/tmp/eksplain-aws-auth-maproles-original"

kubectl -n kube-system get configmap aws-auth -o jsonpath='{.data.mapRoles}' > "${CAPTURE_FILE}"
echo "[eks.auth] captured original aws-auth mapRoles -> ${CAPTURE_FILE}"

echo "[eks.auth] patching aws-auth mapRoles to an empty list (simulating a missing node role mapping)"
kubectl -n kube-system patch configmap aws-auth --type merge -p '{"data":{"mapRoles":"[]"}}'
