// Typed fetch wrappers for the kdiag backend API (backend/src/kdiag/api/routes.py).
//
// VITE_API_BASE_URL is empty/relative in production builds (same-origin once
// Phase 5 serves this build from the backend) and defaults to
// http://localhost:8000 in dev (.env.development).
import type {
  CheckMeta,
  ClusterSummaryResponse,
  Finding,
  FindingsListResponse,
  FindingsQuery,
  HealthResponse,
  ScanStatusResponse,
  ScanTriggerResponse,
} from './types'

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`)
  if (!res.ok) {
    throw new Error(`GET ${path} failed: ${res.status} ${res.statusText}`)
  }
  return (await res.json()) as T
}

async function postJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, { method: 'POST' })
  if (!res.ok && res.status !== 202) {
    throw new Error(`POST ${path} failed: ${res.status} ${res.statusText}`)
  }
  return (await res.json()) as T
}

export function getHealth(): Promise<HealthResponse> {
  return getJson<HealthResponse>('/api/health')
}

export function getCluster(): Promise<ClusterSummaryResponse> {
  return getJson<ClusterSummaryResponse>('/api/cluster')
}

export function getFindings(query: FindingsQuery = {}): Promise<FindingsListResponse> {
  const params = new URLSearchParams()
  if (query.severity) params.set('severity', query.severity)
  if (query.category) params.set('category', query.category)
  if (query.namespace) params.set('namespace', query.namespace)
  if (query.check_id) params.set('check_id', query.check_id)
  params.set('limit', String(query.limit ?? 100))
  params.set('offset', String(query.offset ?? 0))
  return getJson<FindingsListResponse>(`/api/findings?${params.toString()}`)
}

export function getFinding(id: string): Promise<Finding> {
  return getJson<Finding>(`/api/findings/${encodeURIComponent(id)}`)
}

export function postScan(): Promise<ScanTriggerResponse> {
  return postJson<ScanTriggerResponse>('/api/scan')
}

export function getScanStatus(): Promise<ScanStatusResponse> {
  return getJson<ScanStatusResponse>('/api/scan/status')
}

export function getChecks(): Promise<CheckMeta[]> {
  return getJson<CheckMeta[]>('/api/checks')
}
