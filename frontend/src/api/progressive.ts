/** 渐进统计轮次 API 客户端：场景控制、分批读取、封存、签收核销、版本导出。 */
import { request } from './client'
import type { EntryRow } from '@/data/types'

export type StatusDist = {
  total: number
  by_status: Record<string, number>
  by_bucket: Record<string, number>
}

export type BatchRecord = {
  index: number
  requested_at: string
  fetched_at: string
  elapsed_ms: number
  serve_ms: number
  hold_ms: number
  held: boolean
  released_by: string | null
  item_count: number
  ids: number[]
}

export type RosterItem = {
  id: number
  登记编号: string
  合同名称: string
  签署方: string
  status: string
  review_bucket: string
}

export type VersionPublic = {
  version_id: string
  key: string
  kind: 'original' | 'correction' | 'rebased' | string
  rev: number
  created_at: string
  member_ids: number[]
  distribution: StatusDist
  hash: string
  signed_by: string | null
  signed_at: string | null
  sign_kind: string | null
  correction_id?: string
  parent?: string
  baseline?: boolean
  rebased_from?: string
}

export type SignRecord = {
  seq: number
  signer: string
  grant_id: string
  authority: string
  version: string
  version_id: string
  kind: 'closure' | 'correction' | string
  at: string
  note: string
}

export type EvidenceRecord = {
  evidence_id: string
  witness: string
  batch_index: number
  batch_label: string
  ids: number[]
  batch_hash: string
  read_at: string
  recorded_at: string
  note: string
}

export type CorrectionRecord = {
  correction_id: string
  contract_id: number
  code?: string
  operator: string
  from_status: string
  to_status: string
  at: string
  note: string
  rev?: number
}

export type DriftItem = {
  id: number
  kind: string
  snapshot_status?: string
  live_status?: string | null
  code?: string
}

export type Grant = {
  signer: string
  grant_id: string
  authority: string
  allowed_versions: string[]
  allowed_kinds: string[]
  historical?: boolean
  can_submit_correction?: boolean
  max_corrections?: number
  note: string
}

export type RoundState = {
  round_id: string
  module: string
  filters: Record<string, string>
  status_filter: string | null
  status: 'collecting' | 'sealed' | 'closed' | string
  created_at: string
  base_rev: number
  live_rev: number
  size: number
  total: number
  batch_count: number
  batches: Record<string, BatchRecord>
  fetched_indices: number[]
  collected_count: number
  unique_count: number
  complete: boolean
  snapshot_hash: string
  snapshot_distribution: StatusDist
  drift: DriftItem[]
  corrections: CorrectionRecord[]
  versions: Record<string, VersionPublic>
  signs: SignRecord[]
  evidence: EvidenceRecord[]
  closed_version: string | null
  closing_signer: string | null
  grants: Grant[]
}

export type BatchPayload = {
  round_id: string
  version_id: string
  pinned: boolean
  base_rev: number
  batch_index: number
  batch_count: number
  size: number
  total: number
  items: EntryRow[]
  member_ids: number[]
  batch_distribution: StatusDist
  batch_statuses: Record<string, number>
  fetched_at: string
  server_serve_ms: number
  gate_hold: { held: boolean; wait_ms: number; released_by?: string | null }
}

export type ScenarioManifest = {
  prepared_at: string
  module: string
  count: number
  anchor_id: number
  anchor_code: string
  baseline_distribution: StatusDist
  grants: Record<string, Grant>
  batch_size_default: number
  batch_count: number
  gate: { gates: Array<Record<string, unknown>> }
}

export type ScenarioStatus = {
  prepared: boolean
  manifest: ScenarioManifest | null
  contract_rev: number
  gates: { gates: Array<Record<string, unknown>> }
  rounds: Array<{
    round_id: string
    status: string
    created_at: string
    total: number
    size: number
    batch_count: number
    batches_fetched: number
    closed_version: string | null
    closing_signer: string | null
    corrections: string[]
  }>
  grants: Grant[]
}

