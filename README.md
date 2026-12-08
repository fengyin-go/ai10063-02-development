# AI 智能合同审查台

AI 识别合同条款并标注风险点，支持人工复核与审查批次管理。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 合同登记 | `contract` | 合同登记 | 合同名称、签署方、签署日期 |
| 条款字典 | `clause_dict` | 条款字典 | 条款类别、判定说明、风险等级 |
| 风险标注 | `risk_label` | 风险标注 | 风险类别、标注依据、涉及条款 |
| 审查记录 | `review_log` | 审查记录 | 审查编号、审查人员、审查日期 |
| 审查批次 | `review_batch` | 审查批次 | 批次编号、进入日期、合同范围 |
| 审查规则 | `rule_dict` | 审查规则 | 规则名称、适用类别、生效日期 |
| 比对报告 | `compare_report` | 比对报告 | 原合同号、新合同号、差异摘要 |
| 签署人审核 | `signer_audit` | 签署人审核 | 签署人名称、审核结果、审核日期 |
| 法规库维护 | `law_library` | 法规库维护 | 法规编号、生效日期、适用范围 |
| 合规检查 | `compliance` | 合规检查 | 检查项名称、合规结果、检查日期 |
| 审查统计 | `review_stats` | 审查统计 | 统计周期、风险分布、审查通过 |
| 修订建议 | `revision` | 修订建议 | 建议编号、涉及条款、修订内容 |
| 归档管理 | `archive` | 归档管理 | 归档编号、归档日期、合同范围 |
| 通知模板 | `notify_tmpl` | 通知模板 | 模板名称、通知类型、触发条件 |
| 访问控制 | `access_ctrl1` | 访问控制 | 角色名称、模块范围、数据边界 |
| 操作日志 | `audit_log` | 操作日志 | 操作用户、操作模块、操作时间 |
| 规则版本 | `rule_ver` | 规则版本 | 版本编号、生效日期、变更说明 |
| 版本发布 | `release_mgmt` | 版本发布 | 发布说明、审核人员、回退版本 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 工作台使用

分类器在本机用带标签的反馈样本构建 TF-IDF 向量，按余弦相似度寻找邻近样本。样本不足或类别分数接近时转人工复核，复核记录会进入后续预测。无需模型密钥。

## 合同工作台 · 渐进统计与统计轮次核销

`/contract`（合同管理）新增**渐进统计轮次**能力，解决「401 条记录、最后一页停住时旧前端要拉完全部页才渲染，页面显示共 0 条、首条不可见」的问题：

- **首批即办理**：开轮 `POST /api/progressive/rounds` 立即返回全量总数与钉住快照的状态分布；前端按每批 100 条逐批渲染，首批（CONT-0001）到达即可见、可点「查看原文」、可办理，末批在途只在状态条标注「汇总未完成 4/5（400/401）」。
- **同一数据版本**：轮次开轮钉住成员快照（`snapshot_hash`），分批只从快照读数；全部批次到达且服务端核对批次序号、成员并集、去重后才能 `POST /api/progressive/rounds/{id}/seal` 封存版本（`V0` 原版 / `C1` 更正增量 / `V1` 更正后重基）。统计卡、状态分布、页面行、版本 CSV 导出全部取自同一封存版本。
- **更正与双签**：第 201 条更正（待确认→已确认）在首批已读、末批未到时受理，产生 `CORR-201-xxxx` 与 C1；固定授权甲（旧轮 V0 历史签收权，可核销原版）、乙（本轮一次更正权，可另签 C1 或接手未签整轮签 V1）。同一轮 `closure` 核销仅一次，重复/越权返回 409/403；`GET /api/progressive/rounds/{id}/export?version=V0|C1|V1` 导出含成员编号与实际签收人的名册。
- **慢末页演练**：`POST /api/progressive/scenario/prepare`（重置 401 条固定场景）、`/scenario/arm-stall`（武装末页闸门）、`/scenario/release-stall`、`/scenario/correct-anchor`（跨窗口更正并释放末页）；页面内嵌「渐进统计演练控制台」，独立控制台路由 `/scenario` 可在另一窗口操作。

完整请求时序、真实页面读数、甲/乙签收顺序交换与导出成员审计由 `verify/` 下脚本复现，证据见 `verify/reports/`（`sign_matrix.md` 37/37 断言、`ui_proof.md` 26/26 断言 + 截图 + CSV）：

```bash
cd verify && ./run_all.sh        # 启动服务并运行两套取证
```

核心后端实现：`backend/app/progressive.py`（轮次/版本/闸门/授权/签收/导出）、`backend/app/routers/progressive.py`；前端：`frontend/src/composables/useProgressiveRound.ts`、`frontend/src/api/progressive.ts`、`frontend/src/views/WorkbenchView.vue`（仅 `contract` 模块开启 `progressive: true`，其余 17 个模块保持原加载逻辑）、`frontend/src/components/ScenarioConsolePanel.vue`。

