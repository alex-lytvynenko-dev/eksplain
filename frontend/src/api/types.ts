// Types mirroring backend/src/eksplain/models.py and api/routes.py response shapes.
// Keep in sync by hand (no OpenAPI codegen wired up for this phase) — the backend
// enables OpenAPI docs at /docs if a generator is added later.

export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'info'

// Most severe first — mirrors eksplain.models.SEVERITY_ORDER.
export const SEVERITY_ORDER: Severity[] = ['critical', 'high', 'medium', 'low', 'info']

export type Category =
  | 'workload'
  | 'scheduling'
  | 'storage'
  | 'networking'
  | 'node'
  | 'eks_control_plane'
  | 'eks_networking'
  | 'eks_auth'
  | 'eks_addons'

export interface ResourceRef {
  kind: string
  namespace: string | null
  name: string
  uid: string | null
}

export interface Finding {
  id: string
  check_id: string
  title: string
  severity: Severity
  category: Category
  resource: ResourceRef
  evidence: Record<string, unknown>
  probable_cause: string
  remediation: string
  docs_link: string
  timestamp: string
  problem: string | null
  first_seen: string
  resolved_at: string | null
  mute: Mute | null
}

export type MuteScope = 'finding' | 'namespace' | 'check'

export interface Mute {
  id: string
  scope: MuteScope
  reason: string | null
  created_at: string
  expires_at: string | null
}

export interface HealthResponse {
  status: string
  version: string
  last_scan_at: string | null
  k8s_reachable: boolean
  aws_reachable: boolean
  history_persistent: boolean
}

export interface ClusterSummaryResponse {
  node_count: number
  pod_count: number
  k8s_version: string | null
  eks_cluster_name: string | null
  eks_cluster_version: string | null
  health_score: number | null
  cluster_readable: boolean | null
  cluster_error: string | null
  last_scan_at: string | null
  muted_count: number
}

export interface FindingsListResponse {
  items: Finding[]
  total: number
}

export interface ScanTriggerResponse {
  scan_id: string
  started_at: string
}

export type ScanState = 'idle' | 'running'

export interface ScanStatusResponse {
  state: ScanState
  scan_id: string | null
  started_at: string | null
  finished_at: string | null
  duration_s: number | null
  findings_count: number
  error: string | null
}

export type CheckResult = 'passed' | 'problems' | 'skipped' | 'partial' | 'failed' | 'not_run'
export type CheckReason = 'cluster_unreadable' | 'aws_unreachable' | 'aws_off' | 'error' | 'no_permission'

export interface CheckMeta {
  id: string
  title: string
  category: Category
  description: string
  result: CheckResult
  reason: CheckReason | null
  findings_count: number
}

export interface MapPod {
  name: string
  namespace: string
  workload: string
  workload_kind: string
  phase: string
}

export interface MapNode {
  name: string
  ready: boolean
  pressures: string[]
  pods: MapPod[]
}

export interface ClusterMap {
  nodes: MapNode[]
  waiting: MapPod[]
}

export interface Changes {
  since: string | null
  until: string | null
  new: Finding[]
  resolved: Finding[]
}

export interface HistoryPoint {
  at: string
  health_score: number | null
  critical: number
  high: number
  medium: number
  low: number
  info: number
  new: number
  resolved: number
  /** Some checks could not run, so the score may be too high. */
  aws_skipped?: boolean
  failed_checks?: number
}

export interface AlertStatus {
  configured: boolean
  min_severity: Severity
  delay_seconds: number
  last_sent_at: string | null
  last_error: string | null
}

export interface History {
  points: HistoryPoint[]
}
