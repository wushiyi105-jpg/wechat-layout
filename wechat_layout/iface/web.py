"""FastAPI entry point for wechat_layout."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from wechat_layout import __version__
from wechat_layout.domain import agent, ai_settings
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
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeout,
)
from wechat_layout.domain.plan import PlanError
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
            "stage": "C · 工具取证 + 版块规划 + 可粘贴 HTML",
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
        record, gate = run_report(case, store=store)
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
    except TamperError as exc:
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


@app.get("/workbench", response_class=HTMLResponse)
def workbench_page(request: Request) -> HTMLResponse:
    store = _store()
    try:
        summary = store.summary()
        rows = store.list()
    finally:
        store.close()
    return templates.TemplateResponse(
        request=request,
        name="workbench.html",
        context={"title": "工作台", "summary": summary, "rows": rows},
    )


@app.get("/intake", response_class=HTMLResponse)
def intake_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request, name="intake.html", context={"title": "录入"}
    )


@app.get("/reports-page", response_class=HTMLResponse)
def reports_page(request: Request) -> HTMLResponse:
    store = _store()
    try:
        summary = store.summary()
        rows = store.list()
    finally:
        store.close()
    return templates.TemplateResponse(
        request=request,
        name="reports.html",
        context={"title": "排版库", "summary": summary, "rows": rows},
    )


@app.get("/agent", response_class=HTMLResponse)
def agent_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request, name="agent.html", context={"title": "Agent 执行"}
    )


@app.post("/agent/reports")
def agent_reports(case: dict[str, Any]) -> dict[str, Any]:
    store = _store()
    try:
        record = agent.run_agent_report(case, store=store)
    except ModelConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ModelTimeout as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except (ModelHTTPError, ModelOutputError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (CaseValidationError, FactsError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PlanError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except GateFailure as exc:
        raise HTTPException(status_code=422, detail={"failed": exc.gate["failed"]}) from exc
    finally:
        store.close()
    summary = record["agent_plan"]["summary"]
    return {
        "report_id": record["report_id"],
        "gate": record["marks"]["passed"],
        "step_count": summary["step_count"],
        "tools": summary["tools"],
        "plan_sha256": record["plan_sha256"],
        "final_sha256": record["final_sha256"],
        "page": f"/reports/{record['report_id']}/page",
    }


@app.post("/agent/run")
def agent_run(case: dict[str, Any]) -> dict[str, Any]:
    return agent_reports(case)


@app.post("/agent/{report_id}/confirm")
def agent_confirm(report_id: str) -> dict[str, Any]:
    store = _store()
    try:
        record = agent.confirm_agent(report_id, store=store)
    except ReportNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TamperError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        store.close()
    return {"report_id": record["report_id"], "status": record["status"]}


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={"title": "BYOK 设置", "settings": ai_settings.settings_view()},
    )


@app.get("/settings/api")
def settings_api() -> dict[str, Any]:
    return ai_settings.settings_view()


@app.post("/settings/api")
def settings_save(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return ai_settings.save_settings(
            str(payload.get("base_url", "")),
            str(payload.get("model", "")),
            payload.get("api_key"),
            payload.get("timeout"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/settings/test")
def settings_test() -> dict[str, Any]:
    try:
        return ai_settings.probe_saved()
    except ModelConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.delete("/settings/key")
def settings_clear_key() -> dict[str, Any]:
    return ai_settings.clear_key()


@app.get("/about", response_class=HTMLResponse)
def about_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request, name="about.html", context={"title": "边界与可靠性"}
    )


@app.get("/sample")
def sample() -> Any:
    if not SAMPLE.exists():
        raise HTTPException(status_code=404, detail="sample missing")
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
