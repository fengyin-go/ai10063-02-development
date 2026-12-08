# 渐进统计慢末页 · 真实页面读数与请求时序取证报告

- 生成时间：2026-12-08T19:07:27.929Z
- 页面：http://127.0.0.1:5173/contract ；API：http://127.0.0.1:8000
- 浏览器：159.0.8154.6（Playwright Chromium，arm64 本地依赖前缀）
- 场景准备：401 条合同，#201=CONT-0201 初始「待确认」；D0 分布 草稿 15 / 待确认 251 / 已确认 126 / 已撤回 9
- 断言通过：**26/26**

## 1. 请求时序（浏览器实际网络记录）

| 相对开始(ms) | 窗口 | 方法 | 路径 | 状态 | 耗时(ms) | 备注 |
| ---: | --- | --- | --- | ---: | ---: | --- |
| 0 | window1-workbench | GET | `/src/api/progressive.ts` | 200 | 2 |  |
| 2 | window1-workbench | GET | `/src/api/backend-service.ts` | 200 | 1 |  |
| 3 | window1-workbench | GET | `/src/api/client.ts` | 200 | 12 |  |
| 58 | window1-workbench | GET | `/api/progressive/scenario/status` | 200 | 38 |  |
| 58 | window1-workbench | POST | `/api/progressive/rounds` | 200 | 89 |  |
| 148 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/batches/0` | 200 | 172 |  |
| 331 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/batches/1` | 200 | 141 |  |
| 488 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/batches/2` | 200 | 152 |  |
| 655 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/batches/3` | 200 | 189 |  |
| 863 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/batches/4` | 200 | 2542 |  |
| 1646 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001` | 200 | 52 |  |
| 2648 | window1-workbench | GET | `/api/contract/1` | 200 | 23 |  |
| 2884 | window2-console | GET | `/src/api/progressive.ts` | 200 | 3 |  |
| 2885 | window2-console | GET | `/src/api/backend-service.ts` | 200 | 2 |  |
| 2886 | window2-console | GET | `/src/api/client.ts` | 200 | 1 |  |
| 2915 | window2-console | GET | `/api/progressive/scenario/status` | 200 | 48 |  |
| 3063 | window2-console | POST | `/api/progressive/scenario/correct-anchor` | 200 | 236 |  |
| 3146 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001` | 200 | 53 |  |
| 3301 | window2-console | GET | `/api/progressive/scenario/status` | 200 | 21 |  |
| 3412 | window1-workbench | POST | `/api/progressive/rounds/R-20261209-0001/seal` | 200 | 143 |  |
| 4646 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001` | 200 | 36 |  |
| 5076 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/export?version=V0` | 200 | 35 |  |
| 5176 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/export?version=C1` | 200 | 27 |  |
| 5254 | window1-workbench | POST | `/api/progressive/rounds/R-20261209-0001/sign` | 200 | 223 |  |
| 5639 | window1-workbench | POST | `/api/progressive/rounds/R-20261209-0001/sign` | 200 | 260 |  |
| 6829 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/export?version=V0` | 200 | 41 |  |
| 6945 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/export?version=C1` | 200 | 26 |  |
| 7009 | window1-workbench | GET | `/api/progressive/rounds/R-20261209-0001/export?version=V0` | 200 | 29 |  |

## 2. 检查点 A：末页故意停住时的实际页面读数

- 页脚原文：**共 401 条合同管理记录**（旧全页循环此时应为「共 0 条」且无首行）
- 轮次：R-20261209-0001；成员核对：400/401 成员 · 去重 400；批次进度：批次 4/5（80%）
- 横幅 testid=round-banner-incomplete：统计轮次 R-20261209-0001 汇总未完成 已收批次 4/5（400/401 条）， 末批在途不遮挡首条记录；全量分布取自开轮快照 V0，可先查看原文与办理，齐备封存后再提交统计复核。
- 表格已渲染行数：**400**；row-401 存在：false
- 首行 row-1：status=待确认，visible=true，rect={"x":258,"y":644,"w":1138,"h":110}
- 首行读数：渐进演练合同第001号 上海云启数据股份有限公司 2026-10-02 CONT-0001 李四 V2.0 401条渐进统计演练固定数据 · 第1条 待确认 查看原文 登记合同 提交确认 撤回记录
- 首行「查看原文」按钮存在/可见：true/true

