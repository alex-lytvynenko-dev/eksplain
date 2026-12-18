#!/usr/bin/env bash
# The CRD (eksplainwidgets.eksplain.io) is cluster-scoped, so deleting the
# eksplain-scenario-api-deprecated namespace alone (the default cleanup behaviour)
# would leave it behind. Deleting the CRD also removes any CR instances of it.
# Idempotent via --ignore-not-found.
set -euo pipefail
kubectl delete crd eksplainwidgets.eksplain.io --ignore-not-found
