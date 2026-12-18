#!/usr/bin/env bash
# Applies the example EksplainWidget CR instance using the CRD's deprecated v1alpha1
# version. Split out of manifest.yaml because a CRD and a CR of its own kind applied
# in the same `kubectl apply -f` call aren't guaranteed to be ready together — the
# CRD must be Established before the API server will accept instances of it
# (verified live against the VM: applying both together failed with "no matches for
# kind"). `deploy/scenarios_apply.sh` always applies every manifest.yaml before
# running any apply.sh, so by the time this runs the CRD from this scenario's
# manifest.yaml already exists — we just wait for it to finish establishing.
set -euo pipefail

echo "[api.deprecated] waiting for CRD eksplainwidgets.eksplain.io to be Established"
kubectl wait --for=condition=Established crd/eksplainwidgets.eksplain.io --timeout=60s

echo "[api.deprecated] creating example EksplainWidget CR instance (deprecated v1alpha1)"
cat <<'EOF' | kubectl apply -f -
apiVersion: eksplain.io/v1alpha1
kind: EksplainWidget
metadata:
  name: demo-widget
  namespace: eksplain-scenario-api-deprecated
spec:
  note: "created via the deprecated v1alpha1 version"
EOF