async function parseJson<T>(response: Response): Promise<T> {
  const text = await response.text()
  let body: unknown
  try {
    body = text ? JSON.parse(text) : {}
  } catch {
    throw new Error(`接口返回无法解析（${response.status}）`)
  }
  if (!response.ok) {
    const detail = (body as { detail?: unknown })?.detail
    const message =
      typeof detail === 'string'
        ? detail
        : detail
          ? JSON.stringify(detail)
          : `接口返回 ${response.status}`
    throw new Error(message)
  }
  return body as T
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return parseJson<T>(response)
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  return parseJson<T>(response)
}

export function prepareScenario(count = 401, anchorId = 201): Promise<{ ok: boolean; manifest: ScenarioManifest }> {
  return postJson('/api/progressive/scenario/prepare', { count, anchor_id: anchorId })
}

export function scenarioStatus(): Promise<ScenarioStatus> {
  return getJson('/api/progressive/scenario/status')
}

export function armStall(target: 'progressive' | 'legacy' | 'both' = 'progressive') {
  return postJson<{ ok: boolean; gates: unknown[] }>('/api/progressive/scenario/arm-stall', { target })
}

export function releaseStall(target: 'progressive' | 'legacy' | 'all' = 'all') {
  return postJson<{ ok: boolean; gates: unknown[] }>('/api/progressive/scenario/release-stall', { target })
}

export function correctAnchor(
  operator: string,
  roundId?: string,
  note = '',
): Promise<{
  ok: boolean
  correction: CorrectionRecord
  data_version: string
  contract_rev: number
  gate_released: string[]
  round: RoundState | null
  message: string
}> {
  return postJson('/api/progressive/scenario/correct-anchor', {
    operator,
    round_id: roundId ?? null,
    note,
  })
}

export function openRound(payload: {
  filters?: Record<string, string>
  status?: string | null
  size?: number
}): Promise<RoundState> {
  return postJson('/api/progressive/rounds', {
    filters: payload.filters ?? {},
    status: payload.status ?? null,
    size: payload.size ?? 100,
  })
}

export function getRound(roundId: string): Promise<RoundState> {
  return getJson(`/api/progressive/rounds/${encodeURIComponent(roundId)}`)
}

export function fetchBatch(roundId: string, index: number): Promise<BatchPayload> {
  return getJson(`/api/progressive/rounds/${encodeURIComponent(roundId)}/batches/${index}`)
}

export function sealRound(
  roundId: string,
  base: 'pinned' | 'current' = 'pinned',
): Promise<{ ok: boolean; round: RoundState; version: VersionPublic }> {
  return postJson(`/api/progressive/rounds/${encodeURIComponent(roundId)}/seal`, { base })
}

export function signRound(
  roundId: string,
  payload: { signer: string; version: string; kind: 'closure' | 'correction'; note?: string },
): Promise<{ ok: boolean; sign: SignRecord; round: RoundState; version: VersionPublic }> {
  return postJson(`/api/progressive/rounds/${encodeURIComponent(roundId)}/sign`, payload)
}

export function recordEvidence(
  roundId: string,
  payload: { witness: string; batch_index: number; note?: string },
): Promise<{ ok: boolean; evidence: EvidenceRecord }> {
  return postJson(`/api/progressive/rounds/${encodeURIComponent(roundId)}/evidence`, payload)
}

export async function downloadRoundExport(roundId: string, version: string): Promise<void> {
  const response = await request(
    `/api/progressive/rounds/${encodeURIComponent(roundId)}/export?version=${encodeURIComponent(version)}`,
  )
  if (!response.ok) throw new Error(`轮次导出失败（${response.status}）`)
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${roundId}-${version}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function getContractEntry(contractId: number): Promise<EntryRow> {
  return getJson<EntryRow>(`/api/contract/${contractId}`)
}
