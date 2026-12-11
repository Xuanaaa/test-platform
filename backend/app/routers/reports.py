from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response

from app.config import settings

router = APIRouter(tags=["Embedded E2E Report Viewer"])

VIEWER_DIR = Path(__file__).resolve().parent.parent / "static" / "e2e-viewer"


@router.get("/reports/{run_key}/")
@router.get("/reports/{run_key}/index.html")
def serve_report_shell(run_key: str):
    """Serve the single shared Allure3+Midscene single-page report UI."""
    shell = VIEWER_DIR / "report-shell.html"
    if not shell.is_file():
        raise HTTPException(status_code=404, detail="报告前端模板未部署")
    return FileResponse(shell, media_type="text/html; charset=utf-8")


@router.get("/reports/{run_key}/midscene-player/")
@router.get("/reports/{run_key}/midscene-player/index.html")
def serve_midscene_player(run_key: str):
    """Serve the single shared Midscene/Playwright step replay player."""
    player = VIEWER_DIR / "midscene-player.html"
    if not player.is_file():
        raise HTTPException(status_code=404, detail="回放播放器模板未部署")
    return FileResponse(player, media_type="text/html; charset=utf-8")


@router.get("/reports/{run_key}/action-labels.json")
@router.get("/reports/{run_key}/midscene-player/action-labels.json")
def serve_action_labels(run_key: str):
    """Serve the single canonical Midscene/Playwright action-to-Chinese mapping."""
    labels = VIEWER_DIR / "action-labels.json"
    if not labels.is_file():
        return JSONResponse(content={})
    return FileResponse(labels, media_type="application/json; charset=utf-8")


@router.get("/reports/{run_key}/midscene-allure-bridge.js")
def serve_bridge_stub(run_key: str):
    """Serve optional Allure bridge script cleanly without 404 in pure-JSON mode."""
    target = (settings.storage_path / "reports" / run_key / "midscene-allure-bridge.js").resolve()
    if target.is_file():
        return FileResponse(target, media_type="application/javascript")
    return Response(content="// pure-JSON mode bridge no-op\n", media_type="application/javascript")


@router.get("/reports/{run_key}/{asset_path:path}")
def serve_report_asset(run_key: str, asset_path: str):
    """Serve per-run JSON data (widgets/summary.json, replay-index.json, replay-data/*, history/*, replay-assets/*)."""
    run_root = (settings.storage_path / "reports" / run_key).resolve()
    target = (run_root / asset_path).resolve()
    if not str(target).startswith(str(run_root)):
        raise HTTPException(status_code=404, detail="报告资源不存在")
    if target.is_file():
        return FileResponse(target)
    # Optional Allure raw test-result JSON fallback for pure-JSON ingested reports
    if asset_path.startswith("data/test-results/") and asset_path.endswith(".json"):
        return JSONResponse(content={})
    raise HTTPException(status_code=404, detail="报告资源不存在")
