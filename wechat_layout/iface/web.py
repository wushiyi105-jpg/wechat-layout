"""FastAPI entry point for wechat_layout."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from wechat_layout import __version__
from wechat_layout.domain.engine import (
    CaseValidationError,
    ConfirmedVersionError,
    EditsRejected,
    FactsError,
    GateFailure,
    ReportNotFound,
    TamperError,
    apply_edits,
    build_draft,
    confirm_report,
    run_report,
)
from wechat_layout.domain.model import (
    ModelConfig,
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeout,
)
from wechat_layout.domain.store import SheetStore

app = FastAPI(title="公众号排版", version=__version__)
BASE = Path(__file__).resolve().parents[1]
templates = Jinja2Templates(directory=str(BASE / "templates"))
SAMPLE = BASE.parent / "examples" / "wechat-layout-case.json"


def _store() -> SheetStore:
    return SheetStore()


def _row(report_id: str) -> dict[str, Any]:
    store = _store()
    try:
        row = store.get(report_id)
    finally:
        store.close()
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown report: {report_id}")
    return row


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    store = _store()
    try:
        summary = store.summary()
    finally:
        store.close()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "公众号排版",
            "difference": "直接产出可粘贴 HTML",
            "model_task": "基于用户稿件生成有实际排版结构的HTML并核对事实",
            "artifact": "可粘贴排版HTML",
            "stage": "B · 结构块排版 + 事实核对 + 20 项门禁",
            "summary": summary,
        },
    )


@app.post("/intake")
def intake(case: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_draft(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/reports")
def create_report(case: dict[str, Any]) -> dict[str, Any]:
    store = _store()
    try:
        record, gate = run_report(case, config=ModelConfig.from_env(), store=store)
    except ModelConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ModelTimeout as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except (ModelHTTPError, ModelOutputError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (CaseValidationError, FactsError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except GateFailure as exc:
        raise HTTPException(status_code=422, detail={"failed": exc.gate["failed"]}) from exc
    finally:
        store.close()
    return {
        "report_id": record["report_id"],
        "gate": gate["passed"],
        "version": record["version"],
        "sections": record["section_count"],
    }


@app.get("/reports")
def list_reports() -> dict[str, Any]:
    store = _store()
    try:
        rows = store.list()
        summary = store.summary()
    finally:
        store.close()
    return {
        "summary": summary,
        "reports": [
            {
                "report_id": row["report_id"],
                "version": row["version"],
                "status": row["status"],
                "sections": row["section_count"],
                "claims": row["claim_count"],
            }
            for row in rows
        ],
    }


@app.get("/reports/{report_id}")
def get_report(report_id: str) -> dict[str, Any]:
    row = _row(report_id)
    return {
        "report_id": row["report_id"],
        "version": row["version"],
        "status": row["status"],
        "payload": row["payload"],
        "gate": row["marks"],
        "counts": row["facts"]["counts"],
        "anchors": row["facts"]["anchors"],
    }


@app.get("/reports/{report_id}/page", response_class=HTMLResponse)
def report_page(request: Request, report_id: str) -> HTMLResponse:
    row = _row(report_id)
    return templates.TemplateResponse(
        request=request,
        name="card.html",
        context={
            "title": row["title"],
            "report_id": row["report_id"],
            "version": row["version"],
            "status": row["status"],
            "markdown": row["markdown"],
            "gate_passed": row["marks"].get("passed", False),
            "counts": row["facts"]["counts"],
            "sections": row["payload"]["layout"],
            "claims": row["payload"]["claims"],
            "terms": row["payload"]["terms"],
        },
    )


@app.get("/reports/{report_id}/sheet", response_class=PlainTextResponse)
def report_sheet(report_id: str) -> str:
    return _row(report_id)["markdown"]


@app.get("/reports/{report_id}/html", response_class=HTMLResponse)
def report_html(report_id: str) -> str:
    return _row(report_id)["html"]


@app.post("/reports/{report_id}/edits")
def edit_report(report_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    store = _store()
    try:
        record = apply_edits(report_id, patch, store=store)
    except ReportNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConfirmedVersionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except EditsRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        store.close()
    return {"report_id": record["report_id"], "version": record["version"]}


@app.post("/reports/{report_id}/confirm")
def confirm(report_id: str) -> dict[str, Any]:
    store = _store()
    try:
        record = confirm_report(report_id, store=store)
    except ReportNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TamperError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        store.close()
    return {"report_id": record["report_id"], "status": record["status"]}


@app.get("/sample")
def sample() -> Any:
    if not SAMPLE.exists():
        raise HTTPException(status_code=404, detail="sample missing")
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
