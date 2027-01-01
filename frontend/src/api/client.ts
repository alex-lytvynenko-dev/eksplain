// Typed fetch wrappers for the eksplain backend API (backend/src/eksplain/api/).
//
// VITE_API_BASE_URL is empty/relative in production builds (same-origin when
// the backend serves this build) and defaults to
// http://localhost:8000 in dev (.env.development).
import type {
  AlertStatus,
  Changes,
  CheckMeta,
  ClusterMap,
  ClusterSummaryResponse,
  Finding,
  FindingsListResponse,
  HealthResponse,
  History,
  MuteScope,
  ScanStatusResponse,
  ScanTriggerResponse,
} from './types'

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

const PAGE_SIZE = 1000 // the largest page the API allows

export class ApiError extends Error {
  status: number

  constructor(method: string, path: string, res: Response) {
    super(`${method} ${path} failed: ${res.status} ${res.statusText}`)
    this.status = res.status
  }
}

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`)
  if (!res.ok) throw new ApiError('GET', path, res)
  return (await res.json()) as T
}

async function send(method: 'POST' | 'DELETE', path: string, body?: unknown): Promise<Response> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) throw new ApiError(method, path, res)
  return res
}

// /api/health answers 503 with a normal body while the cluster is unreachable.
export async function getHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE_URL}/api/health`)
  if (!res.ok && res.status !== 503) throw new ApiError('GET', '/api/health', res)
  return (await res.json()) as HealthResponse
}

export const getCluster = () => getJson<ClusterSummaryResponse>('/api/cluster')
export const getMap = () => getJson<ClusterMap>('/api/map')
export const getChecks = () => getJson<CheckMeta[]>('/api/checks')
export const getScanStatus = () => getJson<ScanStatusResponse>('/api/scan/status')

// Every finding, not one page: grouping, sorting and search need them all.
export async function getAllFindings(muted: boolean): Promise<Finding[]> {
  const items: Finding[] = []
  for (;;) {
    const page = await getJson<FindingsListResponse>(
      `/api/findings?muted=${muted}&limit=${PAGE_SIZE}&offset=${items.length}`,
    )
    items.push(...page.items)
    if (page.items.length === 0 || items.length >= page.total) return items
  }
}

export const getFinding = (id: string) =>
  getJson<Finding>(`/api/findings/${encodeURIComponent(id)}`)

export const getLastChanges = () => getJson<Changes>('/api/changes')
export const getChanges = (hours: number) => getJson<Changes>(`/api/changes?hours=${hours}`)
export const getHistory = (hours: number) => getJson<History>(`/api/history?hours=${hours}`)

export const getAlerts = () => getJson<AlertStatus>('/api/alerts')

export async function sendTestAlert(): Promise<AlertStatus> {
  return (await (await send('POST', '/api/alerts/test', {})).json()) as AlertStatus
}

export async function postScan(): Promise<ScanTriggerResponse> {
  return (await (await send('POST', '/api/scan')).json()) as ScanTriggerResponse
}

export async function muteFinding(
  id: string,
  body: { scope: MuteScope; reason?: string; hours?: number },
): Promise<void> {
  await send('POST', `/api/findings/${encodeURIComponent(id)}/mute`, body)
}

export async function deleteMute(id: string): Promise<void> {
  await send('DELETE', `/api/mutes/${encodeURIComponent(id)}`)
}

export const EXPORT_FORMATS = [
  { format: 'html', label: 'Report for reading (HTML)' },
  { format: 'md', label: 'Markdown' },
  { format: 'csv', label: 'Spreadsheet (CSV)' },
  { format: 'json', label: 'JSON' },
] as const

export const exportUrl = (format: string) => `${API_BASE_URL}/api/export?format=${format}`
