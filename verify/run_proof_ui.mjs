// 合同工作台 · 渐进统计慢末页真实页面取证（Playwright + Chromium）。
// 运行：node run_proof_ui.mjs   （后端 :8000、Vite :5173 需已启动）
import { chromium } from 'playwright'
import { writeFileSync, mkdirSync, readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { performance } from 'node:perf_hooks'
import { createHash } from 'node:crypto'

const HERE = dirname(fileURLToPath(import.meta.url))
const REPORT = join(HERE, 'reports')
mkdirSync(REPORT, { recursive: true })
const API = process.env.WORKBENCH_API ?? 'http://127.0.0.1:8000'
const WEB = process.env.WORKBENCH_WEB ?? 'http://127.0.0.1:5173'
const LIB_PATH =
  process.env.CHROMIUM_LD_LIBRARY_PATH ??
  '/workspace/verify/chromelibs/root/usr/lib/aarch64-linux-gnu:/workspace/verify/chromelibs/root/lib/aarch64-linux-gnu'

const checks = []
function check(name, ok, detail = null) {
  checks.push({ name, ok: Boolean(ok), detail })
  console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name}${detail && !ok ? ` :: ${JSON.stringify(detail).slice(0, 300)}` : ''}`)
}

async function api(path, options = {}) {
  const t0 = performance.now()
  const res = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  const ms = Math.round(performance.now() - t0)
  const text = await res.text()
  let body = null
  try { body = text ? JSON.parse(text) : null } catch { body = text }
  if (!res.ok) {
    throw new Error(`${options.method ?? 'GET'} ${path} -> ${res.status}: ${typeof body === 'string' ? body : JSON.stringify(body)}`)
  }
  return { status: res.status, body, ms }
}

function parseCsv(text) {
  if (text.charCodeAt(0) === 0xfeff) text = text.slice(1)
  const rows = []
  let row = []
  let cur = ''
  let quoted = false
  for (let i = 0; i < text.length; i += 1) {
    const c = text[i]
    if (quoted) {
      if (c === '"') {
        if (text[i + 1] === '"') { cur += '"'; i += 1 } else quoted = false
      } else cur += c
    } else if (c === '"') quoted = true
    else if (c === ',') { row.push(cur); cur = '' }
    else if (c === '\n') { row.push(cur); rows.push(row); row = []; cur = '' }
    else if (c !== '\r') cur += c
  }
  if (cur || row.length) { row.push(cur); rows.push(row) }
  const header = rows.shift() ?? []
  return rows.filter((r) => r.some((v) => v !== '')).map((r) =>
    Object.fromEntries(header.map((h, i) => [h, r[i] ?? ''])))
}

function audit(rows, idCol = '成员id', statusCol = '状态') {
  const ids = rows.map((r) => Number(r[idCol]))
  const anchor = rows.find((r) => Number(r[idCol]) === 201)
  const sha = createHash('sha256')
    .update([...ids].sort((a, b) => a - b).join(',')).digest('hex').slice(0, 16)
  return {
    rowCount: rows.length,
    idsContinuous1_401: [...ids].sort((a, b) => a - b).join(',') === Array.from({ length: 401 }, (_, i) => i + 1).join(','),
    idSetSha: sha,
    anchor201: anchor ? {
      code: anchor['合同编号'] || anchor['登记编号'] || '',
      status: anchor[statusCol] ?? '',
      bucket: anchor['审查归属'] ?? '',
      signer: anchor['签收人'] ?? '',
      closing: anchor['是否结案导出'] ?? '',
      version: anchor['统计版本'] ?? '',
      kind: anchor['版本类型'] ?? '',
    } : null,
    statusCounts: ['草稿', '待确认', '已确认', '已撤回'].map((s) => [s, rows.filter((r) => r[statusCol] === s).length])
      .reduce((o, [k, v]) => ({ ...o, [k]: v }), {}),
    signers: [...new Set(rows.map((r) => r['签收人']).filter(Boolean))],
  }
}

function attachRecorder(page, label, timeline) {
  const map = new Map()
  page.on('request', (req) => {
    const url = req.url()
    if (!url.includes('/api/')) return
    const rec = {
      window: label,
      method: req.method(),
      path: url.replace(WEB, '').replace(API, ''),
      startWall: new Date().toISOString(),
      t0: performance.now(),
      status: null,
      ms: null,
      failed: null,
    }
    map.set(req, rec)
    timeline.push(rec)
  })
  page.on('response', (res) => {
    const rec = map.get(res.request())
    if (!rec) return
    rec.status = res.status()
    rec.ms = Math.round(performance.now() - rec.t0)
  })
  page.on('requestfailed', (req) => {
    const rec = map.get(req)
    if (rec) {
      rec.failed = req.failure()?.errorText ?? 'failed'
      rec.ms = Math.round(performance.now() - rec.t0)
    }
  })
}

async function readCheckpoint(page) {
  return page.evaluate(() => {
    const q = (s) => document.querySelector(s)
    const qa = (s) => Array.from(document.querySelectorAll(s))
    const txt = (el) => (el ? el.innerText.replace(/\s+/g, ' ').trim() : null)
    const row1 = q('[data-testid="row-1"]')
    const rect = row1?.getBoundingClientRect()
    const viewBtn = q('[data-testid="view-text-1"]')
    const vRect = viewBtn?.getBoundingClientRect()
    return {
      at: new Date().toISOString(),
      footerTotal: txt(q('[data-testid="footer-total"]')),
      footerRound: txt(q('[data-testid="footer-round"]')),
      roundId: txt(q('[data-testid="round-id"]')),
      roundMembers: txt(q('[data-testid="round-members"]')),
      roundProgress: txt(q('[data-testid="round-progress"]')),
      bannerTestid: q('[data-testid^="round-banner-"]')?.getAttribute('data-testid') ?? null,
      banner: txt(q('[data-testid^="round-banner-"]')),
      drift: txt(q('[data-testid="round-drift-alert"]')),
      notice: txt(q('[data-testid="round-notice"]')),
      actionError: txt(q('[data-testid="round-action-error"]')),
      stats: qa('.stat-card').map((c) => ({ label: txt(c.querySelector('.stat-label')), value: txt(c.querySelector('.stat-value')) })),
      legends: qa('[data-testid^="legend-"]').map((el) => ({
        testid: el.getAttribute('data-testid'),
        text: el.textContent.replace(/\s+/g, ' ').trim(),
        count: Number(el.getAttribute('data-count')),
      })),
      batchRows: qa('[data-testid^="batch-row-"]').map((tr) => ({
        testid: tr.getAttribute('data-testid'),
        state: tr.getAttribute('data-state'),
        ms: tr.getAttribute('data-ms'),
        text: tr.innerText.replace(/\s+/g, ' ').trim(),
      })),
      tableRowCount: qa('tbody tr[data-testid^="row-"]').length,
      row1: row1 ? {
        status: row1.getAttribute('data-status'),
        visible: Boolean(rect && rect.width > 0 && rect.height > 0),
        rect: rect ? { x: Math.round(rect.x), y: Math.round(rect.y), w: Math.round(rect.width), h: Math.round(rect.height) } : null,
        text: row1.innerText.replace(/\s+/g, ' ').trim().slice(0, 400),
        viewTextButton: Boolean(viewBtn),
        viewTextVisible: Boolean(vRect && vRect.width > 0 && vRect.height > 0),
      } : null,
      row201Status: q('[data-testid="row-201"]')?.getAttribute('data-status') ?? null,
      row401Present: Boolean(q('[data-testid="row-401"]')),
      signRows: qa('[data-testid^="sign-row-"]').map((tr) => tr.innerText.replace(/\s+/g, ' ').trim()),
      signerNames: qa('[data-testid="signer-name"]').map((el) => el.textContent.trim()),
      exportButtons: qa('[data-testid^="export-"]').map((b) => ({ testid: b.getAttribute('data-testid'), text: b.textContent.replace(/\s+/g, ' ').trim(), disabled: b.disabled })),
    }
  })
}

async function waitGateEvent() {
  const deadline = Date.now() + 15000
  while (Date.now() < deadline) {
    const { body } = await api('/api/progressive/events?limit=100')
    const hit = body.items.find((e) => e.kind === 'gate_wait_start' && e.detail?.gate === 'contract-last')
    if (hit) return hit
    await new Promise((r) => setTimeout(r, 150))
  }
  throw new Error('未观察到末批闸门等待事件')
}

async function exportThroughUiOrApi(page, testid, apiPath, filename) {
  const filePath = join(REPORT, filename)
  let source = 'api'
  try {
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 12000 }),
      page.click(`[data-testid="${testid}"]`),
    ])
    await download.saveAs(filePath)
    source = `browser-download:${download.suggestedFilename()}`
  } catch (err) {
    const res = await fetch(API + apiPath)
    if (!res.ok) throw new Error(`导出失败 ${apiPath} ${res.status}`)
    writeFileSync(filePath, await res.text(), 'utf-8')
    source = `api-fallback(${err.message.split('\n')[0].slice(0, 80)})`
  }
  const text = readFileSync(filePath, 'utf-8')
  return { file: filePath, source, audit: audit(parseCsv(text)) }
}

function renderMarkdown(proof) {
  const L = []
  L.push('# 渐进统计慢末页 · 真实页面读数与请求时序取证报告\n')
  L.push(`- 生成时间：${new Date().toISOString()}`)
  L.push(`- 页面：${WEB}/contract ；API：${API}`)
  L.push(`- 浏览器：${proof.browserVersion}（Playwright Chromium，arm64 本地依赖前缀）`)
  L.push(`- 场景准备：401 条合同，#201=${proof.setup.manifest.anchor_code} 初始「待确认」；D0 分布 ` +
    `草稿 ${proof.d0['草稿']} / 待确认 ${proof.d0['待确认']} / 已确认 ${proof.d0['已确认']} / 已撤回 ${proof.d0['已撤回']}`)
  L.push(`- 断言通过：**${proof.checks.filter((c) => c.ok).length}/${proof.checks.length}**\n`)

  L.push('## 1. 请求时序（浏览器实际网络记录）\n')
  L.push('| 相对开始(ms) | 窗口 | 方法 | 路径 | 状态 | 耗时(ms) | 备注 |')
  L.push('| ---: | --- | --- | --- | ---: | ---: | --- |')
  const t0 = Math.min(...proof.timeline.map((r) => Date.parse(r.startWall)))
  for (const r of proof.timeline) {
    const rel = Date.parse(r.startWall) - t0
    const path = r.path.length > 78 ? r.path.slice(0, 75) + '…' : r.path
    L.push(`| ${rel} | ${r.window} | ${r.method} | \`${path}\` | ${r.status ?? '—'} | ${r.ms ?? '—'} | ${r.failed ?? ''} |`)
  }
  L.push('')

  const A = proof.checkpointA ?? {}
  L.push('## 2. 检查点 A：末页故意停住时的实际页面读数\n')
  L.push(`- 页脚原文：**${A.footerTotal ?? '（未采集）'}**（旧全页循环此时应为「共 0 条」且无首行）`)
  L.push(`- 轮次：${A.roundId ?? '—'}；成员核对：${A.roundMembers ?? '—'}；批次进度：${A.roundProgress ?? '—'}`)
  L.push(`- 横幅 testid=${A.bannerTestid ?? '—'}：${A.banner ?? '（未采集）'}`)
  L.push(`- 表格已渲染行数：**${A.tableRowCount ?? '—'}**；row-401 存在：${A.row401Present ?? '—'}`)
  L.push(`- 首行 row-1：status=${A.row1?.status ?? '—'}，visible=${A.row1?.visible ?? '—'}，rect=${JSON.stringify(A.row1?.rect ?? null)}`)
  L.push(`- 首行读数：${A.row1?.text ?? '（未采集）'}`)
  L.push(`- 首行「查看原文」按钮存在/可见：${A.row1?.viewTextButton ?? '—'}/${A.row1?.viewTextVisible ?? '—'}`)
  L.push('\n### 全量状态分布（开轮快照，首屏即可见）\n')
  L.push('| 状态 | 页面计数 |')
  L.push('| --- | ---: |')
  for (const l of A.legends ?? []) L.push(`| ${l.testid.replace('legend-', '')} | ${l.count} |`)
  L.push('\n### 批次时序表（页面内读数）\n')
  L.push('| 批次 | 状态 | 客户端耗时(ms) | 页面文本 |')
  L.push('| --- | --- | ---: | --- |')
  for (const b of A.batchRows ?? []) L.push(`| ${b.testid} | ${b.state} | ${b.ms ?? '—'} | ${b.text} |`)
  L.push('\n### 原文查看（汇总未齐先看原文）\n')
  L.push(`- 弹窗 testid=contract-text-modal 已打开；正文长度 ${proof.textModal?.length ?? 0} 字；节选：${(proof.textModal ?? '').slice(0, 160)}…`)
  L.push(`- 截图：\`reports/${proof.screenshots.A_row1 ?? ''}\`、\`reports/${proof.screenshots.A_stall_top ?? ''}\`、\`reports/${proof.screenshots.A_text_modal ?? ''}\`\n`)

  const W2 = proof.window2 ?? {}
  L.push('## 3. 另一窗口提交 #201 更正（恢复末页）\n')
  L.push(`- 第二窗口：${WEB}/scenario，填入轮次 ${W2.roundIdFilled ?? '—'}，办理人 ${W2.operator ?? '—'}`)
  L.push(`- 控制台结果：${W2.resultText ?? proof.window2Error ?? '（未取得）'}`)
  if (proof.window2Diagnostic) L.push(`- 失败诊断：${JSON.stringify(proof.window2Diagnostic).slice(0, 600)}`)
  L.push(`- 截图：\`reports/${proof.screenshots.window2_console ?? 'ui_window2_ERROR.png'}\`\n`)

  const B = proof.checkpointB ?? {}
  L.push('## 4. 检查点 B：末批恢复、轮次封存后的同一版本读数\n')
  L.push(`- 页脚：**${B.footerTotal ?? '（未采集）'}**；${B.footerRound ?? ''}`)
  L.push(`- 横幅：${B.banner ?? '（未采集）'}`)
  L.push(`- 成员核对：${B.roundMembers ?? '—'}；表格行数：${B.tableRowCount ?? '—'}；row-401 存在：${B.row401Present ?? '—'}`)
  L.push(`- 表格中 #201 归属状态（首批/前批钉住的 V0 读数）：**${B.row201Status ?? '—'}**`)
  L.push(`- 版本漂移对账提示：${B.drift ?? '（无/未采集）'}`)
  L.push('\n### 恢复后状态分布（封存版本 V0）\n')
  L.push('| 状态 | 页面计数 |')
  L.push('| --- | ---: |')
  for (const l of B.legends ?? []) L.push(`| ${l.testid.replace('legend-', '')} | ${l.count} |`)
  L.push('\n### 末批时序（页面读数）\n')
  const last = (B.batchRows ?? []).at(-1)
  L.push(`- ${last ? `${last.testid} state=${last.state} data-ms=${last.ms}` : '（未采集）'}`)
  L.push(`- 文本：${last?.text ?? '—'}`)
  L.push(`- 截图：\`reports/${proof.screenshots.B_sealed_top ?? ''}\`、\`reports/${proof.screenshots.B_row201 ?? ''}\`\n`)

  L.push('## 5. 同筛选版本导出审计\n')
  L.push('| 导出 | 来源 | 行数 | 编号1..401 | 编号哈希 | #201状态 | #201签收人 | 结案 | 状态分布 |')
  L.push('| --- | --- | ---: | --- | --- | --- | --- | --- | --- |')
  for (const e of proof.exports) {
    const a = e.audit
    L.push(`| ${e.name} | ${e.source} | ${a.rowCount} | ${a.idsContinuous1_401} | ${a.idSetSha} | ${a.anchor201?.status} | ${a.anchor201?.signer || '（空）'} | ${a.anchor201?.closing || '—'} | ${a.statusCounts['草稿']}/${a.statusCounts['待确认']}/${a.statusCounts['已确认']}/${a.statusCounts['已撤回']} |`)
  }
  L.push('')

  L.push('## 6. 页面内签收（甲先签 V0 核销 → 乙另签 C1）\n')
  const C = proof.checkpointC ?? {}
  L.push(`- 结案横幅：${C.banner ?? '（未采集）'}`)
  L.push('- 签收台账实际读数：')
  for (const s of C.signRows ?? []) L.push(`  - ${s}`)
  L.push(`- 签收人列：${(C.signerNames ?? []).join(' → ') || '（未采集）'}`)
  L.push(`- 最终截图：\`reports/${proof.screenshots.C_closed_panel ?? ''}\`\n`)

  L.push('## 7. 页面错误\n')
  L.push(`- pageerror：${proof.pageErrors.length ? proof.pageErrors.join('；') : '无'}`)
  L.push(`- console error：${proof.consoleErrors.length ? proof.consoleErrors.join('；') : '无'}\n`)

  L.push('## 8. 断言清单\n')
  for (const c of proof.checks) L.push(`- [${c.ok ? 'x' : ' '}] ${c.name}${c.ok ? '' : ` —— ${JSON.stringify(c.detail).slice(0, 400)}`}`)
  return L.join('\n') + '\n'
}

