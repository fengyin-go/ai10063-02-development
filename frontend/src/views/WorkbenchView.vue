<template>
  <section class="page" :data-module="meta.key" :data-round-state="progressive ? bannerKind : ''">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value" :data-testid="`stat-${item.label}`">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span
        v-for="item in statusSummary"
        :key="item.status"
        class="legend-item"
        :data-testid="`legend-${item.status}`"
        :data-count="item.count"
      >
        {{ item.status }}：<strong>{{ item.count }}</strong>
        <em v-if="progressive" class="legend-version">{{ legendVersionTag }}</em>
      </span>
    </p>

    <!-- 紧凑轮次状态条：未完成必须明确标识；详细时序与签收区在表格下方 -->
    <section
      v-if="progressive"
      class="round-strip"
      data-testid="round-strip"
      :data-state="bannerKind"
    >
      <div class="round-banner" :data-testid="`round-banner-${bannerKind}`" :class="`banner-${bannerKind}`" role="status">
        <template v-if="bannerKind === 'incomplete'">
          <strong>统计轮次 {{ round?.round_id }} 汇总未完成</strong>
          <span>
            已收批次 {{ doneBatchCount }}/{{ round?.batch_count }}（{{ round?.collected_count ?? progRows.length }}/{{ round?.total }} 条），
            末批在途不遮挡首条记录；全量分布取自开轮快照 V0，可先查看原文与办理，齐备封存后再提交统计复核。
          </span>
        </template>
        <template v-else-if="bannerKind === 'sealing'">
          <strong>全部批次已到达，正在做成员齐备性封存校验…</strong>
          <span>服务端核对批次序号、成员编号并集与去重，确认整轮成员齐备后生成不可变版本。</span>
        </template>
        <template v-else-if="bannerKind === 'sealed'">
          <strong>轮次成员已齐备并封存：版本 {{ currentVersionKey }}（{{ round?.total }} 名成员）</strong>
          <span>快照哈希 {{ (round?.snapshot_hash ?? '').slice(0, 16) }}；统计、页面可见状态与版本导出同属该版本，可在下方签收核销。</span>
        </template>
        <template v-else-if="bannerKind === 'closed'">
          <strong>本轮已核销结案：{{ round?.closing_signer }} 签收版本 {{ round?.closed_version }}</strong>
          <span>同一轮只允许核销一次；结案导出即版本 {{ round?.closed_version }} 的成员名册，后续更正走独立增量签收。</span>
        </template>
        <template v-else>
          <strong>正在开启统计轮次并读取首批…</strong>
          <span>开轮即返回全量总数与状态分布，批次随后逐批到达。</span>
        </template>
      </div>
      <div class="round-strip-meta">
        <span class="strip-chip">轮次 <strong data-testid="round-id">{{ round?.round_id ?? '—' }}</strong></span>
        <span class="strip-chip" data-testid="round-members">{{ round?.collected_count ?? 0 }}/{{ round?.total ?? 0 }} 成员 · 去重 {{ round?.unique_count ?? 0 }}</span>
        <span class="strip-chip" data-testid="round-progress">批次 {{ doneBatchCount }}/{{ round?.batch_count ?? 0 }}（{{ progressPercent }}%）</span>
        <span class="strip-chip">修订 开轮 V{{ round?.base_rev ?? 0 }}／实时 V{{ round?.live_rev ?? 0 }}</span>
        <span v-if="round && (round.drift.length > 0 || round.corrections.length > 0)" class="strip-chip strip-drift" data-testid="round-drift-flag">
          存在 {{ round.corrections.length }} 笔更正/漂移，见下方对账
        </span>
      </div>
      <div class="progress-track" aria-hidden="true">
        <div class="progress-fill" :style="{ width: `${progressPercent}%` }" :data-testid="`round-progress-bar`"></div>
      </div>
    </section>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in tableRows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-if="progressive"
              class="link text-link"
              type="button"
              :data-testid="`view-text-${row.id}`"
              @click="openContractText(row)"
            >
              查看原文
            </button>
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!tableRows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            {{ progressive ? '正在读取首批合同…' : `暂无${meta.name}数据，可先登记${meta.entity}` }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 轮次详情：漂移对账、批次请求时序、封存/签收/导出（表格之后，不遮挡首条） -->
    <section
      v-if="progressive"
      class="round-panel"
      data-testid="round-panel"
      :data-state="bannerKind"
    >
      <div v-if="round && (round.drift.length > 0 || round.corrections.length > 0)" class="drift-alert" data-testid="round-drift-alert">
        <strong>版本漂移对账（首屏归属版本可解释本次办理）：</strong>
        <ul>
          <li v-for="d in round.drift" :key="`drift-${d.id}`">
            合同 #{{ d.id }}<template v-if="d.code">（{{ d.code }}）</template>：轮次快照为「{{ d.snapshot_status }}」，实时数据为「{{ d.live_status ?? '已不存在' }}」
          </li>
          <li v-for="c in round.corrections" :key="c.correction_id">
            更正 {{ c.correction_id }}：#{{ c.contract_id }} {{ c.from_status }} → {{ c.to_status }}（办理人 {{ c.operator }}，{{ c.at }}）
          </li>
        </ul>
        <p>两个版本总条数均为 {{ round.total }}，但待审/已审成员发生迁移；逐成员名册对账才能发现一条多算、一条漏算。</p>
      </div>

      <h3 class="panel-title">批次请求时序（慢统计不遮住首条的直接证据）</h3>
      <div class="batch-timing-wrap">
        <table class="batch-timing">
          <thead>
            <tr><th>批次</th><th>成员编号区间</th><th>到达状态</th><th>页面请求耗时</th><th>末页闸门等待</th><th>恢复来源</th></tr>
          </thead>
          <tbody>
            <tr
              v-for="timing in batchTiming"
              :key="timing.index"
              :data-testid="`batch-row-${timing.index}`"
              :data-state="timing.state"
              :data-ms="timing.clientMs ?? ''"
            >
              <td>第 {{ timing.index + 1 }}/{{ round?.batch_count }} 批</td>
              <td>{{ timing.index * (round?.size ?? 100) + 1 }}–{{ Math.min((timing.index + 1) * (round?.size ?? 100), round?.total ?? 0) }}</td>
              <td>
                <span v-if="timing.state === 'done'">已到达（{{ timing.items }} 条）</span>
                <span v-else-if="timing.state === 'error'" class="error-text">失败：{{ timing.error }}</span>
                <span v-else class="batch-pending">等待中…</span>
              </td>
              <td>{{ timing.clientMs === null ? '—' : `${timing.clientMs} ms` }}</td>
              <td>{{ timing.holdMs > 0 ? `${timing.holdMs} ms` : '—' }}</td>
              <td>{{ timing.releasedBy || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="round-actions">
        <button
          class="btn"
          data-testid="round-seal-current"
          type="button"
          :disabled="busy || !round || Boolean(round.versions.V1)"
          @click="sealAsCurrent"
        >
          按更正后数据重基封存 V1（乙接手未签整轮）
        </button>
        <button
          class="btn"
          data-testid="evidence-jia-batch0"
          type="button"
          :disabled="busy || !round || !round.batches['0']"
          @click="keepJiaFirstPageEvidence"
        >
          甲留存首批第一页证据
        </button>
        <span class="round-action-hint">提交统计复核即核销，同一轮只允许一次：</span>
        <button class="btn primary" data-testid="sign-jia-v0" type="button" :disabled="jiaV0Disabled" @click="doSign('甲', 'V0', 'closure')">
          甲签收原版 V0 并核销
        </button>
        <button class="btn" data-testid="sign-yi-c1" type="button" :disabled="yiC1Disabled" @click="doSign('乙', 'C1', 'correction')">
          乙另签更正 C1
        </button>
        <button class="btn primary" data-testid="sign-yi-v1" type="button" :disabled="yiV1Disabled" @click="doSign('乙', 'V1', 'closure')">
          乙签收重基 V1 并核销
        </button>
      </div>

      <div v-if="round?.signs.length" class="sign-ledger" data-testid="sign-ledger">
        <h4>签收台账（统计轮次 · 版本 · 实际签收人）</h4>
        <table>
          <thead>
            <tr><th>顺序</th><th>签收人</th><th>授权编号</th><th>版本</th><th>类型</th><th>签收时间</th><th>备注</th></tr>
          </thead>
          <tbody>
            <tr v-for="signRecord in round.signs" :key="signRecord.seq" :data-testid="`sign-row-${signRecord.seq}`">
              <td>{{ signRecord.seq }}</td>
              <td><strong data-testid="signer-name">{{ signRecord.signer }}</strong></td>
              <td>{{ signRecord.grant_id }}</td>
              <td>{{ signRecord.version }}（{{ signRecord.version_id }}）</td>
              <td>{{ signRecord.kind === 'closure' ? '整轮核销' : '更正签收' }}</td>
              <td>{{ signRecord.at }}</td>
              <td>{{ signRecord.note }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="round?.evidence.length" class="evidence-ledger" data-testid="evidence-ledger">
        <h4>首屏证据（已见第一页留痕）</h4>
        <ul>
          <li v-for="evidence in round.evidence" :key="evidence.evidence_id" :data-testid="`evidence-${evidence.evidence_id}`">
            {{ evidence.evidence_id }}：{{ evidence.witness }} 留存 {{ evidence.batch_label }}，
            共 {{ evidence.ids.length }} 个成员编号（首号 {{ evidence.ids[0] }}，末号 {{ evidence.ids[evidence.ids.length - 1] }}），
            批次哈希 <code>{{ evidence.batch_hash.slice(0, 16) }}</code>
          </li>
        </ul>
      </div>

      <div class="version-exports" data-testid="version-exports">
        <span>同筛选版本导出（CSV 含成员编号与实际签收人）：</span>
        <button
          v-for="versionKey in exportKeys"
          :key="versionKey"
          class="link"
          :data-testid="`export-${versionKey.toLowerCase()}`"
          type="button"
          @click="exportVersion(versionKey)"
        >
          导出 {{ versionKey }} 名册<template v-if="round?.versions[versionKey]?.signed_by">（签收人：{{ round.versions[versionKey]?.signed_by }}）</template>
        </button>
      </div>

      <p v-if="actionError" class="error-text" data-testid="round-action-error">{{ actionError }}</p>
      <p v-if="notice" class="round-notice" data-testid="round-notice">{{ notice }}</p>
    </section>

    <ScenarioConsolePanel v-if="progressive" :round-id="round?.round_id ?? ''" @prepared="onScenarioPrepared" />

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="textEntry" class="modal-backdrop" data-testid="contract-text-modal" @click.self="textEntry = null">
      <div class="modal modal-wide">
        <h3>合同原文 · #{{ textEntry.id }} {{ textEntry['登记编号'] }}</h3>
        <dl class="text-meta">
          <div><dt>合同名称</dt><dd>{{ textEntry['合同名称'] }}</dd></div>
          <div><dt>签署方</dt><dd>{{ textEntry['签署方'] }}</dd></div>
          <div><dt>签署日期</dt><dd>{{ textEntry['签署日期'] }}</dd></div>
          <div><dt>当前状态</dt><dd>{{ textEntry.status }}</dd></div>
        </dl>
        <div class="contract-text" data-testid="contract-text-content">{{ textEntry.contract_text || '（该记录未附带原文）' }}</div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="textEntry = null">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span data-testid="footer-total">共 {{ footerTotal }} 条{{ meta.name }}记录</span>
      <span v-if="progressive && round" class="footer-round" data-testid="footer-round">
        轮次 {{ round.round_id }} · 已加载 {{ progRows.length }} 行 ·
        版本 {{ round.closed_version ?? currentVersionKey }}
      </span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import { getContractEntry } from '@/api/progressive'
import ScenarioConsolePanel from '@/components/ScenarioConsolePanel.vue'
import { useProgressiveRound } from '@/composables/useProgressiveRound'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const progressive = computed(() => Boolean(meta.progressive))

// 通用（非渐进）模块的原有加载状态与逻辑保持不变。
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const textEntry = ref<EntryRow | null>(null)

// 合同工作台的渐进统计轮次状态机。
const {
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
  displayDistribution,
  startRound,
  sealAsCurrent,
  sign,
  keepJiaFirstPageEvidence,
  exportVersion,
} = useProgressiveRound(filters, meta.batchSize ?? 100)

const tableRows = computed<EntryRow[]>(() => (progressive.value ? progRows.value : rows.value))
const footerTotal = computed(() => (progressive.value ? (round.value?.total ?? 0) : total.value))

const stats = computed(() => {
  if (progressive.value) {
    const byStatus = displayDistribution.value.by_status
    const reviewedStatus = meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1]
    return [
      { label: meta.metrics[0], value: round.value?.total ?? 0 },
      { label: meta.metrics[1], value: byStatus[meta.statuses[1]] ?? 0 },
      { label: meta.metrics[2], value: byStatus[reviewedStatus] ?? 0 },
    ]
  }
  return [
    { label: meta.metrics[0], value: total.value },
    { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
    {
      label: meta.metrics[2],
      value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
    },
  ]
})

const statusSummary = computed(() => {
  if (progressive.value) {
    const byStatus = displayDistribution.value.by_status
    return meta.statuses.map((status) => ({ status, count: byStatus[status] ?? 0 }))
  }
  return meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  }))
})

const legendVersionTag = computed(() => {
  if (!round.value) return '开轮快照'
  if (round.value.status === 'closed') return `已核销 ${round.value.closed_version}`
  return `${currentVersionKey.value} 快照`
})

const bannerKind = computed<'loading' | 'incomplete' | 'sealing' | 'sealed' | 'closed'>(() => {
  if (!round.value) return 'loading'
  if (round.value.status === 'closed') return 'closed'
  if (phase.value === 'sealing') return 'sealing'
  if (!round.value.complete || phase.value === 'streaming') return 'incomplete'
  return 'sealed'
})

const exportKeys = computed(() =>
  (['V0', 'C1', 'V1'] as const).filter((key) => Boolean(round.value?.versions[key])),
)

const jiaV0Disabled = computed(
  () =>
    busy.value ||
    !round.value?.versions.V0 ||
    round.value.status === 'closed' ||
    round.value.versions.V0.signed_by === '甲',
)
const yiC1Disabled = computed(
  () => busy.value || !round.value?.versions.C1 || round.value.versions.C1.signed_by === '乙',
)
const yiV1Disabled = computed(
  () =>
    busy.value ||
    !round.value?.versions.V1 ||
    round.value.status === 'closed' ||
    round.value.versions.V1.signed_by === '乙',
)

async function doSign(signer: string, version: string, kind: 'closure' | 'correction') {
  await sign(signer, version, kind,
    kind === 'closure'
      ? `${signer} 按授权对 ${version} 办理统计复核核销`
      : `${signer} 依本轮一次更正授权签署更正增量 ${version}`)
}

function onScenarioPrepared() {
  void startRound()
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  if (progressive.value) {
    const key = round.value?.closed_version ?? currentVersionKey.value
    if (!round.value || !round.value.versions[key]) {
      errorMessage.value = '轮次尚未封存、统计版本未定；请等待全部批次到达并封存后导出同版本清单（汇总未齐时可先查看合同原文）。'
      return
    }
    await exportVersion(key)
    return
  }
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function openContractText(row: EntryRow) {
  errorMessage.value = ''
  try {
    textEntry.value = await getContractEntry(Number(row.id))
  } catch (error) {
    // 列表行本身带原文时降级使用行数据，保证汇总未齐也能看原文。
    textEntry.value = row
    errorMessage.value = error instanceof Error ? error.message : '原文读取失败（已使用首批行数据）'
  }
}

let requestNumber = 0
async function reload() {
  if (progressive.value) {
    await startRound()
    return
  }
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
