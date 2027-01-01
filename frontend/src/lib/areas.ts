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

const CHECK_NAMES: Record<string, string> = {
  'pod.crashloop': 'Crash loops',
  'pod.oomkilled': 'Out-of-memory kills',
  'pod.imagepull': 'Image downloads',
  'pod.probes': 'Liveness probes',
  'pod.pending.resources': 'Pods waiting for CPU or memory',
  'pod.pending.scheduling': 'Pods blocked by placement rules',
  'pvc.unbound': 'Volume claims',
  'node.notready': 'Node readiness and pressure',
  'svc.noendpoints': 'Services with nothing behind them',
  'dns.coredns': 'Cluster DNS',
  'workload.noresources': 'CPU and memory settings',
  'api.deprecated': 'Outdated API versions',
  'eks.version': 'Cluster and add-on versions',
  'eks.cni.ip_exhaustion': 'Free IP addresses',
  'eks.auth': 'aws-auth access map',
  'eks.irsa': 'IAM roles for service accounts',
  'eks.nodegroup': 'Node groups',
  'eks.ebs_csi': 'EBS volume driver',
  'eks.lb_controller': 'Load balancer setup',
}

export const checkName = (id: string, fallback: string) => CHECK_NAMES[id] ?? fallback
