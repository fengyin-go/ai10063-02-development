/**
 * 合同工作台渐进统计轮次状态机。
 *
 * 关键不变量：
 * - 开轮即拿到钉住快照的全量分布与总数（首屏不再是 0）；
 * - 批次按序到达，每批落地即追加到表格，首批（第 1 条）无需等待末页；
 * - 全部批次到达后由服务端做成员齐备性权威校验并封存 V0；
 * - 轮询只刷新轮次元数据（漂移/更正/签收台账），不触碰已渲染行的版本归属。
 */
import { computed, onUnmounted, ref, type Ref } from 'vue'

import type { EntryRow } from '@/data/types'
import {
  downloadRoundExport,
  fetchBatch,
  getRound,
  openRound,
  recordEvidence,
  sealRound,
  signRound,
  type RoundState,
  type SignRecord,
  type VersionPublic,
} from '@/api/progressive'

export type BatchTimingRow = {
  index: number
  state: 'pending' | 'done' | 'error'
  clientMs: number | null
  items: number
  holdMs: number
  held: boolean
  releasedBy: string | null
  error?: string
}

export type StreamPhase = 'idle' | 'streaming' | 'sealing' | 'ready' | 'closed' | 'error'

export function useProgressiveRound(filters: Ref<Record<string, string>>, batchSize = 100) {
  const round = ref<RoundState | null>(null)
  const progRows = ref<EntryRow[]>([])
  const batchTiming = ref<BatchTimingRow[]>([])
  const phase = ref<StreamPhase>('idle')
  const busy = ref(false)
  const actionError = ref('')
  const notice = ref('')
  const currentVersionKey = ref<string>('V0')

  let streamToken = 0
  let pollTimer: ReturnType<typeof setInterval> | null = null

  const doneBatchCount = computed(
    () => batchTiming.value.filter((row) => row.state === 'done').length,
  )
  const progressPercent = computed(() => {
    const total = round.value?.batch_count ?? 0
    return total ? Math.round((doneBatchCount.value / total) * 100) : 0
  })
  const displayVersion = computed<VersionPublic | null>(() => {
    const state = round.value
    if (!state) return null
    const key = state.closed_version ?? currentVersionKey.value
    return state.versions[key] ?? state.versions.V0 ?? Object.values(state.versions)[0] ?? null
  })
  const displayDistribution = computed(() => {
    return (
      displayVersion.value?.distribution ??
      round.value?.snapshot_distribution ?? { total: 0, by_status: {}, by_bucket: {} }
    )
  })

  function stopPolling() {
    if (pollTimer !== null) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  }

  function startPolling() {
    stopPolling()
    pollTimer = setInterval(() => {
      void refresh()
    }, 1500)
  }

  async function refresh() {
    const state = round.value
    if (!state) return
    try {
      const latest = await getRound(state.round_id)
      round.value = latest
      if (latest.status === 'closed') {
        phase.value = 'closed'
        stopPolling()
      } else if (phase.value === 'sealing') {
        phase.value = 'ready'
      }
    } catch {
      // 轮询失败不打断已渲染内容，下一拍重试。
    }
  }

  async function startRound() {
    const token = ++streamToken
    stopPolling()
    actionError.value = ''
    notice.value = ''
    round.value = null
    progRows.value = []
    batchTiming.value = []
    currentVersionKey.value = 'V0'
    phase.value = 'streaming'
    try {
      const opened = await openRound({ filters: { ...filters.value }, size: batchSize })
      if (token !== streamToken) return
      round.value = opened
      batchTiming.value = Array.from({ length: opened.batch_count }, (_, index) => ({
        index,
        state: 'pending',
        clientMs: null,
        items: 0,
        holdMs: 0,
        held: false,
        releasedBy: null,
      }))
      startPolling()
      await streamBatches(token)
    } catch (error) {
      if (token === streamToken) {
        phase.value = 'error'
        actionError.value = error instanceof Error ? error.message : '统计轮次开启失败'
      }
    }
  }

  async function streamBatches(token: number) {
    const state = round.value
    if (!state) return
    for (let index = 0; index < state.batch_count; index += 1) {
      if (token !== streamToken) return
      const timing = batchTiming.value[index]
      const startedAt = performance.now()
      try {
        const batch = await fetchBatch(state.round_id, index)
        if (token !== streamToken) return
        const clientMs = Math.round(performance.now() - startedAt)
        progRows.value.push(...batch.items)
        batchTiming.value[index] = {
          index,
          state: 'done',
          clientMs,
          items: batch.items.length,
          holdMs: batch.gate_hold?.wait_ms ?? 0,
          held: Boolean(batch.gate_hold?.held),
          releasedBy: batch.gate_hold?.released_by ?? null,
        }
        if (round.value) {
          round.value = {
            ...round.value,
            collected_count: progRows.value.length,
            unique_count: new Set(progRows.value.map((row) => Number(row.id))).size,
          }
        }
      } catch (error) {
        if (token !== streamToken) return
        batchTiming.value[index] = {
          ...timing,
          state: 'error',
          clientMs: Math.round(performance.now() - startedAt),
          error: error instanceof Error ? error.message : '批次读取失败',
        }
        phase.value = 'error'
        actionError.value = `第 ${index + 1} 批读取失败：${
          error instanceof Error ? error.message : '未知错误'
        }`
        return
      }
    }
    // 全部批次到达：服务端权威校验齐备性并封存开轮快照 V0。
    phase.value = 'sealing'
    try {
      const sealed = await sealRound(state.round_id, 'pinned')
      if (token !== streamToken) return
      round.value = sealed.round
      currentVersionKey.value = 'V0'
      phase.value = sealed.round.status === 'closed' ? 'closed' : 'ready'
      notice.value =
        `轮次 ${state.round_id} 成员已齐备（${sealed.version.member_ids.length}/${state.total}），` +
        '原版快照 V0 已封存，可核对分布并签收核销。'
    } catch (error) {
      if (token !== streamToken) return
      phase.value = 'error'
      actionError.value =
        '轮次封存被拒：' + (error instanceof Error ? error.message : '成员齐备性校验未通过')
    }
  }

  async function sealAsCurrent(): Promise<VersionPublic | null> {
    const state = round.value
    if (!state) return null
    busy.value = true
    actionError.value = ''
    try {
      const sealed = await sealRound(state.round_id, 'current')
      round.value = sealed.round
      currentVersionKey.value = 'V1'
      phase.value = 'ready'
      notice.value =
        `已按更正后实时数据重基封存 V1（${sealed.version.member_ids.length} 名成员，#201 已在已审集合）。`
      return sealed.version
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : '重基封存失败'
      return null
    } finally {
      busy.value = false
    }
  }

  async function sign(
    signer: string,
    version: string,
    kind: 'closure' | 'correction',
    note = '',
  ): Promise<SignRecord | null> {
    const state = round.value
    if (!state) return null
    busy.value = true
    actionError.value = ''
    try {
      const result = await signRound(state.round_id, { signer, version, kind, note })
      round.value = result.round
      if (kind === 'closure') {
        currentVersionKey.value = result.round.closed_version ?? version
        phase.value = 'closed'
        stopPolling()
        notice.value =
          kind === 'closure'
            ? `本轮已由 ${signer} 对版本 ${version} 核销结案（同一轮仅核销一次）。`
            : `签收完成：${signer} 签署 ${version}。`
      } else {
        notice.value = `更正版本 ${version} 已由 ${signer} 另签。`
      }
      return result.sign
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : '签收失败'
      return null
    } finally {
      busy.value = false
    }
  }

  async function keepJiaFirstPageEvidence(): Promise<boolean> {
    const state = round.value
    if (!state) return false
    busy.value = true
    actionError.value = ''
    try {
      await recordEvidence(state.round_id, {
        witness: '甲',
        batch_index: 0,
        note: '甲在首批已读、末批未到时留存第一页作为证据',
      })
      await refresh()
      notice.value = '甲的第一页阅读证据已留存（第 1 批 100 个成员编号与批次哈希）。'
      return true
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : '证据留存失败'
      return false
    } finally {
      busy.value = false
    }
  }

  async function exportVersion(version: string) {
    const state = round.value
    if (!state) return
    actionError.value = ''
    try {
      await downloadRoundExport(state.round_id, version)
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : '导出失败'
    }
  }

  onUnmounted(stopPolling)

  return {
    round,
    progRows,
    batchTiming,
    phase,
    busy,
    actionError,
    notice,
    currentVersionKey,
    doneBatchCount,
    progressPercent,
    displayVersion,
    displayDistribution,
    startRound,
    refresh,
    sealAsCurrent,
    sign,
    keepJiaFirstPageEvidence,
    exportVersion,
  }
}