### 全量状态分布（开轮快照，首屏即可见）

| 状态 | 页面计数 |
| --- | ---: |
| 草稿 | 15 |
| 待确认 | 251 |
| 已确认 | 126 |
| 已撤回 | 9 |

### 批次时序表（页面内读数）

| 批次 | 状态 | 客户端耗时(ms) | 页面文本 |
| --- | --- | ---: | --- |
| batch-row-0 | done | 175 | 第 1/5 批 1–100 已到达（100 条） 175 ms — — |
| batch-row-1 | done | 152 | 第 2/5 批 101–200 已到达（100 条） 152 ms — — |
| batch-row-2 | done | 168 | 第 3/5 批 201–300 已到达（100 条） 168 ms — — |
| batch-row-3 | done | 202 | 第 4/5 批 301–400 已到达（100 条） 202 ms — — |
| batch-row-4 | pending |  | 第 5/5 批 401–401 等待中… — — — |

### 原文查看（汇总未齐先看原文）

- 弹窗 testid=contract-text-modal 已打开；正文长度 118 字；节选：第1条 合同原文（渐进统计演练固定文本）：本合同为合同工作台401条场景的第1号记录，约定标的、价款、付款节点、交付与验收、违约责任及保密义务；在统计末批尚未返回时，审查员可先打开本原文并办理，轮次统计以封存版本为准，不与在途分页混用。…
- 截图：`reports/ui_A_row1.png`、`reports/ui_A_stall_top.png`、`reports/ui_A_text_modal.png`

## 3. 另一窗口提交 #201 更正（恢复末页）

- 第二窗口：http://127.0.0.1:5173/scenario，填入轮次 R-20261209-0001，办理人 乙
- 控制台结果：更正 CORR-201-0001 已受理：#201 待确认 → 已确认（办理人 乙，数据版本 V1）；释放闸门 ["contract-last"]；轮次 R-20261209-0001 已挂接 C1。
- 截图：`reports/ui_window2_console.png`

## 4. 检查点 B：末批恢复、轮次封存后的同一版本读数

- 页脚：**共 401 条合同管理记录**；轮次 R-20261209-0001 · 已加载 401 行 · 版本 V0
- 横幅：轮次成员已齐备并封存：版本 V0（401 名成员） 快照哈希 49f60c59be42c199；统计、页面可见状态与版本导出同属该版本，可在下方签收核销。
- 成员核对：401/401 成员 · 去重 401；表格行数：401；row-401 存在：true
- 表格中 #201 归属状态（首批/前批钉住的 V0 读数）：**待确认**
- 版本漂移对账提示：版本漂移对账（首屏归属版本可解释本次办理）： 合同 #201（CONT-0201）：轮次快照为「待确认」，实时数据为「已确认」 更正 CORR-201-0001：#201 待确认 → 已确认（办理人 乙，2026-12-09T03:07:23.830+08:00） 两个版本总条数均为 401，但待审/已审成员发生迁移；逐成员名册对账才能发现一条多算、一条漏算。

### 恢复后状态分布（封存版本 V0）

| 状态 | 页面计数 |
| --- | ---: |
| 草稿 | 15 |
| 待确认 | 251 |
| 已确认 | 126 |
| 已撤回 | 9 |

### 末批时序（页面读数）

- batch-row-4 state=done data-ms=2559
- 文本：第 5/5 批 401–401 已到达（1 条） 2559 ms 2327 ms correction:CORR-201
- 截图：`reports/ui_B_sealed_top.png`、`reports/ui_B_row201.png`

## 5. 同筛选版本导出审计

