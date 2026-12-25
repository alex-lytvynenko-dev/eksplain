#!/usr/bin/env bash
# Apply or clean up scenarios/<check_id>/ against the cluster pointed to by
# $KUBECONFIG (set by the Makefile caller).
#
# Two scenario shapes:
#   1. manifest.yaml (+ optional moto_fragment.py) — the default shape.
#      Each manifest includes its own Namespace object as the first document (named
#      eksplain-scenario-<check-id-with-dashes>) so `kubectl apply -f` alone is
#      sufficient on apply, and the generic eksplain-scenario-* namespace-prefix delete
#      alone is sufficient on clean.
#   2. apply.sh (+ optional cleanup.sh) — for scenarios that mutate shared,
#      cluster-wide state instead of (or in addition to) creating a namespace (e.g.
#      dns.coredns scales the real kube-system/coredns Deployment; pvc.unbound and
#      api.deprecated create cluster-scoped objects — a StorageClass and a CRD —
#      that a namespace delete alone would not clean up). If a scenario directory
#      has an apply.sh, it is run for `apply` (instead of/in addition to any
#      manifest.yaml in the same directory — a scenario may have both). If it has a
#      cleanup.sh, that is run on `clean`, in addition to the default
#      eksplain-scenario-* namespace-prefix delete (never instead of it) — namespace
#      cleanup is cheap/idempotent to always run, and cleanup.sh only needs to
#      handle whatever the namespace delete would miss.
#
# Usage:
#   scenarios_apply.sh apply   # kubectl apply every scenarios/*/manifest.yaml,
#                               # run every scenarios/*/apply.sh,
#                               # + run every scenarios/*/moto_fragment.py if present
#   scenarios_apply.sh clean   # delete every eksplain-scenario-* namespace (idempotent)
#                               # + run every scenarios/*/cleanup.sh if present
#
# An optional second argument limits either mode to one scenario id. `apply` refuses to
# start unless the cluster is at its clean baseline (deploy/lab_baseline.sh).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCENARIOS_DIR="${ROOT_DIR}/scenarios"
MODE="${1:-}"
ONLY="${2:-}"

if [[ "${MODE}" != "apply" && "${MODE}" != "clean" ]]; then
  echo "usage: $0 {apply|clean} [scenario-id]" >&2
  exit 2
fi

if [[ ! -d "${SCENARIOS_DIR}" ]]; then
  echo "[scenarios] no scenarios/ directory found at ${SCENARIOS_DIR}" >&2
  exit 1
fi

if [[ -n "${ONLY}" && ! -d "${SCENARIOS_DIR}/${ONLY}" ]]; then
  echo "[scenarios] unknown scenario '${ONLY}'" >&2
  exit 2
fi
SELECT="*"
# "[p]od.oomkilled" matches only pod.oomkilled, but is still a glob, so nullglob drops
# the script or manifest types that this scenario does not have.
[[ -z "${ONLY}" ]] || SELECT="[${ONLY:0:1}]${ONLY:1}"
# pod.oomkilled -> eksplain-scenario-pod-oomkilled
NS_PATTERN="eksplain-scenario-.*"
[[ -z "${ONLY}" ]] || NS_PATTERN="eksplain-scenario-$(tr '._' '--' <<<"${ONLY}")"

if [[ "${MODE}" == "clean" ]]; then
  # cleanup.sh scripts run FIRST, before the (potentially slow — see below)
  # namespace sweep. dns.coredns's cleanup.sh restores shared, cluster-wide DNS;
  # it must not sit blocked behind a multi-minute sequential namespace deletion
  # queue (observed live: 11 eksplain-scenario-* namespaces with --wait=true deletes
  # processed one at a time took several minutes, which would otherwise leave
  # cluster DNS down for that whole time for no reason — nothing about restoring
  # coredns depends on any scenario namespace being gone first).
  shopt -s nullglob
  cleanup_scripts=("${SCENARIOS_DIR}"/${SELECT}/cleanup.sh)
  shopt -u nullglob
  for cleanup_script in ${cleanup_scripts[@]+"${cleanup_scripts[@]}"}; do
    scenario_dir="$(dirname "${cleanup_script}")"
    scenario_id="$(basename "${scenario_dir}")"
    echo "[scenarios] running cleanup.sh for ${scenario_id}"
    bash "${cleanup_script}"
  done

  echo "[scenarios] deleting ${NS_PATTERN} namespaces (idempotent)"
  # Avoid `mapfile`/`readarray` (bash 4+) — the Mac ships bash 3.2 by default.
  ns_list="$(kubectl get namespaces -o name 2>/dev/null \
    | sed -n "s#^namespace/\(${NS_PATTERN}\)\$#\1#p" || true)"
  if [[ -z "${ns_list}" ]]; then
    echo "[scenarios] no eksplain-scenario-* namespaces found, nothing to do"
  else
    # Issue every delete in parallel (backgrounded) rather than sequentially
    # waiting on each one in turn — a single slow namespace (e.g. one with a
    # local-path PVC, whose PV cleanup needs a helper pod) would otherwise block
    # every namespace after it in the list for no reason.
    pids=""
    while IFS= read -r ns; do
      [[ -z "${ns}" ]] && continue
      echo "[scenarios] deleting namespace ${ns} (backgrounded)"
      kubectl delete namespace "${ns}" --ignore-not-found --wait=true &
      pids="${pids} $!"
    done <<< "${ns_list}"
    wait ${pids}
  fi

  echo "[scenarios] clean done"
  exit 0
fi

# MODE == apply
if ! bash "${ROOT_DIR}/deploy/lab_baseline.sh"; then
  echo "[scenarios] refusing to apply on top of a changed cluster; run 'make scenarios-clean LIVE=1' first" >&2
  exit 1
fi
shopt -s nullglob
manifests=("${SCENARIOS_DIR}"/${SELECT}/manifest.yaml)
apply_scripts=("${SCENARIOS_DIR}"/${SELECT}/apply.sh)
shopt -u nullglob

if [[ "${#manifests[@]}" -eq 0 && "${#apply_scripts[@]}" -eq 0 ]]; then
  if [[ -n "${ONLY}" ]]; then
    echo "[scenarios] ${ONLY} is part of the permanent mock data, nothing to apply"
    exit 0
  fi
  echo "[scenarios] no scenarios/*/manifest.yaml or scenarios/*/apply.sh found, nothing to apply" >&2
  exit 1
fi

for manifest in ${manifests[@]+"${manifests[@]}"}; do
  scenario_dir="$(dirname "${manifest}")"
  scenario_id="$(basename "${scenario_dir}")"
  echo "[scenarios] applying ${scenario_id}"
  kubectl apply -f "${manifest}"

  fragment="${scenario_dir}/moto_fragment.py"
  if [[ -f "${fragment}" ]]; then
    echo "[scenarios] running moto fragment for ${scenario_id}"
    uv run --python 3.12 --with boto3 python3 "${fragment}"
  fi
done

for apply_script in ${apply_scripts[@]+"${apply_scripts[@]}"}; do
  scenario_dir="$(dirname "${apply_script}")"
  scenario_id="$(basename "${scenario_dir}")"
  echo "[scenarios] running apply.sh for ${scenario_id}"
  bash "${apply_script}"
done

echo "[scenarios] apply done (${#manifests[@]} manifest(s), ${#apply_scripts[@]} apply.sh scenario(s))"
