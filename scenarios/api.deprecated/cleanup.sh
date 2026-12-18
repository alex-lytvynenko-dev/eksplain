#!/usr/bin/env bash
# The CRD (kdiagwidgets.kdiag.io) is cluster-scoped, so deleting the
# kdiag-scenario-api-deprecated namespace alone (the default cleanup behaviour)
# would leave it behind. Deleting the CRD also removes any CR instances of it.
# Idempotent via --ignore-not-found.
set -euo pipefail
kubectl delete crd kdiagwidgets.kdiag.io --ignore-not-found
