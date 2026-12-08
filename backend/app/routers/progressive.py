"""渐进统计轮次接口：场景演练控制 + 分批收集 + 版本封存 + 甲乙签收核销 + 版本导出。

路由前缀 ``/api/progressive``，在 ``app.main`` 中先于通用资源路由注册，
避免 ``/api/{module}/{entry_id}`` 抢先匹配多段路径。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import progressive as pc
from app.progressive import (
    BadRequest,
    Conflict,
    Forbidden,
    NotFound,
    RoundNotFound,
    gate,
    registry,
)

router = APIRouter(prefix="/api/progressive", tags=["渐进统计轮次"])


# ---------------------------------------------------------------------------
# 请求模型
# ---------------------------------------------------------------------------

class PrepareBody(BaseModel):
    count: int = Field(default=pc.DEFAULT_COUNT, ge=1, le=10000)
    anchor_id: int = Field(default=pc.ANCHOR_ID, ge=1)


class ArmBody(BaseModel):
    target: str = Field(default="progressive",
                        description="progressive | legacy | both，决定武装哪条末页链路")
    delay_ms: int = 0


class ReleaseBody(BaseModel):
    target: str = Field(default="all")


class CorrectBody(BaseModel):
    operator: str = "乙"
    round_id: str | None = None
    note: str = ""


class OpenRoundBody(BaseModel):
    filters: dict[str, str] = Field(default_factory=dict)
    status: str | None = None
    size: int = pc.DEFAULT_BATCH_SIZE


class SealBody(BaseModel):
    base: str = Field(default="pinned", description="pinned=开轮快照V0；current=更正后重基V1")


class SignBody(BaseModel):
    signer: str
    version: str
    kind: str = "closure"
    note: str = ""


class EvidenceBody(BaseModel):
    witness: str = "甲"
    batch_index: int = 0
    note: str = ""


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, RoundNotFound) or isinstance(exc, NotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, BadRequest):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, Forbidden):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, Conflict):
        detail = exc.detail
        return HTTPException(status_code=409, detail=detail)
    return HTTPException(status_code=500, detail=str(exc))


# ---------------------------------------------------------------------------
# 场景准备与闸门
# ---------------------------------------------------------------------------

@router.post("/scenario/prepare")
def scenario_prepare(body: PrepareBody) -> dict[str, Any]:
    manifest = registry.prepare_scenario(count=body.count, anchor_id=body.anchor_id)
    return {"ok": True, "manifest": manifest}


@router.get("/scenario/status")
def scenario_status() -> dict[str, Any]:
    return registry.scenario_status()


@router.post("/scenario/arm-stall")
def scenario_arm(body: ArmBody) -> dict[str, Any]:
    targets = {
        "progressive": ["contract-last"],
        "legacy": ["contract-legacy-last"],
        "both": ["contract-last", "contract-legacy-last"],
    }.get(body.target, ["contract-last"])
    armed = [gate.arm(name, target="progressive-last" if name == "contract-last"
                      else "legacy-last") for name in targets]
    registry.add_event("gate_armed", None, {"target": body.target, "gates": armed})
    return {"ok": True, "gates": armed}


@router.post("/scenario/release-stall")
def scenario_release(body: ReleaseBody) -> dict[str, Any]:
    names = (["contract-last", "contract-legacy-last"] if body.target == "all"
             else [f"contract-{body.target}-last"] if body.target in ("progressive", "legacy")
             else [body.target])
    released = [gate.release(name, reason="manual-release") for name in names]
    registry.add_event("gate_released", None, {"gates": released})
    return {"ok": True, "gates": released}


@router.post("/scenario/correct-anchor")
def scenario_correct_anchor(body: CorrectBody) -> dict[str, Any]:
    """固定锚点（默认第 201 条）更正；提交即释放被停住的末页。"""
    manifest = registry.get_state("scenario_manifest") or {}
    anchor_id = int(manifest.get("anchor_id", pc.ANCHOR_ID))
    try:
        return registry.submit_correction(
            anchor_id, operator=body.operator, round_id=body.round_id, note=body.note)
    except Exception as exc:  # noqa: BLE001 - 统一映射为 HTTP 错误
        raise _http_error(exc) from exc


@router.post("/contracts/{contract_id}/corrections")
def correct_contract(contract_id: int, body: CorrectBody) -> dict[str, Any]:
    try:
        return registry.submit_correction(
            contract_id, operator=body.operator, round_id=body.round_id, note=body.note)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


# ---------------------------------------------------------------------------
# 轮次
# ---------------------------------------------------------------------------

@router.post("/rounds")
def open_round(body: OpenRoundBody) -> dict[str, Any]:
    try:
        return registry.open_round(filters=body.filters, status=body.status, size=body.size)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/rounds")
def list_rounds() -> dict[str, Any]:
    return {"items": registry.list_rounds_summary()}


@router.get("/rounds/{round_id}")
def get_round(round_id: str) -> dict[str, Any]:
    try:
        return registry.public_round(registry.require_round(round_id))
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/rounds/{round_id}/batches/{index}")
def get_batch(round_id: str, index: int) -> dict[str, Any]:
    try:
        return registry.fetch_batch(round_id, index)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.post("/rounds/{round_id}/seal")
def seal_round(round_id: str, body: SealBody) -> dict[str, Any]:
    try:
        return registry.seal_round(round_id, base=body.base)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.post("/rounds/{round_id}/sign")
def sign_round(round_id: str, body: SignBody) -> dict[str, Any]:
    try:
        return registry.sign(round_id, signer=body.signer, version_key=body.version,
                             kind=body.kind, note=body.note)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.post("/rounds/{round_id}/evidence")
def add_evidence(round_id: str, body: EvidenceBody) -> dict[str, Any]:
    try:
        return {"ok": True,
                "evidence": registry.add_evidence(
                    round_id, witness=body.witness, batch_index=body.batch_index,
                    note=body.note)}
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc


@router.get("/rounds/{round_id}/export")
def export_round(round_id: str,
                 version: str = Query(default="V0")) -> StreamingResponse:
    try:
        csv_text, filename = registry.export_csv(round_id, version)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc) from exc
    return StreamingResponse(
        iter([csv_text]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/events")
def get_events(round_id: str | None = None, limit: int = Query(default=300, le=2000)) -> dict[str, Any]:
    return {"items": registry.list_events(round_id=round_id, limit=limit)}