async function main() {
  const proof = {
    generatedAt: new Date().toISOString(),
    browserVersion: null,
    setup: null,
    d0: {},
    timeline: [],
    checks,
    screenshots: {},
    exports: [],
    consoleErrors: [],
    pageErrors: [],
    textModal: '',
    window2: {},
    checkpointA: null,
    checkpointB: null,
    checkpointC: null,
  }
  let browser
  try {
    // ---- 场景准备 + 武装末页（在打开页面前完成，保证首屏即处于停顿窗口）----
    const prep = await api('/api/progressive/scenario/prepare', {
      method: 'POST', body: JSON.stringify({ count: 401, anchor_id: 201 }),
    })
    proof.setup = prep.body
    proof.d0 = prep.body.manifest.baseline_distribution.by_status
    await api('/api/progressive/scenario/arm-stall', { method: 'POST', body: JSON.stringify({ target: 'progressive' }) })

    browser = await chromium.launch({
      headless: true,
      args: ['--no-sandbox', '--disable-dev-shm-usage'],
      env: {
        ...process.env,
        LD_LIBRARY_PATH: [LIB_PATH, process.env.LD_LIBRARY_PATH].filter(Boolean).join(':'),
      },
    })
    proof.browserVersion = browser.version()
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
    const page1 = await context.newPage()
    attachRecorder(page1, 'window1-workbench', proof.timeline)
    page1.on('console', (m) => { if (m.type() === 'error') proof.consoleErrors.push(m.text()) })
    page1.on('pageerror', (e) => proof.pageErrors.push(String(e)))

    await page1.goto(`${WEB}/contract`, { waitUntil: 'domcontentloaded', timeout: 30000 })

    // 首条记录必须在末批停顿时可见。
    await page1.waitForSelector('[data-testid="row-1"]', { state: 'visible', timeout: 20000 })
    await page1.waitForSelector('[data-testid="round-banner-incomplete"]', { timeout: 20000 })
    await page1.waitForSelector('[data-testid="batch-row-4"][data-state="pending"]', { timeout: 10000 })
    await waitGateEvent()
    await new Promise((r) => setTimeout(r, 1400)) // 保持停顿，采集稳定读数

    proof.checkpointA = await readCheckpoint(page1)
    await page1.screenshot({ path: join(REPORT, 'ui_A_stall_top.png') })
    proof.screenshots.A_stall_top = 'ui_A_stall_top.png'
    await page1.locator('[data-testid="row-1"]').screenshot({ path: join(REPORT, 'ui_A_row1.png') })
    proof.screenshots.A_row1 = 'ui_A_row1.png'

    const A = proof.checkpointA
    check('检查点A 页脚显示共 401 条合同管理记录（不是 0）', A.footerTotal === '共 401 条合同管理记录', A.footerTotal)
    check('检查点A 首条 row-1 真实可见且状态为待确认',
      A.row1?.visible && A.row1.status === '待确认' && A.row1.text.includes('CONT-0001'), A.row1)
    check('检查点A 首行提供「查看原文」按钮且可见', A.row1?.viewTextButton && A.row1.viewTextVisible)
    check('检查点A 未完成横幅明确标识「汇总未完成」', /汇总未完成/.test(A.banner ?? ''), A.banner)
    check('检查点A 全量状态分布首屏可见且等于 D0',
      A.legends.length === 4 &&
      Object.fromEntries(A.legends.map((l) => [l.testid.replace('legend-', ''), l.count]))['待确认'] === proof.d0['待确认'] &&
      Object.fromEntries(A.legends.map((l) => [l.testid.replace('legend-', ''), l.count]))['已确认'] === proof.d0['已确认'],
      A.legends)
    check('检查点A 表格已渲染前 400 行而 row-401 尚未到达', A.tableRowCount === 400 && !A.row401Present, { rows: A.tableRowCount, row401: A.row401Present })
    const batch4A = A.batchRows.find((b) => b.testid === 'batch-row-4')
    check('检查点A 末批行处于 pending（最后一页故意停住）', batch4A?.state === 'pending', batch4A)

    // 汇总未齐先看原文。
    await page1.click('[data-testid="view-text-1"]')
    await page1.waitForSelector('[data-testid="contract-text-modal"]', { timeout: 10000 })
    proof.textModal = await page1.locator('[data-testid="contract-text-content"]').textContent() ?? ''
    await page1.screenshot({ path: join(REPORT, 'ui_A_text_modal.png') })
    proof.screenshots.A_text_modal = 'ui_A_text_modal.png'
    check('原文弹窗在汇总未齐时可打开并包含合同原文', proof.textModal.length > 80 && proof.textModal.includes('合同原文'), { len: proof.textModal.length })
    await page1.click('[data-testid="contract-text-modal"] .modal-wide .page-actions .btn.primary')
    await page1.waitForSelector('[data-testid="contract-text-modal"]', { state: 'detached', timeout: 5000 })

    // ---- 另一窗口：独立页面打开场景控制台，提交 #201 更正 ----
    const page2 = await context.newPage()
    attachRecorder(page2, 'window2-console', proof.timeline)
    page2.on('pageerror', (e) => proof.pageErrors.push(`window2: ${String(e)}`))
    await page2.goto(`${WEB}/scenario`, { waitUntil: 'domcontentloaded', timeout: 30000 })
    await page2.waitForSelector('[data-testid="scenario-console"]', { timeout: 10000 })
    // round-id 元素可能带「轮次」前缀，统一提取裸轮次号，避免把标签文本传给后端。
    const roundId = (A.roundId ?? '').match(/R-\d{8}-\d{4}/)?.[0] ?? (A.roundId ?? '').trim()
    check('从页面读数取得裸轮次编号', /^R-\d{8}-\d{4}$/.test(roundId), A.roundId)
    await page2.fill('[data-testid="console-round-id"]', roundId)
    const filledRoundId = await page2.inputValue('[data-testid="console-round-id"]')
    check('第二窗口轮次输入框回填正确', filledRoundId === roundId, { filledRoundId, roundId })
    await page2.selectOption('[data-testid="console-operator"]', '乙')
    await page2.click('[data-testid="scenario-correct201"]')
    try {
      await page2.waitForFunction(
        () => {
          const el = document.querySelector('[data-testid="console-result"]')
          const t = el?.textContent || ''
          return /已受理/.test(t) && /#201/.test(t) && /已确认/.test(t)
        },
        undefined,
        { timeout: 25000 },
      )
    } catch (waitErr) {
      proof.window2Error = String(waitErr?.message ?? waitErr)
      proof.window2Diagnostic = await page2.evaluate(() => ({
        result: document.querySelector('[data-testid="console-result"]')?.textContent ?? null,
        resultClass: document.querySelector('[data-testid="console-result"]')?.className ?? null,
        url: location.href,
        bodyHead: document.body.innerText.slice(0, 1500),
      })).catch(() => null)
      await page2.screenshot({ path: join(REPORT, 'ui_window2_ERROR.png') }).catch(() => {})
      throw waitErr
    }
    proof.window2 = {
      roundIdFilled: await page2.inputValue('[data-testid="console-round-id"]'),
      operator: await page2.inputValue('[data-testid="console-operator"]'),
      resultText: (await page2.locator('[data-testid="console-result"]').textContent())?.replace(/\s+/g, ' ').trim(),
      statusText: (await page2.locator('[data-testid="console-status"]').textContent())?.replace(/\s+/g, ' ').trim(),
    }
    await page2.screenshot({ path: join(REPORT, 'ui_window2_console.png') })
    proof.screenshots.window2_console = 'ui_window2_console.png'
    check('第二窗口更正受理成功（CORR-201，待确认→已确认，操作人乙）',
      /CORR-201/.test(proof.window2.resultText) && /待确认 → 已确认/.test(proof.window2.resultText) && /乙/.test(proof.window2.resultText),
      proof.window2.resultText)

    // ---- 回到首窗口：末批恢复 → 自动封存 V0 ----
    await page1.waitForSelector('[data-testid="batch-row-4"][data-state="done"]', { timeout: 30000 })
    await page1.waitForSelector('[data-testid="round-banner-sealed"]', { timeout: 30000 })
    await new Promise((r) => setTimeout(r, 1200))
    proof.checkpointB = await readCheckpoint(page1)
    await page1.screenshot({ path: join(REPORT, 'ui_B_sealed_top.png') })
    proof.screenshots.B_sealed_top = 'ui_B_sealed_top.png'
    await page1.locator('[data-testid="row-201"]').screenshot({ path: join(REPORT, 'ui_B_row201.png') })
    proof.screenshots.B_row201 = 'ui_B_row201.png'
    const B = proof.checkpointB
    check('恢复后页脚仍为共 401 条合同管理记录', B.footerTotal === '共 401 条合同管理记录', B.footerTotal)
    check('恢复后横幅显示成员齐备并封存 V0', /已齐备并封存/.test(B.banner ?? '') && /V0/.test(B.banner ?? ''), B.banner)
    check('恢复后表格 401 行且 row-401 到达', B.tableRowCount === 401 && B.row401Present, { rows: B.tableRowCount })
    const legendsB = Object.fromEntries(B.legends.map((l) => [l.testid.replace('legend-', ''), l.count]))
    check('恢复后可见状态分布与封存 V0（D0）一致',
      legendsB['草稿'] === proof.d0['草稿'] && legendsB['待确认'] === proof.d0['待确认'] &&
      legendsB['已确认'] === proof.d0['已确认'] && legendsB['已撤回'] === proof.d0['已撤回'], legendsB)
    check('首屏归属版本保持 V0：表格 #201 仍显示更正前「待确认」', B.row201Status === '待确认', B.row201Status)
    check('漂移对账明确解释 #201 已在实时数据移至已确认', /#201/.test(B.drift ?? '') && /已确认/.test(B.drift ?? ''), B.drift)
    const lastBatchB = B.batchRows[B.batchRows.length - 1]
    check('末批页面时序行变为 done 且记录 correction:CORR-201 释放来源',
      lastBatchB.state === 'done' && /correction:CORR-201/.test(lastBatchB.text), lastBatchB)

    // ---- 同筛选版本导出（页面按钮 + 内容审计）----
    const v0Before = await exportThroughUiOrApi(page1, 'export-v0',
      `/api/progressive/rounds/${roundId}/export?version=V0`, 'ui_proof_V0_before_sign.csv')
    const c1Before = await exportThroughUiOrApi(page1, 'export-c1',
      `/api/progressive/rounds/${roundId}/export?version=C1`, 'ui_proof_C1_before_sign.csv')
    proof.exports.push({ name: '页面导出 V0（签收前）', ...v0Before })
    proof.exports.push({ name: '页面导出 C1（签收前）', ...c1Before })
    check('页面 V0 导出 401 个连续编号且 #201=待确认（与首屏/统计同版本）',
      v0Before.audit.rowCount === 401 && v0Before.audit.idsContinuous1_401 &&
      v0Before.audit.anchor201?.status === '待确认', v0Before.audit.anchor201)
    check('页面 C1 导出 401 个连续编号且 #201=已确认（更正增量版本）',
      c1Before.audit.rowCount === 401 && c1Before.audit.idsContinuous1_401 &&
      c1Before.audit.anchor201?.status === '已确认', c1Before.audit.anchor201)

    // ---- 页面内签收：甲 V0 核销 → 乙 C1 另签 ----
    await page1.click('[data-testid="sign-jia-v0"]')
    await page1.waitForSelector('[data-testid="round-banner-closed"]', { timeout: 15000 })
    await page1.waitForSelector('[data-testid="sign-row-1"]', { timeout: 10000 })
    await page1.click('[data-testid="sign-yi-c1"]')
    await page1.waitForSelector('[data-testid="sign-row-2"]', { timeout: 15000 })
    await new Promise((r) => setTimeout(r, 600))
    proof.checkpointC = await readCheckpoint(page1)
    await page1.locator('[data-testid="round-panel"]').screenshot({ path: join(REPORT, 'ui_C_closed_panel.png') })
    proof.screenshots.C_closed_panel = 'ui_C_closed_panel.png'
    const C = proof.checkpointC
    check('页面签收后台账顺序为 甲/V0/整轮核销 → 乙/C1/更正签收',
      C.signerNames.join('→') === '甲→乙' &&
      C.signRows[0]?.includes('甲') && C.signRows[0]?.includes('V0') && C.signRows[0]?.includes('整轮核销') &&
      C.signRows[1]?.includes('乙') && C.signRows[1]?.includes('C1') && C.signRows[1]?.includes('更正签收'),
      C.signRows)
    check('结案横幅显示甲与 V0（同一轮唯一核销）', /甲/.test(C.banner ?? '') && /V0/.test(C.banner ?? ''), C.banner)

    const v0Signed = await exportThroughUiOrApi(page1, 'export-v0',
      `/api/progressive/rounds/${roundId}/export?version=V0`, 'ui_proof_V0_signed_jia.csv')
    const c1Signed = await exportThroughUiOrApi(page1, 'export-c1',
      `/api/progressive/rounds/${roundId}/export?version=C1`, 'ui_proof_C1_signed_yi.csv')
    const headerExport = await exportThroughUiOrApi(page1, 'export',
      `/api/progressive/rounds/${roundId}/export?version=V0`, 'ui_proof_header_export.csv')
    proof.exports.push({ name: '签收后 V0 导出', ...v0Signed })
    proof.exports.push({ name: '签收后 C1 导出', ...c1Signed })
    proof.exports.push({ name: '页头「导出清单」按钮（结案版本）', ...headerExport })
    check('签收后 V0 导出 #201=待确认、签收人甲、结案=是',
      v0Signed.audit.anchor201?.status === '待确认' && v0Signed.audit.anchor201?.signer === '甲' &&
      v0Signed.audit.anchor201?.closing === '是', v0Signed.audit.anchor201)
    check('签收后 C1 导出 #201=已确认、签收人乙',
      c1Signed.audit.anchor201?.status === '已确认' && c1Signed.audit.anchor201?.signer === '乙', c1Signed.audit.anchor201)
    check('页头导出与甲结案 V0 同一版本（编号哈希一致、#201 甲结案）',
      headerExport.audit.idSetSha === v0Signed.audit.idSetSha &&
      headerExport.audit.anchor201?.signer === '甲' && headerExport.audit.anchor201?.closing === '是',
      { header: headerExport.audit.anchor201, v0: v0Signed.audit.anchor201 })

    check('浏览器无未捕获页面错误', proof.pageErrors.length === 0, proof.pageErrors)
    // console error 仅记录，不致命（Vite/HMR 可能有无关告警）。
  } catch (err) {
    proof.fatal = String(err?.stack ?? err)
    console.error('UI 取证异常：', proof.fatal)
  } finally {
    if (browser) await browser.close().catch(() => {})
    writeFileSync(join(REPORT, 'ui_proof.json'), JSON.stringify(proof, null, 2), 'utf-8')
    try {
      const md = renderMarkdown(proof)
      writeFileSync(join(REPORT, 'ui_proof.md'), md, 'utf-8')
    } catch (mdErr) {
      writeFileSync(join(REPORT, 'ui_proof.md'), `# UI 报告渲染失败\n\n\`\`\`\n${mdErr?.stack ?? mdErr}\n\`\`\`\n`, 'utf-8')
      console.error('markdown render failed:', mdErr)
    }
    const failed = checks.filter((c) => !c.ok)
    console.log(`\nUI 取证断言 ${checks.length - failed.length}/${checks.length} 通过；报告：${join(REPORT, 'ui_proof.md')}`)
    if (proof.fatal || failed.length) process.exitCode = 1
  }
}

main()
