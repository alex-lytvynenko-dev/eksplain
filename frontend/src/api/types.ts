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
}

export interface HealthResponse {
  status: string
  version: string
  last_scan_at: string | null
  k8s_reachable: boolean
  aws_reachable: boolean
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
}

export interface FindingsListResponse {
  items: Finding[]
  total: number
}

export interface FindingsQuery {
  severity?: Severity
  category?: Category
  namespace?: string
  check_id?: string
  limit?: number
  offset?: number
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

export interface CheckMeta {
  id: string
  title: string
  category: Category
  description: string
}
