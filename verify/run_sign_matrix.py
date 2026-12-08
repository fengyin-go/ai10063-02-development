#!/usr/bin/env python3
"""甲/乙签收顺序矩阵 + 轮次齐备性闸门验证。

运行：python3 run_sign_matrix.py
产出：reports/sign_matrix.json / sign_matrix.md
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib_scenario import (  # noqa: E402
    BASE, Client, ApiError, REPORT_DIR,
    audit_export, export_rows, live_export_rows, run_incomplete_window,
    write_report, now_iso,
)

EXPECT_D0 = {"草稿": 15, "待确认": 251, "已确认": 126, "已撤回": 9}
EXPECT_D1 = {"草稿": 15, "待确认": 250, "已确认": 127, "已撤回": 9}

results: list[dict] = []
checks: list[dict] = []


def check(name: str, ok: bool, detail: object = None) -> bool:
    checks.append({"check": name, "ok": bool(ok), "detail": detail})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" :: {detail}" if detail is not None and not ok else ""))
    if not ok:
        raise AssertionError(f"断言失败：{name} :: {detail}")
    return True


def sign(cli: Client, rid: str, signer: str, version: str, kind: str, note: str = ""):
    return cli.post(f"/api/progressive/rounds/{rid}/sign",
                    {"signer": signer, "version": version, "kind": kind, "note": note})


def case_completeness_gate(cli: Client) -> dict:
    print("\n=== 用例 C0：汇总未齐时封存/签收必须被拒绝 ===")
    cli.post("/api/progressive/scenario/prepare", {"count": 401, "anchor_id": 201})
    _, rnd, _ = cli.post("/api/progressive/rounds", {"filters": {}, "size": 100})
    rid = rnd["round_id"]
    cli.get(f"/api/progressive/rounds/{rid}/batches/0")  # 只到首批
    seal_err = cli.expect_error(
        lambda: cli.post(f"/api/progressive/rounds/{rid}/seal", {"base": "pinned"}),
        status=409)
    detail = seal_err["detail"]
    check("未齐封存返回409", seal_err["status"] == 409, seal_err)
    check("指明缺失批次 1-4", detail.get("missing_batches") == [1, 2, 3, 4],
          detail.get("missing_batches"))
    check("已收集100/401", detail.get("collected") == 100 and detail.get("expected") == 401,
          {k: detail.get(k) for k in ("collected", "expected")})
    sign_err = cli.expect_error(
        lambda: sign(cli, rid, "甲", "V0", "closure"), status=409)
    check("未封存先签收返回409", sign_err["status"] == 409, sign_err)
    return {"case": "C0-completeness-gate", "round_id": rid,
            "seal_error": seal_err, "sign_error": sign_err}


def case_a1_jia_first(cli: Client) -> dict:
    print("\n=== 用例 A1：甲先交齐原版 V0 并核销 → 乙另签更正 C1 ===")
    w = run_incomplete_window(cli)
    rid = w["round_id"]
    gh = w["last_reading"]["gate_hold"]
    check("末批确实在更正后才返回且发生等待",
          gh["held"] and gh.get("wait_ms", 0) > 300
          and gh.get("released_by") == "correction:CORR-201",
          gh)
    check("更正把201从待确认移到已确认",
          w["correction"]["correction"]["from_status"] == "待确认"
          and w["correction"]["correction"]["to_status"] == "已确认",
          w["correction"]["correction"])

    _, seal, seal_ms = cli.post(f"/api/progressive/rounds/{rid}/seal", {"base": "pinned"})
    v0 = seal["version"]
    check("V0 封存成员401", len(v0["member_ids"]) == 401, len(v0["member_ids"]))
    check("V0 分布=开轮原版 D0", v0["distribution"]["by_status"] == EXPECT_D0,
          v0["distribution"]["by_status"])

    _, s_jia, jia_ms = sign(cli, rid, "甲", "V0", "closure",
                            "甲作为旧轮汇总签收人交齐原版统计，办理本轮唯一一次核销")
    check("甲签收V0成功且为第1条签收", s_jia["sign"]["seq"] == 1
          and s_jia["sign"]["kind"] == "closure", s_jia["sign"])
    check("轮次结案版本=V0/签收人=甲",
          s_jia["round"]["closed_version"] == "V0"
          and s_jia["round"]["closing_signer"] == "甲",
          {"closed": s_jia["round"]["closed_version"], "by": s_jia["round"]["closing_signer"]})

    dup_jia = cli.expect_error(lambda: sign(cli, rid, "甲", "V0", "closure"), status=409)
    check("甲重复核销同一轮被拒(409)", dup_jia["status"] == 409, dup_jia["detail"])
    yi_v0_closed = cli.expect_error(lambda: sign(cli, rid, "乙", "V0", "closure"), status=409)
    check("甲结案后乙再签同一轮被一次核销规则拦截(409)",
          yi_v0_closed["status"] == 409
          and yi_v0_closed["detail"].get("already_closing_signer") == "甲",
          yi_v0_closed["detail"])

    _, s_yi, yi_ms = sign(cli, rid, "乙", "C1", "correction",
                          "乙依本轮一次更正授权，另签第201条更正增量")
    check("乙签C1更正成功且为第2条签收", s_yi["sign"]["seq"] == 2
          and s_yi["sign"]["kind"] == "correction"
          and s_yi["sign"]["version"] == "C1", s_yi["sign"])
    dup_yi_c1 = cli.expect_error(lambda: sign(cli, rid, "乙", "C1", "correction"), status=409)
    check("乙重复签C1被拒(409)", dup_yi_c1["status"] == 409, dup_yi_c1["detail"])

    v0_rows = export_rows(cli, rid, "V0")
    c1_rows = export_rows(cli, rid, "C1")
    v0_audit = audit_export(v0_rows)
    c1_audit = audit_export(c1_rows)
    check("V0导出401个连续成员编号", v0_audit["ids_equal_1_401"], v0_audit)
    check("C1导出401个连续成员编号", c1_audit["ids_equal_1_401"], c1_audit)
    check("V0导出#201仍为待确认/签收人甲/结案",
          v0_audit["anchor_201"]["status"] == "待确认"
          and v0_audit["anchor_201"]["signer"] == "甲"
          and v0_audit["anchor_201"]["closing"] == "是", v0_audit["anchor_201"])
    check("C1导出#201为已确认/签收人乙/非结案",
          c1_audit["anchor_201"]["status"] == "已确认"
          and c1_audit["anchor_201"]["signer"] == "乙"
          and c1_audit["anchor_201"]["closing"] == "否", c1_audit["anchor_201"])
    check("C1分布=更正后D1", c1_audit["status_counts"] == EXPECT_D1, c1_audit["status_counts"])

    live = live_export_rows(cli)
    live_audit = audit_export(live, id_col="id", status_col="status")
    check("同筛选实时导出成员集合仍是1..401", live_audit["ids_equal_1_401"], live_audit)
    check("实时导出#201=已确认（与C1/V1同版本内容）",
          live_audit["anchor_201"]["status"] == "已确认", live_audit["anchor_201"])

    final_state = s_yi["round"]
    return {"case": "A1-jia-then-yi", "window": w, "signs": final_state["signs"],
            "closed_version": final_state["closed_version"],
            "closing_signer": final_state["closing_signer"],
            "exports": {"V0": v0_audit, "C1": c1_audit, "live": live_audit},
            "negative": {"dup_jia_v0": dup_jia, "yi_v0_after_jia_close": yi_v0_closed,
                         "dup_yi_c1": dup_yi_c1}}


def case_a2_yi_first_swapped(cli: Client) -> dict:
    print("\n=== 用例 A2：交换签收顺序——乙先签 C1 更正，甲后签 V0 原版核销 ===")
    w = run_incomplete_window(cli)
    rid = w["round_id"]
    cli.post(f"/api/progressive/rounds/{rid}/seal", {"base": "pinned"})

    # 轮次已封存但尚未签收：乙试图核销甲的原版 V0，应被授权矩阵拒绝（403）。
    yi_v0_unclosed = cli.expect_error(
        lambda: sign(cli, rid, "乙", "V0", "closure"), status=403)
    check("未结案时乙签甲的原版V0被授权拒绝(403)",
          yi_v0_unclosed["status"] == 403, yi_v0_unclosed["detail"])

    _, s_yi, _ = sign(cli, rid, "乙", "C1", "correction", "顺序交换：乙先签更正")
    check("交换后第1条签收=乙/C1/correction",
          s_yi["sign"]["seq"] == 1 and s_yi["sign"]["signer"] == "乙"
          and s_yi["sign"]["version"] == "C1", s_yi["sign"])

    _, s_jia, _ = sign(cli, rid, "甲", "V0", "closure", "顺序交换：甲随后交齐原版并核销")
    check("交换后第2条签收=甲/V0/closure 且轮次结案",
          s_jia["sign"]["seq"] == 2 and s_jia["sign"]["signer"] == "甲"
          and s_jia["round"]["closed_version"] == "V0",
          {"sign": s_jia["sign"], "closed": s_jia["round"]["closed_version"]})

    dup_jia = cli.expect_error(lambda: sign(cli, rid, "甲", "V0", "closure"), status=409)
    dup_yi = cli.expect_error(lambda: sign(cli, rid, "乙", "C1", "correction"), status=409)
    check("交换顺序后重复核销仍被拒", dup_jia["status"] == 409 and dup_yi["status"] == 409)

    v0_audit = audit_export(export_rows(cli, rid, "V0"))
    c1_audit = audit_export(export_rows(cli, rid, "C1"))
    check("顺序交换不改变版本内容：V0 #201待确认/甲结案",
          v0_audit["anchor_201"]["status"] == "待确认"
          and v0_audit["anchor_201"]["signer"] == "甲"
          and v0_audit["anchor_201"]["closing"] == "是", v0_audit["anchor_201"])
    check("顺序交换不改变版本内容：C1 #201已确认/乙签收",
          c1_audit["anchor_201"]["status"] == "已确认"
          and c1_audit["anchor_201"]["signer"] == "乙", c1_audit["anchor_201"])
    return {"case": "A2-yi-then-jia-swapped", "window": w,
            "signs": s_jia["round"]["signs"],
            "closed_version": s_jia["round"]["closed_version"],
            "closing_signer": s_jia["round"]["closing_signer"],
            "exports": {"V0": v0_audit, "C1": c1_audit},
            "negative": {"yi_v0_unclosed_forbidden": yi_v0_unclosed,
                         "dup_jia_v0": dup_jia, "dup_yi_c1": dup_yi}}


def case_b_yi_takeover(cli: Client) -> dict:
    print("\n=== 用例 B：乙接手未签整轮 → 重基 V1 并核销结案；甲保留首屏证据 ===")
    w = run_incomplete_window(cli)
    rid = w["round_id"]
    check("甲的首屏证据已落档（第0批100个成员）",
          w["evidence"] is not None and len(w["evidence"]["ids"]) == 100
          and w["evidence"]["witness"] == "甲", w["evidence"])

    _, seal, _ = cli.post(f"/api/progressive/rounds/{rid}/seal", {"base": "current"})
    v1 = seal["version"]
    check("重基 V1 成员401且分布=更正后 D1",
          len(v1["member_ids"]) == 401
          and v1["distribution"]["by_status"] == EXPECT_D1,
          {"n": len(v1["member_ids"]), "dist": v1["distribution"]["by_status"]})
    check("V0 基线同时落档（供甲的原版证据回查）",
          "V0" in seal["round"]["versions"], list(seal["round"]["versions"]))

    _, s_yi, _ = sign(cli, rid, "乙", "V1", "closure",
                      "整轮尚未签收，乙以本轮一次更正授权接手，按更正后版本核销整轮")
    check("乙签收V1成功并结案",
          s_yi["sign"]["signer"] == "乙" and s_yi["sign"]["version"] == "V1"
          and s_yi["round"]["closed_version"] == "V1"
          and s_yi["round"]["closing_signer"] == "乙",
          {"sign": s_yi["sign"], "closed": s_yi["round"]["closed_version"]})

    jia_after = cli.expect_error(lambda: sign(cli, rid, "甲", "V0", "closure"), status=409)
    check("甲再签同一轮被拒：轮次已由乙核销一次",
          jia_after["status"] == 409
          and jia_after["detail"].get("already_closing_signer") == "乙"
          and jia_after["detail"].get("already_closed_version") == "V1",
          jia_after["detail"])
    yi_dup = cli.expect_error(lambda: sign(cli, rid, "乙", "V1", "closure"), status=409)
    check("乙重复核销 V1 被拒", yi_dup["status"] == 409, yi_dup["detail"])
    jia_c1 = cli.expect_error(lambda: sign(cli, rid, "甲", "C1", "correction"), status=403)
    check("甲无更正签收授权(403)", jia_c1["status"] == 403, jia_c1["detail"])

    v1_audit = audit_export(export_rows(cli, rid, "V1"))
    v0_audit = audit_export(export_rows(cli, rid, "V0"))
    check("结案导出 V1：401编号、#201已确认、签收人乙、结案=是",
          v1_audit["ids_equal_1_401"] and v1_audit["anchor_201"]["status"] == "已确认"
          and v1_audit["anchor_201"]["signer"] == "乙"
          and v1_audit["anchor_201"]["closing"] == "是", v1_audit["anchor_201"])
    check("原版 V0 导出保留：#201待确认、无签收人、非结案（甲首屏证据对应版本）",
          v0_audit["anchor_201"]["status"] == "待确认"
          and v0_audit["anchor_201"]["signer"] == ""
          and v0_audit["anchor_201"]["closing"] == "否", v0_audit["anchor_201"])
    live = audit_export(live_export_rows(cli), id_col="id", status_col="status")
    check("实时同筛选导出与结案 V1 内容一致（#201已确认，编号集合相同）",
          live["id_set_sha"] == v1_audit["id_set_sha"]
          and live["anchor_201"]["status"] == "已确认",
          {"live": live["anchor_201"], "v1": v1_audit["anchor_201"],
           "sha": [live["id_set_sha"], v1_audit["id_set_sha"]]})

    _, state, _ = cli.get(f"/api/progressive/rounds/{rid}")
    return {"case": "B-yi-takeover-v1", "window": w,
            "signs": state["signs"], "evidence": state["evidence"],
            "closed_version": state["closed_version"],
            "closing_signer": state["closing_signer"],
            "exports": {"V1": v1_audit, "V0": v0_audit, "live": live},
            "negative": {"jia_v0_after_close": jia_after, "yi_v1_dup": yi_dup,
                          "jia_c1_forbidden": jia_c1}}


def render_markdown(payload: dict) -> str:
    L: list[str] = []
    L.append("# 甲/乙签收顺序与统计轮次矩阵 · 验证报告\n")
    L.append(f"- 生成时间：{now_iso()}")
    L.append(f"- 后端：`{BASE}`")
    L.append(f"- 断言通过：**{sum(1 for c in payload['checks'] if c['ok'])}/{len(payload['checks'])}**\n")
    L.append("## 固定数据版本\n")
    L.append("| 版本 | 草稿 | 待确认(待审) | 已确认(已审) | 已撤回 | 合计 | #201 |")
    L.append("| --- | ---: | ---: | ---: | ---: | ---: | --- |")
    L.append("| D0 开轮快照 V0 | 15 | 251 | 126 | 9 | 401 | 待确认 |")
    L.append("| D1 #201更正后 C1/V1 | 15 | 250 | 127 | 9 | 401 | 已确认 |")
    L.append("\n总条数两次都是 401，但待审 -1、已审 +1：版本名册逐成员对账才能识别，"
              "不能用相同总数掩盖一条多算、一条漏算。\n")

    for case in payload["cases"]:
        L.append(f"\n## {case['case']}\n")
        w = case.get("window")
        if w:
            L.append(f"- 轮次：`{w['round_id']}`，批次大小 {w['open']['size']}，"
                     f"批次数 {w['open']['batch_count']}，快照哈希 `{w['open']['snapshot_hash'][:16]}`")
            lb = w["last_reading"]
            gh = lb["gate_hold"]
            L.append("\n### 请求时序（末页停顿窗口）\n")
            L.append("| 事件 | 客户端耗时(ms) | 备注 |")
            L.append("| --- | ---: | --- |")
            for i in sorted(w["batch_readings"]):
                b = w["batch_readings"][i]
                L.append(f"| 批次 {i+1}/{w['open']['batch_count']} 返回 | {b['client_ms']} | "
                         f"{b['item_count']} 条，首条 id={b['first_id']}（{b['first_row']['status']}） |")
            L.append(f"| **末批 {lb['index']+1} 发起（挂起）** | 线程总耗时 {lb['thread_ms']} | "
                     f"等待闸门 {gh.get('wait_ms')} ms，释放者 `{gh.get('released_by')}` |")
            c = w["correction"]["correction"]
            L.append(f"| 另一窗口受理 #{c['contract_id']} 更正 | {w.get('correction_ms', '—')} | "
                     f"{c['from_status']} → {c['to_status']}，操作人 {c['operator']}，"
                     f"释放闸门 {w['correction'].get('gate_released')} |")
            L.append(f"| 末批恢复返回 | {lb['client_ms']} | {lb['item_count']} 条，"
                     f"记录的 held={lb['gate_hold'].get('held')} |")
            L.append("")
        L.append("\n### 签收台账（实际签收人）\n")
        L.append("| seq | 签收人 | 授权 | 版本 | 类型 | 时间 |")
        L.append("| ---: | --- | --- | --- | --- | --- |")
        for s in case.get("signs", []):
            L.append(f"| {s['seq']} | {s['signer']} | `{s['grant_id']}` | {s['version']} "
                     f"({s['version_id']}) | {s['kind']} | {s['at']} |")
        if case.get("closed_version"):
            L.append(f"\n**本轮唯一核销：版本 `{case['closed_version']}`，结案签收人：{case['closing_signer']}。**\n")
        if case.get("evidence"):
            for e in case["evidence"]:
                L.append(f"- 证据 {e['evidence_id']}：{e['witness']} 留存 {e['batch_label']} "
                         f"共 {len(e['ids'])} 个成员编号，批次哈希 `{e['batch_hash'][:16]}`")
        L.append("\n### 导出成员审计\n")
        L.append("| 导出 | 行数 | 编号连续1..401 | #201状态 | #201签收人 | 结案标记 | 状态分布(草/待/确/撤) |")
        L.append("| --- | ---: | --- | --- | --- | --- | --- |")
        for name, a in case.get("exports", {}).items():
            an = a["anchor_201"]
            L.append(f"| {name} | {a['row_count']} | {'是' if a['ids_equal_1_401'] else '否'} | "
                     f"{an['status']} | {an['signer'] or '（空）'} | {an['closing']} | "
                     f"{a['status_counts']['草稿']}/{a['status_counts']['待确认']}/"
                     f"{a['status_counts']['已确认']}/{a['status_counts']['已撤回']} |")
        L.append("\n### 负向/越权尝试\n")
        for name, err in case.get("negative", {}).items():
            detail = err.get("detail")
            text = json.dumps(detail, ensure_ascii=False) if not isinstance(detail, str) else detail
            L.append(f"- `{name}` → HTTP {err['status']}：{text[:220]}")
        if case["case"] == "C0-completeness-gate":
            L.append("\n### 齐备性闸门\n")
            L.append(f"- 未齐封存 → HTTP {case['seal_error']['status']}："
                     f"{json.dumps(case['seal_error']['detail'], ensure_ascii=False)[:400]}")
            L.append(f"- 未封存签收 → HTTP {case['sign_error']['status']}")
    L.append("\n## 全部断言\n")
    for c in payload["checks"]:
        L.append(f"- [{'x' if c['ok'] else ' '}] {c['check']}")
    return "\n".join(L) + "\n"


def main() -> int:
    cli = Client(BASE)
    try:
        cli.get("/api/health")
    except Exception as exc:
        print(f"后端不可用（{BASE}）：{exc}", file=sys.stderr)
        return 2

    cases = []
    for fn in (case_completeness_gate, case_a1_jia_first, case_a2_yi_first_swapped,
               case_b_yi_takeover):
        try:
            cases.append(fn(cli))
        except Exception:
            print(f"\n用例 {fn.__name__} 异常：")
            traceback.print_exc()
            results.append({"case": fn.__name__, "fatal": traceback.format_exc()})
            break

    payload = {"generated_at": now_iso(), "base": BASE,
               "checks": checks, "cases": cases, "traffic": cli.traffic}
    md = render_markdown(payload)
    write_report("sign_matrix", payload, md)
    print(f"\n报告已写入 {REPORT_DIR / 'sign_matrix.md'}")
    failed = [c for c in checks if not c["ok"]]
    print(f"断言 {len(checks) - len(failed)}/{len(checks)} 通过；用例数 {len(cases)}")
    return 0 if not failed and len(cases) == 4 else 1


if __name__ == "__main__":
    raise SystemExit(main())
