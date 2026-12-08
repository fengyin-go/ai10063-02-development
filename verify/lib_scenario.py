"""渐进统计场景验证公共库：API 客户端、慢末页时间窗、CSV 审计与报告落盘。

仅使用 Python 标准库；后端需已在 BASE 上运行（默认 http://127.0.0.1:8000）。
"""
from __future__ import annotations

import csv
import io
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

BASE = os.environ.get("WORKBENCH_BASE", "http://127.0.0.1:8000").rstrip("/")
HERE = Path(__file__).resolve().parent
REPORT_DIR = HERE / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)
CST = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="milliseconds")


class ApiError(Exception):
    def __init__(self, status: int, detail: Any, elapsed_ms: float, path: str):
        self.status = status
        self.detail = detail
        self.elapsed_ms = elapsed_ms
        self.path = path
        text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
        super().__init__(f"HTTP {status} {path}: {text}")


class Client:
    def __init__(self, base: str = BASE, timeout: float = 90):
        self.base = base
        self.timeout = timeout
        self.traffic: list[dict[str, Any]] = []

    def call(self, method: str, path: str, body: Any = None,
             timeout: float | None = None, raw: bool = False) -> tuple[int, Any, float]:
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        t0 = time.perf_counter()
        wall0 = now_iso()
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                blob = resp.read()
                ms = round((time.perf_counter() - t0) * 1000, 1)
                ctype = resp.headers.get("content-type", "")
                if raw or "csv" in ctype or "text/" in ctype:
                    parsed: Any = blob.decode("utf-8-sig")
                else:
                    parsed = json.loads(blob.decode("utf-8"))
                self.traffic.append({"method": method, "path": path, "wall_start": wall0,
                                    "ms": ms, "status": resp.status})
                return resp.status, parsed, ms
        except urllib.error.HTTPError as exc:
            blob = exc.read()
            ms = round((time.perf_counter() - t0) * 1000, 1)
            text = blob.decode("utf-8", "replace")
            try:
                parsed = json.loads(text)
                # FastAPI 错误体统一为 {"detail": ...}，解包成业务 detail。
                detail = parsed.get("detail", parsed) if isinstance(parsed, dict) else parsed
            except json.JSONDecodeError:
                detail = text
            self.traffic.append({"method": method, "path": path, "wall_start": wall0,
                                "ms": ms, "status": exc.code, "error": detail})
            raise ApiError(exc.code, detail, ms, path) from exc

    def get(self, path: str, **kw):
        return self.call("GET", path, **kw)

    def post(self, path: str, body: Any = None, **kw):
        return self.call("POST", path, body or {}, **kw)

    def expect_error(self, fn, *, status: int | None = None) -> dict[str, Any]:
        """执行预期失败的调用，返回错误摘要；若意外成功则抛出。"""
        try:
            result = fn()
        except ApiError as exc:
            if status is not None and exc.status != status:
                raise AssertionError(f"期望 HTTP {status}，实际 {exc.status}：{exc.detail}")
            return {"ok": False, "status": exc.status, "detail": exc.detail,
                    "elapsed_ms": exc.elapsed_ms}
        raise AssertionError(f"预期调用失败但成功了：{result}")


