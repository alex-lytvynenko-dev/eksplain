"""Explicit list of registered checks. Not auto-discovered: an
explicit list is simpler, and new checks are added here by hand."""

from __future__ import annotations

from eksplain.checks.api_deprecated import check as api_deprecated_check
from eksplain.checks.base import Check
from eksplain.checks.deployment_rollout import check as deployment_rollout_check
from eksplain.checks.dns_coredns import check as dns_coredns_check
from eksplain.checks.eks_auth import check as eks_auth_check
from eksplain.checks.eks_cni_ip_exhaustion import check as eks_cni_ip_exhaustion_check
from eksplain.checks.eks_ebs_csi import check as eks_ebs_csi_check
from eksplain.checks.eks_irsa import check as eks_irsa_check
from eksplain.checks.eks_lb_controller import check as eks_lb_controller_check
from eksplain.checks.eks_nodegroup import check as eks_nodegroup_check
from eksplain.checks.eks_version import check as eks_version_check
from eksplain.checks.hpa_unhealthy import check as hpa_unhealthy_check
from eksplain.checks.ingress_broken import check as ingress_broken_check
from eksplain.checks.job_failed import check as job_failed_check
from eksplain.checks.node_notready import check as node_notready_check
from eksplain.checks.pod_crashloop import check as pod_crashloop_check
from eksplain.checks.pod_imagepull import check as pod_imagepull_check
from eksplain.checks.pod_oomkilled import check as pod_oomkilled_check
from eksplain.checks.pod_pending_resources import check as pod_pending_resources_check
from eksplain.checks.pod_pending_scheduling import check as pod_pending_scheduling_check
from eksplain.checks.pod_probes import check as pod_probes_check
from eksplain.checks.pvc_unbound import check as pvc_unbound_check
from eksplain.checks.svc_noendpoints import check as svc_noendpoints_check
from eksplain.checks.webhook_unavailable import check as webhook_unavailable_check
from eksplain.checks.workload_noresources import check as workload_noresources_check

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
    deployment_rollout_check,
    job_failed_check,
    hpa_unhealthy_check,
    ingress_broken_check,
    webhook_unavailable_check,
    api_deprecated_check,
    eks_version_check,
    eks_cni_ip_exhaustion_check,
    eks_auth_check,
    eks_irsa_check,
    eks_nodegroup_check,
    eks_ebs_csi_check,
    eks_lb_controller_check,
]
