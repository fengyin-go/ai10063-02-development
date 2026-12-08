// 共享 WorkbenchView 重构后的回归冒烟：非渐进模块应保持原列表加载，
// 且不应出现渐进轮次面板/场景控制台。
import { chromium } from 'playwright'

const LIB =
  process.env.CHROMIUM_LD_LIBRARY_PATH ??
  '/workspace/verify/chromelibs/root/usr/lib/aarch64-linux-gnu:/workspace/verify/chromelibs/root/lib/aarch64-linux-gnu'
const WEB = process.env.WORKBENCH_WEB ?? 'http://127.0.0.1:5173'

const browser = await chromium.launch({
  headless: true,
  args: ['--no-sandbox', '--disable-dev-shm-usage'],
  env: { ...process.env, LD_LIBRARY_PATH: LIB },
})
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
const errors = []
page.on('pageerror', (e) => errors.push(String(e)))

let failed = 0
for (const key of ['clause_dict', 'review_stats', 'risk_label', 'archive']) {
  await page.goto(`${WEB}/${key}`, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1800)
  const h2 = (await page.textContent('h2'))?.trim() ?? ''
  const rows = await page.evaluate(() => document.querySelectorAll('tbody tr[data-testid^="row-"]').length)
  const footer = (await page.textContent('[data-testid="footer-total"]'))?.trim() ?? ''
  const hasRoundPanel = Boolean(await page.$('[data-testid="round-panel"]'))
  const hasConsole = Boolean(await page.$('[data-testid="scenario-console"]'))
  const hasLegacyEmpty = await page.evaluate(() => Boolean(document.querySelector('.empty-state')))
  const ok = rows > 0 && /共 \d+ 条/.test(footer) && !hasRoundPanel && !hasConsole
  if (!ok) failed += 1
  console.log(`${ok ? 'PASS' : 'FAIL'} ${key} | h2=${h2} | rows=${rows} | footer=${footer} | roundPanel=${hasRoundPanel} console=${hasConsole} empty=${hasLegacyEmpty}`)
}
console.log('pageerrors:', errors.length ? errors : 'none')
await browser.close()
process.exit(failed || errors.length ? 1 : 0)
