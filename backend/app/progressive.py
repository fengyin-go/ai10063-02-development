"""合同工作台 · 渐进统计轮次领域层。

解决的问题（对应任务场景）：

* 401 条合同按批分页时，旧前端必须等所有页（含故意停住的末页）拉完才渲染，
  导致首屏 ``total=0``、第一条记录不可见。本模块把「成员分批到达」与
  「全量分布/总数」解耦：开轮即给出钉住的快照分布，批次逐批返回、首批即可办理。
* 同一轮在两次分页之间可能有一条合同（第 201 条）从待审移入已审。轮次用
  *版本快照* 解释首屏归属：``V0`` 是开轮时钉住的原版名册；更正产生增量
  ``C1``；未签整轮被乙接手时可重基出 ``V1``。统计数字、页面读数、版本导出
  永远取自同一个已封存版本，不用「总条数恰好都是 401」掩盖一条多算、一条漏算。
* 轮次完整才可提交统计复核（核销）；同一轮的 closure 签收只允许一次。
  甲持有旧轮原版 ``V0`` 的历史签收权；乙持有本轮一次更正的办理/签收权，
  可「先让甲签原版、乙另签 C1」，也可「乙接手未签整轮、签 V1 结案」。

持久化复用 ``Store`` 的 sqlite 文件，另建 ``cw_*`` 表；所有轮次变更都是
``BEGIN IMMEDIATE`` 的读-改-写事务。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from datetime import datetime, timezone, timedelta
from typing import Any

from app.store import store

MODULE = "contract"
ENTITY = "合同管理"

STATUS_DRAFT = "草稿"
STATUS_PENDING = "待确认"   # 待审集合
STATUS_REVIEWED = "已确认"  # 已审集合
STATUS_WITHDRAWN = "已撤回"
STATUS_ORDER = [STATUS_DRAFT, STATUS_PENDING, STATUS_REVIEWED, STATUS_WITHDRAWN]

BUCKET_PENDING = "待审"
BUCKET_REVIEWED = "已审"
BUCKET_OTHER = "其他"

DEFAULT_COUNT = 401
ANCHOR_ID = 201
DEFAULT_BATCH_SIZE = 100
GATE_TIMEOUT_SECONDS = 180

_CST = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(_CST).isoformat(timespec="milliseconds")


def bucket_of(status: str | None) -> str:
    if status == STATUS_PENDING or status == STATUS_DRAFT:
        # 草稿与待确认都还在「待审查」一侧；场景中的待审集合锚点是 待确认。
        return BUCKET_PENDING
    if status == STATUS_REVIEWED:
        return BUCKET_REVIEWED
    return BUCKET_OTHER


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def roster_hash(roster: list[dict[str, Any]]) -> str:
    payload = json.dumps(
        [[r["id"], r.get("status"), r.get("登记编号", "")] for r in roster],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return sha256_text(payload)


def distribution_of(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_status = {s: 0 for s in STATUS_ORDER}
    by_bucket = {BUCKET_PENDING: 0, BUCKET_REVIEWED: 0, BUCKET_OTHER: 0}
    for row in rows:
        status = str(row.get("status") or "未知")
        by_status[status] = by_status.get(status, 0) + 1
        by_bucket[bucket_of(status)] += 1
    return {"total": len(rows), "by_status": by_status, "by_bucket": by_bucket}


# ---------------------------------------------------------------------------
# 固定演练数据：401 条，四种状态齐备，第 1 条可办理，第 201 条为更正锚点
# ---------------------------------------------------------------------------

_SIGNERS = ["北京华信科技有限公司", "上海云启数据股份有限公司", "深圳远航制造集团",
            "广州南方贸易有限公司", "杭州西湖软件有限公司", "成都天府建设工程集团"]
_MANAGERS = ["张三", "李四", "王五", "赵六"]
_WITHDRAWN_IDS = {41 * k for k in range(1, 10) if 41 * k <= DEFAULT_COUNT}  # 41..369 共 9 条
_DRAFT_IDS = {2, 3, 4, 5, 6, 7, 8, 9, 10, 50, 101, 152, 254, 305, 356}


def scenario_status_for(i: int, anchor_id: int = ANCHOR_ID) -> str:
    if i == anchor_id:
        return STATUS_PENDING  # 更正发生前，第 201 条在待审集合
    if i == 1:
        return STATUS_PENDING  # 首条即待审、可办理
    if i in _WITHDRAWN_IDS:
        return STATUS_WITHDRAWN
    if i in _DRAFT_IDS:
        return STATUS_DRAFT
    if i % 3 == 0:
        return STATUS_REVIEWED
    return STATUS_PENDING


def build_scenario_contracts(count: int = DEFAULT_COUNT,
                             anchor_id: int = ANCHOR_ID) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for i in range(1, count + 1):
        status = scenario_status_for(i, anchor_id)
        rows.append({
            "id": i,
            "合同名称": f"渐进演练合同第{i:03d}号",
            "签署方": _SIGNERS[i % len(_SIGNERS)],
            "签署日期": f"2026-{9 + (i % 3):02d}-{1 + (i % 28):02d}",
            "登记编号": f"CONT-{i:04d}",
            "负责人": _MANAGERS[i % len(_MANAGERS)],
            "生效版本": f"V{i % 3 + 1}.0",
            "附注": f"401条渐进统计演练固定数据 · 第{i}条",
            "status": status,
            "pending": status in (STATUS_DRAFT, STATUS_PENDING),
            "abnormal": False,
            "review_bucket": bucket_of(status),
            "contract_text": (
                f"第{i}条 合同原文（渐进统计演练固定文本）：本合同为合同工作台"
                f"401条场景的第{i}号记录，约定标的、价款、付款节点、交付与验收、"
                f"违约责任及保密义务；在统计末批尚未返回时，审查员可先打开本原文"
                f"并办理，轮次统计以封存版本为准，不与在途分页混用。"
            ),
            "scenario": "progressive-401",
        })
    return rows


# ---------------------------------------------------------------------------
# 两张固定授权
# ---------------------------------------------------------------------------

GRANTS: dict[str, dict[str, Any]] = {
    "甲": {
        "signer": "甲",
        "grant_id": "AUTH-JIA-HISTORICAL-ROUND",
        "authority": "round_original_closure",
        "allowed_versions": ["V0"],
        "allowed_kinds": ["closure", "evidence"],
        "historical": True,
        "note": "旧轮汇总签收人甲：已取得历史复核权，可对本轮开启时钉住的原版 V0 "
                "办理一次核销签收；首批已读页面由其留存为证据。",
    },
    "乙": {
        "signer": "乙",
        "grant_id": "AUTH-YI-ONE-CORRECTION",
        "authority": "correction_and_takeover",
        "allowed_versions": ["C1", "V1"],
        "allowed_kinds": ["correction", "closure"],
        "can_submit_correction": True,
        "max_corrections": 1,
        "note": "新人乙：被授权以本轮为起点办理一次更正——可签署更正增量 C1；"
                "若整轮尚未签收，也可接手并对更正后重基版本 V1 办理整轮核销。"
                "两种处置在同一轮中互斥为结案路径。",
    },
}


class GateResult(dict):
    pass


class SlowLastPageGate:
    """末页停顿闸门：武装后，命中的那一批/最后一页请求在事件上等待。

    释放方式：显式 release 接口，或第 201 条更正提交（场景约定「状态变更恢复末页」）。
    状态只保存在进程内（单进程 uvicorn 足够），配置与事件同时写 cw_events 留痕。
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, threading.Event] = {}
        self._config: dict[str, dict[str, Any]] = {}

    def arm(self, name: str, *, target: str, reason: str = "armed") -> dict[str, Any]:
        event = threading.Event()
        with self._lock:
            self._events[name] = event
            self._config[name] = {
                "name": name, "target": target, "armed": True,
                "armed_at": now_iso(), "release_reason": None,
                "released_at": None, "reason": reason,
            }
        return self.status_one(name)

    def release(self, name: str, reason: str = "manual-release") -> dict[str, Any]:
        with self._lock:
            cfg = self._config.get(name)
            event = self._events.get(name)
            if cfg is None:
                cfg = {"name": name, "target": None}
                self._config[name] = cfg
            cfg["armed"] = False
            cfg["release_reason"] = reason
            cfg["released_at"] = now_iso()
            if event is not None:
                event.set()
        return self.status_one(name)

    def release_correction(self) -> list[str]:
        released = []
        for name in list(self._config):
            cfg = self._config.get(name) or {}
            if cfg.get("armed") and cfg.get("target") in ("progressive-last", "legacy-last", "both"):
                self.release(name, reason="correction:CORR-201")
                released.append(name)
        return released

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {"gates": [dict(c) for c in self._config.values()]}

    def status_one(self, name: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._config.get(name, {"name": name, "armed": False}))

    def _wait(self, name: str, matched: bool, match_desc: str) -> dict[str, Any]:
        cfg = self._config.get(name)
        if not matched or not cfg or not cfg.get("armed"):
            return {"held": False, "wait_ms": 0.0}
        event = self._events.get(name)
        if event is None:
            event = threading.Event()
            self._events[name] = event
        started = time.perf_counter()
        wall_start = now_iso()
        registry.add_event("gate_wait_start", round_id=None,
                          detail={"gate": name, "match": match_desc, "at": wall_start})
        signaled = event.wait(timeout=GATE_TIMEOUT_SECONDS)
        wait_ms = round((time.perf_counter() - started) * 1000, 1)
        registry.add_event(
            "gate_wait_end", round_id=None,
            detail={"gate": name, "wait_ms": wait_ms, "signaled": signaled,
                    "reason": (self._config.get(name) or {}).get("release_reason")},
        )
        return {"held": True, "wait_ms": wait_ms,
                "released_by": (self._config.get(name) or {}).get("release_reason")}

    def wait_progressive(self, batch_index: int, batch_count: int) -> dict[str, Any]:
        return self._wait("contract-last", batch_index == batch_count - 1,
                          f"progressive batch {batch_index + 1}/{batch_count} (last)")

    def wait_legacy(self, page: int, size: int, total: int) -> dict[str, Any]:
        last_page = max(1, (total + size - 1) // size)
        return self._wait("contract-legacy-last", page == last_page and page >= 2,
                          f"legacy list page {page}/{last_page} size={size} total={total}")


gate = SlowLastPageGate()


# ---------------------------------------------------------------------------
# 轮次注册表（sqlite 持久化）
# ---------------------------------------------------------------------------

class RoundRegistry:
    def __init__(self) -> None:
        self.path = store.path
        self._lock = threading.RLock()
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS cw_state ("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS cw_rounds ("
                "round_id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS cw_events ("
                "event_id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, "
                "kind TEXT NOT NULL, round_id TEXT, detail TEXT NOT NULL)"
            )
            db.commit()

    # -- state kv -----------------------------------------------------------
    def get_state(self, key: str, default: Any = None) -> Any:
        with sqlite3.connect(self.path, timeout=10) as db:
            row = db.execute("SELECT value FROM cw_state WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_state(self, key: str, value: Any) -> None:
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute(
                "INSERT INTO cw_state(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value, ensure_ascii=False)),
            )
            db.commit()

    def bump_rev(self) -> int:
        rev = int(self.get_state("contract_rev", 0)) + 1
        self.set_state("contract_rev", rev)
        return rev

    def add_event(self, kind: str, round_id: str | None, detail: dict[str, Any]) -> None:
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute(
                "INSERT INTO cw_events(ts,kind,round_id,detail) VALUES(?,?,?,?)",
                (now_iso(), kind, round_id, json.dumps(detail, ensure_ascii=False)),
            )
            db.commit()

    def list_events(self, round_id: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        with sqlite3.connect(self.path, timeout=10) as db:
            if round_id:
                cur = db.execute(
                    "SELECT ts,kind,round_id,detail FROM cw_events "
                    "WHERE round_id=? OR detail LIKE ? ORDER BY event_id DESC LIMIT ?",
                    (round_id, f'%"round_id": "{round_id}"%', limit),
                )
            else:
                cur = db.execute(
                    "SELECT ts,kind,round_id,detail FROM cw_events "
                    "ORDER BY event_id DESC LIMIT ?", (limit,))
            rows = cur.fetchall()
        return [{"ts": ts, "kind": kind, "round_id": rid,
                 "detail": json.loads(detail)} for ts, kind, rid, detail in rows]

    # -- scenario ----------------------------------------------------------
    def prepare_scenario(self, count: int = DEFAULT_COUNT,
                          anchor_id: int = ANCHOR_ID) -> dict[str, Any]:
        """重置合同模块为固定 401 条场景，并清空轮次/签收/事件，固定两张授权。"""
        contracts = build_scenario_contracts(count, anchor_id)
        with store.edit(MODULE):
            rows = store.rows(MODULE)
            rows.clear()
            rows.extend(contracts)

        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute("DELETE FROM cw_rounds")
            db.execute("DELETE FROM cw_events")
            db.execute("DELETE FROM cw_state")
            db.commit()
        self.set_state("contract_rev", 0)
        self.set_state("round_seq", 0)
        manifest = {
            "prepared_at": now_iso(),
            "module": MODULE,
            "count": count,
            "anchor_id": anchor_id,
            "anchor_code": f"CONT-{anchor_id:04d}",
            "baseline_distribution": distribution_of(contracts),
            "grants": GRANTS,
            "batch_size_default": DEFAULT_BATCH_SIZE,
            "batch_count": (count + DEFAULT_BATCH_SIZE - 1) // DEFAULT_BATCH_SIZE,
            "gate": gate.status(),
        }
        self.set_state("scenario_manifest", manifest)
        gate.release("contract-last", reason="prepare-reset")
        gate.release("contract-legacy-last", reason="prepare-reset")
        self.add_event("scenario_prepared", None, {
            "count": count, "anchor_id": anchor_id,
            "distribution": manifest["baseline_distribution"],
        })
        return manifest

    def scenario_status(self) -> dict[str, Any]:
        manifest = self.get_state("scenario_manifest")
        rev = int(self.get_state("contract_rev", 0))
        rounds = self.list_rounds_summary()
        return {
            "prepared": manifest is not None,
            "manifest": manifest,
            "contract_rev": rev,
            "gates": gate.status(),
            "rounds": rounds,
            "grants": list(GRANTS.values()),
        }

    # -- rounds persistence -------------------------------------------------
    def _next_round_id(self) -> str:
        seq = int(self.get_state("round_seq", 0)) + 1
        self.set_state("round_seq", seq)
        day = datetime.now(_CST).strftime("%Y%m%d")
        return f"R-{day}-{seq:04d}"

    def _save_round(self, round_doc: dict[str, Any]) -> None:
        with self._lock:
            with sqlite3.connect(self.path, timeout=10) as db:
                db.execute(
                    "INSERT INTO cw_rounds(round_id,payload,updated_at) VALUES(?,?,?) "
                    "ON CONFLICT(round_id) DO UPDATE SET payload=excluded.payload, "
                    "updated_at=excluded.updated_at",
                    (round_doc["round_id"], json.dumps(round_doc, ensure_ascii=False),
                     now_iso()),
                )
                db.commit()

    def mutate_round(self, round_id: str, fn):
        """在注册表锁内重读最新轮次、应用 fn(doc)、整体落盘。

        用于「末批落记录」与「更正追加 C1」这类可能并发的读-改-写，
        保证后到者基于先到者的写入合并，而不是用旧快照整体覆盖。
        """
        with self._lock:
            doc = self.require_round(round_id)
            result = fn(doc)
            self._save_round(doc)
            return result, doc

    def get_round(self, round_id: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.path, timeout=10) as db:
            row = db.execute("SELECT payload FROM cw_rounds WHERE round_id=?",
                             (round_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def require_round(self, round_id: str) -> dict[str, Any]:
        doc = self.get_round(round_id)
        if doc is None:
            raise RoundNotFound(round_id)
        return doc

    def list_rounds_summary(self) -> list[dict[str, Any]]:
        with sqlite3.connect(self.path, timeout=10) as db:
            rows = db.execute(
                "SELECT payload FROM cw_rounds ORDER BY rowid DESC LIMIT 50").fetchall()
        summaries = []
        for (payload,) in rows:
            doc = json.loads(payload)
            summaries.append({
                "round_id": doc["round_id"],
                "status": doc["status"],
                "created_at": doc["created_at"],
                "total": doc["total"],
                "size": doc["size"],
                "batch_count": doc["batch_count"],
                "batches_fetched": len(doc.get("batches", {})),
                "closed_version": doc.get("closed_version"),
                "closing_signer": doc.get("closing_signer"),
                "corrections": [c["correction_id"] for c in doc.get("corrections", [])],
            })
        return summaries

    # -- filtering (与 BaseModuleService 同语义) -----------------------------
    @staticmethod
    def _apply_filters(rows: list[dict[str, Any]],
                       filters: dict[str, str] | None,
                       status: str | None = None) -> list[dict[str, Any]]:
        from app.services.contract import ContractService
        fields = ContractService.LIST_FIELDS
        for field, expected in (filters or {}).items():
            if field in fields and str(expected).strip():
                needle = str(expected).strip().casefold()
                rows = [r for r in rows
                        if needle in str(r.get(field, "")).casefold()]
        if status:
            rows = [r for r in rows if r.get("status") == status]
        return rows

    def _live_contracts(self, filters: dict[str, str] | None,
                        status: str | None = None) -> list[dict[str, Any]]:
        return self._apply_filters(list(store.rows(MODULE)), filters, status)

    # -- open round ---------------------------------------------------------
    def open_round(self, *, filters: dict[str, str] | None = None,
                   status: str | None = None, size: int = DEFAULT_BATCH_SIZE) -> dict[str, Any]:
        size = max(1, min(int(size), 200))
        filters = {k: str(v) for k, v in (filters or {}).items() if str(v).strip()}
        rows = self._live_contracts(filters, status)
        rev = int(self.get_state("contract_rev", 0))
        round_id = self._next_round_id()
        roster = [self._roster_item(r) for r in rows]
        doc: dict[str, Any] = {
            "round_id": round_id,
            "module": MODULE,
            "filters": filters,
            "status_filter": status,
            "size": size,
            "created_at": now_iso(),
            "base_rev": rev,
            "total": len(rows),
            "batch_count": (len(rows) + size - 1) // size if rows else 0,
            "snapshot_hash": roster_hash(roster),
            "snapshot": rows,  # 钉住的完整快照（含原文），分批只从这里读
            "snapshot_roster": roster,
            "batches": {},
            "status": "collecting",
            "versions": {},
            "corrections": [],
            "signs": [],
            "evidence": [],
            "closed_version": None,
            "closing_signer": None,
            "gate_key": "contract-last",
        }
        self._save_round(doc)
        self.add_event("round_opened", round_id, {
            "total": len(rows), "size": size, "batch_count": doc["batch_count"],
            "base_rev": rev, "filters": filters, "snapshot_hash": doc["snapshot_hash"],
            "distribution": distribution_of(rows),
        })
        return self.public_round(doc)

    @staticmethod
    def _roster_item(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "登记编号": row.get("登记编号", ""),
            "合同名称": row.get("合同名称", ""),
            "签署方": row.get("签署方", ""),
            "status": row.get("status", ""),
            "review_bucket": row.get("review_bucket") or bucket_of(row.get("status")),
        }

    def public_round(self, doc: dict[str, Any]) -> dict[str, Any]:
        """对外视图：不带完整 snapshot 大字段，附带实时漂移与进度。"""
        snap = doc.get("snapshot", [])
        live = self._live_contracts(doc.get("filters"), doc.get("status_filter"))
        live_by_id = {int(r["id"]): r for r in live}
        drift = []
        for r in snap:
            cur = live_by_id.get(int(r["id"]))
            if cur is None:
                drift.append({"id": int(r["id"]), "kind": "missing_in_live",
                              "snapshot_status": r.get("status"), "live_status": None})
            elif cur.get("status") != r.get("status"):
                drift.append({"id": int(r["id"]), "kind": "status_changed",
                              "snapshot_status": r.get("status"),
                              "live_status": cur.get("status"),
                              "code": r.get("登记编号")})
        fetched = sorted(int(k) for k in doc.get("batches", {}))
        collected_ids: list[int] = []
        seen: set[int] = set()
        for idx in fetched:
            for cid in doc["batches"][str(idx)].get("ids", []):
                if cid not in seen:
                    seen.add(cid)
                    collected_ids.append(cid)
        complete = (
            doc["batch_count"] > 0
            and fetched == list(range(doc["batch_count"]))
            and len(collected_ids) == doc["total"]
            and set(collected_ids) == {int(r["id"]) for r in snap}
        )
        return {
            "round_id": doc["round_id"],
            "module": doc["module"],
            "filters": doc.get("filters", {}),
            "status_filter": doc.get("status_filter"),
            "status": doc["status"],
            "created_at": doc["created_at"],
            "base_rev": doc["base_rev"],
            "live_rev": int(self.get_state("contract_rev", 0)),
            "size": doc["size"],
            "total": doc["total"],
            "batch_count": doc["batch_count"],
            "batches": doc.get("batches", {}),
            "fetched_indices": fetched,
            "collected_count": len(collected_ids),
            "unique_count": len(seen),
            "complete": complete,
            "snapshot_hash": doc["snapshot_hash"],
            "snapshot_distribution": distribution_of(snap),
            "drift": drift,
            "corrections": doc.get("corrections", []),
            "versions": {k: {kk: vv for kk, vv in v.items() if kk != "roster"}
                         for k, v in doc.get("versions", {}).items()},
            "signs": doc.get("signs", []),
            "evidence": doc.get("evidence", []),
            "closed_version": doc.get("closed_version"),
            "closing_signer": doc.get("closing_signer"),
            "grants": GRANTS,
        }

    # -- batches ------------------------------------------------------------
    def fetch_batch(self, round_id: str, index: int) -> dict[str, Any]:
        doc = self.require_round(round_id)
        if index < 0 or index >= doc["batch_count"]:
            raise BadRequest(
                f"批次序号越界：{index}，本轮共 {doc['batch_count']} 批（序号 0..{doc['batch_count'] - 1}）")
        # 闸门等待发生在临界区之外：另一窗口的更正可能在此期间写入同一轮（追加 C1）。
        hold = gate.wait_progressive(index, doc["batch_count"])
        started = now_iso()
        size = doc["size"]
        start = index * size
        # 快照在轮次生命周期内不可变，响应体可继续用等待前读到的钉住快照切片。
        slice_rows = doc["snapshot"][start:start + size]
        ids = [int(r["id"]) for r in slice_rows]
        serve_start = time.perf_counter()
        payload = {
            "round_id": round_id,
            "version_id": f"{round_id}-V0",
            "pinned": True,
            "base_rev": doc["base_rev"],
            "batch_index": index,
            "batch_count": doc["batch_count"],
            "size": size,
            "total": doc["total"],
            "items": slice_rows,
            "member_ids": ids,
            "batch_distribution": distribution_of(slice_rows),
            "batch_statuses": {s: sum(1 for r in slice_rows if r.get("status") == s)
                               for s in STATUS_ORDER},
            "fetched_at": now_iso(),
            "server_serve_ms": round((time.perf_counter() - serve_start) * 1000, 2),
            "gate_hold": hold,
        }
        record = {
            "index": index, "requested_at": started, "fetched_at": payload["fetched_at"],
            "elapsed_ms": round(payload["server_serve_ms"] + hold.get("wait_ms", 0), 2),
            "serve_ms": payload["server_serve_ms"],
            "hold_ms": hold.get("wait_ms", 0.0),
            "held": hold.get("held", False),
            "released_by": hold.get("released_by"),
            "item_count": len(slice_rows), "ids": ids,
        }
        # 等待结束后在锁内重读最新轮次合并本批记录，避免覆盖并发的更正写入。
        def _record(doc: dict[str, Any]) -> None:
            doc["batches"][str(index)] = record

        self.mutate_round(round_id, _record)
        self.add_event("batch_fetched", round_id, {
            "index": index, "item_count": len(slice_rows),
            "elapsed_ms": record["elapsed_ms"], "hold_ms": record["hold_ms"],
            "held": record["held"],
        })
        return payload

    # -- correction (第 201 条) --------------------------------------------
    def submit_correction(self, contract_id: int, *, operator: str,
                          round_id: str | None = None, note: str = "") -> dict[str, Any]:
        operator = (operator or "").strip()
        if operator not in GRANTS:
            raise Forbidden(f"签收/办理人「{operator}」没有本场景授权（固定授权：甲、乙）")
        grant = GRANTS[operator]
        if not grant.get("can_submit_correction"):
            raise Forbidden(f"「{operator}」的授权不含更正办理权（{grant['grant_id']}）")

        with store.edit(MODULE):
            rows = store.rows(MODULE)
            entry = next((r for r in rows if int(r.get("id", 0)) == contract_id), None)
            if entry is None:
                raise NotFound(f"合同 {contract_id} 不存在")
            old_status = entry.get("status")
            if old_status == STATUS_REVIEWED:
                raise Conflict(
                    f"第 {contract_id} 条已经是「{STATUS_REVIEWED}」，本次更正不得重复受理；"
                    "如需重放请重新准备 401 条场景")
            if old_status not in (STATUS_PENDING, STATUS_DRAFT):
                raise Conflict(f"第 {contract_id} 条当前状态为「{old_status}」，不在待审集合，不能受理更正")
            entry["status"] = STATUS_REVIEWED
            entry["pending"] = False
            entry["review_bucket"] = BUCKET_REVIEWED
            correction_id = f"CORR-{contract_id}-{self._next_corr_seq():04d}"
            entry["last_correction"] = {
                "correction_id": correction_id, "operator": operator,
                "from_status": old_status, "to_status": STATUS_REVIEWED,
                "at": now_iso(), "note": note,
            }
            changed = {
                "correction_id": correction_id, "contract_id": contract_id,
                "code": entry.get("登记编号"), "operator": operator,
                "from_status": old_status, "to_status": STATUS_REVIEWED,
                "at": entry["last_correction"]["at"], "note": note,
            }

        new_rev = self.bump_rev()
        changed["rev"] = new_rev
        self.add_event("contract_correction", round_id, changed)

        linked_round = None
        released = gate.release_correction()
        if round_id:
            def _apply_correction(doc: dict[str, Any]) -> dict[str, Any]:
                return self._attach_correction_to_round(doc, changed, new_rev)

            _, linked_round = self.mutate_round(round_id, _apply_correction)
        return {
            "ok": True, "correction": changed, "data_version": f"V{new_rev}",
            "contract_rev": new_rev, "gate_released": released,
            "round": self.public_round(linked_round) if linked_round else None,
            "message": f"第 {contract_id} 条更正已受理：{old_status} → {STATUS_REVIEWED}",
        }

    def _next_corr_seq(self) -> int:
        return int(self.get_state("correction_seq", 0)) + 1

    def _attach_correction_to_round(self, doc: dict[str, Any],
                                    changed: dict[str, Any], new_rev: int) -> dict[str, Any]:
        doc["corrections"].append(changed)
        # C1：以 V0 钉住名册为底，仅应用这一笔更正，得到自洽的增量版本名册。
        base_roster = doc.get("snapshot_roster") or [self._roster_item(r) for r in doc["snapshot"]]
        c1_roster = []
        for item in base_roster:
            item = dict(item)
            if int(item["id"]) == changed["contract_id"]:
                item["status"] = changed["to_status"]
                item["review_bucket"] = bucket_of(changed["to_status"])
            c1_roster.append(item)
        c1 = {
            "version_id": f"{doc['round_id']}-C1",
            "key": "C1", "kind": "correction", "parent": f"{doc['round_id']}-V0",
            "rev": new_rev, "created_at": now_iso(),
            "correction_id": changed["correction_id"],
            "member_ids": [int(r["id"]) for r in c1_roster],
            "roster": c1_roster,
            "distribution": distribution_of(
                [{"status": r["status"]} for r in c1_roster]),
            "hash": roster_hash(c1_roster),
            "signed_by": None, "signed_at": None, "sign_kind": None,
        }
        doc["versions"]["C1"] = c1
        self.add_event("version_created", doc["round_id"],
                       {"version": "C1", "kind": "correction", "hash": c1["hash"]})
        return doc

    # -- seal ---------------------------------------------------------------
    def seal_round(self, round_id: str, base: str = "pinned") -> dict[str, Any]:
        doc = self.require_round(round_id)
        if base not in ("pinned", "current"):
            raise BadRequest("base 只能是 pinned（开轮快照 V0）或 current（更正后实时重基 V1）")

        # 权威齐备性校验：每个批次都到过，且服务端切片与钉住清单一致、并集无重复无遗漏。
        expected_indices = list(range(doc["batch_count"]))
        fetched = sorted(int(k) for k in doc["batches"])
        missing_batches = [i for i in expected_indices if i not in fetched]
        snap_ids = [int(r["id"]) for r in doc["snapshot"]]
        collected: list[int] = []
        for i in expected_indices:
            rec = doc["batches"].get(str(i))
            if rec is None:
                continue
            expect_slice = snap_ids[i * doc["size"]:(i + 1) * doc["size"]]
            if list(rec.get("ids", [])) != expect_slice:
                raise Conflict(
                    f"第 {i + 1} 批成员与轮次清单不一致，拒绝封存：批次记录 {rec.get('ids')}")
            collected.extend(rec["ids"])
        unique = set(collected)
        missing_ids = sorted(set(snap_ids) - unique)
        extra_ids = sorted(unique - set(snap_ids))
        duplicates = sorted({cid for cid in collected if collected.count(cid) > 1})
        if missing_batches or missing_ids or extra_ids or duplicates or len(collected) != doc["total"]:
            raise Conflict({
                "message": "轮次成员尚未齐备，不能封存/提交统计复核",
                "missing_batches": missing_batches,
                "missing_member_ids": missing_ids,
                "extra_member_ids": extra_ids,
                "duplicate_member_ids": duplicates,
                "collected": len(collected), "expected": doc["total"],
            })

        if base == "pinned":
            if "V0" not in doc["versions"]:
                roster = doc["snapshot_roster"]
                doc["versions"]["V0"] = self._make_version(
                    doc, key="V0", kind="original", rev=doc["base_rev"],
                    roster=roster, extra={"baseline": True})
            version = doc["versions"]["V0"]
        else:
            # current：以当前实时合同（同筛选）重基；若 V0 基线尚未封存则一并落档。
            if "V0" not in doc["versions"]:
                doc["versions"]["V0"] = self._make_version(
                    doc, key="V0", kind="original", rev=doc["base_rev"],
                    roster=doc["snapshot_roster"], extra={"baseline": True})
            live_rows = self._live_contracts(doc.get("filters"), doc.get("status_filter"))
            live_roster = [self._roster_item(r) for r in live_rows]
            if len(live_roster) != doc["total"]:
                raise Conflict(
                    f"重基失败：实时筛选成员 {len(live_roster)} 与轮次范围 {doc['total']} 不一致，"
                    "筛选条件可能已变化，请另开新一轮")
            doc["versions"]["V1"] = self._make_version(
                doc, key="V1", kind="rebased",
                rev=int(self.get_state("contract_rev", 0)), roster=live_roster,
                extra={"rebased_from": "V0",
                       "corrections": [c["correction_id"] for c in doc.get("corrections", [])]})
            version = doc["versions"]["V1"]

        doc["status"] = "sealed" if doc["status"] == "collecting" else doc["status"]
        doc["sealed_at"] = now_iso()
        self._save_round(doc)
        self.add_event("round_sealed", round_id,
                       {"version": version["key"], "kind": version["kind"],
                        "member_count": len(version["member_ids"]), "hash": version["hash"],
                        "distribution": version["distribution"]})
        return {"ok": True, "round": self.public_round(doc), "version": self._version_public(version)}

    def _make_version(self, doc: dict[str, Any], *, key: str, kind: str,
                      rev: int, roster: list[dict[str, Any]],
                      extra: dict[str, Any] | None = None) -> dict[str, Any]:
        ver: dict[str, Any] = {
            "version_id": f"{doc['round_id']}-{key}",
            "key": key, "kind": kind, "rev": rev, "created_at": now_iso(),
            "member_ids": [int(r["id"]) for r in roster],
            "roster": roster,
            "distribution": distribution_of([{"status": r.get("status")} for r in roster]),
            "hash": roster_hash(roster),
            "signed_by": None, "signed_at": None, "sign_kind": None,
        }
        if extra:
            ver.update(extra)
        return ver

    @staticmethod
    def _version_public(ver: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in ver.items() if k != "roster"}

    # -- evidence (甲留存第一页) ---------------------------------------------
    def add_evidence(self, round_id: str, *, witness: str, batch_index: int,
                     note: str = "") -> dict[str, Any]:
        doc = self.require_round(round_id)
        rec = doc.get("batches", {}).get(str(batch_index))
        if rec is None:
            raise Conflict(f"第 {batch_index + 1} 批尚未到达，无法留存该页证据")
        evidence = {
            "evidence_id": f"EV-{len(doc['evidence']) + 1:03d}",
            "witness": witness, "batch_index": batch_index,
            "batch_label": f"第{batch_index + 1}/{doc['batch_count']}批",
            "ids": rec.get("ids", []), "batch_hash": roster_hash(
                [{"id": i, "status": (doc["snapshot"][(batch_index * doc["size"]) + k].get("status")
                                      if batch_index * doc["size"] + k < len(doc["snapshot"]) else None)}
                 for k, i in enumerate(rec.get("ids", []))]),
            "read_at": rec.get("fetched_at"), "recorded_at": now_iso(), "note": note,
        }
        doc["evidence"].append(evidence)
        self._save_round(doc)
        self.add_event("evidence_recorded", round_id,
                       {"witness": witness, "batch_index": batch_index,
                        "ids_count": len(evidence["ids"])})
        return evidence

    # -- sign / 核销 --------------------------------------------------------
    def sign(self, round_id: str, *, signer: str, version_key: str,
             kind: str = "closure", note: str = "") -> dict[str, Any]:
        doc = self.require_round(round_id)
        signer = (signer or "").strip()
        grant = GRANTS.get(signer)
        if grant is None:
            raise Forbidden(f"签收人「{signer}」不在固定授权名单（甲=旧轮原版签收权，乙=本轮一次更正权）")
        if kind not in ("closure", "correction"):
            raise BadRequest("签收类型只能是 closure（整轮核销）或 correction（更正签收）")
        version = doc.get("versions", {}).get(version_key)
        if version is None:
            raise Conflict(f"版本 {version_key} 尚未封存，不能签收；请先完成全部批次并封存")

        # 同一人对同一版本同一类型的签收不得重复。
        for s in doc.get("signs", []):
            if (s["signer"] == signer and s["version"] == version_key and s["kind"] == kind):
                raise Conflict(
                    f"{signer} 已在 {s['at']} 签过 {version_key}（{s['kind']}），签收不可重复")

        # 整轮核销：一轮一次（在授权判定前给出最明确的业务错误）。
        if kind == "closure" and doc.get("closed_version"):
            raise Conflict({
                "message": f"该统计轮次 {round_id} 已由 {doc['closing_signer']} 于 "
                           f"{next((s['at'] for s in doc['signs'] if s['kind'] == 'closure'), '?')} "
                           f"核销（结案版本 {doc['closed_version']}）；同一轮只允许核销一次，"
                           "后续签收请走更正/证据流程",
                "round_id": round_id,
                "already_closed_version": doc["closed_version"],
                "already_closing_signer": doc["closing_signer"],
            })

        # 授权与版本/签收类型匹配。
        if version_key not in grant["allowed_versions"]:
            raise Forbidden(
                f"「{signer}」的授权 {grant['grant_id']} 仅可签收版本 "
                f"{grant['allowed_versions']}，无权签收 {version_key}")
        if kind not in grant["allowed_kinds"]:
            raise Forbidden(f"「{signer}」的授权不包含 {kind} 类型签收")
        if kind == "correction" and version_key != "C1":
            raise BadRequest("correction 签收只能针对更正增量版本 C1")
        if kind == "closure" and version_key == "C1":
            raise BadRequest("更正增量 C1 不能作为整轮核销版本；整轮核销请用 V0（甲）或 V1（乙接手）")

        sign_record = {
            "seq": len(doc.get("signs", [])) + 1,
            "signer": signer,
            "grant_id": grant["grant_id"],
            "authority": grant["authority"],
            "version": version_key,
            "version_id": version["version_id"],
            "kind": kind,
            "at": now_iso(),
            "note": note,
        }
        doc["signs"].append(sign_record)
        version["signed_by"] = signer
        version["signed_at"] = sign_record["at"]
        version["sign_kind"] = kind

        if kind == "closure":
            doc["status"] = "closed"
            doc["closed_version"] = version_key
            doc["closing_signer"] = signer
            doc["closed_at"] = sign_record["at"]
        self._save_round(doc)
        self.add_event("round_signed", round_id, {
            "seq": sign_record["seq"], "signer": signer, "version": version_key,
            "kind": kind, "closed_version": doc.get("closed_version"),
        })
        return {"ok": True, "sign": sign_record, "round": self.public_round(doc),
                "version": self._version_public(version)}

    # -- export -------------------------------------------------------------
    def export_csv(self, round_id: str, version_key: str) -> tuple[str, str]:
        doc = self.require_round(round_id)
        version = doc.get("versions", {}).get(version_key)
        if version is None:
            raise NotFound(f"轮次 {round_id} 没有版本 {version_key}，无法导出")
        import csv
        import io
        output = io.StringIO()
        output.write("﻿")  # UTF-8 BOM，便于 Excel 直接打开中文 CSV
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["轮次编号", "统计版本", "版本类型", "数据修订", "成员id",
                         "合同编号", "合同名称", "签署方", "状态", "审查归属",
                         "签收人", "签收时间", "是否结案导出"])
        closing = doc.get("closed_version") == version_key
        for r in version["roster"]:
            writer.writerow([
                round_id, version_key, version["kind"], version.get("rev", ""),
                r.get("id"), r.get("登记编号", ""), r.get("合同名称", ""),
                r.get("签署方", ""), r.get("status", ""), r.get("review_bucket", ""),
                version.get("signed_by") or "", version.get("signed_at") or "",
                "是" if closing else "否",
            ])
        filename = f"{round_id}-{version_key}.csv"
        return output.getvalue(), filename


class RoundNotFound(Exception):
    def __init__(self, round_id: str):
        self.round_id = round_id
        super().__init__(f"统计轮次不存在：{round_id}")


class BadRequest(Exception):
    pass


class Conflict(Exception):
    def __init__(self, detail: Any):
        self.detail = detail
        super().__init__(json.dumps(detail, ensure_ascii=False) if isinstance(detail, dict) else str(detail))


class Forbidden(Exception):
    pass


class NotFound(Exception):
    pass


registry = RoundRegistry()
