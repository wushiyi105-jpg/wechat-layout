"""Typer command line for wechat_layout."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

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
    load_case,
    run_report,
)
from wechat_layout.domain.model import (
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeout,
)
from wechat_layout.domain.store import SheetStore

app = typer.Typer(help="公众号排版：直接产出可粘贴 HTML")
console = Console()

FAILURE_CODES = {
    CaseValidationError: 2,
    ModelConfigError: 3,
    FactsError: 2,
    ModelTimeout: 4,
    ModelHTTPError: 4,
    ModelOutputError: 5,
    GateFailure: 5,
    EditsRejected: 6,
    ConfirmedVersionError: 6,
    ReportNotFound: 7,
    TamperError: 8,
}


def _store(db: Path | None) -> SheetStore:
    return SheetStore(db)


def _exit_code(exc: Exception) -> int:
    return next((value for kind, value in FAILURE_CODES.items() if isinstance(exc, kind)), 1)


@app.command()
def intake(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """Validate a case and write a model-pending draft."""
    try:
        case = load_case(input_path)
        draft = build_draft(case)
    except (CaseValidationError, json.JSONDecodeError, OSError) as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    console.print(f"[green]已写出草稿：{out}[/green]")
    console.print("状态：model_pending（尚未调用运行时模型）")


@app.command()
def run(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Split the draft, call the runtime model and store a layout sheet."""
    try:
        case = load_case(input_path)
        record, gate = run_report(case, store=_store(db))
    except Exception as exc:  # noqa: BLE001 - mapped to explicit exit codes
        code = _exit_code(exc)
        console.print(f"[red]生成失败（退出 {code}）：{exc}[/red]")
        raise typer.Exit(code) from exc
    console.print(f"[green]排版单 {record['report_id']} 已保存（v{record['version']}）[/green]")
    console.print(f"门禁 {gate['checks_count']} 项，未通过 {len(gate['failed'])} 项")
    console.print(
        f"版块 {record['section_count']} 个、数字表述 {record['claim_count']} 条、"
        f"HTML {record['html_bytes']} 字节"
    )


@app.command()
def show(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Print one stored layout sheet."""
    row = _store(db).get(report_id)
    if row is None:
        console.print(f"[red]未找到排版单：{report_id}[/red]")
        raise typer.Exit(7)
    console.print(row["markdown"])


@app.command()
def export(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
    fmt: Annotated[str, typer.Option("--format", "-f")] = "html",
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Export the pasteable HTML (default) or the Markdown sheet."""
    if fmt not in {"html", "md"}:
        console.print("[red]--format 只支持 html 或 md[/red]")
        raise typer.Exit(2)
    row = _store(db).get(report_id)
    if row is None:
        console.print(f"[red]未找到排版单：{report_id}[/red]")
        raise typer.Exit(7)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = row["html"] if fmt == "html" else row["markdown"]
    out.write_text(payload, encoding="utf-8")
    console.print(f"[green]已导出 {fmt}：{out}[/green]")


@app.command()
def revise(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
    patch_path: Annotated[Path, typer.Option("--patch", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Apply a JSON edit patch and re-run the gates."""
    try:
        patch = json.loads(patch_path.read_text(encoding="utf-8"))
        record = apply_edits(report_id, patch, store=_store(db))
    except Exception as exc:  # noqa: BLE001
        code = _exit_code(exc)
        console.print(f"[red]改稿失败（退出 {code}）：{exc}[/red]")
        raise typer.Exit(code) from exc
    console.print(f"[green]已生成新版本 {record['report_id']}（v{record['version']}）[/green]")


@app.command()
def confirm(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Verify the digest and lock the layout sheet."""
    try:
        record = confirm_report(report_id, store=_store(db))
    except Exception as exc:  # noqa: BLE001
        code = _exit_code(exc)
        console.print(f"[red]确认失败（退出 {code}）：{exc}[/red]")
        raise typer.Exit(code) from exc
    console.print(f"[green]排版单 {record['report_id']} 已确认锁定[/green]")


@app.command()
def history(
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """List stored sheets and summary counters."""
    store = _store(db)
    rows = store.list()
    if not rows:
        console.print("暂无排版单")
        return
    for row in rows:
        console.print(
            f"{row['report_id']} v{row['version']} {row['status']} "
            f"版块 {row['section_count']} 个 数字表述 {row['claim_count']} 条"
        )
    console.print(f"汇总：{json.dumps(store.summary(), ensure_ascii=False)}")


@app.command()
def doctor() -> None:
    """Report package and sample availability."""
    sample = Path(__file__).resolve().parents[2] / "examples" / "wechat-layout-case.json"
    console.print(f"package=wechat_layout version={__version__}")
    console.print(f"sample={'ok' if sample.exists() else 'missing'} path={sample}")
    if not sample.exists():
        raise typer.Exit(1)


@app.command()
def agent_run(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Run the tool-or-final agent loop and enforce all gates."""
    try:
        case = load_case(input_path)
        record = agent.run_agent_report(case, store=_store(db))
    except Exception as exc:  # noqa: BLE001
        code = _exit_code(exc)
        console.print(f"[red]Agent 执行失败（退出 {code}）：{exc}[/red]")
        raise typer.Exit(code) from exc
    summary = record["agent_plan"]["summary"]
    console.print(
        f"[green]{record['report_id']} 步数 {summary['step_count']} "
        f"工具 {summary['tools']}[/green]"
    )
    console.print(f"plan_sha256={record['plan_sha256']}")
    console.print(f"final_sha256={record['final_sha256']}")


@app.command()
def agent_confirm(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Replay tool observations and re-run gates before confirming."""
    try:
        record = agent.confirm_agent(report_id, store=_store(db))
    except Exception as exc:  # noqa: BLE001
        code = _exit_code(exc)
        console.print(f"[red]Agent 确认失败（退出 {code}）：{exc}[/red]")
        raise typer.Exit(code) from exc
    console.print(f"[green]已确认：{record['report_id']}[/green]")


settings_app = typer.Typer(help="BYOK 运行时模型设置")
app.add_typer(settings_app, name="settings")


@settings_app.command("show")
def settings_show() -> None:
    """Show effective model settings with a masked key."""
    console.print(json.dumps(ai_settings.settings_view(), ensure_ascii=False, indent=2))


@settings_app.command("save")
def settings_save(
    base_url: Annotated[str, typer.Option("--base-url")],
    model: Annotated[str, typer.Option("--model")],
    api_key: Annotated[str | None, typer.Option("--api-key")] = None,
    timeout: Annotated[str | None, typer.Option("--timeout")] = None,
) -> None:
    """Save BYOK settings in the local SQLite row."""
    try:
        result = ai_settings.save_settings(base_url, model, api_key, timeout)
    except ValueError as exc:
        console.print(f"[red]保存失败：{exc}[/red]")
        raise typer.Exit(7) from exc
    console.print(json.dumps(result, ensure_ascii=False, indent=2))


@settings_app.command("test")
def settings_test() -> None:
    """Send one synthetic probe request with saved settings."""
    try:
        result = ai_settings.probe_saved()
    except ModelConfigError as exc:
        console.print(f"[red]测试失败：{exc}[/red]")
        raise typer.Exit(3) from exc
    console.print(json.dumps(result, ensure_ascii=False, indent=2))


@settings_app.command("clear")
def settings_clear() -> None:
    """Clear the sealed API key while keeping base URL and model."""
    console.print(json.dumps(ai_settings.clear_key(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    app()
