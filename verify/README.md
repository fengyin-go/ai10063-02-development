# 合同工作台 · 渐进统计与统计轮次核销 —— 验证套件

本目录包含任务要求的两类可复现取证，全部基于**真实运行的后端 + 真实浏览器页面读数**：

| 脚本 | 作用 | 结果 |
| --- | --- | --- |
| `run_sign_matrix.py` | API 级：401 条场景、末页闸门、#201 更正时间窗；C0 齐备性闸门；A1 甲先签 V0→乙签 C1；A2 交换顺序（乙先 C1→甲后 V0）；B 乙接手未签整轮重基 V1 结案、甲保留首屏证据；越权/重复核销/导出成员审计 | **37/37 断言通过** → `reports/sign_matrix.md` / `.json` |
| `run_proof_ui.mjs` | Playwright + Chromium 真实页面：武装末页→打开 `/contract`→检查点 A 读数（页脚 401、row-1 可见、未完成横幅、全量分布、400 行、末批 pending）→打开原文→**第二窗口** `/scenario` 受理 #201 更正释放末页→检查点 B（封存 V0、#201 表格仍属 V0、漂移对账）→页面导出审计→页面内甲/乙签收→截图 | **26/26 断言通过** → `reports/ui_proof.md` / `.json` + 截图 + CSV |
| `run_all.sh` | 按需启动后端(:8000)与 Vite(:5173)，依次跑上面两个脚本 | — |
| `stop_backend.py` | 按 `/proc` 精确停止本任务启动的 uvicorn（避免 `pkill -f` 自匹配） | — |

## 一键复现

```bash
# 后端依赖（仓库自带 .venv 已安装 fastapi/uvicorn）
cd /workspace/backend && .venv/bin/pip install -r requirements.txt   # 首次
# 前端依赖
cd /workspace/frontend && npm ci
# 验证套件的浏览器（Node 版 Playwright，装在 verify/node_modules）
cd /workspace/verify && npm install && npx playwright install chromium
# 运行（服务已在运行时不会重复启动）
chmod +x run_all.sh && ./run_all.sh
```

本容器为 **arm64 Debian 12 且无 root**，Chromium 缺少系统库与中文字体时，
已用 `apt-get download` + `dpkg-deb -x` 解包到 `chromelibs/root`
（libnss3/libnspr4/libatk/libgbm/libdrm/libXi/libwayland 等），
并把文泉驿字体装入 `~/.local/share/fonts`；`run_proof_ui.mjs` 会自动把
`chromelibs/root/*/aarch64-linux-gnu` 注入浏览器 `LD_LIBRARY_PATH`。
在标准 Playwright 镜像（`npx playwright install-deps`）或已有中文字体的环境中可忽略。

## 场景固定数据（每次脚本先 `POST /api/progressive/scenario/prepare` 重置）

- 合同模块恰好 **401** 条：`CONT-0001..CONT-0401`；第 1 条为待确认可办理，
  **第 201 条（CONT-0201）为更正锚点**，初始在待审集合。
- 开轮快照版本 **V0（D0）**：草稿 15 / 待确认 251 / 已确认 126 / 已撤回 9（合计 401）。
- 第 201 条更正 `CORR-201-0001`（乙办理）后为 **D1**：草稿 15 / 待确认 250 / 已确认 127 / 已撤回 9。
  总条数始终 401，但待审 −1、已审 +1——必须逐成员版本对账，不能用相同总数掩盖多算/漏算。
- 分页：每批 100 条，共 5 批；第 5 批（仅 id=401）由闸门 `contract-last` 故意停住，
  更正提交时以 `correction:CORR-201` 释放（也可用 `POST /scenario/release-stall`）。

## 版本与签收语义（自洽的两条结案路径）

- 轮次 `R-YYYYMMDD-####` 开轮即钉住成员快照（`snapshot_hash`），分批只从快照读数；
  全部批次到达且服务端核对批次序号/成员并集/去重后才允许封存。
- 版本产物：`V0` 开轮原版；`C1` 第 201 条更正增量（V0 名册仅替换 #201 状态）；
  `V1` 未签整轮被乙接手时按实时数据重基的全量版本。
- 授权固定在后端 `GRANTS`：
  - **甲** `AUTH-JIA-HISTORICAL-ROUND`：旧轮原版 V0 的历史签收权，可 `closure` 核销 V0（一轮一次）；
    其首批第一页阅读可通过 `/rounds/{id}/evidence` 留存为证据。
  - **乙** `AUTH-YI-ONE-CORRECTION`：本轮一次更正权，可签 `C1`（correction）或对重基 `V1` 做 `closure`（二选一的结案路径）。
- 同一轮 `closure` 核销只允许一次：重复/他人越权返回 409/403；更正签收是独立增量签收，不占核销名额。
- 每份 `GET /api/progressive/rounds/{id}/export?version=V0|C1|V1` 都从**已封存版本名册**生成
  CSV（含成员 id、合同编号、状态、审查归属、签收人、是否结案导出），
  保证最终统计、页面可见状态、同筛选导出属于同一数据版本。

## 证据文件索引

- `reports/ui_proof.md`：浏览器请求时序表（含各批相对起始时间与耗时）、检查点 A/B/C 页面读数、
  第二窗口控制台读数、5 份导出审计、签收台账、26 项断言。
- `reports/ui_proof.json`：上述全部结构化原始读数与网络记录。
- `reports/ui_A_stall_top.png`：末页停顿时首屏（401/分布/未完成横幅/80% 进度/首行 CONT-0001 在首屏）。
- `reports/ui_A_row1.png`、`ui_A_text_modal.png`：首行元素与未齐时查看原文弹窗。
- `reports/ui_window2_console.png`：第二窗口 `/scenario` 受理更正。
- `reports/ui_B_sealed_top.png`、`ui_B_row201.png`：恢复后封存 V0 与 #201 的 V0 归属读数。
- `reports/ui_C_closed_panel.png`：甲核销 V0 + 乙签 C1 的台账、漂移对账、末批 1965ms 等待与释放来源。
- `reports/sign_matrix.md`：C0/A1/A2/B 四用例的时序、台账、导出审计与 37 项断言。
- `reports/ui_proof_*.csv`：浏览器实际下载的版本导出（签收前/后、页头导出）。
