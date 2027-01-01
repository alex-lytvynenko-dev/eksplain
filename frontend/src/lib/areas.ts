import type { Category } from '../api/types'

export const AREAS: Record<Category, string> = {
  workload: 'Workloads',
  scheduling: 'Scheduling',
  storage: 'Storage',
  networking: 'Networking',
  node: 'Nodes',
  eks_control_plane: 'EKS versions and node groups',
  eks_networking: 'EKS IP addresses',
  eks_auth: 'EKS access',
  eks_addons: 'EKS add-ons',
}

export const CATEGORIES = Object.keys(AREAS) as Category[]

// A short name for each check, and what it looks for.
const CHECKS: Record<string, [name: string, looksFor: string]> = {
  'pod.crashloop': ['Crash loops', 'Containers that keep crashing and restarting'],
  'pod.oomkilled': ['Out-of-memory kills', 'Containers killed for going over their memory limit'],
  'pod.imagepull': ['Image downloads', 'Images that are missing or may not be downloaded'],
  'pod.probes': ['Liveness probes', 'Containers restarted because they stopped answering'],
  'pod.pending.resources': ['Pods waiting for room', 'Pods that fit on no node: CPU, memory, GPU or pod slots'],
  'pod.pending.scheduling': [
    'Pods blocked by placement rules',
    'Pods whose selectors, affinity or taints rule out every node',
  ],
  'pvc.unbound': ['Volume claims', 'Claims that have waited too long for a volume'],
  'node.notready': ['Node readiness and pressure', 'Nodes that are down or short of disk, memory or process IDs'],
  'svc.noendpoints': ['Services with nothing behind them', 'Services that match no ready pod'],
  'dns.coredns': ['Cluster DNS', 'Whether CoreDNS is there and running'],
  'workload.noresources': ['CPU and memory settings', 'Containers without requests or limits'],
  'deployment.rollout': ['Rollouts', 'Deployments whose new version does not finish rolling out'],
  'job.failed': ['Jobs and CronJobs', 'Jobs that gave up, and CronJobs whose last run failed'],
  'hpa.unhealthy': ['Autoscalers', 'Autoscalers that cannot scale or have reached their limit'],
  'ingress.broken': ['Ingress routes', 'Routes to Services or ports that do not exist, and missing load balancers'],
  'webhook.unavailable': ['Admission webhooks', 'Webhooks that block changes because nothing answers them'],
  'api.deprecated': ['Outdated API versions', 'Resource types that still offer a version marked as outdated'],
  'eks.version': ['Cluster and add-on versions', 'Versions near the end of support, and add-ons too old for the cluster'],
  'eks.cni.ip_exhaustion': ['Free IP addresses', 'Subnets and nodes that are running out of addresses for pods'],
  'eks.auth': ['aws-auth access map', 'Node roles that are missing from the map'],
  'eks.irsa': ['IAM roles for service accounts', 'Service accounts that point to a role that does not exist'],
  'eks.nodegroup': ['Node groups', 'Groups that are not healthy, and nodes that belong to none'],
  'eks.ebs_csi': ['EBS volume driver', 'Volume claims that need the driver when it is not installed'],
  'eks.lb_controller': ['Load balancer setup', 'Services still waiting for a public address'],
}

export const checkName = (id: string, fallback: string) => CHECKS[id]?.[0] ?? fallback
export const checkLooksFor = (id: string): string | undefined => CHECKS[id]?.[1]