def parse_csv(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


def export_rows(cli: Client, rid: str, version: str) -> list[dict[str, str]]:
    _, text, _ = cli.get(f"/api/progressive/rounds/{rid}/export?version={version}", raw=True)
    return parse_csv(text)


def live_export_rows(cli: Client, module: str = "contract") -> list[dict[str, str]]:
    _, text, _ = cli.get(f"/api/{module}/export", raw=True)
    return parse_csv(text)


def wait_for_event(cli: Client, kind: str, *, contains: str | None = None,
                   timeout: float = 8.0) -> dict[str, Any]:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        _, data, _ = cli.get("/api/progressive/events?limit=100")
        for ev in data["items"]:
            if ev["kind"] == kind and (contains is None or contains in json.dumps(ev["detail"], ensure_ascii=False)):
                return ev
        time.sleep(0.15)
    raise TimeoutError(f"等待事件 {kind} 超时")


def run_incomplete_window(cli: Client, *, size: int = 100,
                          correction_operator: str = "乙",
                          record_jia_evidence: bool = True) -> dict[str, Any]:
    """复现题目时序：401 条 → 武装末页 → 开轮 → 前 N-1 批快速到达 →
    末批请求挂起 → 另一窗口受理第 201 条更正（释放末页）→ 末批返回。

    返回完整请求时序、各批读数与更正响应。
    """
    timeline: list[dict[str, Any]] = []

    def mark(name: str, **fields):
        item = {"step": name, "at": now_iso(), **fields}
        timeline.append(item)
        return item

    st, prep, prep_ms = cli.post("/api/progressive/scenario/prepare",
                                  {"count": 401, "anchor_id": 201})
    manifest = prep["manifest"]
    baseline = manifest["baseline_distribution"]
    mark("prepare", status=st, ms=prep_ms, count=manifest["count"],
         baseline=baseline["by_status"])

    _, arm, arm_ms = cli.post("/api/progressive/scenario/arm-stall", {"target": "progressive"})
    mark("arm_stall", ms=arm_ms, gates=arm["gates"])

    _, rnd, open_ms = cli.post("/api/progressive/rounds",
                               {"filters": {}, "status": None, "size": size})
    rid = rnd["round_id"]
    mark("open_round", round_id=rid, ms=open_ms, total=rnd["total"],
         batch_count=rnd["batch_count"], size=rnd["size"],
         snapshot_distribution=rnd["snapshot_distribution"]["by_status"],
         snapshot_hash=rnd["snapshot_hash"])

    batch_readings: dict[int, dict[str, Any]] = {}
    last_index = rnd["batch_count"] - 1
    for i in range(last_index):
        t0 = time.perf_counter()
        st, batch, ms = cli.get(f"/api/progressive/rounds/{rid}/batches/{i}")
        wall = round((time.perf_counter() - t0) * 1000, 1)
        batch_readings[i] = {
            "index": i, "status": st, "client_ms": ms, "wall_ms": wall,
            "item_count": len(batch["items"]), "first_id": batch["member_ids"][0],
            "last_id": batch["member_ids"][-1],
            "first_row": {
                "id": batch["items"][0]["id"],
                "code": batch["items"][0]["登记编号"],
                "name": batch["items"][0]["合同名称"],
                "status": batch["items"][0]["status"],
            },
            "statuses": batch["batch_statuses"],
            "gate_hold": batch.get("gate_hold"),
        }
        mark(f"batch_{i}_returned", index=i, client_ms=ms, item_count=len(batch["items"]),
             first_id=batch["member_ids"][0],
             first_row_status=batch["items"][0]["status"])

    # 末批在独立线程中发起，故意停在闸门上。
    last_box: dict[str, Any] = {}

    def fetch_last():
        last_box["request_wall_start"] = now_iso()
        t0 = time.perf_counter()
        try:
            st, batch, ms = cli.get(
                f"/api/progressive/rounds/{rid}/batches/{last_index}", timeout=60)
            last_box.update(ok=True, status=st, client_ms=ms,
                            thread_ms=round((time.perf_counter() - t0) * 1000, 1),
                            batch=batch)
        except ApiError as exc:
            last_box.update(ok=False, error=json.loads(json.dumps(
                {"status": exc.status, "detail": exc.detail})))
        finally:
            last_box["request_wall_end"] = now_iso()

    import threading
    th = threading.Thread(target=fetch_last, name=f"last-batch-{rid}")
    th.start()

    gate_event = wait_for_event(cli, "gate_wait_start",
                                contains=f'"gate": "contract-last"', timeout=10)
    mark("last_batch_in_flight_held", last_index=last_index,
         gate_event_at=gate_event["ts"])
    time.sleep(0.25)  # 确保持续挂起，证明不是瞬时抖动

    evidence = None
    if record_jia_evidence:
        _, ev, ev_ms = cli.post(f"/api/progressive/rounds/{rid}/evidence", {
            "witness": "甲", "batch_index": 0,
            "note": "甲在首批已读、末批未到时留存第一页（成员编号与批次哈希为证）"})
        evidence = ev["evidence"]
        mark("jia_first_page_evidence", ms=ev_ms, evidence_id=evidence["evidence_id"],
             witness=evidence["witness"], ids_count=len(evidence["ids"]),
             first_ids=evidence["ids"][:3], batch_hash=evidence["batch_hash"][:16])

    # 另一窗口：提交第 201 条更正；后端在受理后释放末页闸门。
    corr_t0 = time.perf_counter()
    _, corr, corr_ms = cli.post("/api/progressive/scenario/correct-anchor", {
        "operator": correction_operator, "round_id": rid,
        "note": "另一窗口提交第201条状态变更（待确认→已确认）"})
    corr_wall_ms = round((time.perf_counter() - corr_t0) * 1000, 1)
    mark("correction_201_submitted", client_ms=corr_ms, wall_ms=corr_wall_ms,
         correction=corr["correction"], gate_released=corr.get("gate_released"),
         data_version=corr.get("data_version"))

    th.join(timeout=60)
    if not last_box.get("ok"):
        raise RuntimeError(f"末批请求失败：{last_box.get('error')}")
    last_batch = last_box["batch"]
    last_reading = {
        "index": last_index,
        "request_wall_start": last_box["request_wall_start"],
        "request_wall_end": last_box["request_wall_end"],
        "client_ms": last_box["client_ms"],
        "thread_ms": last_box["thread_ms"],
        "item_count": len(last_batch["items"]),
        "ids": last_batch["member_ids"],
        "gate_hold": last_batch.get("gate_hold"),
        "first_row": {
            "id": last_batch["items"][0]["id"],
            "code": last_batch["items"][0]["登记编号"],
            "name": last_batch["items"][0]["合同名称"],
            "status": last_batch["items"][0]["status"],
        },
    }
    mark("last_batch_returned_after_correction",
         client_ms=last_box["client_ms"], hold_ms=last_batch["gate_hold"].get("wait_ms"),
         released_by=last_batch["gate_hold"].get("released_by"),
         item_count=len(last_batch["items"]))

    _, state, state_ms = cli.get(f"/api/progressive/rounds/{rid}")
    mark("round_state_after_window", ms=state_ms, complete=state["complete"],
         collected_count=state["collected_count"], unique_count=state["unique_count"],
         drift=state["drift"], corrections=[c["correction_id"] for c in state["corrections"]])

    return {
        "client_traffic": cli.traffic,
        "timeline": timeline,
        "manifest": manifest,
        "baseline_distribution": baseline,
        "round_id": rid,
        "open": rnd,
        "batch_readings": batch_readings,
        "last_reading": last_reading,
        "correction": corr,
        "correction_ms": corr_ms,
        "evidence": evidence,
        "state": state,
    }


def audit_export(rows: list[dict[str, str]], *, id_col: str = "成员id",
                  status_col: str = "状态") -> dict[str, Any]:
    ids = [int(r[id_col]) for r in rows]
    anchor = next(r for r in rows if int(r[id_col]) == 201)
    signers = sorted({r.get("签收人", "") for r in rows if r.get("签收人")})
    closing_flags = sorted({r.get("是否结案导出", "") for r in rows
                            if r.get("是否结案导出")})
    return {
        "row_count": len(rows),
        "id_min": min(ids), "id_max": max(ids),
        "id_set_sha": __import__("hashlib").sha256(
            ",".join(str(i) for i in sorted(ids)).encode()).hexdigest()[:16],
        "ids_equal_1_401": sorted(ids) == list(range(1, 402)),
        "anchor_201": {"code": anchor.get("合同编号") or anchor.get("登记编号", ""),
                       "status": anchor.get(status_col, ""),
                       "bucket": anchor.get("审查归属", ""),
                       "signer": anchor.get("签收人", ""),
                       "closing": anchor.get("是否结案导出", ""),
                       "version": anchor.get("统计版本", ""),
                       "kind": anchor.get("版本类型", "")},
        "signers_present": signers,
        "closing_flags": closing_flags,
        "status_counts": {s: sum(1 for r in rows if r.get(status_col) == s)
                          for s in ["草稿", "待确认", "已确认", "已撤回"]},
    }


def write_report(name: str, payload: dict[str, Any], markdown: str) -> None:
    (REPORT_DIR / f"{name}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (REPORT_DIR / f"{name}.md").write_text(markdown, encoding="utf-8")
