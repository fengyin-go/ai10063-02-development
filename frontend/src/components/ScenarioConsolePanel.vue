<template>
  <section class="scenario-console" data-testid="scenario-console" :data-standalone="standalone">
    <header class="scenario-head">
      <div>
        <h3>渐进统计演练控制台</h3>
        <p>
          固定 401 条合同（#201 为更正锚点）。武装末页停顿后打开
          <RouterLink to="/contract">合同工作台</RouterLink>
          ，可观察首批先渲染、末批在更正后恢复。
        </p>
      </div>
      <span v-if="standalone" class="scenario-back">
        <RouterLink class="btn" to="/contract">打开合同工作台</RouterLink>
      </span>
    </header>

    <div class="scenario-grid">
      <label class="scenario-field">
        <span>统计轮次编号（更正将挂到该轮）</span>
        <input
          v-model="roundIdInput"
          data-testid="console-round-id"
          :readonly="!standalone"
          :placeholder="standalone ? '粘贴工作台页面上的轮次编号，如 R-20261208-0001' : '等待工作台开轮…'"
        />
      </label>
      <label class="scenario-field scenario-operator">
        <span>更正办理人</span>
        <select v-model="operator" data-testid="console-operator">
          <option value="乙">乙（本轮一次更正授权）</option>
          <option value="甲">甲（旧轮历史签收权）</option>
        </select>
      </label>
    </div>

    <div class="scenario-actions">
      <button class="btn primary" data-testid="scenario-prepare" type="button" :disabled="busy" @click="doPrepare">
        准备 401 条场景数据
      </button>
      <button class="btn" data-testid="scenario-arm" type="button" :disabled="busy" @click="doArm">
        武装末页停顿
      </button>
      <button class="btn" data-testid="scenario-release" type="button" :disabled="busy" @click="doRelease">
        释放末页
      </button>
      <button class="btn primary" data-testid="scenario-correct201" type="button" :disabled="busy" @click="doCorrect">
        受理 #201 更正（另一窗口状态变更）
      </button>
      <button class="btn ghost" data-testid="scenario-refresh-status" type="button" :disabled="busy" @click="refreshStatus">
        刷新场景状态
      </button>
    </div>

    <output
      class="scenario-result"
      data-testid="console-result"
      :class="{ error: Boolean(error) }"
      aria-live="polite"
    >
      {{ error || resultText || '尚未执行操作。' }}
    </output>

    <div v-if="status" class="scenario-status" data-testid="console-status">
      <p>
        场景数据：<strong>{{ status.prepared ? `${status.manifest?.count} 条已就绪` : '未准备' }}</strong>
        <template v-if="status.manifest">
          ｜D0 分布 草稿 {{ status.manifest.baseline_distribution.by_status['草稿'] }}、
          待确认 {{ status.manifest.baseline_distribution.by_status['待确认'] }}、
          已确认 {{ status.manifest.baseline_distribution.by_status['已确认'] }}、
          已撤回 {{ status.manifest.baseline_distribution.by_status['已撤回'] }}
          ｜数据修订 V{{ status.contract_rev }}
        </template>
      </p>
      <p>
        闸门：
        <span v-for="gate in status.gates.gates" :key="String(gate.name)" class="gate-chip" :data-armed="String(gate.armed)">
          {{ gate.name }}：{{ gate.armed ? '已武装·等待末批' : `已释放（${gate.release_reason || '未武装'}）` }}
        </span>
        <span v-if="!status.gates.gates.length" class="gate-chip">无闸门配置</span>
      </p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import {
  armStall,
  correctAnchor,
  prepareScenario,
  releaseStall,
  scenarioStatus,
  type ScenarioStatus,
} from '@/api/progressive'

const props = withDefaults(defineProps<{ roundId?: string; standalone?: boolean }>(), {
  roundId: '',
  standalone: false,
})
const emit = defineEmits<{ (event: 'prepared'): void }>()

const roundIdInput = ref('')
const operator = ref('乙')
const busy = ref(false)
const resultText = ref('')
const error = ref('')
const status = ref<ScenarioStatus | null>(null)

watch(
  () => props.roundId,
  (value) => {
    if (value && !roundIdInput.value) roundIdInput.value = value
  },
)

async function refreshStatus() {
  try {
    status.value = await scenarioStatus()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : '场景状态读取失败'
  }
}

async function run(label: string, task: () => Promise<string>) {
  busy.value = true
  error.value = ''
  try {
    resultText.value = await task()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : `${label}失败`
    resultText.value = ''
  } finally {
    busy.value = false
    await refreshStatus()
  }
}

function doPrepare() {
  void run('准备场景', async () => {
    const result = await prepareScenario(401, 201)
    emit('prepared')
    return `已准备 ${result.manifest.count} 条固定合同；#201=${result.manifest.anchor_code} 初始为待确认；` +
      `D0：待确认 ${result.manifest.baseline_distribution.by_status['待确认']} / ` +
      `已确认 ${result.manifest.baseline_distribution.by_status['已确认']}。`
  })
}

function doArm() {
  void run('武装末页', async () => {
    const result = await armStall('progressive')
    return `末页停顿已武装（${result.gates.length} 个闸门）：下一轮最后一批将挂起，直到更正或手动释放。`
  })
}

function doRelease() {
  void run('释放末页', async () => {
    await releaseStall('all')
    return '所有末页闸门已释放，在途批次将立即返回。'
  })
}

function doCorrect() {
  const roundId = props.roundId || roundIdInput.value.trim()
  void run('受理更正', async () => {
    const result = await correctAnchor(operator.value, roundId || undefined, '控制台跨窗口受理第201条更正')
    const c = result.correction
    return `更正 ${c.correction_id} 已受理：#${c.contract_id} ${c.from_status} → ${c.to_status}` +
      `（办理人 ${c.operator}，数据版本 ${result.data_version}）；释放闸门 ${JSON.stringify(result.gate_released)}` +
      (result.round ? `；轮次 ${result.round.round_id} 已挂接 C1。` : '；未指定轮次，更正未挂接轮次。')
  })
}

onMounted(refreshStatus)
</script>
