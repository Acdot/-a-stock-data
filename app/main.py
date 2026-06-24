from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.data_sources import (
    build_ai_explanation,
    build_ai_evidence_review,
    build_ai_subjective_score,
    build_backtest,
    build_document_texts,
    build_research,
    build_v2_score,
    build_valuation,
    normalize_code,
    schedule_v2_job,
    schedule_refresh,
    start_background_updater,
    start_v2_job_worker,
    v2_job_status,
)


ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"

app = FastAPI(title="公司估值平台", version="0.1.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.on_event("startup")
def startup() -> None:
    start_background_updater()
    start_v2_job_worker()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/calibration")
def calibration() -> FileResponse:
    return FileResponse(STATIC_DIR / "calibration.html")


@app.get("/modern")
def modern() -> FileResponse:
    return FileResponse(STATIC_DIR / "modern.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/valuation/{code}")
def valuation(code: str) -> dict:
    try:
        normalize_code(code)
        return build_valuation(code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"数据源请求失败：{exc}") from exc


@app.get("/api/research/{code}")
def research(code: str) -> dict:
    try:
        normalize_code(code)
        return build_research(code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"数据源请求失败：{exc}") from exc


@app.get("/api/v2-score/{code}")
def v2_score(code: str) -> dict:
    try:
        normalize_code(code)
        return build_v2_score(code, generate_ai=False, schedule_updates=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"V2评分生成失败：{exc}") from exc


@app.post("/api/v2-score/{code}")
def v2_score_ai(code: str, force: bool = False) -> dict:
    try:
        normalize_code(code)
        return build_v2_score(code, generate_ai=True, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"V2 AI评分生成失败：{exc}") from exc


@app.post("/api/v2-job/{code}")
def start_v2_job(code: str, force: bool = False) -> dict:
    try:
        normalized = normalize_code(code)
        return schedule_v2_job(normalized, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"完整评分任务启动失败：{exc}") from exc


@app.get("/api/v2-job/{code}")
def get_v2_job(code: str) -> dict:
    try:
        normalized = normalize_code(code)
        return v2_job_status(normalized)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"完整评分任务状态读取失败：{exc}") from exc


@app.post("/api/ai-explain/{code}")
def ai_explain(code: str, force: bool = False) -> dict:
    try:
        normalize_code(code)
        return build_ai_explanation(code, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI 解读生成失败：{exc}") from exc


@app.post("/api/ai-evidence/{code}")
def ai_evidence(code: str, force: bool = False) -> dict:
    try:
        normalize_code(code)
        return build_ai_evidence_review(code, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI 证据精筛失败：{exc}") from exc


@app.post("/api/ai-subjective/{code}")
def ai_subjective(code: str, force: bool = False) -> dict:
    try:
        normalize_code(code)
        return build_ai_subjective_score(code, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI 主观评分失败：{exc}") from exc


@app.get("/api/documents/{code}")
def documents(code: str, force: bool = False) -> dict:
    try:
        normalize_code(code)
        return build_document_texts(code, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"文档原文获取失败：{exc}") from exc


@app.get("/api/backtest")
def backtest() -> dict:
    try:
        return build_backtest()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"回测失败：{exc}") from exc


@app.post("/api/refresh/{code}")
def refresh(code: str) -> dict:
    try:
        normalized = normalize_code(code)
        scheduled = schedule_refresh(normalized)
        return {"status": "queued" if scheduled else "already_queued", "code": normalized}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
