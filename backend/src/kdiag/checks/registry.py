"""Explicit list of registered checks. Not auto-discovered (per Phase 2 spec: an
explicit list is simpler and this registry is extended by hand in Phase 3)."""

from __future__ import annotations

from kdiag.checks.api_deprecated import check as api_deprecated_check
from kdiag.checks.base import Check
from kdiag.checks.dns_coredns import check as dns_coredns_check
from kdiag.checks.eks_auth import check as eks_auth_check
from kdiag.checks.eks_cni_ip_exhaustion import check as eks_cni_ip_exhaustion_check
from kdiag.checks.eks_ebs_csi import check as eks_ebs_csi_check
from kdiag.checks.eks_irsa import check as eks_irsa_check
from kdiag.checks.eks_lb_controller import check as eks_lb_controller_check
from kdiag.checks.eks_nodegroup import check as eks_nodegroup_check
from kdiag.checks.eks_version import check as eks_version_check
from kdiag.checks.node_notready import check as node_notready_check
from kdiag.checks.pod_crashloop import check as pod_crashloop_check
from kdiag.checks.pod_imagepull import check as pod_imagepull_check
from kdiag.checks.pod_oomkilled import check as pod_oomkilled_check
from kdiag.checks.pod_pending_resources import check as pod_pending_resources_check
from kdiag.checks.pod_pending_scheduling import check as pod_pending_scheduling_check
from kdiag.checks.pod_probes import check as pod_probes_check
from kdiag.checks.pvc_unbound import check as pvc_unbound_check
from kdiag.checks.svc_noendpoints import check as svc_noendpoints_check
from kdiag.checks.workload_noresources import check as workload_noresources_check

CHECKS: list[Check] = [
    pod_crashloop_check,
    pod_oomkilled_check,
    pod_pending_resources_check,
    pod_imagepull_check,
    pod_pending_scheduling_check,
    pvc_unbound_check,
    pod_probes_check,
    node_notready_check,
    svc_noendpoints_check,
    dns_coredns_check,
    workload_noresources_check,
    api_deprecated_check,
    eks_version_check,
    eks_cni_ip_exhaustion_check,
    eks_auth_check,
    eks_irsa_check,
    eks_nodegroup_check,
    eks_ebs_csi_check,
    eks_lb_controller_check,
]