| 导出 | 来源 | 行数 | 编号1..401 | 编号哈希 | #201状态 | #201签收人 | 结案 | 状态分布 |
| --- | --- | ---: | --- | --- | --- | --- | --- | --- |
| 页面导出 V0（签收前） | browser-download:R-20261209-0001-V0.csv | 401 | true | 2f6d0994f30b39c6 | 待确认 | （空） | 否 | 15/251/126/9 |
| 页面导出 C1（签收前） | browser-download:R-20261209-0001-C1.csv | 401 | true | 2f6d0994f30b39c6 | 已确认 | （空） | 否 | 15/250/127/9 |
| 签收后 V0 导出 | browser-download:R-20261209-0001-V0.csv | 401 | true | 2f6d0994f30b39c6 | 待确认 | 甲 | 是 | 15/251/126/9 |
| 签收后 C1 导出 | browser-download:R-20261209-0001-C1.csv | 401 | true | 2f6d0994f30b39c6 | 已确认 | 乙 | 否 | 15/250/127/9 |
| 页头「导出清单」按钮（结案版本） | browser-download:R-20261209-0001-V0.csv | 401 | true | 2f6d0994f30b39c6 | 待确认 | 甲 | 是 | 15/251/126/9 |

## 6. 页面内签收（甲先签 V0 核销 → 乙另签 C1）

- 结案横幅：本轮已核销结案：甲 签收版本 V0 同一轮只允许核销一次；结案导出即版本 V0 的成员名册，后续更正走独立增量签收。
- 签收台账实际读数：
  - 1 甲 AUTH-JIA-HISTORICAL-ROUND V0（R-20261209-0001-V0） 整轮核销 2026-12-09T03:07:26.024+08:00 甲 按授权对 V0 办理统计复核核销
  - 2 乙 AUTH-YI-ONE-CORRECTION C1（R-20261209-0001-C1） 更正签收 2026-12-09T03:07:26.405+08:00 乙 依本轮一次更正授权签署更正增量 C1
- 签收人列：甲 → 乙
- 最终截图：`reports/ui_C_closed_panel.png`

## 7. 页面错误

- pageerror：无
- console error：无

## 8. 断言清单

- [x] 检查点A 页脚显示共 401 条合同管理记录（不是 0）
- [x] 检查点A 首条 row-1 真实可见且状态为待确认
- [x] 检查点A 首行提供「查看原文」按钮且可见
- [x] 检查点A 未完成横幅明确标识「汇总未完成」
- [x] 检查点A 全量状态分布首屏可见且等于 D0
- [x] 检查点A 表格已渲染前 400 行而 row-401 尚未到达
- [x] 检查点A 末批行处于 pending（最后一页故意停住）
- [x] 原文弹窗在汇总未齐时可打开并包含合同原文
- [x] 从页面读数取得裸轮次编号
- [x] 第二窗口轮次输入框回填正确
- [x] 第二窗口更正受理成功（CORR-201，待确认→已确认，操作人乙）
- [x] 恢复后页脚仍为共 401 条合同管理记录
- [x] 恢复后横幅显示成员齐备并封存 V0
- [x] 恢复后表格 401 行且 row-401 到达
- [x] 恢复后可见状态分布与封存 V0（D0）一致
- [x] 首屏归属版本保持 V0：表格 #201 仍显示更正前「待确认」
- [x] 漂移对账明确解释 #201 已在实时数据移至已确认
- [x] 末批页面时序行变为 done 且记录 correction:CORR-201 释放来源
- [x] 页面 V0 导出 401 个连续编号且 #201=待确认（与首屏/统计同版本）
- [x] 页面 C1 导出 401 个连续编号且 #201=已确认（更正增量版本）
- [x] 页面签收后台账顺序为 甲/V0/整轮核销 → 乙/C1/更正签收
- [x] 结案横幅显示甲与 V0（同一轮唯一核销）
- [x] 签收后 V0 导出 #201=待确认、签收人甲、结案=是
- [x] 签收后 C1 导出 #201=已确认、签收人乙
- [x] 页头导出与甲结案 V0 同一版本（编号哈希一致、#201 甲结案）
- [x] 浏览器无未捕获页面错误
