"""FastAPI entry point for wechat_layout."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from wechat_layout import __version__
from wechat_layout.domain.engine import CaseValidationError, build_draft

app = FastAPI(title="公众号排版", version=__version__)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "公众号排版",
            "difference": "直接产出可粘贴 HTML",
            "model_task": "基于用户稿件生成有实际排版结构的HTML并核对事实",
            "artifact": "可粘贴排版HTML",
            "stage": "A · 原创骨架，模型路径待实现",
        },
    )


@app.post("/intake")
def intake(case: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_draft(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
