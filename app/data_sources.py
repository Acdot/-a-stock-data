from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from queue import Empty, Queue
from typing import Any, Callable
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
SCORE_MAX = 10
HIGH_SCORE_THRESHOLD = 8.5
WATCH_SCORE_THRESHOLD = 7.0
NEUTRAL_SCORE_THRESHOLD = 5.5
LOW_MODULE_THRESHOLD = 4
EASTMONEY_LAST_CALL = 0.0
EASTMONEY_LOCK = threading.Lock()
CNINFO_ORGID_MAP: dict[str, str] = {}
CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "data_sources"
CACHE_TTL_SECONDS = {
    "quote": 60,
    "pe_history": 86400,
    "income_statement": 86400,
    "balance_sheet": 86400,
    "cash_flow": 86400,
    "quarterly_income_statement": 21600,
    "quarterly_balance_sheet": 21600,
    "quarterly_cash_flow": 21600,
    "financial_indicators": 21600,
    "company": 86400,
    "concepts": 86400,
    "reports": 21600,
    "document_texts": 604800,
    "dividends": 86400,
    "buybacks": 86400,
    "holders": 86400,
    "lockup": 21600,
    "announcements": 21600,
    "news": 21600,
    "margin": 21600,
    "block_trades": 21600,
    "ai_explanation": 604800,
    "ai_evidence_review": 604800,
    "ai_subjective_score": 604800,
    "ai_v2_score": 604800,
}
CACHE_LABELS = {
    "quote": "行情",
    "pe_history": "PE历史估值",
    "income_statement": "利润表",
    "balance_sheet": "资产负债表",
    "cash_flow": "现金流量表",
    "quarterly_income_statement": "最新季度利润表",
    "quarterly_balance_sheet": "最新季度资产负债表",
    "quarterly_cash_flow": "最新季度现金流量表",
    "financial_indicators": "扶摇财务指标",
    "company": "公司资料",
    "concepts": "概念板块",
    "reports": "研报",
    "document_texts": "年报/研报原文",
    "dividends": "分红",
    "buybacks": "回购",
    "holders": "股东户数",
    "lockup": "解禁",
    "announcements": "公告",
    "news": "新闻",
    "margin": "融资融券",
    "block_trades": "大宗交易",
    "ai_explanation": "AI解读",
    "ai_evidence_review": "AI证据精筛",
    "ai_subjective_score": "AI主观评分",
}
CORE_SOURCE_NAMES = ["quote", "income_statement", "balance_sheet", "cash_flow", "company"]
BACKTEST_SAMPLE_GROUPS = {
    "消费品牌": ["600519", "000858", "000568", "600887", "603288", "000651", "600690", "000333", "600809", "600872", "601888", "600754"],
    "成长科技": [
        "300750", "002594", "601012", "300274", "002371", "300124", "600089", "603986", "002050", "300014",
        "688981", "603501", "688012", "002475", "300782", "002415", "688111", "688008", "688041", "688256",
        "600031", "600570", "002410", "300454", "300496", "300033", "002230",
    ],
    "医药医疗": ["603259", "300760", "600276", "000538", "300015", "688235", "000661", "600436", "300122", "600196"],
    "周期资源": ["601899", "600028", "601088", "600309", "600019", "600585", "601600", "603993", "600362", "603799", "002714", "300498", "601919", "600018"],
    "公用分红": ["600900", "600886", "600674", "600795", "601985", "600027", "600011", "601006", "600025", "601816", "600009", "600377"],
    "金融": ["000001", "601318", "600030", "300059", "600036", "601166", "601688", "601601", "601398", "601628", "601288", "601211"],
    "地产基建": ["600512", "601668", "601390", "601186", "600048", "000002", "001979", "600383", "601800", "600039"],
}
BACKTEST_SAMPLE_CODES = [code for codes in BACKTEST_SAMPLE_GROUPS.values() for code in codes]
BACKTEST_SAMPLE_GROUP_BY_CODE = {
    code: group for group, codes in BACKTEST_SAMPLE_GROUPS.items() for code in codes
}
FINANCIAL_REPORT_PERIODS = 12
FINANCIAL_REPORT_TYPE = "4"
DOCUMENT_TEXT_SCHEMA_VERSION = 9
DOCUMENT_ANNUAL_REPORT_TARGET = 5
DOCUMENT_ANNUAL_REPORT_FETCH = 20
DOCUMENT_LATEST_PERIODIC_TARGET = 1
DOCUMENT_LATEST_PERIODIC_FETCH = 20
DOCUMENT_RESEARCH_REPORT_TARGET = 10
DOCUMENT_RESEARCH_REPORT_FETCH = 12
FUYAO_BASE_URL = "https://fuyao.aicubes.cn"
WATCHLIST_FILE = CACHE_DIR / "watchlist.json"
REFRESH_QUEUE: Queue[str] = Queue()
REFRESHING_CODES: set[str] = set()
REFRESH_LOCK = threading.Lock()
BACKGROUND_STARTED = False
V2_JOB_QUEUE: Queue[tuple[str, bool]] = Queue()
V2_RUNNING_CODES: set[str] = set()
V2_JOB_LOCK = threading.Lock()
V2_JOB_STARTED = False
CACHE_VERSION = 3
CACHE_ITEM_VERSIONS = {
    "quote": 6,
    "income_statement": 9,
    "balance_sheet": 9,
    "cash_flow": 9,
    "quarterly_income_statement": 1,
    "quarterly_balance_sheet": 1,
    "quarterly_cash_flow": 1,
    "financial_indicators": 1,
    "dividends": 4,
    "ai_explanation": 1,
    "document_texts": 9,
    "ai_evidence_review": 5,
    "ai_subjective_score": 4,
    "ai_v2_score": 1,
    "buybacks": 1,
    "announcements": 5,
    "news": 1,
    "margin": 1,
    "block_trades": 1,
}


def cache_version_for(name: str) -> int:
    return CACHE_ITEM_VERSIONS.get(name, CACHE_VERSION)


def is_bj_code_value(code: str) -> bool:
    normalized = normalize_code(code)
    return normalized.startswith(("920", "8", "4"))


def is_sh_code_value(code: str) -> bool:
    normalized = normalize_code(code)
    return normalized.startswith("6") or (normalized.startswith("9") and not is_bj_code_value(normalized))


def market_prefix(code: str) -> str:
    normalized = normalize_code(code)
    if normalized.startswith("HK"):
        return "hk"
    if is_bj_code_value(normalized):
        return "bj"
    if is_sh_code_value(normalized):
        return "sh"
    return "sz"


def market_id(code: str) -> int:
    normalized = normalize_code(code)
    if normalized.startswith("HK"):
        return 116
    return 1 if is_sh_code_value(normalized) else 0


def normalize_code(code: str) -> str:
    text = str(code or "").strip().upper().replace(" ", "")
    if re.fullmatch(r"\d{6}", text):
        return text

    hk_match = re.fullmatch(r"(?:HK)?(\d{1,5})(?:\.HK)?", text)
    if hk_match:
        digits = hk_match.group(1).zfill(5)
        if digits == "00000":
            raise ValueError("港股代码不能为 00000")
        return f"HK{digits}"

    raise ValueError("请输入 6 位 A 股代码，或港股代码（如 00700、HK00700、00700.HK）")


def is_hk_code(code: str) -> bool:
    return normalize_code(code).startswith("HK")


def security_digits(code: str) -> str:
    normalized = normalize_code(code)
    return normalized[2:] if normalized.startswith("HK") else normalized


def display_code(code: str) -> str:
    normalized = normalize_code(code)
    return f"{normalized[2:]}.HK" if normalized.startswith("HK") else normalized


def eastmoney_secucode(code: str) -> str:
    normalized = normalize_code(code)
    if normalized.startswith("HK"):
        return f"{normalized[2:]}.HK"
    suffix = "BJ" if is_bj_code_value(normalized) else "SH" if is_sh_code_value(normalized) else "SZ"
    return f"{normalized}.{suffix}"


def to_float(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_round(value: float | None, digits: int = 2) -> float | None:
    if value is None or math.isinf(value) or math.isnan(value):
        return None
    return round(value, digits)


def urlopen_text(
    url: str,
    *,
    encoding: str = "utf-8",
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    retries: int = 2,
    timeout: int = 12,
) -> str:
    last_error: Exception | None = None
    request_headers = {"User-Agent": UA, **(headers or {})}
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=request_headers, data=data)
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return response.read().decode(encoding, errors="ignore")
        except Exception as exc:
            last_error = exc
            if attempt < retries - 1:
                time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"外部数据接口请求失败：{last_error}") from last_error


def urlopen_json(url: str, **kwargs: Any) -> dict[str, Any]:
    return json.loads(urlopen_text(url, **kwargs))


def eastmoney_json(url: str, params: dict[str, Any], *, timeout: int = 8) -> dict[str, Any]:
    global EASTMONEY_LAST_CALL
    with EASTMONEY_LOCK:
        elapsed = time.time() - EASTMONEY_LAST_CALL
        if elapsed < 1.2:
            time.sleep(1.2 - elapsed)
        EASTMONEY_LAST_CALL = time.time()
        full_url = f"{url}?{urllib.parse.urlencode(params)}"
        return urlopen_json(
            full_url,
            headers={"Referer": "https://data.eastmoney.com/"},
            retries=1,
            timeout=timeout,
        )


def safe_call(name: str, fn: Callable[[], Any]) -> dict[str, Any]:
    try:
        return {"name": name, "ok": True, "data": fn(), "error": None}
    except Exception as exc:
        return {"name": name, "ok": False, "data": None, "error": str(exc)}


def cache_path(code: str, name: str) -> Path:
    return CACHE_DIR / normalize_code(code) / f"{name}.json"


def read_cache(code: str, name: str, *, allow_stale: bool = True) -> dict[str, Any] | None:
    path = cache_path(code, name)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if payload.get("version") != cache_version_for(name):
        return None

    fetched_at = to_float(payload.get("fetched_at"))
    if not allow_stale and fetched_at is not None:
        ttl = CACHE_TTL_SECONDS.get(name, 21600)
        if time.time() - fetched_at > ttl:
            return None
    return payload


def write_cache(code: str, name: str, data: Any) -> None:
    path = cache_path(code, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "code": normalize_code(code),
        "name": name,
        "version": cache_version_for(name),
        "fetched_at": time.time(),
        "fetched_at_text": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "data": data,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def cached_call(code: str, name: str, fn: Callable[[], Any], *, force: bool = False) -> dict[str, Any]:
    fresh_cache = None if force else read_cache(code, name, allow_stale=False)
    if fresh_cache is not None:
        return {
            "name": name,
            "ok": True,
            "data": fresh_cache.get("data"),
            "error": None,
            "cached": True,
            "cache_stale": False,
            "as_of": fresh_cache.get("fetched_at_text"),
        }

    try:
        data = fn()
        write_cache(code, name, data)
        return {
            "name": name,
            "ok": True,
            "data": data,
            "error": None,
            "cached": False,
            "cache_stale": False,
            "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
    except Exception as exc:
        stale_cache = read_cache(code, name, allow_stale=True)
        if stale_cache is not None:
            return {
                "name": name,
                "ok": True,
                "data": stale_cache.get("data"),
                "error": f"实时取数失败，使用缓存：{exc}",
                "cached": True,
                "cache_stale": True,
                "as_of": stale_cache.get("fetched_at_text"),
            }
        return {
            "name": name,
            "ok": False,
            "data": None,
            "error": str(exc),
            "cached": False,
            "cache_stale": False,
            "as_of": None,
        }


def cache_result(code: str, name: str) -> dict[str, Any]:
    cached = read_cache(code, name, allow_stale=True)
    if cached is None:
        return {
            "name": name,
            "ok": False,
            "data": None,
            "error": "暂无缓存，后台更新中",
            "cached": False,
            "cache_stale": False,
            "fallback": False,
            "as_of": None,
        }
    fetched_at = to_float(cached.get("fetched_at"))
    ttl = CACHE_TTL_SECONDS.get(name, 21600)
    stale = fetched_at is None or time.time() - fetched_at > ttl
    return {
        "name": name,
        "ok": True,
        "data": cached.get("data"),
        "error": "缓存已过期，后台更新中" if stale else None,
        "cached": True,
        "cache_stale": stale,
        "fallback": False,
        "as_of": cached.get("fetched_at_text"),
    }


def source_jobs(code: str) -> list[tuple[str, Callable[[], Any]]]:
    normalized = normalize_code(code)
    announcement_limit = 80 if is_hk_code(normalized) else 20
    jobs = [
        ("quote", lambda: quote_with_fuyao(normalized)),
        ("pe_history", lambda: eastmoney_pe_history(normalized, 3000)),
        ("income_statement", lambda: financial_report_with_fallback(normalized, "income_statement", "lrb")),
        ("balance_sheet", lambda: financial_report_with_fallback(normalized, "balance_sheet", "fzb")),
        ("cash_flow", lambda: financial_report_with_fallback(normalized, "cash_flow", "llb")),
        ("company", lambda: eastmoney_stock_info(normalized)),
        ("concepts", lambda: eastmoney_concept_blocks(normalized)),
        ("reports", lambda: eastmoney_reports(normalized, 12)),
        ("dividends", lambda: dividend_history_with_fuyao(normalized, 8)),
        ("buybacks", lambda: buyback_history(normalized, 12)),
        ("holders", lambda: holder_num_change(normalized, 8)),
        ("lockup", lambda: lockup_expiry(normalized, 120)),
        ("announcements", lambda: cninfo_announcements(normalized, announcement_limit)),
        ("news", lambda: eastmoney_stock_news(normalized, 12)),
        ("margin", lambda: margin_trading(normalized, 20)),
        ("block_trades", lambda: block_trades(normalized, 20)),
    ]
    if not is_hk_code(normalized):
        jobs[5:5] = [
            (
                "quarterly_income_statement",
                lambda: fuyao_financial_report(normalized, "income_statement", 4, period="quarterly"),
            ),
            (
                "quarterly_balance_sheet",
                lambda: fuyao_financial_report(normalized, "balance_sheet", 4, period="quarterly"),
            ),
            (
                "quarterly_cash_flow",
                lambda: fuyao_financial_report(normalized, "cash_flow", 4, period="quarterly"),
            ),
            ("financial_indicators", lambda: fuyao_financial_indicators(normalized)),
        ]
    return jobs


def refresh_code_data(code: str, *, force: bool = False) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    jobs = source_jobs(normalized)
    job_map = dict(jobs)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(cached_call, normalized, name, fn, force=force) for name, fn in jobs]
        results = [future.result() for future in futures]

    for index, result in enumerate(results):
        if result["ok"]:
            continue
        time.sleep(1)
        retry = cached_call(normalized, result["name"], job_map[result["name"]], force=force)
        if retry["ok"]:
            retry["error"] = f"首次失败后重试成功；首次错误：{result['error']}"
            results[index] = retry

    quote_result = next((item for item in results if item["name"] == "quote" and item["ok"]), None)
    if quote_result is None:
        quote_index = next((index for index, item in enumerate(results) if item["name"] == "quote"), None)
        pe_result = next((item for item in results if item["name"] == "pe_history" and item["ok"]), None)
        company_result = next((item for item in results if item["name"] == "company" and item["ok"]), None)
        if quote_index is not None and pe_result:
            company_data = (company_result or {}).get("data") or {}
            if not company_data.get("name"):
                company_data = {**company_data, "name": infer_company_name_from_results(results)}
            fallback_quote = quote_from_pe_history(
                normalized,
                pe_result.get("data") or [],
                company_data,
            )
            if fallback_quote:
                write_cache(normalized, "quote", fallback_quote)
                results[quote_index] = {
                    "name": "quote",
                    "ok": True,
                    "data": fallback_quote,
                    "error": f"实时行情取数失败，使用PE历史最新收盘兜底：{results[quote_index].get('error')}",
                    "cached": False,
                    "cache_stale": False,
                    "fallback": True,
                    "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                quote_result = results[quote_index]
    for index, result in enumerate(results):
        if result["name"] == "company" and not result["ok"] and quote_result:
            quote_data = quote_result.get("data") or {}
            fallback = {
                "code": display_code(normalized),
                "canonical_code": normalized,
                "name": quote_data.get("name", ""),
                "industry": "",
                "list_date": "",
            }
            write_cache(normalized, "company", fallback)
            results[index] = {
                "name": "company",
                "ok": True,
                "data": fallback,
                "error": f"公司资料实时取数失败，使用行情基础信息降级：{result['error']}",
                "cached": False,
                "cache_stale": False,
                "fallback": True,
                "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        if result["name"] == "lockup" and not result["ok"]:
            fallback = {"history": [], "upcoming": [], "unavailable": True}
            write_cache(normalized, "lockup", fallback)
            results[index] = {
                "name": "lockup",
                "ok": True,
                "data": fallback,
                "error": f"解禁数据实时取数失败，风险模块标记为待取数：{result['error']}",
                "cached": False,
                "cache_stale": False,
                "fallback": True,
                "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
    return results


def cache_snapshot(code: str) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    return [cache_result(normalized, name) for name, _ in source_jobs(normalized)]


def needs_refresh(code: str) -> bool:
    normalized = normalize_code(code)
    for name, _ in source_jobs(normalized):
        cached = read_cache(normalized, name, allow_stale=False)
        if cached is None:
            return True
    return False


def register_watch_code(code: str) -> None:
    normalized = normalize_code(code)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    codes: list[str] = []
    if WATCHLIST_FILE.exists():
        try:
            codes = json.loads(WATCHLIST_FILE.read_text(encoding="utf-8"))
        except Exception:
            codes = []
    if normalized not in codes:
        codes.append(normalized)
        WATCHLIST_FILE.write_text(json.dumps(sorted(codes), ensure_ascii=False), encoding="utf-8")


def watched_codes() -> list[str]:
    if not WATCHLIST_FILE.exists():
        return []
    try:
        values = json.loads(WATCHLIST_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    codes: list[str] = []
    for value in values:
        try:
            codes.append(normalize_code(str(value)))
        except ValueError:
            continue
    return codes


def schedule_refresh(code: str) -> bool:
    normalized = normalize_code(code)
    register_watch_code(normalized)
    with REFRESH_LOCK:
        if normalized in REFRESHING_CODES:
            return False
        REFRESHING_CODES.add(normalized)
    REFRESH_QUEUE.put(normalized)
    return True


def v2_job_path(code: str) -> Path:
    return CACHE_DIR / normalize_code(code) / "v2_job.json"


def read_v2_job(code: str) -> dict[str, Any] | None:
    path = v2_job_path(code)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def write_v2_job(code: str, data: dict[str, Any]) -> None:
    path = v2_job_path(code)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(".tmp")
    temp_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temp_path.replace(path)


def update_v2_job(code: str, **changes: Any) -> dict[str, Any]:
    normalized = normalize_code(code)
    with V2_JOB_LOCK:
        current = read_v2_job(normalized) or {
            "code": normalized,
            "status": "idle",
            "stage": "idle",
            "stage_label": "尚未开始",
            "progress": 0,
            "detail": "",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        current.update(changes)
        current["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        write_v2_job(normalized, current)
        return dict(current)


def v2_job_status(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    current = read_v2_job(normalized)
    if current is None:
        return {
            "code": normalized,
            "status": "idle",
            "stage": "idle",
            "stage_label": "尚未开始完整评分",
            "progress": 0,
            "detail": "",
            "result_ready": False,
        }
    with V2_JOB_LOCK:
        running = normalized in V2_RUNNING_CODES
    if current.get("status") == "completed":
        cached_score = read_cache(normalized, "ai_v2_score", allow_stale=False)
        cached_data = (cached_score or {}).get("data") or {}
        if not valid_cached_v2_ai_score(cached_data):
            current = update_v2_job(
                normalized,
                status="interrupted",
                stage="ai_cache_invalid",
                stage_label="AI评分缓存需重新生成",
                progress=0,
                detail="上次AI返回格式异常，已忽略旧缓存，请重新生成完整AI评分。",
                result_ready=False,
            )
    if (
        current.get("status") == "failed"
        and "核心数据仍未取得" in str(current.get("error") or current.get("detail") or "")
    ):
        core_ready = all(
            read_cache(normalized, name, allow_stale=True) is not None
            for name in CORE_SOURCE_NAMES
        )
        if core_ready:
            current = update_v2_job(
                normalized,
                status="interrupted",
                stage="base_data_recovered",
                stage_label="基础数据已恢复，可重新生成",
                progress=0,
                detail="行情和财务三表已经补齐，重新生成时会复用现有数据与原文缓存。",
                result_ready=False,
                error="",
            )
    if current.get("status") in ("queued", "running") and not running:
        current = update_v2_job(
            normalized,
            status="interrupted",
            stage="interrupted",
            stage_label="任务已中断，可重新开始",
            detail="服务重启或任务异常中断，已完成的基础数据和原文缓存会继续复用。",
            result_ready=False,
        )
    return current


def schedule_v2_job(code: str, *, force: bool = False) -> dict[str, Any]:
    normalized = normalize_code(code)
    register_watch_code(normalized)
    with V2_JOB_LOCK:
        if normalized in V2_RUNNING_CODES:
            current = read_v2_job(normalized) or {}
            return {**current, "accepted": False, "already_running": True}
        cached_score = read_cache(normalized, "ai_v2_score", allow_stale=False)
        cached_data = (cached_score or {}).get("data") or {}
        current = read_v2_job(normalized) or {}
        if (
            not force
            and current.get("status") == "completed"
            and current.get("rubric_version") == V2_RUBRIC_VERSION
            and valid_cached_v2_ai_score(cached_data)
        ):
            return {**current, "accepted": False, "already_completed": True}
        V2_RUNNING_CODES.add(normalized)
        job = {
            "code": normalized,
            "status": "queued",
            "stage": "queued",
            "stage_label": "已加入评分队列",
            "progress": 1,
            "detail": "等待后台开始处理",
            "force": bool(force),
            "result_ready": False,
            "error": "",
            "rubric_version": V2_RUBRIC_VERSION,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        write_v2_job(normalized, job)
    V2_JOB_QUEUE.put((normalized, bool(force)))
    return {**job, "accepted": True}


def retry_ai_stage(fn: Callable[[], Any], *, retries: int = 1) -> Any:
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as exc:
            text = str(exc)
            transient = any(token in text for token in ["SSL", "EOF", "连接失败", "服务暂时异常", "timed out"])
            if attempt >= retries or not transient:
                raise
            time.sleep(4)
    raise RuntimeError("AI任务重试失败")


def run_v2_job(code: str, *, force: bool = False) -> None:
    normalized = normalize_code(code)
    try:
        update_v2_job(
            normalized,
            status="running",
            stage="base_data",
            stage_label="正在准备基础数据",
            progress=5,
            detail="更新行情、财务三表和公司资料",
        )
        refresh_results = refresh_code_data(normalized, force=force)
        missing_core = [
            CACHE_LABELS.get(item["name"], item["name"])
            for item in refresh_results
            if item["name"] in CORE_SOURCE_NAMES and not item.get("ok")
        ]
        if missing_core:
            raise RuntimeError(f"核心数据仍未取得：{'、'.join(missing_core)}")

        update_v2_job(
            normalized,
            stage="rule_score",
            stage_label="基础数据已完成",
            progress=18,
            detail="正在计算五维规则底座",
        )
        research = build_research(normalized, schedule_updates=False)

        def document_progress(event: dict[str, Any]) -> None:
            completed = int(event.get("completed") or 0)
            total = max(int(event.get("total") or 0), 1)
            progress = 20 + round(completed / total * 45)
            kind_labels = {
                "annual_report": "年报",
                "latest_periodic_report": "最新定期报告",
                "research_report": "研报",
                "announcement": "重要公告",
                "cached": "原文缓存",
            }
            kind = str(event.get("kind") or "")
            title = str(event.get("title") or "")
            update_v2_job(
                normalized,
                stage="documents",
                stage_label=f"正在准备原文材料 {completed}/{total}",
                progress=min(progress, 65),
                detail=f"{kind_labels.get(kind, '材料')}：{title}" if title else "下载并解析年报、研报和重要公告",
                document_progress={
                    "completed": completed,
                    "total": total,
                    "kind": kind,
                    "text_ready": int(event.get("text_ready") or 0),
                },
            )

        update_v2_job(
            normalized,
            stage="documents",
            stage_label="正在准备原文材料",
            progress=20,
            detail="下载并解析年报、研报和重要公告",
        )
        documents = build_document_texts(normalized, force=force, progress_callback=document_progress)
        summary = documents.get("summary") or {}
        annual_ready = any(
            doc.get("kind") == "annual_report" and doc.get("ok") and doc.get("text")
            for doc in documents.get("documents") or []
        )
        if not annual_ready:
            raise RuntimeError("未取得可解析的年报原文，暂不能生成完整AI评分")

        update_v2_job(
            normalized,
            stage="evidence",
            stage_label="正在整理AI证据",
            progress=72,
            detail="清洗并分级年报、研报和公告证据",
        )
        retry_ai_stage(lambda: build_ai_evidence_review(normalized, force=force), retries=1)

        update_v2_job(
            normalized,
            stage="final_score",
            stage_label="正在生成最终评分",
            progress=86,
            detail="DeepSeek正在合成五维评分和逐项解释",
        )
        result = retry_ai_stage(
            lambda: build_v2_score(
                normalized,
                generate_ai=True,
                force=force,
                schedule_updates=False,
            ),
            retries=1,
        )
        if not ((result.get("ai") or {}).get("score")):
            message = (result.get("ai") or {}).get("message") or "AI未返回有效评分"
            raise RuntimeError(message)
        update_v2_job(
            normalized,
            status="completed",
            stage="completed",
            stage_label="完整评分已生成",
            progress=100,
            detail="基础数据、原文材料、证据整理和最终评分均已完成",
            result_ready=True,
            error="",
            completed_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            rubric_version=result.get("rubric_version") or V2_RUBRIC_VERSION,
            material_summary=summary,
        )
    except Exception as exc:
        update_v2_job(
            normalized,
            status="failed",
            stage="failed",
            stage_label="完整评分生成失败",
            detail=str(exc)[:500],
            error=str(exc)[:500],
            result_ready=False,
        )
    finally:
        with V2_JOB_LOCK:
            V2_RUNNING_CODES.discard(normalized)


def v2_job_worker() -> None:
    while True:
        code, force = V2_JOB_QUEUE.get()
        try:
            run_v2_job(code, force=force)
        finally:
            V2_JOB_QUEUE.task_done()


def start_v2_job_worker() -> None:
    global V2_JOB_STARTED
    if V2_JOB_STARTED:
        return
    V2_JOB_STARTED = True
    thread = threading.Thread(target=v2_job_worker, name="v2-score-worker", daemon=True)
    thread.start()


def refresh_worker() -> None:
    while True:
        try:
            code = REFRESH_QUEUE.get(timeout=60)
        except Empty:
            for watched in watched_codes():
                if needs_refresh(watched):
                    schedule_refresh(watched)
            continue
        try:
            refresh_code_data(code)
        finally:
            with REFRESH_LOCK:
                REFRESHING_CODES.discard(code)
            REFRESH_QUEUE.task_done()


def start_background_updater() -> None:
    global BACKGROUND_STARTED
    if BACKGROUND_STARTED:
        return
    BACKGROUND_STARTED = True
    thread = threading.Thread(target=refresh_worker, name="data-refresh-worker", daemon=True)
    thread.start()


def tencent_quote(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    digits = security_digits(normalized)
    symbol = f"{market_prefix(normalized)}{digits}"
    data = ""
    errors: list[str] = []
    for url in (
        f"http://qt.gtimg.cn/q={symbol}",
        f"https://web.sqt.gtimg.cn/q={symbol}",
        f"https://qt.gtimg.cn/q={symbol}",
    ):
        try:
            data = urlopen_text(url, encoding="gbk", retries=2, timeout=10)
            if '"' in data:
                break
        except Exception as exc:
            errors.append(str(exc))

    if '"' not in data:
        return eastmoney_realtime_quote(normalized)

    values = data.split('"')[1].split("~")
    if len(values) < 53:
        raise RuntimeError("腾讯行情字段不完整")

    hk_market = is_hk_code(normalized)
    price = to_float(values[3])
    if not values[1] or price is None:
        return eastmoney_realtime_quote(normalized)
    return {
        "code": display_code(normalized),
        "canonical_code": normalized,
        "market": "HK" if hk_market else market_prefix(normalized).upper(),
        "currency": values[75] if hk_market and len(values) > 75 and values[75] else ("HKD" if hk_market else "CNY"),
        "name": values[1],
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "price": price,
        "last_close": to_float(values[4]),
        "open": to_float(values[5]),
        "change_amount": to_float(values[31]),
        "change_percent": to_float(values[32]),
        "high": to_float(values[33]),
        "low": to_float(values[34]),
        "amount_wan": to_float(values[37]),
        "turnover_percent": to_float(values[38]),
        "pe_ttm": to_float(values[39]),
        "amplitude_percent": to_float(values[43]),
        "market_cap_yi": to_float(values[44]),
        "float_market_cap_yi": to_float(values[45]),
        "pb": to_float(values[43] if hk_market else values[46]),
        "limit_up": None if hk_market else to_float(values[47]),
        "limit_down": None if hk_market else to_float(values[48]),
        "volume_ratio": None if hk_market else to_float(values[49]),
        "pe_static": to_float(values[57] if hk_market and len(values) > 57 else values[52]),
    }


def eastmoney_realtime_quote(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    digits = security_digits(normalized)
    hk_market = is_hk_code(normalized)
    if is_bj_code_value(normalized):
        return eastmoney_clist_quote(normalized)
    payload = eastmoney_json(
        "https://push2.eastmoney.com/api/qt/stock/get",
        {
            "fltt": "2",
            "invt": "2",
            "fields": "f57,f58,f43,f44,f45,f46,f48,f116,f117,f162,f167,f168,f169,f170",
            "secid": f"{market_id(normalized)}.{digits}",
        },
    )
    data = payload.get("data", {}) or {}
    price = to_float(data.get("f43"))
    if not data.get("f58") or price is None:
        return eastmoney_clist_quote(normalized)
    return {
        "code": display_code(normalized),
        "canonical_code": normalized,
        "market": "HK" if hk_market else market_prefix(normalized).upper(),
        "currency": "HKD" if hk_market else "CNY",
        "name": data.get("f58", ""),
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "price": price,
        "last_close": None,
        "open": to_float(data.get("f46")),
        "change_amount": to_float(data.get("f169")),
        "change_percent": to_float(data.get("f170")),
        "high": to_float(data.get("f44")),
        "low": to_float(data.get("f45")),
        "amount_wan": safe_round((to_float(data.get("f48")) or 0) / 10000, 2),
        "turnover_percent": to_float(data.get("f168")),
        "pe_ttm": to_float(data.get("f162")),
        "amplitude_percent": None,
        "market_cap_yi": safe_round((to_float(data.get("f116")) or 0) / 100000000, 2),
        "float_market_cap_yi": safe_round((to_float(data.get("f117")) or 0) / 100000000, 2),
        "pb": to_float(data.get("f167")),
        "limit_up": None,
        "limit_down": None,
        "volume_ratio": None,
        "pe_static": to_float(data.get("f162")),
    }


def eastmoney_clist_quote(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    digits = security_digits(normalized)
    if is_hk_code(normalized):
        raise RuntimeError("Eastmoney clist quote is only used for A-share fallback")
    fs = "m:0+t:81+s:2048" if is_bj_code_value(normalized) else "m:1+t:2,m:1+t:23" if is_sh_code_value(normalized) else "m:0+t:6,m:0+t:80"
    payload = eastmoney_json(
        "http://80.push2.eastmoney.com/api/qt/clist/get",
        {
            "pn": "1",
            "pz": "6000",
            "po": "1",
            "np": "1",
            "ut": "bd1d9ddb04089700cf9c27f6f7426281",
            "fltt": "2",
            "invt": "2",
            "fid": "f3",
            "fs": fs,
            "fields": "f2,f3,f4,f6,f7,f8,f9,f10,f12,f14,f15,f16,f17,f18,f20,f21,f23",
        },
        timeout=12,
    )
    diff = ((payload.get("data") or {}).get("diff") or [])
    rows = diff.values() if isinstance(diff, dict) else diff
    row = next((item for item in rows if str(item.get("f12") or "") == digits), None)
    if not row:
        raise RuntimeError("Eastmoney list quote returned no matching stock")
    price = to_float(row.get("f2"))
    if not row.get("f14") or price is None:
        raise RuntimeError("Eastmoney list quote returned incomplete data")
    return {
        "code": display_code(normalized),
        "canonical_code": normalized,
        "market": market_prefix(normalized).upper(),
        "currency": "CNY",
        "name": row.get("f14", ""),
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "price": price,
        "last_close": to_float(row.get("f18")),
        "open": to_float(row.get("f17")),
        "change_amount": to_float(row.get("f4")),
        "change_percent": to_float(row.get("f3")),
        "high": to_float(row.get("f15")),
        "low": to_float(row.get("f16")),
        "amount_wan": safe_round((to_float(row.get("f6")) or 0) / 10000, 2),
        "turnover_percent": to_float(row.get("f8")),
        "pe_ttm": to_float(row.get("f9")),
        "amplitude_percent": to_float(row.get("f7")),
        "market_cap_yi": safe_round((to_float(row.get("f20")) or 0) / 100000000, 2),
        "float_market_cap_yi": safe_round((to_float(row.get("f21")) or 0) / 100000000, 2),
        "pb": to_float(row.get("f23")),
        "limit_up": None,
        "limit_down": None,
        "volume_ratio": to_float(row.get("f10")),
        "pe_static": to_float(row.get("f9")),
    }


def fuyao_ticker_search(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        raise ValueError("扶摇标的检索当前仅用于 A 股")
    payload = fuyao_api_json(
        "api/meta/tickers/search",
        {"q": security_digits(normalized), "asset_type": "a-share", "limit": "10"},
    )
    items = (payload.get("data") or {}).get("item") or []
    target = fuyao_thscode(normalized)
    match = next(
        (
            item
            for item in items
            if isinstance(item, dict) and str(item.get("thscode") or "").upper() == target
        ),
        None,
    )
    if match is None:
        raise RuntimeError("扶摇标的检索未返回匹配证券")
    return {
        "code": display_code(normalized),
        "canonical_code": normalized,
        "thscode": target,
        "name": str(match.get("name") or ""),
        "market": str(match.get("exchange") or market_prefix(normalized).upper()),
        "currency": str(match.get("currency") or "CNY"),
        "asset_type": str(match.get("asset_type") or "a-share"),
        "_source": "fuyao",
    }


def fuyao_quote(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        raise ValueError("扶摇行情当前仅用于 A 股")
    payload = fuyao_api_json(
        "api/a-share/prices/snapshot",
        {"thscodes": fuyao_thscode(normalized)},
    )
    data = payload.get("data") or {}
    items = data.get("item") or []
    row = next((item for item in items if isinstance(item, dict)), None)
    price = to_float((row or {}).get("last_price"))
    if row is None or price is None:
        raise RuntimeError("扶摇行情未返回有效价格")
    timestamp = to_float(data.get("timestamp"))
    as_of = (
        datetime.fromtimestamp(timestamp / 1000).strftime("%Y-%m-%d %H:%M:%S")
        if timestamp
        else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )
    return {
        "code": display_code(normalized),
        "canonical_code": normalized,
        "market": market_prefix(normalized).upper(),
        "currency": "CNY",
        "name": display_code(normalized),
        "as_of": as_of,
        "price": price,
        "last_close": to_float(row.get("prev_price")),
        "open": to_float(row.get("open_price")),
        "change_amount": to_float(row.get("price_change")),
        "change_percent": to_float(row.get("price_change_ratio_pct")),
        "high": to_float(row.get("high_price")),
        "low": to_float(row.get("low_price")),
        "amount_wan": safe_round((to_float(row.get("turnover")) or 0) / 10000, 2),
        "volume": to_float(row.get("volume")),
        "turnover_percent": None,
        "pe_ttm": None,
        "amplitude_percent": None,
        "market_cap_yi": None,
        "float_market_cap_yi": None,
        "pb": None,
        "limit_up": None,
        "limit_down": None,
        "volume_ratio": None,
        "pe_static": None,
        "source": "fuyao",
        "price_source": "fuyao",
    }


def quote_with_fuyao(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return tencent_quote(normalized)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fuyao_future = pool.submit(safe_call, "fuyao_quote", lambda: fuyao_quote(normalized))
        legacy_future = pool.submit(safe_call, "legacy_quote", lambda: tencent_quote(normalized))
        fuyao_result = fuyao_future.result()
        legacy_result = legacy_future.result()

    if not fuyao_result["ok"] and not legacy_result["ok"]:
        raise RuntimeError(
            f"扶摇行情失败：{fuyao_result['error']}；原行情失败：{legacy_result['error']}"
        )
    if not fuyao_result["ok"]:
        return {**legacy_result["data"], "price_source": "legacy"}
    if not legacy_result["ok"]:
        quote = dict(fuyao_result["data"])
        try:
            meta = fuyao_ticker_search(normalized)
            quote["name"] = meta.get("name") or quote["name"]
            quote["market"] = meta.get("market") or quote["market"]
        except Exception:
            pass
        quote["valuation_source"] = "unavailable"
        return quote

    fuyao_data = fuyao_result["data"]
    legacy_data = legacy_result["data"]
    price_fields = {
        "as_of",
        "price",
        "last_close",
        "open",
        "change_amount",
        "change_percent",
        "high",
        "low",
        "amount_wan",
        "volume",
        "price_source",
    }
    merged = dict(legacy_data)
    merged.update({key: fuyao_data.get(key) for key in price_fields})
    merged["source"] = "fuyao+legacy"
    merged["valuation_source"] = "legacy"
    return merged


def infer_company_name_from_results(results: list[dict[str, Any]]) -> str:
    texts: list[str] = []
    for item in results:
        if item.get("name") not in {"announcements", "reports", "news"}:
            continue
        for row in (item.get("data") or [])[:20]:
            if not isinstance(row, dict):
                continue
            texts.append(" ".join(str(row.get(key) or "") for key in ("title", "content")))
    joined = "\n".join(texts)
    patterns = [
        r"关于([\u4e00-\u9fa5（）()]{2,40}?股份有限公司)",
        r"([\u4e00-\u9fa5（）()]{2,40}?股份有限公司)",
    ]
    for pattern in patterns:
        for match in re.findall(pattern, joined):
            candidate = str(match).strip("：:，,。；; ")
            if candidate and not any(token in candidate for token in ("律师事务所", "证券", "交易所")):
                return candidate
    return ""


def quote_from_pe_history(
    code: str,
    pe_history: list[dict[str, Any]],
    company: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    normalized = normalize_code(code)
    latest = next((row for row in pe_history if to_float(row.get("close")) is not None), None)
    if not latest:
        return None
    company = company or {}
    latest_date = str(latest.get("date") or "")
    return {
        "code": display_code(normalized),
        "canonical_code": normalized,
        "market": "HK" if is_hk_code(normalized) else market_prefix(normalized).upper(),
        "currency": "HKD" if is_hk_code(normalized) else "CNY",
        "name": company.get("name") or display_code(normalized),
        "as_of": f"{latest_date} 收盘" if latest_date else datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "price": to_float(latest.get("close")),
        "last_close": None,
        "open": None,
        "change_amount": None,
        "change_percent": None,
        "high": None,
        "low": None,
        "amount_wan": None,
        "turnover_percent": None,
        "pe_ttm": to_float(latest.get("pe_ttm")),
        "amplitude_percent": None,
        "market_cap_yi": to_float(latest.get("market_cap_yi")),
        "float_market_cap_yi": None,
        "pb": to_float(latest.get("pb")),
        "limit_up": None,
        "limit_down": None,
        "volume_ratio": None,
        "pe_static": to_float(latest.get("pe_lar")) or to_float(latest.get("pe_ttm")),
        "source": "PE历史最新收盘兜底",
    }


def fuyao_api_key() -> str:
    return os.getenv("FUYAO_API_KEY") or os.getenv("AI_CUBES_API_KEY") or ""


def fuyao_base_url() -> str:
    return (os.getenv("FUYAO_BASE_URL") or FUYAO_BASE_URL).rstrip("/")


def fuyao_api_json(
    endpoint: str,
    params: dict[str, Any],
    *,
    timeout: int = 20,
) -> dict[str, Any]:
    api_key = fuyao_api_key()
    if not api_key:
        raise RuntimeError("未配置 FUYAO_API_KEY")
    url = f"{fuyao_base_url()}/{endpoint.lstrip('/')}?{urllib.parse.urlencode(params)}"
    payload = urlopen_json(
        url,
        headers={"X-api-key": api_key},
        retries=2,
        timeout=timeout,
    )
    if not isinstance(payload, dict):
        raise RuntimeError("扶摇接口返回格式不符合预期")
    code = payload.get("code")
    if code not in (None, 0):
        raise RuntimeError(f"扶摇接口返回错误 {code}：{payload.get('message') or '未知错误'}")
    return payload


def fuyao_thscode(code: str) -> str:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        raise ValueError("Fuyao 财务接口当前仅用于 A 股")
    if is_bj_code_value(normalized):
        return f"{normalized}.BJ"
    if is_sh_code_value(normalized):
        return f"{normalized}.SH"
    return f"{normalized}.SZ"


FUYAO_STATEMENT_ENDPOINTS = {
    "income_statement": "api/a-share/financials/income-statements",
    "balance_sheet": "api/a-share/financials/balance-sheets",
    "cash_flow": "api/a-share/financials/cash-flow-statements",
}


FUYAO_FIELD_MAPS = {
    "income_statement": {
        "营业收入": ["total_operating_income", "operating_income", "revenue", "total_revenue", "营业收入"],
        "营业成本": ["operating_costs", "operating_cost", "cost_of_goods_sold", "营业成本"],
        "营业总成本": ["operating_expenses", "total_operating_cost", "营业总成本"],
        "销售费用": ["sales_fee", "selling_expenses", "selling_expense", "销售费用"],
        "管理费用": ["manage_fee", "admin_expenses", "administrative_expense", "管理费用"],
        "研发费用": ["research_and_development_expenses", "rd_expense", "r_and_d_expenses", "研发费用"],
        "财务费用": ["finance_fee", "financial_expense", "财务费用"],
        "营业利润": ["operating_profit", "营业利润"],
        "利润总额": ["profit_total", "total_profit", "利润总额"],
        "所得税费用": ["income_tax_expense", "所得税费用"],
        "净利润": ["net_profit", "净利润"],
        "归属于母公司所有者的净利润": [
            "parent_holder_net_profit",
            "net_profit_parent_company",
            "net_profit_attributable_to_parent",
            "归属于母公司所有者的净利润",
            "归母净利润",
        ],
        "基本每股收益": ["basic_eps", "eps_basic", "基本每股收益"],
    },
    "balance_sheet": {
        "资产总计": ["assets_total", "total_assets", "资产总计"],
        "流动资产合计": ["total_current_assets", "current_assets_total", "total_current_asset", "流动资产合计"],
        "非流动资产合计": ["non_current_nets_total", "total_non_current_assets", "non_current_assets_total", "非流动资产合计"],
        "货币资金": ["cash", "cash_and_equivalents", "monetary_capital", "货币资金"],
        "应收账款": ["accounts_receivable", "account_receivable", "应收账款"],
        "存货": ["inventory", "inventories", "存货"],
        "负债合计": ["total_debt", "total_liabilities", "liabilities_total", "负债合计"],
        "流动负债合计": ["total_current_debt", "total_current_liabilities", "current_liabilities_total", "流动负债合计"],
        "非流动负债合计": ["total_non_current_debt", "total_non_current_liabilities", "non_current_liabilities_total", "非流动负债合计"],
        "所有者权益合计": ["holder_equity_total", "total_equity", "shareholders_equity_total", "所有者权益合计"],
        "归属于母公司所有者权益合计": [
            "parent_holder_equity_total",
            "equity_attributable_to_parent",
            "归属于母公司所有者权益合计",
        ],
    },
    "cash_flow": {
        "经营活动产生的现金流量净额": [
            "act_cash_flow_net",
            "net_cash_flows_oper_act",
            "net_cash_flow_operating",
            "net_operate_cash_flow",
            "经营活动产生的现金流量净额",
        ],
        "投资活动产生的现金流量净额": [
            "invest_cash_flow_net",
            "net_cash_flows_inv_act",
            "net_cash_flow_investing",
            "net_invest_cash_flow",
            "投资活动产生的现金流量净额",
        ],
        "筹资活动产生的现金流量净额": [
            "financing_cash_flow_net",
            "net_cash_flows_fnc_act",
            "net_cash_flow_financing",
            "net_finance_cash_flow",
            "筹资活动产生的现金流量净额",
        ],
        "现金及现金等价物净增加额": [
            "cash_equivalents_net_addition",
            "net_increase_cash_cash_equ",
            "net_increase_in_cash",
            "cash_net_increase",
            "现金及现金等价物净增加额",
        ],
        "购建固定资产、无形资产和其他长期资产支付的现金": [
            "pay_fixed_assets_etc_cash",
            "cash_pay_acq_const_fiolta",
            "cash_paid_for_fixed_assets",
            "capital_expenditure",
            "购建固定资产、无形资产和其他长期资产支付的现金",
        ],
        "分配股利、利润或偿付利息支付的现金": [
            "pay_dividends_profits_interest_cash",
            "cash_pay_dist_dpcp_int_exp",
            "cash_paid_for_dividends_interest",
            "分配股利、利润或偿付利息支付的现金",
        ],
    },
}


HK_FINANCIAL_REPORT_NAMES = {
    "income_statement": "RPT_HKF10_FN_INCOME_PC",
    "balance_sheet": "RPT_HKF10_FN_BALANCE_PC",
    "cash_flow": "RPT_HKF10_FN_CASHFLOW_PC",
}


HK_FINANCIAL_ITEM_MAPS = {
    "income_statement": {
        "营业收入": ["营业额", "营运收入", "收入"],
        "销售费用": ["销售及分销费用"],
        "管理费用": ["行政开支"],
        "财务费用": ["融资成本"],
        "营业利润": ["经营溢利"],
        "利润总额": ["除税前溢利"],
        "所得税费用": ["税项"],
        "净利润": ["除税后溢利", "持续经营业务税后利润"],
        "归属于母公司所有者的净利润": ["股东应占溢利", "本公司拥有人应占溢利"],
        "基本每股收益": ["每股基本盈利"],
        "_gross_profit": ["毛利"],
    },
    "balance_sheet": {
        "资产总计": ["总资产"],
        "流动资产合计": ["流动资产合计"],
        "非流动资产合计": ["非流动资产合计"],
        "_cash_equivalents": ["现金及等价物"],
        "_short_deposits": ["短期存款"],
        "应收账款": ["应收帐款", "应收账款"],
        "存货": ["存货"],
        "负债合计": ["总负债"],
        "流动负债合计": ["流动负债合计"],
        "非流动负债合计": ["非流动负债合计"],
        "所有者权益合计": ["总权益", "净资产"],
        "归属于母公司所有者权益合计": ["股东权益"],
    },
    "cash_flow": {
        "经营活动产生的现金流量净额": ["经营业务现金净额"],
        "投资活动产生的现金流量净额": ["投资业务现金净额"],
        "筹资活动产生的现金流量净额": ["融资业务现金净额"],
        "现金及现金等价物净增加额": ["现金净额"],
        "_fixed_asset_capex": ["购建固定资产"],
        "_intangible_capex": ["购建无形资产及其他资产"],
        "分配股利、利润或偿付利息支付的现金": ["已付股息(融资)"],
    },
}


def first_value_from_aliases(row: dict[str, Any], aliases: list[str]) -> Any:
    normalized = {str(key).lower(): value for key, value in row.items()}
    for key in aliases:
        if key in row:
            return row.get(key)
        lower_key = key.lower()
        if lower_key in normalized:
            return normalized.get(lower_key)
    return None


def fuyao_report_date(row: dict[str, Any]) -> str:
    value = first_value_from_aliases(
        row,
        ["period_end_ms", "report_date_ms", "report_date", "end_date", "date", "period_end", "report_period", "stat_date", "公告日期", "报告期"],
    )
    if isinstance(value, (int, float)):
        text = str(int(value))
        if len(text) == 8:
            return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        if len(text) == 13:
            return datetime.fromtimestamp(value / 1000).strftime("%Y-%m-%d")
    text = str(value or "").strip()
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text[:10]


def fuyao_financial_report(
    code: str,
    statement_type: str,
    periods: int = FINANCIAL_REPORT_PERIODS,
    *,
    period: str = "annual",
) -> list[dict[str, Any]]:
    endpoint = FUYAO_STATEMENT_ENDPOINTS[statement_type]
    params = {
        "thscode": fuyao_thscode(code),
        "period": period,
        "limit": str(periods),
    }
    payload = fuyao_api_json(endpoint, params)
    data = payload.get("data") if isinstance(payload, dict) else None
    rows = data.get("item") if isinstance(data, dict) else data
    if isinstance(rows, dict):
        rows = rows.get("item") or rows.get("items") or rows.get("list") or rows.get("records") or rows.get("data")
    if not isinstance(rows, list):
        raise RuntimeError("Fuyao 三表接口返回格式不符合预期")

    field_map = FUYAO_FIELD_MAPS[statement_type]
    parsed: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        report_date = fuyao_report_date(row)
        if not report_date:
            continue
        record: dict[str, Any] = {
            "report_date": report_date,
            "_source": "fuyao",
            "_period": period,
            "_fiscal_year": row.get("fiscal_year"),
            "_fiscal_period": row.get("fiscal_period"),
            "_report_date_ms": row.get("report_date_ms"),
            "_period_end_ms": row.get("period_end_ms"),
            "_currency": row.get("currency") or "CNY",
        }
        for target, aliases in field_map.items():
            value = to_float(first_value_from_aliases(row, aliases))
            if value is not None:
                record[target] = value
        parsed.append(record)

    parsed.sort(key=lambda item: str(item.get("report_date") or ""), reverse=True)
    result = parsed[:periods]
    return add_statement_yoy(result) if period == "annual" else result


def fuyao_indicator_report(code: str, report: str) -> dict[str, Any]:
    payload = fuyao_api_json(
        "api/a-share/financials/indicators",
        {"thscode": fuyao_thscode(code), "report": report},
    )
    data = payload.get("data") or {}
    abilities = data.get("abilities") or []
    if not isinstance(abilities, list):
        raise RuntimeError("扶摇财务指标接口返回格式不符合预期")

    values: dict[str, float | None] = {}
    parsed_abilities: list[dict[str, Any]] = []
    for ability in abilities:
        if not isinstance(ability, dict):
            continue
        indicators = []
        for item in ability.get("indicators") or []:
            if not isinstance(item, dict) or not item.get("index_id"):
                continue
            value = to_float(item.get("value"))
            values[str(item["index_id"])] = value
            indicators.append({"index_id": str(item["index_id"]), "value": value})
        parsed_abilities.append(
            {
                "ability": str(ability.get("ability") or ""),
                "indicators": indicators,
            }
        )
    if not values or not any(value is not None for value in values.values()):
        raise RuntimeError(f"扶摇财务指标未返回 {report} 数据")
    return {
        "report": str(data.get("report") or report),
        "values": values,
        "abilities": parsed_abilities,
        "_source": "fuyao",
    }


def latest_indicator_report_candidates(today: date | None = None) -> list[str]:
    current = today or date.today()
    year = current.year
    if current.month >= 10:
        candidates = [f"{year}-3", f"{year}-2", f"{year}-1"]
    elif current.month >= 8:
        candidates = [f"{year}-2", f"{year}-1"]
    elif current.month >= 4:
        candidates = [f"{year}-1"]
    else:
        candidates = [f"{year - 1}-4", f"{year - 1}-3"]
    candidates.extend([f"{year - 1}-4", f"{year - 2}-4"])
    return list(dict.fromkeys(candidates))


def fuyao_financial_indicators(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        raise ValueError("扶摇财务指标当前仅用于 A 股")

    errors: list[str] = []
    annual: dict[str, Any] | None = None
    current_year = date.today().year
    annual_years = [current_year - 1, current_year - 2]
    if date.today().month < 4:
        annual_years.reverse()
    for year in annual_years:
        try:
            annual = fuyao_indicator_report(normalized, f"{year}-4")
            break
        except Exception as exc:
            errors.append(str(exc))

    latest: dict[str, Any] | None = None
    for report in latest_indicator_report_candidates():
        try:
            latest = fuyao_indicator_report(normalized, report)
            break
        except Exception as exc:
            errors.append(str(exc))

    if annual is None and latest is None:
        raise RuntimeError("；".join(errors[-3:]) or "扶摇财务指标暂无可用数据")
    return {
        "annual": annual,
        "latest": latest or annual,
        "annual_report": (annual or {}).get("report"),
        "latest_report": (latest or annual or {}).get("report"),
        "_source": "fuyao",
    }


def add_statement_yoy(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_year: dict[str, dict[str, Any]] = {str(row.get("report_date", ""))[:4]: row for row in rows}
    for row in rows:
        year_text = str(row.get("report_date", ""))[:4]
        if not year_text.isdigit():
            continue
        previous = by_year.get(str(int(year_text) - 1))
        if not previous:
            continue
        for key, value in list(row.items()):
            if key == "report_date" or key.startswith("_") or key.endswith("_yoy"):
                continue
            current_value = to_float(value)
            previous_value = to_float(previous.get(key))
            if current_value is None or previous_value in (None, 0):
                continue
            row[f"{key}_yoy"] = current_value / previous_value - 1
    return rows


def eastmoney_hk_financial_report(
    code: str,
    statement_type: str,
    periods: int = FINANCIAL_REPORT_PERIODS,
) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if not is_hk_code(normalized):
        raise ValueError("该接口仅用于港股财务报表")

    report_name = HK_FINANCIAL_REPORT_NAMES[statement_type]
    page_number = 1
    total_pages = 1
    source_rows: list[dict[str, Any]] = []
    while page_number <= total_pages and page_number <= 8:
        payload: dict[str, Any] | None = None
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                payload = eastmoney_json(
                    "https://datacenter.eastmoney.com/securities/api/data/v1/get",
                    {
                        "reportName": report_name,
                        "columns": "ALL",
                        "filter": f'(SECUCODE="{eastmoney_secucode(normalized)}")(DATE_TYPE_CODE="001")',
                        "pageNumber": str(page_number),
                        "pageSize": "500",
                        "sortColumns": "REPORT_DATE",
                        "sortTypes": "-1",
                        "source": "HSF10",
                        "client": "PC",
                    },
                    timeout=30,
                )
                break
            except Exception as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
        if payload is None:
            raise RuntimeError(f"港股{CACHE_LABELS.get(statement_type, statement_type)}请求失败：{last_error}")

        result = payload.get("result") or {}
        rows = result.get("data") or []
        if not isinstance(rows, list):
            break
        source_rows.extend(row for row in rows if isinstance(row, dict))
        total_pages = max(int(result.get("pages") or 1), 1)
        page_number += 1

    grouped: dict[str, dict[str, Any]] = {}
    for row in source_rows:
        report_date = str(row.get("REPORT_DATE") or row.get("STD_REPORT_DATE") or "")[:10]
        if not report_date:
            continue
        item_name = str(row.get("ITEM_NAME") or row.get("STD_ITEM_NAME") or "").strip()
        amount = to_float(row.get("AMOUNT"))
        if not item_name or amount is None:
            continue
        bucket = grouped.setdefault(
            report_date,
            {
                "_items": {},
                "_currency": row.get("CURRENCY_CODE") or row.get("CURRENCY") or "",
            },
        )
        bucket["_items"][item_name] = amount

    parsed: list[dict[str, Any]] = []
    field_map = HK_FINANCIAL_ITEM_MAPS[statement_type]
    for report_date in sorted(grouped.keys(), reverse=True)[:periods]:
        bucket = grouped[report_date]
        items = bucket["_items"]
        record: dict[str, Any] = {
            "report_date": report_date,
            "_source": "eastmoney_hk",
            "_currency": bucket.get("_currency") or "",
        }
        for target, aliases in field_map.items():
            for alias in aliases:
                if alias in items:
                    record[target] = items[alias]
                    break

        if statement_type == "income_statement":
            revenue = to_float(record.get("营业收入"))
            gross_profit = to_float(record.pop("_gross_profit", None))
            if revenue is not None and gross_profit is not None:
                record["营业成本"] = revenue - gross_profit
        elif statement_type == "balance_sheet":
            cash_parts = [
                to_float(record.pop("_cash_equivalents", None)),
                to_float(record.pop("_short_deposits", None)),
            ]
            available_cash = [value for value in cash_parts if value is not None]
            if available_cash:
                record["货币资金"] = sum(available_cash)
        elif statement_type == "cash_flow":
            capex_parts = [
                to_float(record.pop("_fixed_asset_capex", None)),
                to_float(record.pop("_intangible_capex", None)),
            ]
            available_capex = [value for value in capex_parts if value is not None]
            if available_capex:
                record["购建固定资产、无形资产和其他长期资产支付的现金"] = sum(available_capex)
        parsed.append(record)

    if not parsed:
        raise RuntimeError("港股财务报表接口未返回年度数据")
    return add_statement_yoy(parsed)


def financial_report_with_fallback(code: str, statement_type: str, sina_type: str) -> list[dict[str, Any]]:
    if is_hk_code(code):
        return eastmoney_hk_financial_report(code, statement_type, FINANCIAL_REPORT_PERIODS)

    fuyao_error = ""
    try:
        rows = fuyao_financial_report(code, statement_type, FINANCIAL_REPORT_PERIODS)
        if rows:
            return rows
    except Exception as exc:
        fuyao_error = str(exc)
    rows = sina_financial_report(code, sina_type, FINANCIAL_REPORT_PERIODS)
    for row in rows:
        row["_source"] = "sina"
        if fuyao_error:
            row["_fallback_reason"] = fuyao_error[:240]
    return rows


def sina_financial_report(code: str, report_type: str, periods: int = 8, period_type: str = FINANCIAL_REPORT_TYPE) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    paper_code = f"{market_prefix(normalized)}{normalized}"
    base_url = "http://quotes.sina.cn/cn/api/openapi.php/CompanyFinanceService.getFinanceReport2022"
    params = {
        "paperCode": paper_code,
        "source": report_type,
        "type": period_type,
        "page": "1",
        "num": str(periods),
    }
    payload = urlopen_json(f"{base_url}?{urllib.parse.urlencode(params)}", retries=2, timeout=18)
    report_list = payload.get("result", {}).get("data", {}).get("report_list", {}) or {}

    rows: list[dict[str, Any]] = []
    for period in sorted(report_list.keys(), reverse=True)[:periods]:
        item = report_list[period]
        record: dict[str, Any] = {"report_date": f"{period[:4]}-{period[4:6]}-{period[6:8]}"}
        for line in item.get("data", []) or []:
            title = line.get("item_title")
            value = to_float(line.get("item_value"))
            if not title or value is None:
                continue
            record[title] = value
            yoy = to_float(line.get("item_tongbi"))
            if yoy is not None:
                record[f"{title}_yoy"] = yoy
        rows.append(record)
    return rows


def eastmoney_datacenter(
    report_name: str,
    *,
    filter_str: str = "",
    page_size: int = 10,
    sort_columns: str = "",
    sort_types: str = "-1",
) -> list[dict[str, Any]]:
    params = {
        "sortColumns": sort_columns,
        "sortTypes": sort_types,
        "pageSize": str(page_size),
        "pageNumber": "1",
        "reportName": report_name,
        "columns": "ALL",
        "filter": filter_str,
        "source": "WEB",
        "client": "WEB",
    }
    payload = eastmoney_json("https://datacenter-web.eastmoney.com/api/data/v1/get", params, timeout=15)
    result = payload.get("result") or {}
    if not isinstance(result, dict):
        return []
    return result.get("data", []) or []


def eastmoney_hk_company_info(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    payload: dict[str, Any] | None = None
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            payload = eastmoney_json(
                "https://datacenter.eastmoney.com/securities/api/data/v1/get",
                {
                    "reportName": "RPT_HKF10_INFO_ORGPROFILE",
                    "columns": "ALL",
                    "filter": f'(SECUCODE="{eastmoney_secucode(normalized)}")',
                    "pageNumber": "1",
                    "pageSize": "1",
                    "source": "HSF10",
                    "client": "PC",
                },
                timeout=20,
            )
            break
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    if payload is None:
        raise RuntimeError(f"港股公司资料请求失败：{last_error}")
    rows = (payload.get("result") or {}).get("data") or []
    row = rows[0] if rows else {}
    if not row:
        quote = tencent_quote(normalized)
        return {
            "code": display_code(normalized),
            "canonical_code": normalized,
            "name": quote.get("name", ""),
            "industry": "",
            "list_date": "",
            "market": "香港交易所",
            "currency": quote.get("currency") or "HKD",
        }
    return {
        "code": display_code(normalized),
        "canonical_code": normalized,
        "name": row.get("SECURITY_NAME_ABBR", ""),
        "full_name": row.get("ORG_NAME", ""),
        "industry": row.get("BELONG_INDUSTRY") or row.get("INDUSTRY_TYPE") or "",
        "industry_detail": row.get("INDUSTRY_TYPE", ""),
        "main_business": row.get("MAIN_BUSINESS", ""),
        "company_profile": row.get("ORG_PROFILE", ""),
        "chairman": row.get("CHAIRMAN", ""),
        "employees": row.get("EMP_NUM"),
        "total_shares": row.get("HK_SHARES"),
        "float_shares": row.get("HK_SHARES"),
        "list_date": str(row.get("LISTING_DATE", ""))[:10],
        "market": row.get("BELONG_MARKET") or "香港交易所",
        "currency": row.get("CURRENCY") or "港元",
    }


def eastmoney_stock_info(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return eastmoney_hk_company_info(normalized)
    digits = security_digits(normalized)
    payload = eastmoney_json(
        "https://push2.eastmoney.com/api/qt/stock/get",
        {
            "fltt": "2",
            "invt": "2",
            "fields": "f57,f58,f84,f85,f127,f116,f117,f189,f43",
            "secid": f"{market_id(normalized)}.{digits}",
        },
    )
    data = payload.get("data", {}) or {}
    return {
        "code": data.get("f57", normalized),
        "name": data.get("f58", ""),
        "industry": data.get("f127", ""),
        "total_shares": data.get("f84"),
        "float_shares": data.get("f85"),
        "market_cap": data.get("f116"),
        "float_market_cap": data.get("f117"),
        "list_date": str(data.get("f189", "")),
        "price": data.get("f43"),
    }


def eastmoney_pe_history(code: str, page_size: int = 3000) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return []
    payload = eastmoney_json(
        "https://datacenter.eastmoney.com/securities/api/data/v1/get",
        {
            "reportName": "RPT_VALUEANALYSIS_DET",
            "columns": "ALL",
            "filter": f'(SECURITY_CODE="{normalized}")',
            "pageNumber": "1",
            "pageSize": str(page_size),
            "sortColumns": "TRADE_DATE",
            "sortTypes": "-1",
            "source": "HSF10",
            "client": "PC",
        },
        timeout=30,
    )
    rows = (payload.get("result") or {}).get("data") or []
    parsed: list[dict[str, Any]] = []
    for row in rows:
        parsed.append(
            {
                "date": str(row.get("TRADE_DATE", ""))[:10],
                "close": to_float(row.get("CLOSE_PRICE")),
                "pe_ttm": to_float(row.get("PE_TTM")),
                "pe_lar": to_float(row.get("PE_LAR")),
                "pb": to_float(row.get("PB_MRQ")),
                "ps_ttm": to_float(row.get("PS_TTM")),
                "market_cap_yi": safe_round((to_float(row.get("TOTAL_MARKET_CAP")) or 0) / 100000000, 2),
            }
        )
    return parsed


def eastmoney_reports(code: str, page_size: int = 20) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    digits = security_digits(normalized)
    payload = eastmoney_json(
        "https://reportapi.eastmoney.com/report/list",
        {
            "industryCode": "*",
            "pageSize": str(page_size),
            "industry": "*",
            "rating": "*",
            "ratingChange": "*",
            "beginTime": "2000-01-01",
            "endTime": "2030-01-01",
            "pageNo": "1",
            "fields": "",
            "qType": "0",
            "orgCode": "",
            "code": digits,
            "rcode": "",
            "p": "1",
            "pageNum": "1",
            "pageNumber": "1",
        },
        timeout=20,
    )
    rows = payload.get("data") or []
    return [
        {
            "title": row.get("title", ""),
            "publish_date": (row.get("publishDate") or "")[:10],
            "org": row.get("orgSName", ""),
            "info_code": row.get("infoCode", ""),
            "pdf_url": f"https://pdf.dfcfw.com/pdf/H3_{row.get('infoCode')}_1.pdf" if row.get("infoCode") else "",
            "rating": row.get("emRatingName", ""),
            "industry": row.get("indvInduName", ""),
            "eps_this_year": to_float(row.get("predictThisYearEps")),
            "eps_next_year": to_float(row.get("predictNextYearEps")),
            "eps_next_two_year": to_float(row.get("predictNextTwoYearEps")),
        }
        for row in rows[:page_size]
    ]


def eastmoney_concept_blocks(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        company = eastmoney_hk_company_info(normalized)
        tags = [
            str(value).strip()
            for value in [company.get("industry"), company.get("industry_detail")]
            if str(value or "").strip()
        ]
        return {
            "total": len(tags),
            "boards": [{"name": tag, "code": "", "change_percent": None, "lead_stock": ""} for tag in tags],
            "tags": tags,
        }
    digits = security_digits(normalized)
    payload = eastmoney_json(
        "https://push2.eastmoney.com/api/qt/slist/get",
        {
            "fltt": "2",
            "invt": "2",
            "secid": f"{market_id(normalized)}.{digits}",
            "spt": "3",
            "pi": "0",
            "pz": "200",
            "po": "1",
            "fields": "f12,f14,f3,f128",
        },
    )
    diff = (payload.get("data") or {}).get("diff") or []
    items = diff.values() if isinstance(diff, dict) else diff
    boards = [
        {
            "name": item.get("f14", ""),
            "code": item.get("f12", ""),
            "change_percent": item.get("f3"),
            "lead_stock": item.get("f128", ""),
        }
        for item in items
        if item.get("f14")
    ]
    return {"total": len(boards), "boards": boards, "tags": [item["name"] for item in boards]}


def dividend_history(code: str, page_size: int = 10) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return []
    rows = eastmoney_datacenter(
        "RPT_SHAREBONUS_DET",
        filter_str=f'(SECURITY_CODE="{normalized}")',
        page_size=page_size,
        sort_columns="EX_DIVIDEND_DATE",
        sort_types="-1",
    )
    return [
        {
            "date": str(row.get("EX_DIVIDEND_DATE", ""))[:10],
            "bonus_rmb": row.get("PRETAX_BONUS_RMB"),
            "transfer_ratio": row.get("TRANSFER_RATIO"),
            "bonus_ratio": row.get("BONUS_RATIO"),
            "plan": row.get("ASSIGN_PROGRESS", ""),
        }
        for row in rows
    ]


def fuyao_dividend_history(code: str) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        raise ValueError("扶摇分红事件当前仅用于 A 股")
    payload = fuyao_api_json(
        "api/a-share/corporate-actions/adjustment-factors",
        {"thscode": fuyao_thscode(normalized)},
    )
    rows = (payload.get("data") or {}).get("item") or []
    parsed: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ex_date_ms = to_float(row.get("ex_date_ms"))
        if not ex_date_ms:
            continue
        dividend_per_share = to_float(row.get("dividend_per_share"))
        per_share_bonus = to_float(row.get("per_share_bonus"))
        parsed.append(
            {
                "date": datetime.fromtimestamp(ex_date_ms / 1000).strftime("%Y-%m-%d"),
                "bonus_rmb": dividend_per_share * 10 if dividend_per_share is not None else None,
                "transfer_ratio": None,
                "bonus_ratio": per_share_bonus * 10 if per_share_bonus is not None else None,
                "plan": "已实施",
                "_source": "fuyao",
            }
        )
    parsed.sort(key=lambda item: item["date"], reverse=True)
    return parsed


def dividend_history_with_fuyao(code: str, page_size: int = 10) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return dividend_history(normalized, page_size)

    fuyao_rows: list[dict[str, Any]] = []
    legacy_rows: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        fuyao_rows = fuyao_dividend_history(normalized)
    except Exception as exc:
        errors.append(f"扶摇：{exc}")
    try:
        legacy_rows = dividend_history(normalized, page_size)
    except Exception as exc:
        errors.append(f"原接口：{exc}")

    if not fuyao_rows and not legacy_rows and errors:
        raise RuntimeError("；".join(errors))
    by_date = {
        str(item.get("date") or ""): dict(item)
        for item in legacy_rows
        if item.get("date")
    }
    for item in fuyao_rows:
        event_date = str(item.get("date") or "")
        by_date[event_date] = {**by_date.get(event_date, {}), **item}
    return sorted(
        by_date.values(),
        key=lambda item: str(item.get("date") or ""),
        reverse=True,
    )[:page_size]


BUYBACK_PROGRESS_LABELS = {
    "001": "董事会预案",
    "002": "股东大会通过",
    "003": "股东大会否决",
    "004": "实施中",
    "005": "停止实施",
    "006": "完成实施",
}


def parse_ymd(value: Any) -> date | None:
    text = str(value or "")[:10]
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def buyback_history(code: str, page_size: int = 12) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return []
    rows = eastmoney_datacenter(
        "RPTA_WEB_GETHGLIST_NEW",
        filter_str=f'(DIM_SCODE="{normalized}")',
        page_size=page_size,
        sort_columns="UPD,DIM_DATE,DIM_SCODE",
        sort_types="-1,-1,1",
    )
    parsed: list[dict[str, Any]] = []
    for row in rows:
        progress_code = str(row.get("REPURPROGRESS") or "")
        parsed.append(
            {
                "date": str(row.get("DIM_DATE") or row.get("LBRQ") or "")[:10],
                "notice_date": str(row.get("NOTICEDATE") or row.get("UPDATEDATE") or row.get("UPD") or "")[:10],
                "finish_date": str(row.get("FINISHDATE") or row.get("EDATE") or "")[:10],
                "start_date": str(row.get("REPURSTARTDATE") or "")[:10],
                "progress_code": progress_code,
                "progress": BUYBACK_PROGRESS_LABELS.get(progress_code, progress_code),
                "amount": to_float(row.get("REPURAMOUNT") or row.get("ZJJE")),
                "shares": to_float(row.get("REPURNUM") or row.get("ZJSL")),
                "avg_price": to_float(row.get("ZJJG") or row.get("HGJG_VAG")),
                "plan_amount_lower": to_float(row.get("REPURAMOUNTLOWER")),
                "plan_amount_upper": to_float(row.get("REPURAMOUNTLIMIT")),
                "objective": row.get("REPUROBJECTIVE") or "",
                "remark": row.get("REMARK") or row.get("BZ") or "",
                "market_cap": to_float(row.get("ZSZ")),
            }
        )
    return parsed


def buyback_effective_factor(item: dict[str, Any]) -> tuple[float, str]:
    amount = to_float(item.get("amount"))
    if amount is None or amount <= 0:
        return 0.0, "无实际回购金额"
    progress_code = str(item.get("progress_code") or "")
    if progress_code not in ("004", "006"):
        return 0.0, f"回购进度为{item.get('progress') or '未实施'}"
    text = " ".join(
        str(item.get(key) or "")
        for key in ("objective", "remark", "progress")
    )
    completion_factor = 1.0 if progress_code == "006" else 0.8
    direct_cancel = any(
        term in text
        for term in (
            "用于注销",
            "用于依法注销",
            "回购股份将用于注销",
            "回购股份用于注销",
            "注销并减少",
            "减少注册资本",
            "减少公司注册资本",
            "减少公司股本",
        )
    )
    incentive_use = any(term in text for term in ("股权激励", "员工持股", "库存股", "激励计划"))
    if direct_cancel:
        return completion_factor, "注销/减少注册资本用途"
    if incentive_use:
        return 0.25 * completion_factor, "员工持股/股权激励用途，弱计入"
    return 0.6 * completion_factor, "已实施但未明确注销，折算计入"


def shareholder_cash_return_summary(
    dividend_yield: float | None,
    buybacks: list[dict[str, Any]],
    quote: dict[str, Any],
) -> dict[str, Any]:
    cutoff = date.today() - timedelta(days=370)
    market_cap = to_float(quote.get("market_cap_yi"))
    if market_cap is not None:
        market_cap *= 100000000
    if not market_cap:
        market_cap = next((to_float(row.get("market_cap")) for row in buybacks if to_float(row.get("market_cap"))), None)

    raw_amount = 0.0
    effective_amount = 0.0
    counted: list[dict[str, Any]] = []
    for row in buybacks or []:
        event_date = (
            parse_ymd(row.get("finish_date"))
            or parse_ymd(row.get("notice_date"))
            or parse_ymd(row.get("date"))
        )
        if event_date and event_date < cutoff:
            continue
        amount = to_float(row.get("amount"))
        factor, reason = buyback_effective_factor(row)
        if amount is None or amount <= 0 or factor <= 0:
            continue
        raw_amount += amount
        effective_amount += amount * factor
        counted.append(
            {
                "date": event_date.strftime("%Y-%m-%d") if event_date else "",
                "amount": safe_round(amount / 100000000),
                "factor": safe_round(factor, 2),
                "reason": reason,
            }
        )

    buyback_yield = effective_amount / market_cap * 100 if market_cap and effective_amount else None
    total_yield = None
    if dividend_yield is not None or buyback_yield is not None:
        total_yield = (dividend_yield or 0) + (buyback_yield or 0)
    source = "近12个月分红 + 结构化已实施回购"
    if not counted:
        source = "近12个月分红；未取得可计入的已实施回购"
    return {
        "dividend_yield": dividend_yield,
        "buyback_yield": buyback_yield,
        "total_yield": total_yield,
        "effective_buyback_amount": effective_amount if effective_amount else None,
        "raw_buyback_amount": raw_amount if raw_amount else None,
        "counted": counted[:5],
        "source": source,
    }


def dividend_yield_from_history(dividends: list[dict[str, Any]], quote: dict[str, Any]) -> float | None:
    if not dividends or not quote.get("price"):
        return None
    cutoff = date.today() - timedelta(days=370)
    annual_dividend_per_share = 0.0
    for dividend in dividends:
        dividend_date = parse_ymd(dividend.get("date"))
        bonus = to_float(dividend.get("bonus_rmb"))
        if bonus is None:
            continue
        if dividend_date is None or dividend_date >= cutoff:
            annual_dividend_per_share += bonus / 10
    if annual_dividend_per_share == 0 and dividends:
        latest_bonus = to_float((dividends or [{}])[0].get("bonus_rmb"))
        annual_dividend_per_share = (latest_bonus or 0) / 10
    return annual_dividend_per_share / float(quote["price"]) * 100 if annual_dividend_per_share else None


def holder_num_change(code: str, page_size: int = 8) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return []
    rows = eastmoney_datacenter(
        "RPT_HOLDERNUMLATEST",
        filter_str=f'(SECURITY_CODE="{normalized}")',
        page_size=page_size,
        sort_columns="END_DATE",
        sort_types="-1",
    )
    return [
        {
            "date": str(row.get("END_DATE", ""))[:10],
            "holder_num": row.get("HOLDER_NUM"),
            "change_num": row.get("HOLDER_NUM_CHANGE"),
            "change_ratio": row.get("HOLDER_NUM_RATIO"),
            "avg_shares": row.get("AVG_FREE_SHARES"),
        }
        for row in rows
    ]


def lockup_expiry(code: str, forward_days: int = 120) -> dict[str, Any]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return {"history": [], "upcoming": [], "unavailable": True}
    today = date.today()
    end_date = today + timedelta(days=forward_days)
    history_rows = eastmoney_datacenter(
        "RPT_LIFT_STAGE",
        filter_str=f'(SECURITY_CODE="{normalized}")',
        page_size=8,
        sort_columns="FREE_DATE",
        sort_types="-1",
    )
    upcoming_rows = eastmoney_datacenter(
        "RPT_LIFT_STAGE",
        filter_str=(
            f'(SECURITY_CODE="{normalized}")'
            f"(FREE_DATE>='{today:%Y-%m-%d}')"
            f"(FREE_DATE<='{end_date:%Y-%m-%d}')"
        ),
        page_size=10,
        sort_columns="FREE_DATE",
        sort_types="1",
    )

    def parse(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "date": str(row.get("FREE_DATE", ""))[:10],
            "type": row.get("LIMITED_STOCK_TYPE", ""),
            "shares": row.get("FREE_SHARES_NUM"),
            "ratio": row.get("FREE_RATIO"),
        }

    return {"history": [parse(row) for row in history_rows], "upcoming": [parse(row) for row in upcoming_rows]}


def margin_trading(code: str, page_size: int = 30) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return []
    rows = eastmoney_datacenter(
        "RPTA_WEB_RZRQ_GGMX",
        filter_str=f'(SCODE="{normalized}")',
        page_size=page_size,
        sort_columns="DATE",
        sort_types="-1",
    )
    return [
        {
            "date": str(row.get("DATE", ""))[:10],
            "margin_balance": to_float(row.get("RZYE")),
            "margin_buy": to_float(row.get("RZMRE")),
            "margin_repay": to_float(row.get("RZCHE")),
            "short_balance": to_float(row.get("RQYE")),
            "short_sell_volume": to_float(row.get("RQMCL")),
            "short_repay_volume": to_float(row.get("RQCHL")),
            "total_balance": to_float(row.get("RZRQYE")),
        }
        for row in rows
    ]


def block_trades(code: str, page_size: int = 20) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return []
    rows = eastmoney_datacenter(
        "RPT_DATA_BLOCKTRADE",
        filter_str=f'(SECURITY_CODE="{normalized}")',
        page_size=page_size,
        sort_columns="TRADE_DATE",
        sort_types="-1",
    )
    parsed: list[dict[str, Any]] = []
    for row in rows:
        close = to_float(row.get("CLOSE_PRICE"))
        price = to_float(row.get("DEAL_PRICE"))
        premium = (price / close - 1) * 100 if close and price else None
        parsed.append(
            {
                "date": str(row.get("TRADE_DATE", ""))[:10],
                "price": price,
                "close": close,
                "premium_pct": safe_round(premium),
                "volume": to_float(row.get("DEAL_VOLUME")),
                "amount": to_float(row.get("DEAL_AMT")),
                "buyer": row.get("BUYER_NAME", ""),
                "seller": row.get("SELLER_NAME", ""),
            }
        )
    return parsed


def eastmoney_stock_news(code: str, page_size: int = 20) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    keyword = security_digits(normalized)
    inner_params = json.dumps(
        {
            "uid": "",
            "keyword": keyword,
            "type": ["cmsArticleWebOld"],
            "client": "web",
            "clientType": "web",
            "clientVersion": "curr",
            "param": {
                "cmsArticleWebOld": {
                    "searchScope": "default",
                    "sort": "default",
                    "pageIndex": 1,
                    "pageSize": page_size,
                    "preTag": "",
                    "postTag": "",
                }
            },
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )
    text = urlopen_text(
        f"https://search-api-web.eastmoney.com/search/jsonp?{urllib.parse.urlencode({'cb': 'jQuery_news', 'param': inner_params})}",
        headers={"Referer": "https://so.eastmoney.com/"},
        retries=2,
        timeout=15,
    )
    try:
        json_text = text[text.index("(") + 1 : text.rindex(")")]
        payload = json.loads(json_text)
    except Exception:
        return []
    articles = ((payload.get("result") or {}).get("cmsArticleWebOld") or [])
    if isinstance(articles, dict):
        articles = articles.get("list") or []
    parsed: list[dict[str, Any]] = []
    for item in articles[:page_size]:
        title = re.sub(r"<[^>]+>", "", str(item.get("title") or "")).strip()
        content = re.sub(r"<[^>]+>", "", str(item.get("content") or "")).strip()
        if not title:
            continue
        parsed.append(
            {
                "title": title,
                "content": content[:240],
                "date": str(item.get("date") or item.get("showTime") or "")[:19],
                "source": item.get("mediaName", "") or "东方财富新闻",
                "url": item.get("url", ""),
            }
        )
    return parsed


def hkex_stock_id(code: str) -> str:
    normalized = normalize_code(code)
    digits = security_digits(normalized)
    text = urlopen_text(
        "https://www1.hkexnews.hk/search/prefix.do?"
        + urllib.parse.urlencode(
            {
                "callback": "hkexCallback",
                "lang": "EN",
                "type": "A",
                "name": digits,
                "market": "SEHK",
            }
        ),
        headers={"Referer": "https://www1.hkexnews.hk/search/titlesearch.xhtml?lang=zh"},
        retries=3,
        timeout=20,
    )
    match = re.search(r"\((\{.*\})\)\s*;?\s*$", text, re.S)
    if not match:
        raise RuntimeError("港交所股票代码查询返回格式异常")
    payload = json.loads(match.group(1))
    for item in payload.get("stockInfo") or []:
        if str(item.get("code") or "").zfill(5) == digits:
            return str(item.get("stockId") or "")
    raise RuntimeError(f"港交所未找到股票代码 {digits}")


def hkex_disclosures(
    code: str,
    *,
    page_size: int = 100,
    financial_reports_only: bool = False,
    years: int = 8,
) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    stock_id = hkex_stock_id(normalized)
    today = date.today()
    from_date = today - timedelta(days=366 * years)
    payload = urlopen_json(
        "https://www1.hkexnews.hk/search/titleSearchServlet.do?"
        + urllib.parse.urlencode(
            {
                "sortDir": "0",
                "sortByOptions": "DateTime",
                "category": "0",
                "market": "SEHK",
                "stockId": stock_id,
                "documentType": "-1",
                "fromDate": from_date.strftime("%Y%m%d"),
                "toDate": today.strftime("%Y%m%d"),
                "title": "",
                "searchType": "1",
                "t1code": "40000" if financial_reports_only else "-2",
                "t2Gcode": "-2",
                "t2code": "-2",
                "rowRange": str(max(20, min(page_size, 100))),
                "lang": "zh",
            }
        ),
        headers={"Referer": "https://www1.hkexnews.hk/search/titlesearch.xhtml?lang=zh"},
        retries=3,
        timeout=30,
    )
    raw_rows = payload.get("result") or "[]"
    rows = json.loads(raw_rows) if isinstance(raw_rows, str) else raw_rows
    if not isinstance(rows, list):
        return []

    parsed: list[dict[str, Any]] = []
    for item in rows:
        file_link = str(item.get("FILE_LINK") or "")
        title = html.unescape(re.sub(r"<[^>]+>", "", str(item.get("TITLE") or ""))).strip()
        category = html.unescape(re.sub(r"<[^>]+>", "", str(item.get("LONG_TEXT") or ""))).strip()
        date_text = str(item.get("DATE_TIME") or "")
        try:
            published = datetime.strptime(date_text, "%d/%m/%Y %H:%M").strftime("%Y-%m-%d")
        except ValueError:
            published = date_text[:10]
        parsed.append(
            {
                "title": title,
                "type": category,
                "date": published,
                "announcement_id": str(item.get("NEWS_ID") or file_link),
                "adjunct_url": file_link,
                "pdf_url": f"https://www1.hkexnews.hk{file_link}" if file_link else "",
                "adjunct_size": item.get("FILE_INFO"),
                "url": f"https://www1.hkexnews.hk{file_link}" if file_link else "",
                "source": "香港交易所披露易",
            }
        )
    return parsed[:page_size]


def hkex_annual_reports(code: str, page_size: int = 5) -> list[dict[str, Any]]:
    rows = hkex_disclosures(code, page_size=100, financial_reports_only=True, years=12)
    reports: list[dict[str, Any]] = []
    for item in rows:
        text = f"{item.get('title', '')} {item.get('type', '')}".lower()
        is_annual = any(term in text for term in ["年報", "年报", "annual report"])
        is_interim = any(term in text for term in ["中期", "半年度", "interim"])
        if is_annual and not is_interim:
            reports.append(item)
    return reports[:page_size]


def hkex_periodic_reports(code: str, page_size: int = 20) -> list[dict[str, Any]]:
    rows = hkex_disclosures(code, page_size=100, financial_reports_only=True, years=8)
    reports: list[dict[str, Any]] = []
    for item in rows:
        text = f"{item.get('title', '')} {item.get('type', '')}".lower()
        if any(term in text for term in ["年報", "年报", "annual report", "中期", "半年度", "interim"]):
            reports.append(item)
    return reports[:page_size]


def hkex_announcements(code: str, page_size: int = 20) -> list[dict[str, Any]]:
    rows = hkex_disclosures(code, page_size=100, financial_reports_only=False, years=3)
    return rows[:page_size]


def cninfo_ts_to_date(value: Any) -> str:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000).strftime("%Y-%m-%d")
    return str(value)[:10] if value else ""


def cninfo_orgid(code: str) -> str:
    global CNINFO_ORGID_MAP
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        raise ValueError("港股公告使用香港交易所披露易")
    if not CNINFO_ORGID_MAP:
        try:
            payload = urlopen_json("http://www.cninfo.com.cn/new/data/szse_stock.json", retries=2, timeout=15)
            for item in payload.get("stockList", []) or []:
                if item.get("code") and item.get("orgId"):
                    CNINFO_ORGID_MAP[item["code"]] = item["orgId"]
        except Exception:
            CNINFO_ORGID_MAP = {}

    if normalized in CNINFO_ORGID_MAP:
        return CNINFO_ORGID_MAP[normalized]
    if is_bj_code_value(normalized):
        return f"gsbj0{normalized}"
    if is_sh_code_value(normalized):
        return f"gssh0{normalized}"
    return f"gssz0{normalized}"


def cninfo_announcements(code: str, page_size: int = 8) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return hkex_announcements(normalized, page_size)
    payload = urllib.parse.urlencode(
        {
            "stock": f"{normalized},{cninfo_orgid(normalized)}",
            "tabName": "fulltext",
            "pageSize": str(page_size),
            "pageNum": "1",
            "column": "",
            "category": "",
            "plate": "",
            "seDate": "",
            "searchkey": "",
            "secid": "",
            "sortName": "",
            "sortType": "",
            "isHLtitle": "true",
        }
    ).encode("utf-8")
    response = urlopen_json(
        "https://www.cninfo.com.cn/new/hisAnnouncement/query",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": "https://www.cninfo.com.cn/new/disclosure",
            "Origin": "https://www.cninfo.com.cn",
        },
        data=payload,
        retries=2,
        timeout=15,
    )
    return [
        {
            "title": item.get("announcementTitle", ""),
            "type": item.get("announcementTypeName", ""),
            "date": cninfo_ts_to_date(item.get("announcementTime")),
            "announcement_id": item.get("announcementId", ""),
            "adjunct_url": item.get("adjunctUrl", ""),
            "pdf_url": f"https://static.cninfo.com.cn/{item.get('adjunctUrl')}" if item.get("adjunctUrl") else "",
            "adjunct_size": item.get("adjunctSize"),
            "url": f"https://www.cninfo.com.cn/new/disclosure/detail?annoId={item.get('announcementId', '')}",
        }
        for item in response.get("announcements", []) or []
    ]


def cninfo_annual_reports(code: str, page_size: int = 3) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return hkex_annual_reports(normalized, page_size)
    is_sh = is_sh_code_value(normalized)
    is_bj = is_bj_code_value(normalized)
    payload = urllib.parse.urlencode(
        {
            "stock": f"{normalized},{cninfo_orgid(normalized)}",
            "tabName": "fulltext",
            "pageSize": str(page_size),
            "pageNum": "1",
            "column": "third" if is_bj else "sse" if is_sh else "szse",
            "category": "category_ndbg_szsh;",
            "plate": "bj" if is_bj else "sh" if is_sh else "sz",
            "seDate": "",
            "searchkey": "",
            "secid": "",
            "sortName": "",
            "sortType": "",
            "isHLtitle": "true",
        }
    ).encode("utf-8")
    response = urlopen_json(
        "https://www.cninfo.com.cn/new/hisAnnouncement/query",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": "https://www.cninfo.com.cn/new/disclosure",
            "Origin": "https://www.cninfo.com.cn",
        },
        data=payload,
        retries=2,
        timeout=15,
    )
    reports: list[dict[str, Any]] = []
    for item in response.get("announcements", []) or []:
        title = item.get("announcementTitle", "")
        if "英文" in title or "摘要" in title:
            continue
        adjunct_url = item.get("adjunctUrl", "")
        reports.append(
            {
                "title": title,
                "type": item.get("announcementTypeName", "") or "年度报告",
                "date": cninfo_ts_to_date(item.get("announcementTime")),
                "announcement_id": item.get("announcementId", ""),
                "adjunct_url": adjunct_url,
                "pdf_url": f"https://static.cninfo.com.cn/{adjunct_url}" if adjunct_url else "",
                "adjunct_size": item.get("adjunctSize"),
                "url": f"https://www.cninfo.com.cn/new/disclosure/detail?annoId={item.get('announcementId', '')}",
            }
        )
    return reports[:page_size]


def cninfo_periodic_reports(code: str, page_size: int = 20) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    if is_hk_code(normalized):
        return hkex_periodic_reports(normalized, page_size)
    is_sh = is_sh_code_value(normalized)
    is_bj = is_bj_code_value(normalized)
    payload = urllib.parse.urlencode(
        {
            "stock": f"{normalized},{cninfo_orgid(normalized)}",
            "tabName": "fulltext",
            "pageSize": str(page_size),
            "pageNum": "1",
            "column": "third" if is_bj else "sse" if is_sh else "szse",
            "category": "category_yjdbg_szsh;category_bndbg_szsh;category_ndbg_szsh;",
            "plate": "bj" if is_bj else "sh" if is_sh else "sz",
            "seDate": "",
            "searchkey": "",
            "secid": "",
            "sortName": "",
            "sortType": "",
            "isHLtitle": "true",
        }
    ).encode("utf-8")
    response = urlopen_json(
        "https://www.cninfo.com.cn/new/hisAnnouncement/query",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": "https://www.cninfo.com.cn/new/disclosure",
            "Origin": "https://www.cninfo.com.cn",
        },
        data=payload,
        retries=2,
        timeout=15,
    )
    reports: list[dict[str, Any]] = []
    for item in response.get("announcements", []) or []:
        title = item.get("announcementTitle", "")
        if "英文" in title or "摘要" in title:
            continue
        adjunct_url = item.get("adjunctUrl", "")
        reports.append(
            {
                "title": title,
                "type": item.get("announcementTypeName", "") or "定期报告",
                "date": cninfo_ts_to_date(item.get("announcementTime")),
                "announcement_id": item.get("announcementId", ""),
                "adjunct_url": adjunct_url,
                "pdf_url": f"https://static.cninfo.com.cn/{adjunct_url}" if adjunct_url else "",
                "adjunct_size": item.get("adjunctSize"),
                "url": f"https://www.cninfo.com.cn/new/disclosure/detail?annoId={item.get('announcementId', '')}",
            }
        )
    return reports[:page_size]


def document_cache_dir(code: str) -> Path:
    return CACHE_DIR / normalize_code(code) / "documents"


def safe_document_filename(value: str, fallback: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", value).strip("_")
    return (cleaned or fallback)[:120]


def download_pdf_document(code: str, *, source: str, doc_id: str, url: str, title: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    filename = f"{source}_{safe_document_filename(doc_id or title, source)}.pdf"
    path = document_cache_dir(normalized) / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size < 1024:
        candidate_urls = [url]
        if "www1.hkexnews.hk/" in url:
            candidate_urls.append(url.replace("www1.hkexnews.hk/", "www.hkexnews.hk/", 1))
        last_error: Exception | None = None
        data = b""
        content_type = ""
        for candidate_url in candidate_urls:
            for attempt in range(3):
                try:
                    if "hkexnews.hk" in candidate_url:
                        referer = "https://www1.hkexnews.hk/search/titlesearch.xhtml?lang=zh"
                    elif source == "research":
                        referer = "https://data.eastmoney.com/"
                    else:
                        referer = "https://www.cninfo.com.cn/"
                    req = urllib.request.Request(
                        candidate_url,
                        headers={"User-Agent": UA, "Referer": referer},
                    )
                    with urllib.request.urlopen(req, timeout=90) as response:
                        content_type = response.headers.get("Content-Type", "")
                        data = response.read()
                    if data:
                        break
                except Exception as exc:
                    last_error = exc
                    if attempt < 2:
                        time.sleep(1.5 * (attempt + 1))
            if data:
                break
        if not data:
            raise RuntimeError(f"PDF 下载失败：{title}；{last_error}") from last_error
        if not data.startswith(b"%PDF") and "pdf" not in content_type.lower():
            raise RuntimeError(f"PDF 下载失败：{title}")
        path.write_bytes(data)
    return {
        "path": str(path),
        "size": path.stat().st_size,
    }


def extract_pdf_text(path: str, *, max_pages: int = 20, max_chars: int = 60000) -> dict[str, Any]:
    try:
        from pypdf import PdfReader
    except Exception as exc:
        return {
            "ok": False,
            "error": f"缺少 PDF 文本提取库 pypdf：{exc}",
            "page_count": None,
            "pages_extracted": 0,
            "text": "",
            "text_length": 0,
        }
    try:
        reader = PdfReader(path)
        page_count = len(reader.pages)
        texts: list[str] = []
        for page in reader.pages[:max_pages]:
            if sum(len(text) for text in texts) >= max_chars:
                break
            text = page.extract_text() or ""
            if text.strip():
                texts.append(text.strip())
        combined = "\n\n".join(texts)
        if len(combined) > max_chars:
            combined = combined[:max_chars]
        return {
            "ok": bool(combined.strip()),
            "error": None if combined.strip() else "PDF 未提取到有效文本，可能是扫描版或加密版",
            "page_count": page_count,
            "pages_extracted": min(page_count, max_pages),
            "text": combined,
            "text_length": len(combined),
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "page_count": None,
            "pages_extracted": 0,
            "text": "",
            "text_length": 0,
        }


DOCUMENT_SECTION_RULES = {
    "annual_report": [
        ("business_overview", "业务与行业", ["公司从事的主要业务", "主营业务", "报告期内公司所处行业情况", "主要业务"]),
        ("management_discussion", "经营讨论", ["管理层讨论与分析", "经营情况讨论与分析", "报告期内经营情况"]),
        ("core_competitiveness", "核心竞争力", ["核心竞争力", "竞争优势", "主要竞争优势"]),
        ("future_plan", "未来展望", ["未来发展", "经营计划", "公司未来发展的展望", "发展战略"]),
        ("risk_factors", "风险因素", ["可能面对的风险", "风险因素", "主要风险", "公司面临的风险"]),
        ("capital_allocation", "资本配置", ["利润分配", "现金分红", "回购", "股权激励", "募集资金"]),
        ("governance_events", "治理与重大事项", ["重大事项", "关联交易", "诉讼", "处罚", "担保"]),
    ],
    "research_report": [
        ("core_view", "核心观点", ["核心观点", "投资要点", "事件", "点评", "报告摘要"]),
        ("investment_logic", "投资逻辑", ["投资逻辑", "投资建议", "推荐逻辑", "评级"]),
        ("profit_forecast", "盈利预测", ["盈利预测", "业绩预测", "利润预测", "EPS", "估值"]),
        ("industry_judgment", "行业判断", ["行业", "需求", "竞争", "价格", "渠道", "市场"]),
        ("risk_warning", "风险提示", ["风险提示", "风险因素", "下行风险"]),
    ],
    "announcement": [
        ("event_summary", "事项概述", ["重要内容提示", "特别提示", "一、", "本公司", "公司"]),
        ("decision_detail", "决议与方案", ["审议通过", "具体内容", "方案", "议案", "实施"]),
        ("risk_warning", "风险提示", ["风险提示", "不确定性", "可能存在风险", "重大风险"]),
    ],
}

EVIDENCE_RULES = [
    ("moat", "真实护城河", ["品牌", "渠道", "客户", "粘性", "规模", "成本", "专利", "技术", "牌照", "资源", "定价权", "市占率", "高端", "CRDMO", "CDMO", "CRO", "端到端", "一体化", "TIDES", "全球客户", "客户信任", "声誉"]),
    ("industry", "行业格局与空间", ["行业", "需求", "竞争", "价格战", "市场空间", "渗透率", "周期", "政策", "消费", "景气", "外包", "创新药", "制药研发", "医药研发", "监管环境", "国际贸易"]),
    ("management", "管理层与资本配置", ["管理层", "战略", "改革", "分红", "回购", "股权激励", "资本开支", "并购", "治理", "股东回报"]),
    ("execution", "业务质量与执行", ["产品", "渠道", "产能", "库存", "订单", "交付", "研发", "营销", "费用", "直营", "经销", "在手订单", "研发人员", "产能效率", "TIDES", "CRDMO"]),
    ("risk", "非财务风险", ["风险", "诉讼", "处罚", "监管", "关联交易", "担保", "减持", "质押", "客户集中", "供应商", "存货", "商誉", "国际贸易", "监管环境", "地缘", "出口管制", "制裁", "生物安全", "政策超预期"]),
]

ANNUAL_TOPIC_RULES = [
    ("business_model", "商业模式与产品", ["主要业务", "主营业务", "经营模式", "主要产品", "产品结构", "业务模式"]),
    ("industry_position", "行业地位与格局", ["行业地位", "行业格局", "竞争格局", "市场地位", "市场占有率", "行业排名"]),
    ("core_competitiveness", "核心竞争力", ["核心竞争力", "竞争优势", "品牌优势", "渠道优势", "技术优势", "成本优势"]),
    ("revenue_structure", "收入结构", ["主营业务分行业", "主营业务分产品", "主营业务分地区", "分销售模式", "营业收入构成", "收入构成"]),
    ("channel_sales", "渠道与销售", ["销售模式", "经销", "直销", "渠道", "客户", "门店", "线上", "线下"]),
    ("production_inventory", "产销量与库存", ["生产量", "销售量", "库存量", "产销量", "存货", "合同负债", "订单"]),
    ("rd_innovation", "研发与创新", ["研发投入", "研发人员", "研发项目", "专利", "技术", "创新", "新产品"]),
    ("customers_suppliers", "客户与供应商", ["前五名客户", "前五名供应商", "客户集中", "供应商集中", "采购额", "销售额"]),
    ("capital_allocation", "资本配置与股东回报", ["利润分配", "现金分红", "分红", "回购", "资本开支", "募集资金", "股东回报"]),
    ("governance_incentive", "治理与激励", ["公司治理", "内部控制", "股权激励", "员工持股", "董事会", "管理层", "关联交易"]),
    ("risk_factors", "风险因素", ["可能面对的风险", "风险因素", "主要风险", "公司面临的风险", "不确定性"]),
]

RESEARCH_TOPIC_RULES = [
    ("core_view", "核心观点", ["核心观点", "投资要点", "事件", "点评", "报告摘要", "投资建议"]),
    ("earnings_review", "业绩拆解", ["业绩", "收入", "营业收入", "归母净利润", "利润", "毛利率", "费用率", "净利率", "同比", "环比"]),
    ("growth_drivers", "增长驱动", ["增长", "驱动", "放量", "提价", "新品", "渠道", "扩张", "需求", "动销", "改革"]),
    ("industry_view", "行业判断", ["行业", "需求", "竞争", "价格", "库存", "景气", "周期", "政策", "消费"]),
    ("moat_competition", "护城河与竞争", ["品牌", "渠道", "竞争优势", "市占率", "定价权", "高端", "份额", "壁垒", "龙头", "CRDMO", "CDMO", "CRO", "端到端", "一体化", "客户粘性", "客户信任", "TIDES"]),
    ("forecast_valuation", "盈利预测与估值", ["盈利预测", "业绩预测", "EPS", "PE", "估值", "目标价", "DCF", "股息率", "回购"]),
    ("catalysts", "催化剂与跟踪点", ["催化", "展望", "改革", "新品", "价格", "渠道", "分红", "回购", "预期"]),
    ("risk_assumptions", "风险与假设", ["风险提示", "风险因素", "不及预期", "假设", "下行风险", "宏观经济", "消费信心", "国际贸易", "监管环境", "地缘", "出口管制", "制裁", "生物安全", "政策超预期"]),
]

DOCUMENT_TOPIC_RULES = {
    "annual_report": ANNUAL_TOPIC_RULES,
    "research_report": RESEARCH_TOPIC_RULES,
}


def compact_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def sentence_snippet(text: str, position: int, *, radius: int = 120) -> str:
    start = max(0, position - radius)
    end = min(len(text), position + radius)
    snippet = text[start:end]
    left = max(snippet.rfind("。", 0, radius), snippet.rfind("；", 0, radius), snippet.rfind("\n", 0, radius))
    if left > 0:
        snippet = snippet[left + 1 :]
    right_candidates = [idx for idx in [snippet.find("。", radius), snippet.find("；", radius), snippet.find("\n", radius)] if idx >= 0]
    if right_candidates:
        snippet = snippet[: min(right_candidates) + 1]
    return compact_whitespace(snippet)


def looks_like_toc_snippet(snippet: str) -> bool:
    compact = compact_whitespace(snippet)
    if len(compact) < 24:
        return True
    boilerplate_hits = sum(
        1
        for token in ["敬请参阅", "免责声明", "证券研究报告", "分析师", "执业证书", "评级说明", "风险揭示"]
        if token in compact
    )
    if boilerplate_hits >= 2:
        return True
    if compact.count(".") >= 8 or compact.count("·") >= 8:
        return True
    if "目录" in compact[:80] and ("页" in compact[:120] or "......" in compact):
        return True
    if re.search(r"第[一二三四五六七八九十]+节.{0,40}第?\s*\d+\s*页", compact):
        return True
    return False


def topic_snippets(text: str, keywords: list[str], *, limit: int = 6, radius: int = 260) -> list[dict[str, Any]]:
    snippets: list[dict[str, Any]] = []
    seen: set[str] = set()
    for keyword in keywords:
        search_from = 0
        hits = 0
        while hits < 40:
            pos = text.find(keyword, search_from)
            if pos < 0:
                break
            search_from = pos + len(keyword)
            hits += 1
            snippet = sentence_snippet(text, pos, radius=radius)
            if looks_like_toc_snippet(snippet):
                continue
            key = snippet[:120]
            if key in seen:
                continue
            seen.add(key)
            snippets.append({"keyword": keyword, "snippet": snippet[:520]})
            if len(snippets) >= limit:
                return snippets
    return snippets


def analyze_document_topics(kind: str, text: str, *, limit: int = 6, radius: int = 260) -> dict[str, Any]:
    rules = DOCUMENT_TOPIC_RULES.get(kind, [])
    topics: list[dict[str, Any]] = []
    for topic_id, name, keywords in rules:
        snippets = topic_snippets(text, keywords, limit=limit, radius=radius)
        topics.append(
            {
                "id": topic_id,
                "name": name,
                "hit_count": len(snippets),
                "coverage": "有材料" if len(snippets) >= 3 else "偏少" if snippets else "缺失",
                "snippets": snippets,
            }
        )
    covered = sum(1 for topic in topics if topic["hit_count"] > 0)
    strong = sum(1 for topic in topics if topic["hit_count"] >= 3)
    summary = {
        "total": len(topics),
        "covered": covered,
        "strong": strong,
        "coverage": "较完整" if strong >= max(1, int(len(topics) * 0.72)) else "一般" if covered >= max(1, int(len(topics) * 0.62)) else "偏少",
    }
    return {"topics": topics, "summary": summary}


def analyze_annual_report_text(text: str) -> dict[str, Any]:
    analyzed = analyze_document_topics("annual_report", text, limit=6, radius=260)
    return {
        "annual_topics": analyzed["topics"],
        "annual_topic_summary": analyzed["summary"],
    }


def analyze_research_report_text(text: str) -> dict[str, Any]:
    analyzed = analyze_document_topics("research_report", text, limit=5, radius=230)
    return {
        "research_topics": analyzed["topics"],
        "research_topic_summary": analyzed["summary"],
    }


IMPORTANT_ANNOUNCEMENT_KEYWORDS = [
    "分红",
    "股息",
    "利润分配",
    "溢利分派",
    "回购",
    "購回",
    "股权激励",
    "股份獎勵",
    "员工持股",
    "减持",
    "增持",
    "质押",
    "解除质押",
    "解禁",
    "限售",
    "处罚",
    "處罰",
    "监管",
    "監管",
    "问询",
    "查詢",
    "回复",
    "回覆",
    "诉讼",
    "訴訟",
    "仲裁",
    "担保",
    "擔保",
    "关联交易",
    "關連交易",
    "重大合同",
    "重大合約",
    "对外投资",
    "投資",
    "收购",
    "收購",
    "并购",
    "合併",
    "资产重组",
    "資產重組",
    "业绩预告",
    "盈利預告",
    "业绩快报",
    "業績",
    "董事",
    "高级管理人员",
    "高級管理人員",
    "發行債務證券",
]

LOW_VALUE_ANNOUNCEMENT_KEYWORDS = [
    "独立董事候选人声明",
    "独立董事提名人声明",
    "法律意见书",
    "会议资料",
    "章程",
    "规则",
    "翌日披露報表",
    "翌日披露报表",
    "月報表",
    "月报表",
    "董事會會議召開日期",
]


def is_important_announcement(title: str) -> bool:
    clean = title or ""
    if any(keyword in clean for keyword in LOW_VALUE_ANNOUNCEMENT_KEYWORDS):
        return False
    return any(keyword in clean for keyword in IMPORTANT_ANNOUNCEMENT_KEYWORDS)


def select_important_announcements(announcements: list[dict[str, Any]], *, limit: int = 4) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in announcements:
        title = str(item.get("title") or "")
        pdf_url = str(item.get("pdf_url") or "")
        announcement_id = str(item.get("announcement_id") or title)
        if not title or not pdf_url or announcement_id in seen:
            continue
        if not is_important_announcement(title):
            continue
        seen.add(announcement_id)
        selected.append(item)
        if len(selected) >= limit:
            break
    return selected


def locate_document_sections(kind: str, text: str, *, max_section_chars: int = 9000) -> list[dict[str, Any]]:
    rules = DOCUMENT_SECTION_RULES.get(kind, [])
    located: list[dict[str, Any]] = []
    for section_id, label, keywords in rules:
        positions = [(text.find(keyword), keyword) for keyword in keywords if text.find(keyword) >= 0]
        if not positions:
            continue
        start, keyword = min(positions, key=lambda item: item[0])
        end = min(len(text), start + max_section_chars)
        later_positions: list[int] = []
        for other_id, _, other_keywords in rules:
            if other_id == section_id:
                continue
            for other_keyword in other_keywords:
                pos = text.find(other_keyword, start + len(keyword))
                if pos > start:
                    later_positions.append(pos)
        if later_positions:
            end = min(end, min(later_positions))
        excerpt = compact_whitespace(text[start:end])
        located.append(
            {
                "id": section_id,
                "name": label,
                "keyword": keyword,
                "start": start,
                "text_length": len(excerpt),
                "excerpt": excerpt[:4500],
            }
        )
    return located


def extract_document_evidence(kind: str, text: str, sections: list[dict[str, Any]], *, per_category: int = 12) -> list[dict[str, Any]]:
    search_blocks = sections or [{"id": "full_text", "name": "全文", "excerpt": text[:50000]}]
    evidence: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for category_id, category_name, keywords in EVIDENCE_RULES:
        count = 0
        for block in search_blocks:
            source_text = block.get("excerpt") or ""
            for keyword in keywords:
                search_from = 0
                while count < per_category:
                    pos = source_text.find(keyword, search_from)
                    if pos < 0:
                        break
                    search_from = pos + len(keyword)
                    snippet = sentence_snippet(source_text, pos, radius=150)
                    if len(snippet) < 12:
                        continue
                    key = (category_id, snippet[:100])
                    if key in seen:
                        continue
                    seen.add(key)
                    evidence.append(
                        {
                            "category": category_id,
                            "category_name": category_name,
                            "keyword": keyword,
                            "section_id": block.get("id"),
                            "section_name": block.get("name"),
                            "snippet": snippet[:420],
                        }
                    )
                    count += 1
            if count >= per_category:
                break
    return evidence


def analyze_document_text(kind: str, text: str) -> dict[str, Any]:
    clean_text = text or ""
    sections = locate_document_sections(kind, clean_text)
    evidence = extract_document_evidence(kind, clean_text, sections)
    counts: dict[str, int] = {}
    for item in evidence:
        category = str(item.get("category") or "")
        counts[category] = counts.get(category, 0) + 1
    return {
        "sections": sections,
        "evidence": evidence,
        "evidence_counts": counts,
    }


def evidence_coverage_level(total: int, annual_count: int, research_count: int, source_count: int) -> str:
    if total >= 18 and annual_count >= 3 and research_count >= 6 and source_count >= 3:
        return "充足"
    if total >= 8 and source_count >= 2:
        return "一般"
    if total >= 3:
        return "偏少"
    return "不足"


def aggregate_document_evidence(documents: list[dict[str, Any]]) -> dict[str, Any]:
    counts = {category_id: 0 for category_id, _, _ in EVIDENCE_RULES}
    examples: dict[str, list[dict[str, Any]]] = {category_id: [] for category_id, _, _ in EVIDENCE_RULES}
    coverage: dict[str, dict[str, Any]] = {
        category_id: {"total": 0, "annual": 0, "research": 0, "source_count": 0, "level": "不足"}
        for category_id, _, _ in EVIDENCE_RULES
    }
    sources: dict[str, set[str]] = {category_id: set() for category_id, _, _ in EVIDENCE_RULES}
    for doc in documents:
        for item in doc.get("evidence") or []:
            category = item.get("category")
            if category not in counts:
                continue
            counts[category] += 1
            coverage[category]["total"] += 1
            if doc.get("kind") in ("annual_report", "latest_periodic_report"):
                coverage[category]["annual"] += 1
            if doc.get("kind") == "research_report":
                coverage[category]["research"] += 1
            source_key = f"{doc.get('kind') or '-'}:{doc.get('title') or doc.get('source') or '-'}"
            sources[category].add(source_key)
            if len(examples[category]) < 25:
                examples[category].append(
                    {
                        "document_title": doc.get("title"),
                        "document_kind": doc.get("kind"),
                        "document_date": doc.get("date"),
                        "source": doc.get("source"),
                        **item,
                    }
                )
    for category_id, item in coverage.items():
        item["source_count"] = len(sources[category_id])
        item["level"] = evidence_coverage_level(
            int(item["total"]),
            int(item["annual"]),
            int(item["research"]),
            int(item["source_count"]),
        )
    labels = {category_id: category_name for category_id, category_name, _ in EVIDENCE_RULES}
    return {
        "counts": counts,
        "labels": labels,
        "examples": examples,
        "coverage": coverage,
    }


def aggregate_research_topics(documents: list[dict[str, Any]]) -> dict[str, Any]:
    labels = {topic_id: name for topic_id, name, _ in RESEARCH_TOPIC_RULES}
    topics = {
        topic_id: {
            "id": topic_id,
            "name": name,
            "document_count": 0,
            "hit_count": 0,
            "examples": [],
        }
        for topic_id, name in labels.items()
    }
    for doc in documents:
        if doc.get("kind") != "research_report":
            continue
        for topic in doc.get("research_topics") or []:
            topic_id = topic.get("id")
            if topic_id not in topics:
                continue
            hit_count = int(topic.get("hit_count") or 0)
            if hit_count <= 0:
                continue
            topics[topic_id]["document_count"] += 1
            topics[topic_id]["hit_count"] += hit_count
            if len(topics[topic_id]["examples"]) < 3:
                first = (topic.get("snippets") or [{}])[0]
                topics[topic_id]["examples"].append(
                    {
                        "document_title": doc.get("title"),
                        "document_date": doc.get("date"),
                        "source": doc.get("source"),
                        "keyword": first.get("keyword"),
                        "snippet": first.get("snippet"),
                    }
                )
    topic_list = list(topics.values())
    covered = sum(1 for topic in topic_list if topic["document_count"] > 0)
    strong = sum(1 for topic in topic_list if topic["document_count"] >= 2)
    return {
        "total": len(topic_list),
        "covered": covered,
        "strong": strong,
        "coverage": "较完整" if strong >= 5 else "一般" if covered >= 5 else "偏少",
        "topics": topic_list,
    }


def build_document_texts(
    code: str,
    *,
    force: bool = False,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    normalized = normalize_code(code)
    cached = read_cache(normalized, "document_texts", allow_stale=False)
    if cached is not None and not force:
        data = cached.get("data") or {}
        has_annual_text = any(
            doc.get("kind") == "annual_report" and doc.get("ok") and doc.get("text")
            for doc in data.get("documents") or []
        )
        if (
            data.get("schema_version") == DOCUMENT_TEXT_SCHEMA_VERSION
            and data.get("evidence_summary")
            and has_annual_text
        ):
            summary = data.get("summary") or {}
            if progress_callback:
                progress_callback(
                    {
                        "completed": int(summary.get("total") or 0),
                        "total": int(summary.get("total") or 0),
                        "kind": "cached",
                        "title": "已复用原文材料缓存",
                        "text_ready": int(summary.get("text_ready") or 0),
                    }
                )
            return {**data, "cached": True, "as_of": cached.get("fetched_at_text")}

    annual_reports = cninfo_annual_reports(normalized, DOCUMENT_ANNUAL_REPORT_FETCH)
    periodic_reports = cninfo_periodic_reports(normalized, DOCUMENT_LATEST_PERIODIC_FETCH)
    try:
        research_reports = eastmoney_reports(normalized, DOCUMENT_RESEARCH_REPORT_FETCH)
    except Exception:
        research_reports = []
    try:
        announcements = cninfo_announcements(normalized, 20)
    except Exception:
        announcements = []
    documents: list[dict[str, Any]] = []
    annual_targets = [item for item in annual_reports[:DOCUMENT_ANNUAL_REPORT_TARGET] if item.get("pdf_url")]
    annual_report_ids = {str(item.get("announcement_id") or item.get("pdf_url") or "") for item in annual_targets}
    latest_annual_date = max((str(item.get("date") or "") for item in annual_targets), default="")
    latest_periodic_reports = [
        item
        for item in periodic_reports
        if item.get("pdf_url")
        if str(item.get("announcement_id") or item.get("pdf_url") or "") not in annual_report_ids
        and str(item.get("date") or "") > latest_annual_date
    ][:DOCUMENT_LATEST_PERIODIC_TARGET]
    research_targets = [
        item for item in research_reports[:DOCUMENT_RESEARCH_REPORT_TARGET] if item.get("pdf_url")
    ]
    announcement_targets = [
        item for item in select_important_announcements(announcements, limit=4) if item.get("pdf_url")
    ]
    planned_total = len(annual_targets) + len(latest_periodic_reports) + len(research_targets) + len(announcement_targets)
    completed_documents = 0
    text_ready_documents = 0

    def emit_document_progress(doc: dict[str, Any]) -> None:
        nonlocal completed_documents, text_ready_documents
        completed_documents += 1
        if doc.get("ok") and doc.get("text"):
            text_ready_documents += 1
        if progress_callback:
            progress_callback(
                {
                    "completed": completed_documents,
                    "total": planned_total,
                    "kind": doc.get("kind"),
                    "title": doc.get("title"),
                    "text_ready": text_ready_documents,
                }
            )

    for item in annual_targets:
        doc = {
            "kind": "annual_report",
            "title": item.get("title", ""),
            "date": item.get("date", ""),
            "source": item.get("source") or "巨潮资讯",
            "url": item.get("url", ""),
            "pdf_url": item.get("pdf_url", ""),
        }
        try:
            downloaded = download_pdf_document(
                normalized,
                source="annual",
                doc_id=str(item.get("announcement_id") or item.get("date") or "annual"),
                url=str(item.get("pdf_url")),
                title=str(item.get("title") or "annual"),
            )
            extracted = extract_pdf_text(downloaded["path"], max_pages=220, max_chars=700000)
            doc.update({"downloaded": True, **downloaded, **extracted})
            if extracted.get("text"):
                annual_text = str(extracted.get("text") or "")
                doc.update(analyze_document_text("annual_report", annual_text))
                doc.update(analyze_annual_report_text(annual_text))
        except Exception as exc:
            doc.update({"downloaded": False, "ok": False, "error": str(exc), "text": "", "text_length": 0})
        documents.append(doc)
        emit_document_progress(doc)

    for item in latest_periodic_reports:
        if not item.get("pdf_url"):
            continue
        doc = {
            "kind": "latest_periodic_report",
            "title": item.get("title", ""),
            "date": item.get("date", ""),
            "source": item.get("source") or "巨潮资讯",
            "url": item.get("url", ""),
            "pdf_url": item.get("pdf_url", ""),
        }
        try:
            downloaded = download_pdf_document(
                normalized,
                source="periodic",
                doc_id=str(item.get("announcement_id") or item.get("date") or "periodic"),
                url=str(item.get("pdf_url")),
                title=str(item.get("title") or "periodic"),
            )
            extracted = extract_pdf_text(downloaded["path"], max_pages=80, max_chars=220000)
            doc.update({"downloaded": True, **downloaded, **extracted})
            if extracted.get("text"):
                periodic_text = str(extracted.get("text") or "")
                doc.update(analyze_document_text("annual_report", periodic_text))
                doc.update(analyze_annual_report_text(periodic_text))
        except Exception as exc:
            doc.update({"downloaded": False, "ok": False, "error": str(exc), "text": "", "text_length": 0})
        documents.append(doc)
        emit_document_progress(doc)

    for item in research_targets:
        doc = {
            "kind": "research_report",
            "title": item.get("title", ""),
            "date": item.get("publish_date", ""),
            "source": item.get("org", "") or "东方财富研报",
            "rating": item.get("rating", ""),
            "url": "",
            "pdf_url": item.get("pdf_url", ""),
            "eps_this_year": item.get("eps_this_year"),
            "eps_next_year": item.get("eps_next_year"),
            "eps_next_two_year": item.get("eps_next_two_year"),
        }
        try:
            downloaded = download_pdf_document(
                normalized,
                source="research",
                doc_id=str(item.get("info_code") or item.get("publish_date") or "research"),
                url=str(item.get("pdf_url")),
                title=str(item.get("title") or "research"),
            )
            extracted = extract_pdf_text(downloaded["path"], max_pages=24, max_chars=90000)
            doc.update({"downloaded": True, **downloaded, **extracted})
            if extracted.get("text"):
                research_text = str(extracted.get("text") or "")
                doc.update(analyze_document_text("research_report", research_text))
                doc.update(analyze_research_report_text(research_text))
        except Exception as exc:
            doc.update({"downloaded": False, "ok": False, "error": str(exc), "text": "", "text_length": 0})
        documents.append(doc)
        emit_document_progress(doc)

    for item in announcement_targets:
        doc = {
            "kind": "announcement",
            "title": item.get("title", ""),
            "date": item.get("date", ""),
            "source": item.get("source") or item.get("type", "") or "巨潮公告",
            "url": item.get("url", ""),
            "pdf_url": item.get("pdf_url", ""),
        }
        try:
            downloaded = download_pdf_document(
                normalized,
                source="announcement",
                doc_id=str(item.get("announcement_id") or item.get("date") or "announcement"),
                url=str(item.get("pdf_url")),
                title=str(item.get("title") or "announcement"),
            )
            extracted = extract_pdf_text(downloaded["path"], max_pages=18, max_chars=80000)
            doc.update({"downloaded": True, **downloaded, **extracted})
            if extracted.get("text"):
                announcement_text = str(extracted.get("text") or "")
                doc.update(analyze_document_text("announcement", announcement_text))
        except Exception as exc:
            doc.update({"downloaded": False, "ok": False, "error": str(exc), "text": "", "text_length": 0})
        documents.append(doc)
        emit_document_progress(doc)

    evidence_summary = aggregate_document_evidence(documents)
    research_topic_summary = aggregate_research_topics(documents)
    result = {
        "schema_version": DOCUMENT_TEXT_SCHEMA_VERSION,
        "code": normalized,
        "material_policy": {
            "annual_report_target": DOCUMENT_ANNUAL_REPORT_TARGET,
            "annual_report_fetch": DOCUMENT_ANNUAL_REPORT_FETCH,
            "latest_periodic_report_target": DOCUMENT_LATEST_PERIODIC_TARGET,
            "latest_periodic_report_fetch": DOCUMENT_LATEST_PERIODIC_FETCH,
            "research_report_target": DOCUMENT_RESEARCH_REPORT_TARGET,
            "research_report_fetch": DOCUMENT_RESEARCH_REPORT_FETCH,
            "announcement_target": 4,
            "note": "年报优先；最新季报/半年报晚于最新年报时额外解析；研报不足时按实际可取得数量解析。",
        },
        "documents": documents,
        "summary": {
            "total": len(documents),
            "downloaded": sum(1 for doc in documents if doc.get("downloaded")),
            "text_ready": sum(1 for doc in documents if doc.get("ok") and doc.get("text")),
            "annual_reports": sum(1 for doc in documents if doc.get("kind") == "annual_report"),
            "latest_periodic_reports": sum(1 for doc in documents if doc.get("kind") == "latest_periodic_report"),
            "research_reports": sum(1 for doc in documents if doc.get("kind") == "research_report"),
            "announcement_reports": sum(1 for doc in documents if doc.get("kind") == "announcement"),
            "sections": sum(len(doc.get("sections") or []) for doc in documents),
            "evidence": sum(len(doc.get("evidence") or []) for doc in documents),
            "annual_topics": sum(len(doc.get("annual_topics") or []) for doc in documents),
            "annual_topics_covered": sum(1 for doc in documents for topic in (doc.get("annual_topics") or []) if topic.get("hit_count")),
            "research_topics": sum(len(doc.get("research_topics") or []) for doc in documents),
            "research_topics_covered": sum(1 for doc in documents for topic in (doc.get("research_topics") or []) if topic.get("hit_count")),
        },
        "evidence_summary": evidence_summary,
        "research_topic_summary": research_topic_summary,
    }
    write_cache(normalized, "document_texts", result)
    return {**result, "cached": False, "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


def latest_value(records: list[dict[str, Any]], key: str) -> float | None:
    for record in records:
        value = record.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def first_existing(records: list[dict[str, Any]], keys: list[str]) -> float | None:
    for key in keys:
        value = latest_value(records, key)
        if value is not None:
            return value
    return None


def annual_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    annual = [row for row in records if str(row.get("report_date", "")).endswith("12-31")]
    return annual if len(annual) >= 2 else records


def latest_annual_record(records: list[dict[str, Any]]) -> dict[str, Any]:
    annual = [row for row in records if str(row.get("report_date", "")).endswith("12-31")]
    return annual[0] if annual else (records[0] if records else {})


def annual_values(records: list[dict[str, Any]], key: str, limit: int = 4) -> list[float]:
    values: list[float] = []
    for row in annual_records(records)[:limit]:
        value = row.get(key)
        if isinstance(value, (int, float)):
            values.append(float(value))
    return values


def average(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def positive_ratio(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(1 for value in values if value > 0) / len(values)


def cagr(records: list[dict[str, Any]], key: str) -> float | None:
    rows = [row for row in annual_records(records) if isinstance(row.get(key), (int, float))]
    if len(rows) < 2:
        return None
    latest = rows[0][key]
    base = rows[min(len(rows) - 1, 3)][key]
    years = min(len(rows) - 1, 3)
    if not latest or not base or base <= 0 or latest <= 0 or years <= 0:
        return None
    return (float(latest) / float(base)) ** (1 / years) - 1


def cagr_span(records: list[dict[str, Any]], key: str, *, max_years: int, min_years: int = 2) -> float | None:
    rows = [row for row in annual_records(records) if isinstance(row.get(key), (int, float))]
    if len(rows) < min_years + 1:
        return None
    end = min(len(rows) - 1, max_years)
    if end < min_years:
        return None
    latest = rows[0][key]
    base = rows[end][key]
    if not latest or not base or base <= 0 or latest <= 0:
        return None
    return (float(latest) / float(base)) ** (1 / end) - 1


def growth_trend_ok(recent_cagr: float | None, long_cagr: float | None, yoy_values: list[float]) -> bool | None:
    yoy_improving = None
    if len(yoy_values) >= 2:
        prior_avg = average(yoy_values[1:4])
        if prior_avg is not None:
            yoy_improving = yoy_values[0] >= prior_avg
    if recent_cagr is not None and long_cagr is not None:
        if long_cagr <= 0:
            return recent_cagr > 0 or yoy_improving is True
        return recent_cagr >= long_cagr * 0.7 or (recent_cagr > 0 and yoy_improving is True)
    if yoy_improving is not None:
        return yoy_improving
    return None


def trend_gap(recent_cagr: float | None, long_cagr: float | None) -> float | None:
    if recent_cagr is None or long_cagr is None:
        return None
    return (recent_cagr - long_cagr) * 100


def score_from_checks(checks: list[bool]) -> int:
    if not checks:
        return 1
    passed = sum(1 for item in checks if item)
    return min(SCORE_MAX, max(1, round((passed / len(checks)) * (SCORE_MAX - 1) + 1)))


def score_or_pending(checks: list[bool], available: int, min_available: int = 2) -> int | None:
    if available < min_available:
        return None
    return score_from_checks(checks)


def weighted_grade(items: list[tuple[int | None, float]]) -> int | None:
    valid = [(score, weight) for score, weight in items if score is not None]
    if len(valid) < 2:
        return None
    total_weight = sum(weight for _, weight in valid)
    if total_weight <= 0:
        return None
    return min(SCORE_MAX, max(1, round(sum(score * weight for score, weight in valid) / total_weight)))


def weighted_grade_available(items: list[tuple[int | None, float]]) -> int | None:
    """Calculate a grade from available inputs and redistribute missing weights."""
    valid = [(score, weight) for score, weight in items if score is not None and weight > 0]
    if not valid:
        return None
    total_weight = sum(weight for _, weight in valid)
    return min(SCORE_MAX, max(1, round(sum(score * weight for score, weight in valid) / total_weight)))


def grade_growth_rate(value: float | None, threshold: float) -> int | None:
    if value is None:
        return None
    if value < 0:
        return 1
    if value < threshold * 0.25:
        return 2
    if value < threshold * 0.5:
        return 3
    if value < threshold * 0.75:
        return 5
    if value < threshold:
        return 6
    if value < threshold * 1.5:
        return 7
    if value < threshold * 2:
        return 8
    if value < threshold * 3:
        return 9
    return 10


def grade_growth_stability(value: float | None, threshold: float) -> int | None:
    if value is None:
        return None
    if value <= 0:
        return 1
    if value < 0.25:
        return 2
    if value < 0.5:
        return 4
    if value < threshold:
        return 6
    if value < 0.9:
        return 8
    return 10


def grade_growth_trend(recent_cagr: float | None, long_cagr: float | None) -> int | None:
    gap = trend_gap(recent_cagr, long_cagr)
    if gap is None:
        return None
    if gap >= 5:
        return 10
    if gap >= 0:
        return 9
    if gap >= -5:
        return 7
    if gap >= -10:
        return 5
    if gap >= -20:
        return 3
    return 1


def grade_higher(value: float | None, threshold: float) -> int | None:
    if value is None:
        return None
    if value <= 0:
        return 1
    if value < threshold * 0.25:
        return 2
    if value < threshold * 0.5:
        return 3
    if value < threshold * 0.75:
        return 5
    if value < threshold:
        return 6
    if value < threshold * 1.25:
        return 7
    if value < threshold * 1.5:
        return 8
    if value < threshold * 2:
        return 9
    return 10


def grade_lower(value: float | None, good_threshold: float, risk_threshold: float | None = None) -> int | None:
    if value is None:
        return None
    risk = risk_threshold if risk_threshold is not None else good_threshold * 1.5
    if value <= good_threshold * 0.5:
        return 10
    if value <= good_threshold * 0.75:
        return 9
    if value <= good_threshold:
        return 8
    if value <= (good_threshold + risk) / 2:
        return 6
    if value <= risk:
        return 4
    if value <= risk * 1.2:
        return 2
    return 1


def grade_positive_lower(value: float | None, good_threshold: float, risk_threshold: float | None = None) -> int | None:
    if value is None:
        return None
    if value <= 0:
        return 1
    return grade_lower(value, good_threshold, risk_threshold)


def pe_growth_ratio_value(pe: float | None, growth_rate: float | None) -> float | None:
    if pe is None or pe <= 0 or growth_rate is None or growth_rate <= 0:
        return None
    return pe / (growth_rate * 100)


def grade_pe_growth_ratio(pe: float | None, growth_rate: float | None, good_threshold: float, risk_threshold: float) -> int | None:
    if pe is None:
        return None
    if pe <= 0:
        return 1
    if growth_rate is None:
        return None
    if growth_rate <= 0:
        return 1
    return grade_positive_lower(pe_growth_ratio_value(pe, growth_rate), good_threshold, risk_threshold)


def grade_abs_lower(value: float | None, good_threshold: float, risk_threshold: float | None = None) -> int | None:
    if value is None:
        return None
    return grade_lower(abs(value), good_threshold, risk_threshold)


def grade_positive_flag(value: float | None) -> int | None:
    if value is None:
        return None
    return 10 if value > 0 else 1


def grade_profit_shock(value: float | None) -> int | None:
    if value is None:
        return None
    if value >= -0.10:
        return 10
    if value >= -0.30:
        return 7
    if value >= -0.50:
        return 4
    if value >= -0.80:
        return 2
    return 1


def grade_cash_profit_risk(value: float | None) -> int | None:
    if value is None:
        return None
    if value <= 0:
        return 1
    if value < 0.5:
        return 4
    if value < 0.8:
        return 7
    return 10


def grade_pe_percentile(value: float | None) -> int | None:
    if value is None:
        return None
    if value <= 10:
        return 10
    if value <= 30:
        return 9
    if value <= 50:
        return 8
    if value <= 70:
        return 6
    if value <= 85:
        return 3
    return 1


def grade_dividend_years(years: int | None, window: int = 5) -> int | None:
    if years is None:
        return None
    ratio_value = years / max(window, 1)
    if ratio_value >= 1:
        return 10
    if ratio_value >= 0.8:
        return 8
    if ratio_value >= 0.6:
        return 6
    if ratio_value >= 0.4:
        return 4
    if ratio_value > 0:
        return 2
    return 1


def grade_dilution_rate(value: float | None) -> int | None:
    if value is None:
        return None
    if value <= 0:
        return 10
    if value <= 0.05:
        return 8
    if value <= 0.15:
        return 5
    if value <= 0.30:
        return 3
    return 1


def grade_retained_profit_conversion(value: float | None) -> int | None:
    if value is None:
        return None
    if value >= 0.30:
        return 10
    if value >= 0.18:
        return 8
    if value >= 0.08:
        return 6
    if value >= 0:
        return 4
    return 1


def grade_free_cash_retention(value: float | None) -> int | None:
    if value is None:
        return None
    if value >= 0.65:
        return 10
    if value >= 0.40:
        return 8
    if value >= 0.15:
        return 6
    if value >= 0:
        return 4
    return 2


def grade_governance_events(risk_count: int, watch_count: int, covered: bool) -> int | None:
    if not covered:
        return None
    if risk_count >= 3:
        return 1
    if risk_count == 2:
        return 2
    if risk_count == 1:
        return 4
    if watch_count >= 3:
        return 5
    if watch_count:
        return 6
    # Absence of a title-level warning is not proof of perfect governance.
    return 8


def grade_lockup_count(count: int | None) -> int | None:
    if count is None:
        return None
    if count <= 0:
        return 10
    if count == 1:
        return 6
    if count <= 3:
        return 3
    return 1


def grade_notes(items: list[tuple[str, int | None]], *, limit: int = 3) -> list[str]:
    lows = [f"{label}{score}分" for label, score in items if score is not None and score <= LOW_MODULE_THRESHOLD]
    strong = [f"{label}{score}分" for label, score in items if score is not None and score >= 8]
    pending = [label for label, score in items if score is None]
    notes: list[str] = []
    if lows:
        notes.append(f"低分项：{'；'.join(lows[:limit])}。")
    if strong:
        notes.append(f"高分项：{'；'.join(strong[:limit])}。")
    if pending:
        notes.append(f"待取数：{'；'.join(pending[:limit])}。")
    if not notes:
        notes.append("分档评分无明显短板。")
    return notes


def check_values(checks: list[tuple[str, bool | None]]) -> list[bool]:
    return [passed is True for _, passed in checks]


def check_notes(checks: list[tuple[str, bool | None]], *, limit: int = 3) -> list[str]:
    failed = [label for label, passed in checks if passed is False]
    pending = [label for label, passed in checks if passed is None]
    notes: list[str] = []
    if failed:
        notes.append(f"未达标：{'；'.join(failed[:limit])}。")
    if pending:
        notes.append(f"待取数：{'；'.join(pending[:limit])}。")
    if not notes:
        notes.append("核心条件全部达标。")
    return notes


def confidence_from_data(available: int, expected: int) -> str:
    ratio = available / expected if expected else 0
    if ratio >= 0.85:
        return "高"
    if ratio >= 0.55:
        return "中"
    return "低"


BASE_THRESHOLDS = {
    "debt_good": 60,
    "debt_risk": 70,
    "debt_trend_max": 5,
    "current_ratio": 1,
    "cash_debt": 0.2,
    "cash_profit": 0.8,
    "revenue_yoy": 0.05,
    "profit_yoy": 0.05,
    "revenue_cagr": 0.08,
    "profit_cagr": 0.08,
    "growth_stability": 0.75,
    "gross_margin": 30,
    "net_margin": 10,
    "roe": 12,
    "pe_max": 25,
    "pb_max": 4,
    "dividend_yield": 2,
}


BASE_WEIGHTS = {
    "financial_resilience": 1.0,
    "growth": 1.0,
    "moat_proxy": 1.0,
    "valuation_safety": 1.0,
}


RESILIENCE_PROFILES = {
    "general": {
        "name": "通用企业",
        "items": [
            {"key": "debt_ratio", "label": "资产负债率", "direction": "lower", "good": 45, "risk": 70, "weight": 0.25},
            {"key": "debt_trend", "label": "年报负债率变化", "direction": "debt_change", "good": 3, "risk": 10, "weight": 0.15},
            {"key": "current_ratio", "label": "流动比率", "direction": "higher", "good": 1.5, "risk": 0.8, "weight": 0.15},
            {"key": "cash_debt", "label": "现金/负债", "direction": "higher", "good": 0.35, "risk": 0.10, "weight": 0.20},
            {"key": "cash_profit", "label": "经营现金流/净利润", "direction": "higher", "good": 1.0, "risk": 0.30, "weight": 0.25},
        ],
    },
    "consumer_brand": {
        "name": "消费品牌类",
        "items": [
            {"key": "debt_ratio", "label": "资产负债率", "direction": "lower", "good": 35, "risk": 60, "weight": 0.20},
            {"key": "debt_trend", "label": "年报负债率变化", "direction": "debt_change", "good": 3, "risk": 8, "weight": 0.15},
            {"key": "cash_debt", "label": "现金/负债", "direction": "higher", "good": 0.60, "risk": 0.20, "weight": 0.30},
            {"key": "cash_profit", "label": "经营现金流/净利润", "direction": "higher", "good": 1.0, "risk": 0.50, "weight": 0.30},
            {"key": "current_ratio", "label": "流动比率", "direction": "higher", "good": 1.2, "risk": 0.8, "weight": 0.05},
        ],
    },
    "software_light_asset": {
        "name": "软件轻资产类",
        "items": [
            {"key": "debt_ratio", "label": "资产负债率", "direction": "lower", "good": 35, "risk": 60, "weight": 0.20},
            {"key": "debt_trend", "label": "年报负债率变化", "direction": "debt_change", "good": 4, "risk": 10, "weight": 0.10},
            {"key": "cash_debt", "label": "现金/负债", "direction": "higher", "good": 0.70, "risk": 0.20, "weight": 0.35},
            {"key": "cash_profit", "label": "经营现金流/净利润", "direction": "higher", "good": 0.8, "risk": 0.0, "weight": 0.30},
            {"key": "current_ratio", "label": "流动比率", "direction": "higher", "good": 1.2, "risk": 0.7, "weight": 0.05},
        ],
    },
    "manufacturing_growth": {
        "name": "制造成长类",
        "items": [
            {"key": "debt_ratio", "label": "资产负债率", "direction": "lower", "good": 50, "risk": 75, "weight": 0.30},
            {"key": "debt_trend", "label": "年报负债率变化", "direction": "debt_change", "good": 5, "risk": 15, "weight": 0.20},
            {"key": "cash_debt", "label": "现金/负债", "direction": "higher", "good": 0.25, "risk": 0.08, "weight": 0.20},
            {"key": "cash_profit", "label": "经营现金流/净利润", "direction": "higher", "good": 0.8, "risk": 0.20, "weight": 0.25},
            {"key": "current_ratio", "label": "流动比率", "direction": "higher", "good": 1.0, "risk": 0.6, "weight": 0.05},
        ],
    },
    "healthcare": {
        "name": "医药医疗类",
        "items": [
            {"key": "debt_ratio", "label": "资产负债率", "direction": "lower", "good": 40, "risk": 65, "weight": 0.25},
            {"key": "debt_trend", "label": "年报负债率变化", "direction": "debt_change", "good": 5, "risk": 12, "weight": 0.15},
            {"key": "cash_debt", "label": "现金/负债", "direction": "higher", "good": 0.45, "risk": 0.12, "weight": 0.25},
            {"key": "cash_profit", "label": "经营现金流/净利润", "direction": "higher", "good": 0.8, "risk": 0.10, "weight": 0.30},
            {"key": "current_ratio", "label": "流动比率", "direction": "higher", "good": 1.1, "risk": 0.7, "weight": 0.05},
        ],
    },
    "cyclical": {
        "name": "周期资源类",
        "items": [
            {"key": "debt_ratio", "label": "资产负债率", "direction": "lower", "good": 45, "risk": 70, "weight": 0.35},
            {"key": "debt_trend", "label": "年报负债率变化", "direction": "debt_change", "good": 5, "risk": 15, "weight": 0.25},
            {"key": "cash_debt", "label": "现金/负债", "direction": "higher", "good": 0.25, "risk": 0.08, "weight": 0.20},
            {"key": "cash_profit", "label": "经营现金流/净利润", "direction": "higher", "good": 0.6, "risk": 0.0, "weight": 0.15},
            {"key": "current_ratio", "label": "流动比率", "direction": "higher", "good": 1.0, "risk": 0.6, "weight": 0.05},
        ],
    },
    "utility_dividend": {
        "name": "公用事业/稳定分红类",
        "items": [
            {"key": "debt_ratio", "label": "资产负债率", "direction": "lower", "good": 60, "risk": 80, "weight": 0.20},
            {"key": "debt_trend", "label": "年报负债率变化", "direction": "debt_change", "good": 5, "risk": 12, "weight": 0.20},
            {"key": "cash_profit", "label": "经营现金流/净利润", "direction": "higher", "good": 1.0, "risk": 0.40, "weight": 0.35},
            {"key": "cash_debt", "label": "现金/负债", "direction": "higher", "good": 0.08, "risk": 0.01, "weight": 0.15},
            {"key": "current_ratio", "label": "流动比率", "direction": "higher", "good": 0.5, "risk": 0.2, "weight": 0.10},
        ],
    },
    "construction_infrastructure": {
        "name": "地产基建类",
        "items": [
            {"key": "debt_ratio", "label": "资产负债率", "direction": "lower", "good": 65, "risk": 85, "weight": 0.35},
            {"key": "debt_trend", "label": "年报负债率变化", "direction": "debt_change", "good": 5, "risk": 12, "weight": 0.20},
            {"key": "cash_debt", "label": "现金/负债", "direction": "higher", "good": 0.12, "risk": 0.03, "weight": 0.25},
            {"key": "current_ratio", "label": "流动比率", "direction": "higher", "good": 1.0, "risk": 0.6, "weight": 0.15},
            {"key": "cash_profit", "label": "经营现金流/净利润", "direction": "higher", "good": 0.5, "risk": -0.5, "weight": 0.05},
        ],
    },
}


def resilience_profile_for(company_type_id: str) -> dict[str, Any]:
    return RESILIENCE_PROFILES.get(company_type_id) or RESILIENCE_PROFILES["general"]


def grade_debt_ratio_change(value: float | None, good_threshold: float, risk_threshold: float) -> int | None:
    if value is None:
        return None
    if value <= -good_threshold:
        return 10
    if value <= 0:
        return 9
    if value <= good_threshold:
        return 8
    if value <= (good_threshold + risk_threshold) / 2:
        return 6
    if value <= risk_threshold:
        return 4
    if value <= risk_threshold * 1.2:
        return 2
    return 1


def grade_resilience_value(value: float | None, item: dict[str, Any]) -> int | None:
    if value is None:
        return None
    direction = item["direction"]
    good = float(item["good"])
    risk = float(item["risk"])
    if direction == "lower":
        return grade_lower(value, good, risk)
    if direction == "abs_lower":
        return grade_abs_lower(value, good, risk)
    if direction == "debt_change":
        return grade_debt_ratio_change(value, good, risk)
    if direction == "higher":
        midpoint = (good + risk) / 2
        if value >= good * 1.25:
            return 10
        if value >= good:
            return 8
        if value >= midpoint:
            return 6
        if value >= risk:
            return 4
        if value >= min(risk, 0):
            return 2
        return 1
    return None


EQUITY_KEYS = [
    "归属于母公司的股东权益合计",
    "归属于母公司股东权益合计",
    "归属于母公司股东的权益",
    "归属于母公司所有者权益合计",
    "归属于母公司的所有者权益合计",
    "所有者权益合计",
    "所有者权益(或股东权益)合计",
    "股东权益合计",
    "股东权益",
]


TYPE_PROFILES = {
    "general": {
        "name": "通用企业",
        "thresholds": {},
        "weights": {},
    },
    "consumer_brand": {
        "name": "消费品牌类",
        "thresholds": {
            "debt_good": 55,
            "debt_trend_max": 5,
            "gross_margin": 45,
            "net_margin": 15,
            "roe": 15,
            "pe_max": 35,
            "pb_max": 8,
            "revenue_cagr": 0.06,
            "profit_cagr": 0.06,
        },
        "weights": {"moat_proxy": 1.3, "valuation_safety": 1.1, "growth": 0.9},
    },
    "healthcare": {
        "name": "医药医疗类",
        "thresholds": {
            "debt_good": 50,
            "debt_trend_max": 5,
            "gross_margin": 45,
            "net_margin": 10,
            "roe": 10,
            "pe_max": 45,
            "pb_max": 6,
            "revenue_cagr": 0.08,
            "profit_cagr": 0.08,
            "growth_stability": 0.67,
            "dividend_yield": 0,
        },
        "weights": {"moat_proxy": 1.2, "growth": 1.1, "valuation_safety": 0.9},
    },
    "manufacturing_growth": {
        "name": "制造成长类",
        "thresholds": {
            "gross_margin": 20,
            "debt_trend_max": 8,
            "net_margin": 6,
            "roe": 10,
            "pe_max": 45,
            "pb_max": 6,
            "revenue_yoy": 0.10,
            "profit_yoy": 0.10,
            "revenue_cagr": 0.12,
            "profit_cagr": 0.12,
            "dividend_yield": 0,
        },
        "weights": {"growth": 1.35, "moat_proxy": 1.15, "valuation_safety": 0.85},
    },
    "software_light_asset": {
        "name": "软件轻资产类",
        "thresholds": {
            "debt_good": 50,
            "debt_trend_max": 5,
            "gross_margin": 45,
            "net_margin": 8,
            "roe": 10,
            "pe_max": 50,
            "pb_max": 8,
            "revenue_yoy": 0.12,
            "profit_yoy": 0.10,
            "revenue_cagr": 0.15,
            "profit_cagr": 0.12,
            "dividend_yield": 0,
        },
        "weights": {"growth": 1.4, "moat_proxy": 1.2, "valuation_safety": 0.8},
    },
    "cyclical": {
        "name": "周期资源类",
        "thresholds": {
            "gross_margin": 15,
            "debt_trend_max": 10,
            "net_margin": 5,
            "roe": 10,
            "pe_max": 15,
            "pb_max": 2.5,
            "dividend_yield": 3,
            "revenue_cagr": 0.03,
            "profit_cagr": 0.03,
            "growth_stability": 0.5,
        },
        "weights": {"valuation_safety": 1.35, "growth": 0.75},
    },
    "construction_infrastructure": {
        "name": "地产基建类",
        "thresholds": {
            "debt_good": 75,
            "debt_risk": 85,
            "debt_trend_max": 8,
            "current_ratio": 0.9,
            "cash_debt": 0.05,
            "gross_margin": 10,
            "net_margin": 3,
            "roe": 7,
            "pe_max": 18,
            "pb_max": 2,
            "dividend_yield": 1,
            "revenue_cagr": 0.03,
            "profit_cagr": 0.03,
            "growth_stability": 0.5,
        },
        "weights": {"financial_resilience": 1.25, "valuation_safety": 1.15, "growth": 0.8},
    },
    "utility_dividend": {
        "name": "公用事业/稳定分红类",
        "thresholds": {
            "debt_good": 70,
            "debt_risk": 80,
            "debt_trend_max": 8,
            "current_ratio": 0.2,
            "cash_debt": 0.01,
            "gross_margin": 20,
            "net_margin": 6,
            "roe": 8,
            "pe_max": 22,
            "pb_max": 2.5,
            "dividend_yield": 3,
            "revenue_yoy": 0.02,
            "profit_yoy": 0.02,
            "revenue_cagr": 0.03,
            "profit_cagr": 0.03,
            "growth_stability": 0.5,
        },
        "weights": {"financial_resilience": 1.25, "valuation_safety": 1.25, "growth": 0.65},
    },
    "financial": {
        "name": "金融类",
        "thresholds": {
            "pe_max": 12,
            "pb_max": 1.2,
            "dividend_yield": 3,
        },
        "weights": {"financial_resilience": 1.25, "valuation_safety": 1.25, "growth": 0.8},
    },
}


TYPE_KEYWORDS = [
    ("financial", ["银行", "保险", "证券", "券商", "多元金融", "金融"]),
    ("utility_dividend", ["电力", "水电", "水力发电", "发电", "核电", "水务", "燃气", "高速", "公路", "铁路", "机场", "公用事业", "电讯", "电信", "通信运营", "无线电信"]),
    ("cyclical", ["煤炭", "有色", "钢铁", "化工", "石油", "航运", "港口", "稀土", "金属", "采掘", "水泥", "建材", "建筑材料", "农业", "养殖", "畜牧", "猪肉", "生猪", "饲料"]),
    ("construction_infrastructure", ["房地产", "地产", "房屋开发", "住宅开发", "园区开发", "物业", "基础建设", "工程建设", "建筑", "基建", "装饰", "PPP", "水利建设"]),
    ("healthcare", ["医药", "医疗", "CXO", "创新药", "生物制品", "医疗器械", "化学制药"]),
    ("software_light_asset", ["软件", "互联网", "游戏", "信息技术", "IT服务", "计算机应用", "软件开发", "软件服务", "电子商务", "互动媒体", "数字平台", "网络平台", "云服务", "云设施", "技术基础设施", "数字媒体"]),
    ("manufacturing_growth", ["半导体", "新能源", "电池", "光伏", "机器人", "高端制造", "汽车零部件", "汽车", "乘用车", "整车", "军工", "机械", "电子", "计算机设备", "安防设备", "通信设备", "消费电子", "智能硬件", "电网设备", "电力设备", "输变电设备", "智能电网", "特高压", "家电零部件", "汽车热管理", "机器人执行器", "空气能热泵"]),
    ("consumer_brand", ["白酒", "食品", "饮料", "家电", "消费", "旅游", "酒店", "免税", "调味", "零售"]),
]

CONCEPT_FINANCIAL_KEYWORDS = ["证券Ⅱ", "证券Ⅲ", "非银金融", "券商概念", "银行Ⅱ", "银行Ⅲ", "保险Ⅱ", "保险Ⅲ", "多元金融"]

CONCEPT_FALLBACK_KEYWORDS = [
    ("financial", CONCEPT_FINANCIAL_KEYWORDS),
    ("utility_dividend", ["电力", "水力发电", "核能核电", "水务", "燃气", "高速公路", "公用事业"]),
    ("construction_infrastructure", ["房地产开发", "住宅开发", "房地产", "物业管理", "基础建设", "工程建设"]),
    ("cyclical", ["煤炭", "有色金属", "钢铁", "化工", "石油石化", "炼油化工", "航运", "港口", "稀土", "水泥", "建筑材料", "建材", "农业", "养殖业", "畜牧", "猪肉概念", "生猪", "饲料"]),
    ("healthcare", ["医药", "医疗", "创新药", "生物制品", "医疗器械", "化学制药"]),
    ("manufacturing_growth", ["半导体", "新能源", "新能源车", "锂电池", "电池", "光伏", "机器人", "高端制造", "汽车", "乘用车", "军工", "机械", "电子", "通信设备", "计算机设备", "安防设备", "电网设备", "电力设备", "输变电设备", "智能电网", "特高压", "家电零部件", "汽车热管理", "机器人执行器", "空气能热泵"]),
    ("consumer_brand", ["白酒", "食品饮料", "饮料", "家用电器", "白色家电", "旅游", "酒店", "免税", "调味", "零售"]),
    ("software_light_asset", ["软件开发", "软件服务", "互联网服务", "游戏", "IT服务", "计算机应用", "信息技术服务"]),
]

BROAD_CONCEPT_ONLY_KEYWORDS = ["云计算", "人工智能", "信创", "虚拟现实", "大数据", "物联网"]

TYPE_KEYWORD_EXCLUSIONS = {
    "utility_dividend": ["电力设备", "光伏设备", "电池", "锂电池", "新能源车"],
    "construction_infrastructure": ["水泥", "建筑材料", "建材"],
    "consumer_brand": ["家电零部件", "汽车热管理", "机器人执行器"],
}


def merge_profile(profile_id: str, rationale: str) -> dict[str, Any]:
    profile = TYPE_PROFILES.get(profile_id, TYPE_PROFILES["general"])
    thresholds = {**BASE_THRESHOLDS, **profile.get("thresholds", {})}
    weights = {**BASE_WEIGHTS, **profile.get("weights", {})}
    return {
        "id": profile_id,
        "name": profile["name"],
        "rationale": rationale,
        "thresholds": thresholds,
        "weights": weights,
    }


def classify_company(company: dict[str, Any], concepts: dict[str, Any]) -> dict[str, Any]:
    industry = str(company.get("industry") or "")
    business_text = " ".join(
        str(company.get(key) or "") for key in ("main_business", "company_profile")
    )
    tags = concepts.get("tags") or []
    primary_tags = [str(tag) for tag in tags[:3]]
    primary_text = " ".join([industry] + primary_tags + [business_text])
    tag_text = " ".join(str(tag) for tag in tags)
    for profile_id, keywords in TYPE_KEYWORDS:
        exclusions = TYPE_KEYWORD_EXCLUSIONS.get(profile_id, [])
        match_text = " ".join([industry] + primary_tags) if profile_id == "financial" else primary_text
        if any(exclusion in match_text for exclusion in exclusions):
            continue
        matched = [keyword for keyword in keywords if keyword and keyword in match_text]
        if matched:
            if any(keyword in industry for keyword in matched):
                source = "行业"
            elif any(keyword in " ".join(primary_tags) for keyword in matched):
                source = "核心标签"
            else:
                source = "主营业务"
            return merge_profile(profile_id, f"{source}命中主业关键词：{', '.join(matched[:3])}")
    for profile_id, keywords in CONCEPT_FALLBACK_KEYWORDS:
        if profile_id == "financial":
            matched = [keyword for keyword in CONCEPT_FINANCIAL_KEYWORDS if keyword in tag_text]
            if matched:
                return merge_profile(profile_id, f"概念命中金融主业关键词：{', '.join(matched[:3])}")
            continue
        exclusions = TYPE_KEYWORD_EXCLUSIONS.get(profile_id, [])
        if any(exclusion in tag_text for exclusion in exclusions):
            continue
        matched = [keyword for keyword in keywords if keyword in tag_text]
        if matched:
            return merge_profile(profile_id, f"辅助概念命中主业关键词：{', '.join(matched[:3])}")
    broad_matched = [keyword for keyword in BROAD_CONCEPT_ONLY_KEYWORDS if keyword in tag_text]
    if broad_matched:
        return merge_profile(
            "general",
            f"仅命中泛概念：{', '.join(broad_matched[:3])}，不单独决定公司类型，使用通用企业规则",
        )
    return merge_profile("general", "未命中特定行业关键词，使用通用企业规则")


def metric(value: Any, unit: str = "", digits: int = 2, source: str = "") -> dict[str, Any]:
    return {"value": safe_round(to_float(value), digits), "unit": unit, "source": source}


def currency_amount_unit(currency: Any, scale: str = "亿") -> str:
    text = str(currency or "").upper()
    if "HKD" in text or "港元" in text:
        return f"{scale}港元"
    if "USD" in text or "美元" in text:
        return f"{scale}美元"
    return f"{scale}元"


def text_metric(value: Any, unit: str = "", source: str = "") -> dict[str, Any]:
    return {"value": value, "unit": unit, "source": source}


def pe_history_summary(history: list[dict[str, Any]], current_pe: Any) -> dict[str, Any]:
    values = [to_float(row.get("pe_ttm")) for row in history]
    valid_values = [value for value in values if value is not None and value > 0]
    current = to_float(current_pe)
    percentile = None
    if current is not None and current > 0 and len(valid_values) >= 120:
        percentile = sum(1 for value in valid_values if value <= current) / len(valid_values) * 100
    latest_date = history[0].get("date") if history else None
    earliest_date = history[-1].get("date") if history else None
    label = f"{earliest_date}至{latest_date}，{len(valid_values)}日" if earliest_date and latest_date else ""
    return {
        "current_pe": safe_round(current, 2),
        "percentile": safe_round(percentile, 1),
        "sample_count": len(history),
        "valid_count": len(valid_values),
        "start_date": earliest_date,
        "end_date": latest_date,
        "label": label,
    }


QUALITATIVE_RULES = {
    "positive": [
        ("回购", "资本回报"),
        ("增持", "股东信心"),
        ("分红", "股东回报"),
        ("利润分配", "股东回报"),
        ("中标", "经营进展"),
        ("订单", "经营进展"),
        ("提质增效", "治理改善"),
    ],
    "risk": [
        ("减持", "股东减持"),
        ("质押", "股权质押"),
        ("处罚", "监管处罚"),
        ("立案", "监管/法律"),
        ("诉讼", "诉讼纠纷"),
        ("仲裁", "诉讼纠纷"),
        ("担保", "担保风险"),
        ("亏损", "业绩压力"),
        ("退市", "退市风险"),
        ("问询", "交易所问询"),
        ("风险提示", "风险提示"),
    ],
    "watch": [
        ("定增", "资本动作"),
        ("向特定对象发行", "资本动作"),
        ("收购", "并购重组"),
        ("重组", "并购重组"),
        ("关联交易", "关联交易"),
        ("业绩预告", "业绩预告"),
        ("解除限售", "限售解禁"),
    ],
}


def qualitative_item(
    sentiment: str,
    category: str,
    title: str,
    date_text: str = "",
    source: str = "",
    url: str = "",
) -> dict[str, Any]:
    return {
        "sentiment": sentiment,
        "category": category,
        "title": title,
        "date": date_text,
        "source": source,
        "url": url,
    }


def classify_qualitative_title(title: str) -> tuple[str, str] | None:
    for sentiment, rules in QUALITATIVE_RULES.items():
        for keyword, category in rules:
            if keyword in title:
                return sentiment, category
    return None


def build_qualitative_evidence(extended: dict[str, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for item in extended.get("announcements") or []:
        title = str(item.get("title") or "")
        matched = classify_qualitative_title(title)
        if matched:
            sentiment, category = matched
            items.append(
                qualitative_item(
                    sentiment,
                    category,
                    title,
                    str(item.get("date") or ""),
                    "公告",
                    str(item.get("url") or ""),
                )
            )

    for item in extended.get("reports") or []:
        title = str(item.get("title") or "")
        matched = classify_qualitative_title(title)
        if matched:
            sentiment, category = matched
            items.append(
                qualitative_item(
                    sentiment,
                    category,
                    title,
                    str(item.get("publish_date") or ""),
                    item.get("org") or "研报",
                    "",
                )
            )

    for item in (extended.get("lockup") or {}).get("upcoming") or []:
        ratio_value = to_float(item.get("ratio"))
        if ratio_value is not None and ratio_value >= 1:
            items.append(
                qualitative_item(
                    "risk",
                    "限售解禁",
                    f"未来解禁比例 {safe_round(ratio_value)}%",
                    str(item.get("date") or ""),
                    "解禁",
                    "",
                )
            )

    latest_holder = (extended.get("holders") or [{}])[0] if extended.get("holders") else {}
    holder_change = to_float(latest_holder.get("change_ratio"))
    if holder_change is not None:
        if holder_change >= 10:
            items.append(
                qualitative_item(
                    "risk",
                    "筹码分散",
                    f"股东户数环比增加 {safe_round(holder_change)}%",
                    str(latest_holder.get("date") or ""),
                    "股东户数",
                    "",
                )
            )
        elif holder_change <= -10:
            items.append(
                qualitative_item(
                    "positive",
                    "筹码集中",
                    f"股东户数环比下降 {safe_round(abs(holder_change))}%",
                    str(latest_holder.get("date") or ""),
                    "股东户数",
                    "",
                )
            )

    latest_dividend = (extended.get("dividends") or [{}])[0] if extended.get("dividends") else {}
    if to_float(latest_dividend.get("bonus_rmb")):
        items.append(
            qualitative_item(
                "positive",
                "股东回报",
                f"最近分红 {safe_round(to_float(latest_dividend.get('bonus_rmb')))} 元/10股",
                str(latest_dividend.get("date") or ""),
                "分红",
                "",
            )
        )

    sentiment_order = {"risk": 0, "watch": 1, "positive": 2}
    items = sorted(items, key=lambda item: (sentiment_order.get(item["sentiment"], 9), item.get("date") or ""), reverse=False)
    positive_count = sum(1 for item in items if item["sentiment"] == "positive")
    risk_count = sum(1 for item in items if item["sentiment"] == "risk")
    watch_count = sum(1 for item in items if item["sentiment"] == "watch")
    concepts = (extended.get("concepts") or {}).get("tags") or []
    summary = [
        f"已整理 {len(items)} 条公告/研报/事件线索，其中风险 {risk_count} 条、观察 {watch_count} 条、正向 {positive_count} 条。",
        "这一步只做证据归类，不直接替代 AI 对护城河、管理层和行业格局的主观判断。",
    ]
    if concepts:
        summary.append(f"概念与行业标签用于辅助识别业务背景：{', '.join(str(tag) for tag in concepts[:6])}。")
    return {
        "items": items[:12],
        "positive_count": positive_count,
        "risk_count": risk_count,
        "watch_count": watch_count,
        "total_count": len(items),
        "summary": summary,
    }


def qualitative_metrics(evidence: dict[str, Any]) -> dict[str, Any]:
    return {
        "证据线索": metric(evidence.get("total_count"), "条", digits=0),
        "风险线索": metric(evidence.get("risk_count"), "条", digits=0),
        "观察线索": metric(evidence.get("watch_count"), "条", digits=0),
        "正向线索": metric(evidence.get("positive_count"), "条", digits=0),
    }


def build_event_materials(research: dict[str, Any]) -> dict[str, Any]:
    external = research.get("external") or {}
    qualitative = research.get("qualitative_evidence") or {}
    company_name = str((research.get("quote") or {}).get("name") or "")
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    def add_item(sentiment: str, category: str, title: str, date_text: str = "", source: str = "", url: str = "", detail: str = "") -> None:
        key = (sentiment, category, title[:120])
        if key in seen or not title:
            return
        seen.add(key)
        items.append(
            {
                "sentiment": sentiment,
                "category": category,
                "title": title,
                "date": date_text,
                "source": source,
                "url": url,
                "detail": detail,
            }
        )

    for item in qualitative.get("items") or []:
        add_item(
            str(item.get("sentiment") or "watch"),
            str(item.get("category") or "事件线索"),
            str(item.get("title") or ""),
            str(item.get("date") or ""),
            str(item.get("source") or ""),
            str(item.get("url") or ""),
        )

    ordinary_announcement_count = 0
    for item in external.get("announcements") or []:
        title = str(item.get("title") or "")
        matched = classify_qualitative_title(title)
        if matched:
            sentiment, category = matched
        else:
            low_value_title = any(token in title for token in ["独立董事候选人声明", "独立董事提名人声明", "会议资料", "法律意见书"])
            if low_value_title or ordinary_announcement_count >= 5:
                continue
            ordinary_announcement_count += 1
            sentiment, category = "watch", "普通公告"
        add_item(
            sentiment,
            category,
            title,
            str(item.get("date") or ""),
            f"公告/{item.get('type') or '-'}",
            str(item.get("url") or ""),
            f"公告ID {item.get('announcement_id') or '-'}",
        )

    for item in (external.get("lockup") or {}).get("upcoming") or []:
        ratio_value = to_float(item.get("ratio"))
        sentiment = "risk" if ratio_value is not None and ratio_value >= 1 else "watch"
        add_item(
            sentiment,
            "限售解禁",
            f"未来解禁 {safe_round(ratio_value) if ratio_value is not None else '-'}%",
            str(item.get("date") or ""),
            "解禁",
            "",
            str(item.get("type") or ""),
        )

    for item in (external.get("holders") or [])[:3]:
        change = to_float(item.get("change_ratio"))
        if change is None:
            continue
        sentiment = "risk" if change >= 10 else "positive" if change <= -10 else "watch"
        category = "筹码分散" if change >= 10 else "筹码集中" if change <= -10 else "股东户数"
        add_item(
            sentiment,
            category,
            f"股东户数环比 {safe_round(change)}%",
            str(item.get("date") or ""),
            "股东户数",
            "",
            f"股东户数 {item.get('holder_num') or '-'}",
        )

    for item in (external.get("dividends") or [])[:3]:
        bonus = to_float(item.get("bonus_rmb"))
        if bonus is None:
            continue
        add_item(
            "positive",
            "股东回报",
            f"分红 {safe_round(bonus)} 元/10股",
            str(item.get("date") or ""),
            "分红",
            "",
            str(item.get("plan") or ""),
        )

    for item in (external.get("block_trades") or [])[:3]:
        premium = to_float(item.get("premium_pct"))
        if premium is None:
            sentiment = "watch"
        elif premium <= -8:
            sentiment = "risk"
        elif premium >= 5:
            sentiment = "positive"
        else:
            sentiment = "watch"
        add_item(
            sentiment,
            "大宗交易",
            f"大宗交易折溢价 {safe_round(premium) if premium is not None else '-'}%",
            str(item.get("date") or ""),
            "大宗交易",
            "",
            f"买方 {item.get('buyer') or '-'}；卖方 {item.get('seller') or '-'}",
        )

    margin_rows = external.get("margin") or []
    if len(margin_rows) >= 2:
        latest = margin_rows[0]
        previous = margin_rows[1]
        latest_balance = to_float(latest.get("margin_balance"))
        previous_balance = to_float(previous.get("margin_balance"))
        if latest_balance is not None and previous_balance:
            change_pct = (latest_balance / previous_balance - 1) * 100
            sentiment = "risk" if change_pct <= -8 else "positive" if change_pct >= 8 else "watch"
            add_item(
                sentiment,
                "融资融券",
                f"融资余额环比 {safe_round(change_pct)}%",
                str(latest.get("date") or ""),
                "融资融券",
                "",
                f"融资余额 {safe_round(latest_balance / 100000000)} 亿",
            )

    for item in (external.get("news") or [])[:5]:
        title = str(item.get("title") or "")
        content = str(item.get("content") or "")
        if company_name and company_name not in title:
            continue
        matched = classify_qualitative_title(f"{title} {content}")
        if matched:
            sentiment, category = matched
        else:
            sentiment, category = "watch", "新闻线索"
        add_item(
            sentiment,
            category,
            title,
            str(item.get("date") or ""),
            str(item.get("source") or "新闻"),
            str(item.get("url") or ""),
            content[:160],
        )

    sentiment_order = {"risk": 0, "watch": 1, "positive": 2}
    items = sorted(items, key=lambda item: (sentiment_order.get(item.get("sentiment"), 9), item.get("date") or ""), reverse=False)
    counts = {
        "risk": sum(1 for item in items if item.get("sentiment") == "risk"),
        "watch": sum(1 for item in items if item.get("sentiment") == "watch"),
        "positive": sum(1 for item in items if item.get("sentiment") == "positive"),
    }
    return {
        "items": items[:30],
        "counts": counts,
        "total": len(items),
        "summary": f"公告/事件材料 {len(items)} 条：风险 {counts['risk']}，观察 {counts['watch']}，正向 {counts['positive']}。",
    }


def build_event_research_bundle(code: str, research: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_code(code)
    external = dict(research.get("external") or {})
    if not external.get("announcements"):
        result = cached_call(normalized, "announcements", lambda: cninfo_announcements(normalized, 20))
        if result.get("ok"):
            external["announcements"] = result.get("data") or []
    if not external.get("dividends"):
        result = cached_call(normalized, "dividends", lambda: dividend_history(normalized, 8))
        if result.get("ok"):
            external["dividends"] = result.get("data") or []
    if not external.get("buybacks"):
        result = cached_call(normalized, "buybacks", lambda: buyback_history(normalized, 12))
        if result.get("ok"):
            external["buybacks"] = result.get("data") or []
    if not external.get("holders"):
        result = cached_call(normalized, "holders", lambda: holder_num_change(normalized, 8))
        if result.get("ok"):
            external["holders"] = result.get("data") or []
    if not external.get("lockup"):
        result = cached_call(normalized, "lockup", lambda: lockup_expiry(normalized, 120))
        if result.get("ok"):
            external["lockup"] = result.get("data") or {"history": [], "upcoming": []}
    if not external.get("news"):
        result = cached_call(normalized, "news", lambda: eastmoney_stock_news(normalized, 12))
        if result.get("ok"):
            external["news"] = result.get("data") or []
    if not external.get("margin"):
        result = cached_call(normalized, "margin", lambda: margin_trading(normalized, 20))
        if result.get("ok"):
            external["margin"] = result.get("data") or []
    if not external.get("block_trades"):
        result = cached_call(normalized, "block_trades", lambda: block_trades(normalized, 20))
        if result.get("ok"):
            external["block_trades"] = result.get("data") or []
    qualitative = build_qualitative_evidence(external)
    return {"quote": research.get("quote") or {}, "external": external, "qualitative_evidence": qualitative}


def annual_period_label(records: list[dict[str, Any]], max_years: int = 4) -> str:
    rows = annual_records(records)[:max_years]
    years = [str(row.get("report_date", ""))[:4] for row in rows if row.get("report_date")]
    if not years:
        return "年报"
    return f"{years[-1]}-{years[0]}年报" if len(years) > 1 else f"{years[0]}年报"


def annual_span_label(records: list[dict[str, Any]], years: int) -> str:
    rows = annual_records(records)
    if not rows:
        return "年报"
    end = min(len(rows) - 1, years)
    latest = str(rows[0].get("report_date", ""))[:4]
    base = str(rows[end].get("report_date", ""))[:4]
    if latest and base and latest != base:
        return f"{base}-{latest}年报"
    return f"{latest or base or '年报'}"


def latest_annual_label(records: list[dict[str, Any]]) -> str:
    row = latest_annual_record(records)
    return str(row.get("report_date", "年报")) if row else "年报"


def ratio(numerator: float | None, denominator: float | None, multiplier: float = 1.0) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator * multiplier


def first_existing_in_record(record: dict[str, Any], keys: list[str]) -> float | None:
    for key in keys:
        value = record.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def first_matching_in_record(
    record: dict[str, Any],
    include_terms: list[str],
    exclude_terms: list[str] | None = None,
) -> float | None:
    exclude_terms = exclude_terms or ["_yoy", "同比"]
    for key, value in record.items():
        if not isinstance(value, (int, float)):
            continue
        if all(term in key for term in include_terms) and not any(term in key for term in exclude_terms):
            return float(value)
    return None


def annual_net_profit(record: dict[str, Any], preferred_key: str = "") -> float | None:
    value = first_existing_in_record(record, [preferred_key, "归属于母公司所有者的净利润", "归属于母公司的净利润", "净利润"])
    if value is not None:
        return value
    value = first_matching_in_record(record, ["归属", "母", "净利润"])
    return value if value is not None else first_matching_in_record(record, ["净利润"])


def annual_operating_cash_flow(record: dict[str, Any]) -> float | None:
    value = first_existing_in_record(record, ["经营活动产生的现金流量净额"])
    return value if value is not None else first_matching_in_record(record, ["经营活动", "现金流量净额"])


CAPITAL_ALLOCATION_PROFILES = {
    "software_light_asset": {
        "name": "轻资产资本配置",
        "capital_weights": {"retained": 0.45, "free_cash": 0.20, "goodwill": 0.35},
    },
    "manufacturing_growth": {
        "name": "制造扩张资本配置",
        "capital_weights": {"retained": 0.30, "free_cash": 0.45, "goodwill": 0.25},
    },
    "cyclical": {
        "name": "周期纪律资本配置",
        "capital_weights": {"retained": 0.25, "free_cash": 0.55, "goodwill": 0.20},
    },
    "construction_infrastructure": {
        "name": "重资产资本配置",
        "capital_weights": {"retained": 0.25, "free_cash": 0.55, "goodwill": 0.20},
    },
    "utility_dividend": {
        "name": "公用分红资本配置",
        "capital_weights": {"retained": 0.20, "free_cash": 0.55, "goodwill": 0.25},
    },
    "financial": {
        "name": "金融资本与股东回报",
        "capital_weights": {"retained": 0.60, "free_cash": 0.0, "goodwill": 0.40},
    },
    "default": {
        "name": "均衡资本配置",
        "capital_weights": {"retained": 0.35, "free_cash": 0.35, "goodwill": 0.30},
    },
}


def governance_capital_card(
    income_statement: list[dict[str, Any]],
    balance_sheet: list[dict[str, Any]],
    cash_flow: list[dict[str, Any]],
    extended: dict[str, Any],
    company_type_id: str,
) -> dict[str, Any]:
    annual_income = annual_records(income_statement)[:5]
    annual_balance = annual_records(balance_sheet)[:5]
    annual_cash = annual_records(cash_flow)[:5]
    profile = CAPITAL_ALLOCATION_PROFILES.get(company_type_id, CAPITAL_ALLOCATION_PROFILES["default"])

    profit_values = [
        first_existing_in_record(row, ["归属于母公司所有者的净利润", "归属于母公司的净利润", "净利润"])
        for row in annual_income
    ]
    retained_values = [first_existing_in_record(row, ["未分配利润"]) for row in annual_balance]
    share_values = [first_existing_in_record(row, ["实收资本(或股本)", "股本"]) for row in annual_balance]
    latest_balance = annual_balance[0] if annual_balance else {}
    latest_equity = first_existing_in_record(
        latest_balance,
        ["归属于母公司股东权益合计", "归属于母公司所有者权益合计", "所有者权益(或股东权益)合计", "所有者权益合计"],
    )
    latest_goodwill = first_existing_in_record(latest_balance, ["商誉"])
    capex_values = [
        first_existing_in_record(
            row,
            [
                "购建固定资产、无形资产和其他长期资产所支付的现金",
                "购建固定资产、无形资产和其他长期资产支付的现金",
            ],
        )
        for row in annual_cash
    ]
    ocf_values = [annual_operating_cash_flow(row) for row in annual_cash]
    valid_capex = [abs(value) for value in capex_values if value is not None]
    valid_ocf = [value for value in ocf_values if value is not None]
    cumulative_capex = sum(valid_capex) if valid_capex else None
    cumulative_ocf = sum(valid_ocf) if valid_ocf else None
    free_cash_retention = (
        (cumulative_ocf - cumulative_capex) / cumulative_ocf
        if cumulative_ocf is not None and cumulative_ocf > 0 and cumulative_capex is not None
        else None
    )

    latest_profit = next((value for value in profit_values if value is not None), None)
    oldest_profit = next((value for value in reversed(profit_values) if value is not None), None)
    latest_retained = next((value for value in retained_values if value is not None), None)
    oldest_retained = next((value for value in reversed(retained_values) if value is not None), None)
    retained_increase = (
        latest_retained - oldest_retained
        if latest_retained is not None and oldest_retained is not None
        else None
    )
    profit_increase = (
        latest_profit - oldest_profit
        if latest_profit is not None and oldest_profit is not None
        else None
    )
    retained_profit_conversion = (
        profit_increase / retained_increase
        if retained_increase is not None and retained_increase > 0 and profit_increase is not None
        else None
    )
    latest_shares = next((value for value in share_values if value is not None), None)
    oldest_shares = next((value for value in reversed(share_values) if value is not None), None)
    dilution_rate = (
        latest_shares / oldest_shares - 1
        if latest_shares is not None and oldest_shares not in (None, 0)
        else None
    )
    goodwill_equity_ratio = (
        latest_goodwill / latest_equity
        if latest_goodwill is not None and latest_equity not in (None, 0)
        else None
    )

    current_year = date.today().year
    dividend_years = {
        int(str(item.get("date") or "")[:4])
        for item in extended.get("dividends") or []
        if str(item.get("date") or "")[:4].isdigit()
        and current_year - 4 <= int(str(item.get("date") or "")[:4]) <= current_year
        and (to_float(item.get("bonus_rmb")) or 0) > 0
    }
    dividend_coverage_available = bool(extended.get("dividends"))
    dividend_year_count = len(dividend_years) if dividend_coverage_available else None

    qualitative = build_qualitative_evidence(extended)
    governance_categories = {
        "监管处罚",
        "监管/法律",
        "诉讼纠纷",
        "担保风险",
        "股权质押",
        "交易所问询",
        "关联交易",
    }
    governance_items = [
        item for item in qualitative.get("items") or [] if item.get("category") in governance_categories
    ]
    governance_risk_count = sum(1 for item in governance_items if item.get("sentiment") == "risk")
    governance_watch_count = sum(1 for item in governance_items if item.get("sentiment") == "watch")
    governance_covered = bool(extended.get("announcements"))

    retained_score = grade_retained_profit_conversion(retained_profit_conversion)
    free_cash_score = grade_free_cash_retention(free_cash_retention)
    goodwill_score = grade_lower(goodwill_equity_ratio * 100 if goodwill_equity_ratio is not None else None, 10, 35)
    capital_weights = profile["capital_weights"]
    capital_efficiency_score = weighted_grade_available(
        [
            (retained_score, capital_weights["retained"]),
            (free_cash_score, capital_weights["free_cash"]),
            (goodwill_score, capital_weights["goodwill"]),
        ]
    )
    dilution_score = grade_dilution_rate(dilution_rate)
    dividend_score = grade_dividend_years(dividend_year_count)
    shareholder_score = weighted_grade_available([(dilution_score, 0.55), (dividend_score, 0.45)])
    governance_score = grade_governance_events(governance_risk_count, governance_watch_count, governance_covered)
    capital_metric_names = ["留存利润增量回报代理", "商誉/归母净资产"]
    if capital_weights["free_cash"] > 0:
        capital_metric_names.insert(0, "资本开支后自由现金保留率")
    rule_components = [
        {
            "id": "capital_efficiency",
            "name": "资本配置效率",
            "weight": 0.40,
            "score": capital_efficiency_score,
            "metric_names": capital_metric_names,
        },
        {
            "id": "shareholder_protection",
            "name": "股东利益保护",
            "weight": 0.25,
            "score": shareholder_score,
            "metric_names": ["近五年股本变化", "近五年有分红年份"],
        },
        {
            "id": "governance_compliance",
            "name": "治理规范性",
            "weight": 0.20,
            "score": governance_score,
            "metric_names": ["治理事件记录"],
        },
        {
            "id": "strategy_execution",
            "name": "战略执行能力",
            "weight": 0.15,
            "score": None,
            "metric_names": [],
        },
    ]
    rule_score = weighted_grade_available(
        [(component["score"], component["weight"]) for component in rule_components]
    )
    data_span = annual_period_label(income_statement, 5)
    governance_status = (
        f"风险线索{governance_risk_count}条、观察线索{governance_watch_count}条"
        if governance_covered
        else "公告材料不足"
    )
    return {
        "id": "governance_capital",
        "name": "治理与资本配置",
        "method": f"{profile['name']}规则评分",
        "score": rule_score,
        "confidence": confidence_from_data(sum(item["score"] is not None for item in rule_components), 4),
        "metrics": {
            "近五年资本开支/经营现金流": metric(
                cumulative_capex / cumulative_ocf * 100
                if cumulative_capex is not None and cumulative_ocf not in (None, 0)
                else None,
                "%",
                source=data_span,
            ),
            "资本开支后自由现金保留率": metric(
                free_cash_retention * 100 if free_cash_retention is not None else None,
                "%",
                source=data_span,
            ),
            "留存利润增量回报代理": metric(
                retained_profit_conversion * 100 if retained_profit_conversion is not None else None,
                "%",
                source=data_span,
            ),
            "近五年股本变化": metric(
                dilution_rate * 100 if dilution_rate is not None else None,
                "%",
                source=data_span,
            ),
            "近五年有分红年份": metric(dividend_year_count, "年", digits=0, source=f"{current_year - 4}-{current_year}"),
            "商誉/归母净资产": metric(
                goodwill_equity_ratio * 100 if goodwill_equity_ratio is not None else None,
                "%",
                source=latest_annual_label(balance_sheet),
            ),
            "治理事件记录": text_metric(governance_status, source="公告标题与事件材料"),
        },
        "governance_components": rule_components,
        "evidence": [
            f"公司使用{profile['name']}，规则只评价已发生的资本配置结果、股东利益保护和治理事实。",
            "战略一致性、并购逻辑、扩产纪律和管理层纠错能力由AI结合多年材料评价。",
            "当前股东现金回报率不在本模块重复计分；这里只评价多年分红/回购政策的连续性。",
        ]
        + grade_notes(
            [
                ("资本配置效率", capital_efficiency_score),
                ("股东利益保护", shareholder_score),
                ("治理规范性", governance_score),
            ]
        ),
        "review_required": any(component["score"] is None for component in rule_components),
    }


def financial_subtype(income_statement: list[dict[str, Any]], balance_sheet: list[dict[str, Any]]) -> str:
    latest_income = latest_annual_record(income_statement)
    latest_balance = latest_annual_record(balance_sheet)
    has_insurance = any(key in latest_income for key in ["已赚保费", "赔付支出", "保险业务收入", "其中:保险业务收入"])
    has_bank = any(key in latest_balance for key in ["客户存款(吸收存款)", "吸收存款", "发放贷款及垫款净额", "发放贷款及垫款"])
    has_broker = any(key in latest_income for key in ["手续费净收入", "代理买卖证券业务净收入", "证券承销业务净收入"])
    if sum([has_insurance, has_bank, has_broker]) > 1:
        return "综合金融"
    if has_insurance:
        return "保险"
    if has_broker:
        return "券商"
    if has_bank:
        return "银行"
    return "金融"


def build_financial_scorecards(
    quote: dict[str, Any],
    income_statement: list[dict[str, Any]],
    balance_sheet: list[dict[str, Any]],
    cash_flow: list[dict[str, Any]],
    extended: dict[str, Any],
    company_type: dict[str, Any],
) -> list[dict[str, Any]]:
    annual_income = annual_records(income_statement)
    annual_balance = annual_records(balance_sheet)
    latest_income = latest_annual_record(income_statement)
    latest_balance = latest_annual_record(balance_sheet)
    annual_label = annual_period_label(income_statement)
    long_growth_label = annual_span_label(income_statement, 10)
    recent_growth_label = annual_span_label(income_statement, 3)
    trend_growth_label = f"{recent_growth_label} vs {long_growth_label}"
    latest_annual_income_label = latest_annual_label(income_statement)
    quote_label = quote.get("as_of") or "行情缓存"
    subtype = financial_subtype(income_statement, balance_sheet)

    revenue = first_existing_in_record(latest_income, ["营业收入"])
    net_profit_key = "归属于母公司的净利润"
    if first_existing_in_record(latest_income, [net_profit_key]) is None:
        net_profit_key = "净利润"
    net_profit = annual_net_profit(latest_income, net_profit_key)
    total_assets = first_existing_in_record(latest_balance, ["资产总计"])
    total_liabilities = first_existing_in_record(latest_balance, ["负债合计"])
    total_equity = first_existing_in_record(latest_balance, EQUITY_KEYS)
    if total_equity is None and total_assets is not None and total_liabilities is not None:
        total_equity = total_assets - total_liabilities
    deposits = first_existing_in_record(latest_balance, ["客户存款(吸收存款)", "吸收存款"])
    loans = first_existing_in_record(latest_balance, ["发放贷款及垫款净额", "发放贷款及垫款"])
    loan_reserve = first_existing_in_record(latest_balance, ["减:贷款损失准备", "贷款损失准备"])
    premium = first_existing_in_record(latest_income, ["已赚保费", "其中:保险业务收入", "保险业务收入"])
    claims = first_existing_in_record(latest_income, ["赔付支出"])
    fee_income = first_existing_in_record(latest_income, ["手续费及佣金净收入", "手续费净收入"])
    net_interest_income = first_existing_in_record(latest_income, ["净利息收入", "银行业务利息净收入", "利息净收入"])
    investment_income = first_existing_in_record(latest_income, ["投资收益"])
    fair_value_gain = first_existing_in_record(latest_income, ["公允价值变动收益", "公允价值变动收益/(损失)"])
    credit_loss = first_existing_in_record(latest_income, ["信用减值损失"])
    operating_cash_flow = annual_operating_cash_flow(latest_annual_record(cash_flow))

    roe_latest = ratio(net_profit, total_equity, 100)
    leverage = ratio(total_assets, total_equity)
    loan_deposit_ratio = ratio(loans, deposits, 100)
    reserve_loan_ratio = ratio(abs(loan_reserve) if loan_reserve is not None else None, loans, 100)
    claims_premium_ratio = ratio(claims, premium, 100)
    fee_revenue_ratio = ratio(fee_income, revenue, 100)
    interest_revenue_ratio = ratio(net_interest_income, revenue, 100)
    investment_revenue_ratio = ratio((investment_income or 0) + (fair_value_gain or 0), revenue, 100) if revenue else None
    credit_loss_revenue_ratio = ratio(abs(credit_loss) if credit_loss is not None else None, revenue, 100)
    ocf_profit_ratio = ratio(operating_cash_flow, net_profit)

    revenue_cagr = cagr(income_statement, "营业收入")
    profit_cagr = cagr(income_statement, net_profit_key)
    revenue_long_cagr = cagr_span(income_statement, "营业收入", max_years=10)
    profit_long_cagr = cagr_span(income_statement, net_profit_key, max_years=10)
    revenue_yoy_values = annual_values(income_statement, "营业收入_yoy", 5)
    profit_yoy_values = annual_values(income_statement, f"{net_profit_key}_yoy", 5)
    latest_annual_profit_yoy = profit_yoy_values[0] if profit_yoy_values else None
    revenue_growth_stability = positive_ratio(revenue_yoy_values[:4])
    profit_growth_stability = positive_ratio(profit_yoy_values[:4])
    revenue_trend_ok = growth_trend_ok(revenue_cagr, revenue_long_cagr, revenue_yoy_values)
    profit_trend_ok = growth_trend_ok(profit_cagr, profit_long_cagr, profit_yoy_values)

    latest_announcement = (extended.get("announcements") or [{}])[0] if extended.get("announcements") else {}
    latest_report = (extended.get("reports") or [{}])[0] if extended.get("reports") else {}
    qualitative = build_qualitative_evidence(extended)
    pe_history = pe_history_summary(extended.get("pe_history") or [], quote.get("pe_ttm"))
    pe_history_percentile = pe_history.get("percentile")
    dividend_yield = dividend_yield_from_history(extended.get("dividends") or [], quote)
    shareholder_return = shareholder_cash_return_summary(
        dividend_yield,
        extended.get("buybacks") or [],
        quote,
    )
    shareholder_cash_return_yield = shareholder_return.get("total_yield")
    buyback_yield = shareholder_return.get("buyback_yield")
    effective_buyback_amount = shareholder_return.get("effective_buyback_amount")

    resilience_available = sum(v is not None for v in [leverage, loan_deposit_ratio, reserve_loan_ratio, claims_premium_ratio])
    growth_available = sum(
        v is not None
        for v in [
            revenue_long_cagr,
            profit_long_cagr,
            revenue_cagr,
            profit_cagr,
            revenue_trend_ok,
            profit_trend_ok,
            revenue_growth_stability,
            profit_growth_stability,
        ]
    )
    quality_available = sum(v is not None for v in [roe_latest, fee_revenue_ratio, interest_revenue_ratio, investment_revenue_ratio])
    valuation_available = sum(v is not None for v in [quote.get("pe_ttm"), quote.get("pb"), roe_latest, shareholder_cash_return_yield])
    risk_available = sum(v is not None for v in [credit_loss_revenue_ratio, leverage, quote.get("pe_ttm")])

    if subtype == "银行":
        resilience_checks = [
            ("贷存比不高于 90%", None if loan_deposit_ratio is None else loan_deposit_ratio < 90),
            ("贷款拨备/贷款不低于 2%", None if reserve_loan_ratio is None else reserve_loan_ratio > 2),
            ("资产/权益不高于 16 倍", None if leverage is None else leverage < 16),
            ("净利息收入占比不低于 50%", None if interest_revenue_ratio is None else interest_revenue_ratio > 50),
        ]
        resilience_metrics = {
            "贷存比": metric(loan_deposit_ratio, "%", source=latest_annual_income_label),
            "贷款拨备/贷款": metric(reserve_loan_ratio, "%", source=latest_annual_income_label),
            "资产/权益": metric(leverage, "倍", source=latest_annual_income_label),
            "净利息收入占比": metric(interest_revenue_ratio, "%", source=latest_annual_income_label),
        }
        resilience_grade_items = [
            ("贷存比", grade_lower(loan_deposit_ratio, 80, 95), 1.2),
            ("贷款拨备/贷款", grade_higher(reserve_loan_ratio, 2), 1.4),
            ("资产/权益", grade_lower(leverage, 12, 18), 1.2),
            ("净利息收入占比", grade_higher(interest_revenue_ratio, 50), 1.0),
        ]
    elif subtype == "保险":
        resilience_checks = [
            ("赔付/保费不高于 75%", None if claims_premium_ratio is None else claims_premium_ratio < 75),
            ("资产/权益不高于 14 倍", None if leverage is None else leverage < 14),
            ("投资收益占比不低于 10%", None if investment_revenue_ratio is None else investment_revenue_ratio > 10),
            ("已赚保费为正", None if premium is None else premium > 0),
        ]
        resilience_metrics = {
            "赔付/保费": metric(claims_premium_ratio, "%", source=latest_annual_income_label),
            "资产/权益": metric(leverage, "倍", source=latest_annual_income_label),
            "投资收益占比": metric(investment_revenue_ratio, "%", source=latest_annual_income_label),
            "已赚保费": metric(premium / 100000000 if premium else None, "亿", source=latest_annual_income_label),
        }
        resilience_grade_items = [
            ("赔付/保费", grade_lower(claims_premium_ratio, 65, 80), 1.3),
            ("资产/权益", grade_lower(leverage, 10, 16), 1.1),
            ("投资收益占比", grade_higher(investment_revenue_ratio, 10), 0.8),
            ("已赚保费", grade_positive_flag(premium), 0.8),
        ]
    elif subtype == "券商":
        resilience_checks = [
            ("资产/权益不高于 6 倍", None if leverage is None else leverage < 6),
            ("手续费收入占比不低于 25%", None if fee_revenue_ratio is None else fee_revenue_ratio > 25),
            ("投资收益占比不高于 55%", None if investment_revenue_ratio is None else investment_revenue_ratio < 55),
            ("信用减值/营收不高于 15%", None if credit_loss_revenue_ratio is None else credit_loss_revenue_ratio < 15),
        ]
        resilience_metrics = {
            "资产/权益": metric(leverage, "倍", source=latest_annual_income_label),
            "手续费收入占比": metric(fee_revenue_ratio, "%", source=latest_annual_income_label),
            "投资收益占比": metric(investment_revenue_ratio, "%", source=latest_annual_income_label),
            "信用减值/营收": metric(credit_loss_revenue_ratio, "%", source=latest_annual_income_label),
        }
        resilience_grade_items = [
            ("资产/权益", grade_lower(leverage, 4.5, 7), 1.3),
            ("手续费收入占比", grade_higher(fee_revenue_ratio, 25), 1.0),
            ("投资收益占比", grade_lower(investment_revenue_ratio, 40, 60), 0.8),
            ("信用减值/营收", grade_lower(credit_loss_revenue_ratio, 8, 20), 1.0),
        ]
    else:
        resilience_checks = [
            ("资产/权益不高于 14 倍", None if leverage is None else leverage < 14),
            ("年报 ROE 不低于 8%", None if roe_latest is None else roe_latest > 8),
            ("投资收益占比不高于 60%", None if investment_revenue_ratio is None else investment_revenue_ratio < 60),
            ("经营现金流/净利润不低于 -2 倍", None if ocf_profit_ratio is None else ocf_profit_ratio > -2),
        ]
        resilience_metrics = {
            "资产/权益": metric(leverage, "倍", source=latest_annual_income_label),
            "年报ROE": metric(roe_latest, "%", source=latest_annual_income_label),
            "投资收益占比": metric(investment_revenue_ratio, "%", source=latest_annual_income_label),
            "经营现金流/净利润": metric(ocf_profit_ratio, "倍", source=latest_annual_income_label),
        }
        resilience_grade_items = [
            ("资产/权益", grade_lower(leverage, 10, 16), 1.2),
            ("年报ROE", grade_higher(roe_latest, 8), 1.0),
            ("投资收益占比", grade_lower(investment_revenue_ratio, 45, 65), 0.8),
            ("经营现金流/净利润", grade_higher(ocf_profit_ratio, 0), 0.8),
        ]

    resilience_available = sum(item.get("value") is not None for item in resilience_metrics.values())
    resilience_score = weighted_grade([(score, weight) for _, score, weight in resilience_grade_items])
    growth_checks = [
        ("十年营收 CAGR 不低于 3%", None if revenue_long_cagr is None else revenue_long_cagr > 0.03),
        ("十年净利润 CAGR 不低于 3%", None if profit_long_cagr is None else profit_long_cagr > 0.03),
        ("近三年营收 CAGR 不低于 2.25%", None if revenue_cagr is None else revenue_cagr > 0.0225),
        ("近三年净利润 CAGR 不低于 2.25%", None if profit_cagr is None else profit_cagr > 0.0225),
        ("营收增长趋势未明显恶化", revenue_trend_ok),
        ("净利增长趋势未明显恶化", profit_trend_ok),
        ("营收正增长年占比不低于 50%", None if revenue_growth_stability is None else revenue_growth_stability >= 0.5),
        ("净利正增长年占比不低于 50%", None if profit_growth_stability is None else profit_growth_stability >= 0.5),
    ]
    growth_grade_items = [
        ("十年营收CAGR", grade_growth_rate(revenue_long_cagr, 0.03), 1.2),
        ("十年净利润CAGR", grade_growth_rate(profit_long_cagr, 0.03), 1.5),
        ("近三年营收CAGR", grade_growth_rate(revenue_cagr, 0.0225), 0.9),
        ("近三年净利润CAGR", grade_growth_rate(profit_cagr, 0.0225), 1.1),
        ("营收趋势", grade_growth_trend(revenue_cagr, revenue_long_cagr), 0.8),
        ("净利趋势", grade_growth_trend(profit_cagr, profit_long_cagr), 0.9),
        ("营收稳定性", grade_growth_stability(revenue_growth_stability, 0.5), 0.6),
        ("净利稳定性", grade_growth_stability(profit_growth_stability, 0.5), 0.7),
    ]
    growth_score = weighted_grade([(score, weight) for _, score, weight in growth_grade_items])
    if subtype == "银行":
        quality_checks = [
            ("年报 ROE 不低于 8%", None if roe_latest is None else roe_latest > 8),
            ("净利息收入占比不低于 50%", None if interest_revenue_ratio is None else interest_revenue_ratio > 50),
            ("手续费收入占比不低于 10%", None if fee_revenue_ratio is None else fee_revenue_ratio > 10),
            ("投资收益占比不高于 35%", None if investment_revenue_ratio is None else investment_revenue_ratio < 35),
        ]
        quality_grade_items = [
            ("年报ROE", grade_higher(roe_latest, 8), 1.4),
            ("净利息收入占比", grade_higher(interest_revenue_ratio, 50), 1.0),
            ("手续费收入占比", grade_higher(fee_revenue_ratio, 10), 0.8),
            ("投资收益占比", grade_lower(investment_revenue_ratio, 30, 45), 0.8),
        ]
    elif subtype == "券商":
        quality_checks = [
            ("年报 ROE 不低于 8%", None if roe_latest is None else roe_latest > 8),
            ("手续费收入占比不低于 25%", None if fee_revenue_ratio is None else fee_revenue_ratio > 25),
            ("投资收益占比不高于 55%", None if investment_revenue_ratio is None else investment_revenue_ratio < 55),
            ("资产/权益不高于 7 倍", None if leverage is None else leverage < 7),
        ]
        quality_grade_items = [
            ("年报ROE", grade_higher(roe_latest, 8), 1.3),
            ("手续费收入占比", grade_higher(fee_revenue_ratio, 25), 1.0),
            ("投资收益占比", grade_lower(investment_revenue_ratio, 40, 60), 0.8),
            ("资产/权益", grade_lower(leverage, 5, 8), 0.8),
        ]
    else:
        quality_checks = [
            ("年报 ROE 不低于 8%", None if roe_latest is None else roe_latest > 8),
            ("投资收益占比不低于 10%", None if investment_revenue_ratio is None else investment_revenue_ratio > 10),
            ("资产/权益不高于 14 倍", None if leverage is None else leverage < 14),
            ("经营现金流/净利润不低于 -2 倍", None if ocf_profit_ratio is None else ocf_profit_ratio > -2),
        ]
        quality_grade_items = [
            ("年报ROE", grade_higher(roe_latest, 8), 1.3),
            ("投资收益占比", grade_higher(investment_revenue_ratio, 10), 0.7),
            ("资产/权益", grade_lower(leverage, 10, 16), 0.8),
            ("经营现金流/净利润", grade_higher(ocf_profit_ratio, 0), 0.8),
        ]
    quality_available = sum(passed is not None for _, passed in quality_checks)
    quality_score = weighted_grade([(score, weight) for _, score, weight in quality_grade_items])
    valuation_checks = [
        ("PE TTM 不高于 12 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < 12),
        ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
        ("PB 不高于 1.5 倍", None if quote.get("pb") is None else 0 < quote["pb"] < 1.5),
        ("年报 ROE 不低于 8%", None if roe_latest is None else roe_latest > 8),
    ]
    valuation_grade_items = [
        ("PE TTM", grade_positive_lower(quote.get("pe_ttm"), 10, 18), 0.8),
        ("PE历史分位", grade_pe_percentile(pe_history_percentile), 1.0),
        ("PB", grade_positive_lower(quote.get("pb"), 1.2, 2.0), 1.2),
        ("年报ROE", grade_higher(roe_latest, 8), 1.0),
        ("股东现金回报率", grade_higher(shareholder_cash_return_yield, 3), 0.8),
    ]
    risk_checks = [
        ("信用减值/营收不高于 20%", None if credit_loss_revenue_ratio is None else credit_loss_revenue_ratio < 20),
        ("资产/权益不高于 16 倍", None if leverage is None else leverage < 16),
        ("PE 为正或缺失", None if quote.get("pe_ttm") is None else quote.get("pe_ttm") > 0),
    ]
    pe_risk_label = "TTM盈利口径" if to_float(quote.get("pe_ttm")) is not None and to_float(quote.get("pe_ttm")) <= 0 and net_profit and net_profit > 0 else "PE异常"
    risk_grade_items = [
        ("信用减值/营收", grade_lower(credit_loss_revenue_ratio, 10, 25), 1.1),
        ("资产/权益", grade_lower(leverage, 12, 18), 1.0),
        (pe_risk_label, grade_positive_flag(quote.get("pe_ttm")), 0.8),
    ]
    valuation_item_scores = {label: score for label, score, _ in valuation_grade_items}
    financial_current_match_score = weighted_grade_available(
        [
            (valuation_item_scores.get("PE TTM"), 0.30),
            (valuation_item_scores.get("PB"), 0.45),
            (valuation_item_scores.get("年报ROE"), 0.25),
        ]
    )
    valuation_components = [
        {
            "id": "historical_position",
            "name": "历史估值位置",
            "weight": 0.30,
            "score": valuation_item_scores.get("PE历史分位"),
            "metric_names": ["PE历史分位"],
        },
        {
            "id": "current_growth_match",
            "name": "当前估值与增长匹配",
            "weight": 0.30,
            "score": financial_current_match_score,
            "metric_names": ["PE TTM", "PB", "年报ROE"],
        },
        {
            "id": "forward_valuation",
            "name": "前瞻估值",
            "weight": 0.25,
            "score": None,
            "metric_names": [],
        },
        {
            "id": "shareholder_return",
            "name": "股东现金回报",
            "weight": 0.15,
            "score": valuation_item_scores.get("股东现金回报率"),
            "metric_names": ["股东现金回报率", "股息率估算", "有效回购收益率"],
        },
    ]
    valuation_available = sum(component["score"] is not None for component in valuation_components)
    valuation_score = weighted_grade_available(
        [(component["score"], component["weight"]) for component in valuation_components]
    )
    risk_score = weighted_grade([(score, weight) for _, score, weight in risk_grade_items])
    risk_alert = risk_alert_from_items(risk_grade_items)
    governance_card = governance_capital_card(
        income_statement,
        balance_sheet,
        cash_flow,
        extended,
        "financial",
    )

    return [
        {
            "id": "financial_resilience",
            "name": "金融稳健性",
            "method": f"{subtype}专用分档评分",
            "score": resilience_score,
            "confidence": confidence_from_data(resilience_available, 4),
            "metrics": resilience_metrics,
            "evidence": [
                f"识别为{subtype}，不使用普通企业资产负债率/流动比率模型。",
                "不良率、拨备覆盖率、资本充足率等监管口径待接入后替换代理指标。",
            ]
            + grade_notes([(label, score) for label, score, _ in resilience_grade_items]),
            "review_required": subtype in ("金融", "综合金融"),
        },
        {
            "id": "growth",
            "name": "金融增长质量",
            "method": "多年年报分档评分",
            "score": growth_score,
            "confidence": confidence_from_data(growth_available, 8),
            "metrics": {
                "十年营收CAGR": metric(revenue_long_cagr * 100 if revenue_long_cagr is not None else None, "%", source=long_growth_label),
                "十年净利润CAGR": metric(profit_long_cagr * 100 if profit_long_cagr is not None else None, "%", source=long_growth_label),
                "近三年营收CAGR": metric(revenue_cagr * 100 if revenue_cagr is not None else None, "%", source=recent_growth_label),
                "近三年净利润CAGR": metric(profit_cagr * 100 if profit_cagr is not None else None, "%", source=recent_growth_label),
                "营收趋势差": metric(trend_gap(revenue_cagr, revenue_long_cagr), "百分点", source=trend_growth_label),
                "净利趋势差": metric(trend_gap(profit_cagr, profit_long_cagr), "百分点", source=trend_growth_label),
                "营收正增长年占比": metric(revenue_growth_stability * 100 if revenue_growth_stability is not None else None, "%", source=annual_label),
                "净利正增长年占比": metric(profit_growth_stability * 100 if profit_growth_stability is not None else None, "%", source=annual_label),
            },
            "evidence": ["金融类增长看多年年报，避免单年投资收益或减值波动误导。"] + grade_notes(
                [(label, score) for label, score, _ in growth_grade_items]
            ),
            "review_required": profit_cagr is None,
        },
        {
            "id": "moat_proxy",
            "name": "金融盈利质量",
            "method": f"{subtype}盈利结构分档评分",
            "score": quality_score,
            "confidence": confidence_from_data(quality_available, 4),
            "metrics": {
                "年报ROE": metric(roe_latest, "%", source=latest_annual_income_label),
                "手续费收入占比": metric(fee_revenue_ratio, "%", source=latest_annual_income_label),
                "利息收入占比": metric(interest_revenue_ratio, "%", source=latest_annual_income_label),
                "投资收益占比": metric(investment_revenue_ratio, "%", source=latest_annual_income_label),
            },
            "evidence": [
                "金融护城河先用 ROE 和收入结构代理，真实护城河仍需年报/监管指标/AI 证据评分。",
            ]
            + grade_notes([(label, score) for label, score, _ in quality_grade_items]),
            "review_required": True,
        },
        {
            "id": "valuation_safety",
            "name": "金融估值安全垫",
            "method": "金融类估值分档评分",
            "score": valuation_score,
            "confidence": confidence_from_data(valuation_available, len(valuation_components)),
            "metrics": {
                "PE TTM": metric(quote.get("pe_ttm"), "倍", source=quote_label),
                "PE历史分位": metric(pe_history_percentile, "%", source=pe_history.get("label", "")),
                "PB": metric(quote.get("pb"), "倍", source=quote_label),
                "年报ROE": metric(roe_latest, "%", source=latest_annual_income_label),
                "股息率估算": metric(dividend_yield, "%", source="近12个月分红/现价"),
                "有效回购收益率": metric(buyback_yield, "%", source=shareholder_return.get("source", "")),
                "有效回购金额": metric(
                    effective_buyback_amount / 100000000 if effective_buyback_amount is not None else None,
                    currency_amount_unit(quote.get("currency")),
                    source=shareholder_return.get("source", ""),
                ),
                "股东现金回报率": metric(shareholder_cash_return_yield, "%", source="股息率 + 有效回购收益率"),
                "总市值": metric(
                    quote.get("market_cap_yi"),
                    currency_amount_unit(quote.get("currency")),
                    source=quote_label,
                ),
            },
            "valuation_components": valuation_components,
            "evidence": ["金融估值更重视 PB 与 ROE 配合，PE 仅作辅助。"] + grade_notes(
                [(label, score) for label, score, _ in valuation_grade_items]
            ),
            "review_required": quote.get("pb") is None or roe_latest is None or shareholder_cash_return_yield is None,
        },
        governance_card,
        {
            "id": "risk",
            "name": "金融风险雷达",
            "method": "风险提示，不计入总分",
            "score": None,
            "risk_score": risk_score,
            "risk_level": risk_alert["level"],
            "risk_reasons": risk_alert["reasons"],
            "display_score": risk_alert["level"],
            "confidence": confidence_from_data(risk_available, 3),
            "metrics": {
                "信用减值/营收": metric(credit_loss_revenue_ratio, "%", source=latest_annual_income_label),
                "资产/权益": metric(leverage, "倍", source=latest_annual_income_label),
                "PE异常": {"value": "否" if quote.get("pe_ttm") is None or quote.get("pe_ttm") > 0 else "是", "unit": "", "source": quote_label},
                "最新公告": {"value": latest_announcement.get("date") if latest_announcement else None, "unit": "", "source": latest_announcement.get("type", "") if latest_announcement else ""},
            },
            "evidence": ["金融风险目前使用信用减值、杠杆和公告代理；监管专有风险指标待接入。"]
            + ([f"风险提示：{'、'.join(risk_alert['reasons'])}"] if risk_alert["reasons"] else [])
            + grade_notes(
                [(label, score) for label, score, _ in risk_grade_items]
            ),
            "review_required": True,
        },
        {
            "id": "ai_subjective",
            "name": "AI 主观评分",
            "method": "待接入",
            "score": None,
            "confidence": "低",
            "metrics": qualitative_metrics(qualitative),
            "evidence": qualitative["summary"][:2]
            + ["金融类尤其需要监管指标、资产质量和管理层表述的证据评分。"],
            "review_required": True,
        },
    ]


def build_scorecards(
    quote: dict[str, Any],
    income_statement: list[dict[str, Any]],
    balance_sheet: list[dict[str, Any]],
    cash_flow: list[dict[str, Any]],
    extended: dict[str, Any],
    company_type: dict[str, Any],
) -> list[dict[str, Any]]:
    thresholds = company_type["thresholds"]
    is_financial = company_type["id"] == "financial"
    if is_financial:
        return build_financial_scorecards(quote, income_statement, balance_sheet, cash_flow, extended, company_type)
    revenue = latest_value(income_statement, "营业收入")
    revenue_yoy = latest_value(income_statement, "营业收入_yoy")
    revenue_cagr = cagr(income_statement, "营业收入")
    net_profit = first_existing(income_statement, ["归属于母公司所有者的净利润", "净利润"])
    net_profit_yoy = first_existing(income_statement, ["归属于母公司所有者的净利润_yoy", "净利润_yoy"])
    net_profit_key = "归属于母公司所有者的净利润"
    if latest_value(income_statement, net_profit_key) is None:
        net_profit_key = "净利润"
    net_profit_cagr = cagr(income_statement, net_profit_key)
    revenue_long_cagr = cagr_span(income_statement, "营业收入", max_years=10)
    net_profit_long_cagr = cagr_span(income_statement, net_profit_key, max_years=10)
    revenue_yoy_values = annual_values(income_statement, "营业收入_yoy", 5)
    profit_yoy_values = annual_values(income_statement, f"{net_profit_key}_yoy", 5)
    latest_annual_profit_yoy = profit_yoy_values[0] if profit_yoy_values else None
    revenue_growth_stability = positive_ratio(revenue_yoy_values[:4])
    profit_growth_stability = positive_ratio(profit_yoy_values[:4])
    revenue_trend_ok = growth_trend_ok(revenue_cagr, revenue_long_cagr, revenue_yoy_values)
    profit_trend_ok = growth_trend_ok(net_profit_cagr, net_profit_long_cagr, profit_yoy_values)
    operating_cash_flow = latest_value(cash_flow, "经营活动产生的现金流量净额")
    latest_annual_income = latest_annual_record(income_statement)
    latest_annual_cash = latest_annual_record(cash_flow)
    latest_annual_profit = annual_net_profit(latest_annual_income, net_profit_key)
    latest_annual_ocf = annual_operating_cash_flow(latest_annual_cash)
    total_assets = latest_value(balance_sheet, "资产总计")
    total_liabilities = latest_value(balance_sheet, "负债合计")
    current_assets = latest_value(balance_sheet, "流动资产合计")
    current_liabilities = latest_value(balance_sheet, "流动负债合计")
    cash = latest_value(balance_sheet, "货币资金")
    total_equity = first_existing(balance_sheet, EQUITY_KEYS)
    if total_equity is None and total_assets is not None and total_liabilities is not None:
        total_equity = total_assets - total_liabilities
    cost = latest_value(income_statement, "营业成本")
    indicator_bundle = extended.get("financial_indicators") or {}
    annual_indicator_report = indicator_bundle.get("annual") or {}
    annual_indicator_values = annual_indicator_report.get("values") or {}

    debt_ratio = total_liabilities / total_assets * 100 if total_assets and total_liabilities else None
    current_ratio = current_assets / current_liabilities if current_assets and current_liabilities else None
    debt_ratio_calculated = debt_ratio is not None
    current_ratio_calculated = current_ratio is not None
    if debt_ratio is None:
        debt_ratio = to_float(annual_indicator_values.get("assets_debt_ratio"))
    if current_ratio is None:
        current_ratio = to_float(annual_indicator_values.get("current_ratio"))
    cash_debt_ratio = cash / total_liabilities if cash and total_liabilities else None
    cash_profit_ratio = latest_annual_ocf / latest_annual_profit if latest_annual_ocf is not None and latest_annual_profit else None
    net_margin = net_profit / revenue * 100 if revenue and net_profit else None
    gross_margin = (revenue - cost) / revenue * 100 if revenue and cost else None
    roe = net_profit / total_equity * 100 if net_profit and total_equity else None
    annual_income = annual_records(income_statement)
    annual_balance_by_date = {row.get("report_date"): row for row in annual_records(balance_sheet)}
    annual_cash_by_date = {row.get("report_date"): row for row in annual_records(cash_flow)}
    annual_gross_margins: list[float] = []
    annual_net_margins: list[float] = []
    annual_cash_profit_ratios: list[float] = []
    annual_roes: list[float] = []
    annual_debt_ratios: list[float] = []
    for balance_row in annual_records(balance_sheet)[:4]:
        annual_assets = to_float(balance_row.get("资产总计"))
        annual_liabilities = to_float(balance_row.get("负债合计"))
        if annual_assets and annual_liabilities is not None:
            annual_debt_ratios.append(annual_liabilities / annual_assets * 100)
    for row in annual_income[:4]:
        report_date = row.get("report_date")
        annual_revenue = to_float(row.get("营业收入"))
        annual_cost = to_float(row.get("营业成本"))
        annual_profit = annual_net_profit(row, net_profit_key)
        if annual_revenue and annual_cost is not None:
            annual_gross_margins.append((annual_revenue - annual_cost) / annual_revenue * 100)
        if annual_revenue and annual_profit is not None:
            annual_net_margins.append(annual_profit / annual_revenue * 100)
        cash_row = annual_cash_by_date.get(report_date, {})
        annual_ocf = annual_operating_cash_flow(cash_row)
        if annual_ocf is not None and annual_profit:
            annual_cash_profit_ratios.append(annual_ocf / annual_profit)
        balance_row = annual_balance_by_date.get(report_date, {})
        annual_equity = first_existing([balance_row], EQUITY_KEYS)
        if annual_equity is None:
            annual_assets = to_float(balance_row.get("资产总计"))
            annual_liabilities = to_float(balance_row.get("负债合计"))
            if annual_assets is not None and annual_liabilities is not None:
                annual_equity = annual_assets - annual_liabilities
        if annual_profit is not None and annual_equity:
            annual_roes.append(annual_profit / annual_equity * 100)
    annual_gross_margin_avg = average(annual_gross_margins)
    annual_net_margin_avg = average(annual_net_margins)
    annual_cash_profit_avg = average(annual_cash_profit_ratios)
    annual_roe_latest = annual_roes[0] if annual_roes else None
    if annual_roe_latest is None:
        annual_roe_latest = to_float(annual_indicator_values.get("index_weighted_avg_roe"))
    annual_roe_avg = average(annual_roes)
    annual_debt_ratio_latest = annual_debt_ratios[0] if annual_debt_ratios else None
    annual_debt_ratio_avg = average(annual_debt_ratios)
    annual_debt_ratio_change = (
        annual_debt_ratios[0] - annual_debt_ratios[-1] if len(annual_debt_ratios) >= 2 else None
    )
    annual_label = annual_period_label(income_statement)
    long_growth_label = annual_span_label(income_statement, 10)
    recent_growth_label = annual_span_label(income_statement, 3)
    trend_growth_label = f"{recent_growth_label} vs {long_growth_label}"
    latest_income_label = str(income_statement[0].get("report_date", "")) if income_statement else ""
    latest_balance_label = str(balance_sheet[0].get("report_date", "")) if balance_sheet else ""
    latest_cash_label = str(cash_flow[0].get("report_date", "")) if cash_flow else ""
    latest_annual_income_label = latest_annual_label(income_statement)
    latest_annual_cash_label = latest_annual_label(cash_flow)
    quote_label = quote.get("as_of") or "行情缓存"
    pe_history = pe_history_summary(extended.get("pe_history") or [], quote.get("pe_ttm"))
    pe_history_percentile = pe_history.get("percentile")
    dividend_yield = dividend_yield_from_history(extended.get("dividends") or [], quote)

    shareholder_return = shareholder_cash_return_summary(
        dividend_yield,
        extended.get("buybacks") or [],
        quote,
    )
    shareholder_cash_return_yield = shareholder_return.get("total_yield")
    buyback_yield = shareholder_return.get("buyback_yield")
    effective_buyback_amount = shareholder_return.get("effective_buyback_amount")

    lockup_data = extended.get("lockup") or {}
    lockup_unavailable = bool(lockup_data.get("unavailable"))
    upcoming_lockups = lockup_data.get("upcoming", [])
    latest_holder = (extended.get("holders") or [{}])[0] if extended.get("holders") else {}
    latest_announcement = (extended.get("announcements") or [{}])[0] if extended.get("announcements") else {}
    latest_report = (extended.get("reports") or [{}])[0] if extended.get("reports") else {}
    qualitative = build_qualitative_evidence(extended)
    resilience_available = sum(
        v is not None for v in [debt_ratio, annual_debt_ratio_change, current_ratio, cash_debt_ratio, cash_profit_ratio]
    )
    growth_available = sum(
        v is not None
        for v in [
            revenue_long_cagr,
            net_profit_long_cagr,
            revenue_cagr,
            net_profit_cagr,
            revenue_trend_ok,
            profit_trend_ok,
            revenue_growth_stability,
            profit_growth_stability,
        ]
    )
    moat_available = sum(
        v is not None
        for v in [annual_gross_margin_avg, annual_net_margin_avg, annual_roe_latest, annual_cash_profit_avg]
    )
    valuation_available = sum(
        v is not None for v in [quote.get("pe_ttm"), quote.get("pb"), shareholder_cash_return_yield]
    )
    risk_available = sum(
        v is not None
        for v in [
            None if lockup_unavailable else len(upcoming_lockups),
            to_float(latest_holder.get("change_ratio")),
            quote.get("pe_ttm"),
            latest_annual_profit,
            latest_annual_profit_yoy,
            cash_profit_ratio,
        ]
    )
    company_type_id = company_type["id"]
    pe_growth_ratio = None
    pe_growth_ratio_label = "PE/增长比"
    pe_growth_ratio_source = annual_label
    pb_roe_ratio = None
    best_growth = max(value for value in [revenue_cagr or None, net_profit_cagr or None] if value is not None) if any(value is not None for value in [revenue_cagr, net_profit_cagr]) else None
    if quote.get("pe_ttm") and quote["pe_ttm"] > 0 and best_growth and best_growth > 0:
        pe_growth_ratio = quote["pe_ttm"] / (best_growth * 100)
    software_growth_anchor = revenue_cagr if revenue_cagr is not None else revenue_long_cagr
    if company_type_id == "software_light_asset":
        pe_growth_ratio = pe_growth_ratio_value(to_float(quote.get("pe_ttm")), software_growth_anchor)
        pe_growth_ratio_label = "PE/收入增长比"
        pe_growth_ratio_source = recent_growth_label if revenue_cagr is not None else long_growth_label
    if quote.get("pb") is not None and quote["pb"] > 0 and annual_roe_latest and annual_roe_latest > 0:
        pb_roe_ratio = quote["pb"] / annual_roe_latest
    resilience_profile = resilience_profile_for(company_type_id)
    resilience_cash_profit_ratio = annual_cash_profit_avg if annual_cash_profit_avg is not None else cash_profit_ratio
    resilience_cash_profit_source = annual_label if annual_cash_profit_avg is not None else f"{latest_annual_cash_label} / {latest_annual_income_label}"
    resilience_value_map = {
        "debt_ratio": (
            debt_ratio,
            "%",
            latest_balance_label
            if debt_ratio_calculated
            else f"扶摇财务指标 {annual_indicator_report.get('report') or ''}".strip(),
        ),
        "debt_trend": (annual_debt_ratio_change, "百分点", annual_label),
        "current_ratio": (
            current_ratio,
            "倍",
            latest_balance_label
            if current_ratio_calculated
            else f"扶摇财务指标 {annual_indicator_report.get('report') or ''}".strip(),
        ),
        "cash_debt": (cash_debt_ratio, "倍", latest_balance_label),
        "cash_profit": (resilience_cash_profit_ratio, "倍", resilience_cash_profit_source),
    }
    resilience_metrics = {}
    resilience_grade_items = []
    for item in resilience_profile["items"]:
        value, unit, source = resilience_value_map.get(item["key"], (None, "", ""))
        resilience_metrics[item["label"]] = metric(value, unit, source=source)
        resilience_grade_items.append((item["label"], grade_resilience_value(value, item), item["weight"]))
    resilience_available = sum(score is not None for _, score, _ in resilience_grade_items)
    resilience_score = weighted_grade([(score, weight) for _, score, weight in resilience_grade_items])
    resilience_item_text = "、".join(str(item["label"]) for item in resilience_profile["items"])
    resilience_weight_text = "、".join(
        f"{item['label']}{safe_round(float(item['weight']) * 100, 0)}%" for item in resilience_profile["items"]
    )
    recent_revenue_threshold = thresholds["revenue_cagr"] * 0.75
    recent_profit_threshold = thresholds["profit_cagr"] * 0.75
    growth_checks = [
        (f"十年营收 CAGR 不低于 {safe_round(thresholds['revenue_cagr'] * 100)}%", None if revenue_long_cagr is None else revenue_long_cagr > thresholds["revenue_cagr"]),
        (f"十年净利润 CAGR 不低于 {safe_round(thresholds['profit_cagr'] * 100)}%", None if net_profit_long_cagr is None else net_profit_long_cagr > thresholds["profit_cagr"]),
        (f"近三年营收 CAGR 不低于 {safe_round(recent_revenue_threshold * 100)}%", None if revenue_cagr is None else revenue_cagr > recent_revenue_threshold),
        (f"近三年净利润 CAGR 不低于 {safe_round(recent_profit_threshold * 100)}%", None if net_profit_cagr is None else net_profit_cagr > recent_profit_threshold),
        ("营收增长趋势未明显恶化", revenue_trend_ok),
        ("净利增长趋势未明显恶化", profit_trend_ok),
        (f"近多年营收正增长占比不低于 {safe_round(thresholds['growth_stability'] * 100)}%", None if revenue_growth_stability is None else revenue_growth_stability >= thresholds["growth_stability"]),
        (f"近多年净利正增长占比不低于 {safe_round(thresholds['growth_stability'] * 100)}%", None if profit_growth_stability is None else profit_growth_stability >= thresholds["growth_stability"]),
    ]
    growth_grade_items = [
        ("十年营收CAGR", grade_growth_rate(revenue_long_cagr, thresholds["revenue_cagr"]), 1.2),
        ("十年净利润CAGR", grade_growth_rate(net_profit_long_cagr, thresholds["profit_cagr"]), 1.5),
        ("近三年营收CAGR", grade_growth_rate(revenue_cagr, recent_revenue_threshold), 0.9),
        ("近三年净利润CAGR", grade_growth_rate(net_profit_cagr, recent_profit_threshold), 1.1),
        ("营收趋势", grade_growth_trend(revenue_cagr, revenue_long_cagr), 0.8),
        ("净利趋势", grade_growth_trend(net_profit_cagr, net_profit_long_cagr), 0.9),
        ("营收稳定性", grade_growth_stability(revenue_growth_stability, thresholds["growth_stability"]), 0.6),
        ("净利稳定性", grade_growth_stability(profit_growth_stability, thresholds["growth_stability"]), 0.7),
    ]
    if company_type_id == "utility_dividend":
        growth_grade_items = [
            ("十年营收CAGR", grade_growth_rate(revenue_long_cagr, thresholds["revenue_cagr"]), 0.9),
            ("十年净利润CAGR", grade_growth_rate(net_profit_long_cagr, thresholds["profit_cagr"]), 0.8),
            ("近三年营收CAGR", grade_growth_rate(revenue_cagr, recent_revenue_threshold), 0.35),
            ("近三年净利润CAGR", grade_growth_rate(net_profit_cagr, recent_profit_threshold), 0.45),
            ("营收趋势", grade_growth_trend(revenue_cagr, revenue_long_cagr), 0.25),
            ("净利趋势", grade_growth_trend(net_profit_cagr, net_profit_long_cagr), 0.35),
            ("营收稳定性", grade_growth_stability(revenue_growth_stability, thresholds["growth_stability"]), 1.2),
            ("净利稳定性", grade_growth_stability(profit_growth_stability, thresholds["growth_stability"]), 1.3),
        ]
    elif company_type_id == "cyclical":
        growth_grade_items = [
            ("十年营收CAGR", grade_growth_rate(revenue_long_cagr, thresholds["revenue_cagr"]), 0.9),
            ("十年净利润CAGR", grade_growth_rate(net_profit_long_cagr, thresholds["profit_cagr"]), 0.9),
            ("近三年营收CAGR", grade_growth_rate(revenue_cagr, recent_revenue_threshold), 0.45),
            ("近三年净利润CAGR", grade_growth_rate(net_profit_cagr, recent_profit_threshold), 0.55),
            ("营收趋势", grade_growth_trend(revenue_cagr, revenue_long_cagr), 0.35),
            ("净利趋势", grade_growth_trend(net_profit_cagr, net_profit_long_cagr), 0.45),
            ("营收稳定性", grade_growth_stability(revenue_growth_stability, thresholds["growth_stability"]), 0.8),
            ("净利稳定性", grade_growth_stability(profit_growth_stability, thresholds["growth_stability"]), 0.9),
        ]
    elif company_type_id == "software_light_asset":
        growth_grade_items = [
            ("十年营收CAGR", grade_growth_rate(revenue_long_cagr, thresholds["revenue_cagr"]), 1.5),
            ("十年净利润CAGR", grade_growth_rate(net_profit_long_cagr, thresholds["profit_cagr"]), 0.7),
            ("近三年营收CAGR", grade_growth_rate(revenue_cagr, recent_revenue_threshold), 1.25),
            ("近三年净利润CAGR", grade_growth_rate(net_profit_cagr, recent_profit_threshold), 0.55),
            ("营收趋势", grade_growth_trend(revenue_cagr, revenue_long_cagr), 0.9),
            ("净利趋势", grade_growth_trend(net_profit_cagr, net_profit_long_cagr), 0.45),
            ("营收稳定性", grade_growth_stability(revenue_growth_stability, thresholds["growth_stability"]), 0.9),
            ("净利稳定性", grade_growth_stability(profit_growth_stability, thresholds["growth_stability"]), 0.45),
        ]
    growth_score = weighted_grade([(score, weight) for _, score, weight in growth_grade_items])
    growth_type_notes: list[str] = []
    if company_type_id == "utility_dividend":
        growth_type_notes.append("公用分红类增长更重视稳定性，短期增速下滑只作为弱项提示。")
    elif company_type_id == "cyclical":
        growth_type_notes.append("周期资源类增长更重视周期位置和长期盈利，短期下行按周期压力处理。")
    elif company_type_id == "software_light_asset":
        growth_type_notes.append("软件轻资产类增长更重视收入扩张和留存能力，利润波动按研发投入和费用周期弱化处理。")
    moat_checks = [
        (f"多年平均毛利率不低于 {safe_round(thresholds['gross_margin'])}%", None if annual_gross_margin_avg is None else annual_gross_margin_avg > thresholds["gross_margin"]),
        (f"多年平均净利率不低于 {safe_round(thresholds['net_margin'])}%", None if annual_net_margin_avg is None else annual_net_margin_avg > thresholds["net_margin"]),
        (f"最新年报 ROE 不低于 {safe_round(thresholds['roe'])}%", None if annual_roe_latest is None else annual_roe_latest > thresholds["roe"]),
        (f"多年现金利润比不低于 {safe_round(thresholds['cash_profit'])} 倍", None if annual_cash_profit_avg is None else annual_cash_profit_avg > thresholds["cash_profit"]),
    ]
    moat_grade_items = [
        ("多年平均毛利率", grade_higher(annual_gross_margin_avg, thresholds["gross_margin"]), 1.0),
        ("多年平均净利率", grade_higher(annual_net_margin_avg, thresholds["net_margin"]), 1.1),
        ("最新年报ROE", grade_higher(annual_roe_latest, thresholds["roe"]), 1.4),
        ("多年现金利润比", grade_higher(annual_cash_profit_avg, thresholds["cash_profit"]), 1.0),
    ]
    moat_type_notes: list[str] = []
    if company_type_id == "software_light_asset":
        moat_grade_items = [
            ("多年平均毛利率", grade_higher(annual_gross_margin_avg, thresholds["gross_margin"]), 1.45),
            ("多年平均净利率", grade_higher(annual_net_margin_avg, thresholds["net_margin"]), 0.75),
            ("最新年报ROE", grade_higher(annual_roe_latest, thresholds["roe"]), 0.75),
            ("多年现金利润比", grade_higher(annual_cash_profit_avg, thresholds["cash_profit"]), 1.35),
        ]
        moat_type_notes.append("软件轻资产类质量更重视毛利率和现金利润比，ROE/净利率受研发投入和费用周期影响较大。")
    moat_score = weighted_grade([(score, weight) for _, score, weight in moat_grade_items])
    if company_type_id == "software_light_asset":
        valuation_checks = [
            (f"PE 不高于 {safe_round(thresholds['pe_max'] * 1.5)} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"] * 1.5),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            ("PE/收入增长比不高于 5", None if quote.get("pe_ttm") is None or software_growth_anchor is None else quote.get("pe_ttm") > 0 and software_growth_anchor > 0 and (pe_growth_ratio or 999) < 5),
        ]
        valuation_grade_items = [
            ("PE", grade_positive_lower(quote.get("pe_ttm"), thresholds["pe_max"], thresholds["pe_max"] * 2), 0.35),
            ("PE历史分位", grade_pe_percentile(pe_history_percentile), 1.0),
            ("PE/收入增长比", grade_pe_growth_ratio(to_float(quote.get("pe_ttm")), software_growth_anchor, 3.0, 6.0), 0.65),
            ("股东现金回报率", grade_higher(shareholder_cash_return_yield, 1.5), 1.0),
        ]
        valuation_method = "软件轻资产估值规则"
    elif company_type_id == "manufacturing_growth":
        valuation_checks = [
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            ("PE/增长比不高于 2.5", None if pe_growth_ratio is None else pe_growth_ratio < 2.5),
            ("PB/ROE 不高于 0.5", None if pb_roe_ratio is None else pb_roe_ratio < 0.5),
            ("盈利为正", None if quote.get("pe_ttm") is None else quote["pe_ttm"] > 0),
        ]
        valuation_grade_items = [
            ("PE", grade_positive_lower(quote.get("pe_ttm"), thresholds["pe_max"] * 0.75, thresholds["pe_max"] * 1.25), 0.35),
            ("PE历史分位", grade_pe_percentile(pe_history_percentile), 1.0),
            ("PE/增长比", grade_positive_lower(pe_growth_ratio, 1.5, 3), 0.45),
            ("PB/ROE", grade_positive_lower(pb_roe_ratio, 0.35, 0.7), 0.20),
            ("股东现金回报率", grade_higher(shareholder_cash_return_yield, 1.5), 1.0),
        ]
        valuation_method = "成长估值规则"
    elif company_type_id == "healthcare":
        valuation_checks = [
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            ("PE/增长比不高于 3", None if pe_growth_ratio is None else pe_growth_ratio < 3),
            ("PB/ROE 不高于 0.6", None if pb_roe_ratio is None else pb_roe_ratio < 0.6),
        ]
        valuation_grade_items = [
            ("PE", grade_positive_lower(quote.get("pe_ttm"), thresholds["pe_max"] * 0.75, thresholds["pe_max"] * 1.25), 0.35),
            ("PE历史分位", grade_pe_percentile(pe_history_percentile), 1.0),
            ("PE/增长比", grade_positive_lower(pe_growth_ratio, 1.8, 3.5), 0.45),
            ("PB/ROE", grade_positive_lower(pb_roe_ratio, 0.4, 0.8), 0.20),
            ("股东现金回报率", grade_higher(shareholder_cash_return_yield, 1.5), 1.0),
        ]
        valuation_method = "医药估值规则"
    elif company_type_id == "cyclical":
        valuation_checks = [
            (f"PB 不高于 {safe_round(thresholds['pb_max'])} 倍", None if quote.get("pb") is None else 0 < quote["pb"] < thresholds["pb_max"]),
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            (f"股东现金回报率不低于 {safe_round(thresholds['dividend_yield'])}%", None if shareholder_cash_return_yield is None else shareholder_cash_return_yield > thresholds["dividend_yield"]),
        ]
        valuation_grade_items = [
            ("PB", grade_positive_lower(quote.get("pb"), thresholds["pb_max"] * 0.75, thresholds["pb_max"] * 1.25), 0.70),
            ("PE", grade_positive_lower(quote.get("pe_ttm"), thresholds["pe_max"] * 0.75, thresholds["pe_max"] * 1.25), 0.30),
            ("PE历史分位", grade_pe_percentile(pe_history_percentile), 1.0),
            ("股东现金回报率", grade_higher(shareholder_cash_return_yield, thresholds["dividend_yield"]), 1.0),
        ]
        valuation_method = "周期估值规则"
    elif company_type_id == "construction_infrastructure":
        valuation_checks = [
            (f"PB 不高于 {safe_round(thresholds['pb_max'])} 倍", None if quote.get("pb") is None else 0 < quote["pb"] < thresholds["pb_max"]),
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            (f"股东现金回报率不低于 {safe_round(thresholds['dividend_yield'])}%", None if shareholder_cash_return_yield is None else shareholder_cash_return_yield > thresholds["dividend_yield"]),
        ]
        valuation_grade_items = [
            ("PB", grade_positive_lower(quote.get("pb"), thresholds["pb_max"] * 0.75, thresholds["pb_max"] * 1.25), 0.65),
            ("PE", grade_positive_lower(quote.get("pe_ttm"), thresholds["pe_max"] * 0.75, thresholds["pe_max"] * 1.25), 0.35),
            ("PE历史分位", grade_pe_percentile(pe_history_percentile), 1.0),
            ("股东现金回报率", grade_higher(shareholder_cash_return_yield, thresholds["dividend_yield"]), 1.0),
        ]
        valuation_method = "地产基建估值规则"
    elif company_type_id in ("consumer_brand", "utility_dividend"):
        if company_type_id == "utility_dividend":
            valuation_checks = [
                (f"股东现金回报率不低于 {safe_round(thresholds['dividend_yield'])}%", None if shareholder_cash_return_yield is None else shareholder_cash_return_yield > thresholds["dividend_yield"]),
                (f"PB 不高于 {safe_round(thresholds['pb_max'])} 倍", None if quote.get("pb") is None else 0 < quote["pb"] < thresholds["pb_max"]),
                ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            ]
            valuation_grade_items = [
                ("股东现金回报率", grade_higher(shareholder_cash_return_yield, thresholds["dividend_yield"]), 1.0),
                ("PB", grade_positive_lower(quote.get("pb"), thresholds["pb_max"] * 0.75, thresholds["pb_max"] * 1.25), 1.0),
                ("PE历史分位", grade_pe_percentile(pe_history_percentile), 1.0),
            ]
            valuation_method = "公用分红估值规则"
        else:
            valuation_checks = [
                (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
                ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
                ("PE/增长比不高于 3.5", None if pe_growth_ratio is None else pe_growth_ratio < 3.5),
                (f"股东现金回报率不低于 {safe_round(thresholds['dividend_yield'])}%", None if shareholder_cash_return_yield is None else shareholder_cash_return_yield > thresholds["dividend_yield"]),
                ("PB/ROE 不高于 0.4", None if pb_roe_ratio is None else pb_roe_ratio < 0.4),
            ]
            valuation_grade_items = [
                ("PE", grade_positive_lower(quote.get("pe_ttm"), thresholds["pe_max"] * 0.75, thresholds["pe_max"] * 1.25), 0.35),
                ("PE历史分位", grade_pe_percentile(pe_history_percentile), 1.0),
                ("PE/增长比", grade_positive_lower(pe_growth_ratio, 2.0, 4.0), 0.40),
                ("股东现金回报率", grade_higher(shareholder_cash_return_yield, thresholds["dividend_yield"]), 1.0),
                ("PB/ROE", grade_positive_lower(pb_roe_ratio, 0.3, 0.6), 0.25),
            ]
            valuation_method = "品牌估值规则"
    else:
        valuation_checks = [
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            (f"PB 不高于 {safe_round(thresholds['pb_max'])} 倍", None if quote.get("pb") is None else 0 < quote["pb"] < thresholds["pb_max"]),
            (f"股东现金回报率不低于 {safe_round(thresholds['dividend_yield'])}%", None if shareholder_cash_return_yield is None else shareholder_cash_return_yield > thresholds["dividend_yield"]),
        ]
        valuation_grade_items = [
            ("PE", grade_positive_lower(quote.get("pe_ttm"), thresholds["pe_max"] * 0.75, thresholds["pe_max"] * 1.25), 0.60),
            ("PE历史分位", grade_pe_percentile(pe_history_percentile), 1.0),
            ("PB", grade_positive_lower(quote.get("pb"), thresholds["pb_max"] * 0.75, thresholds["pb_max"] * 1.25), 0.40),
            ("股东现金回报率", grade_higher(shareholder_cash_return_yield, max(thresholds["dividend_yield"], 1.5)), 1.0),
        ]
        valuation_method = "通用估值规则"
    valuation_item_scores = {label: score for label, score, _ in valuation_grade_items}
    if company_type_id == "software_light_asset":
        current_match_items = [("PE", 0.35), ("PE/收入增长比", 0.65)]
    elif company_type_id in ("manufacturing_growth", "healthcare"):
        current_match_items = [("PE", 0.35), ("PE/增长比", 0.45), ("PB/ROE", 0.20)]
    elif company_type_id == "cyclical":
        current_match_items = [("PB", 0.70), ("PE", 0.30)]
    elif company_type_id == "construction_infrastructure":
        current_match_items = [("PB", 0.65), ("PE", 0.35)]
    elif company_type_id == "utility_dividend":
        current_match_items = [("PB", 1.0)]
    elif company_type_id == "consumer_brand":
        current_match_items = [("PE", 0.35), ("PE/增长比", 0.40), ("PB/ROE", 0.25)]
    else:
        current_match_items = [("PE", 0.60), ("PB", 0.40)]
    current_match_score = weighted_grade_available(
        [(valuation_item_scores.get(label), weight) for label, weight in current_match_items]
    )
    valuation_components = [
        {
            "id": "historical_position",
            "name": "历史估值位置",
            "weight": 0.30,
            "score": valuation_item_scores.get("PE历史分位"),
            "metric_names": ["PE历史分位"],
        },
        {
            "id": "current_growth_match",
            "name": "当前估值与增长匹配",
            "weight": 0.30,
            "score": current_match_score,
            "metric_names": [label for label, _ in current_match_items],
        },
        {
            "id": "forward_valuation",
            "name": "前瞻估值",
            "weight": 0.25,
            "score": None,
            "metric_names": [],
        },
        {
            "id": "shareholder_return",
            "name": "股东现金回报",
            "weight": 0.15,
            "score": valuation_item_scores.get("股东现金回报率"),
            "metric_names": ["股东现金回报率", "股息率估算", "有效回购收益率"],
        },
    ]
    valuation_available = sum(component["score"] is not None for component in valuation_components)
    valuation_score = weighted_grade_available(
        [(component["score"], component["weight"]) for component in valuation_components]
    )
    profit_route_invalid = False
    valuation_redline_notes: list[str] = []
    pe_ttm_value = to_float(quote.get("pe_ttm"))
    if latest_annual_profit is not None and latest_annual_profit < 0:
        profit_route_invalid = True
        valuation_redline_notes.append("估值红线：最新年报净利润为负，盈利估值口径需要人工复核。")
    elif pe_ttm_value is not None and pe_ttm_value <= 0:
        if latest_annual_profit is not None and latest_annual_profit > 0:
            profit_route_invalid = True
            valuation_redline_notes.append("估值红线：PE TTM 为负但最新年报盈利为正，TTM盈利口径需要人工复核。")
        else:
            profit_route_invalid = True
            valuation_redline_notes.append("估值红线：PE TTM 为负，盈利口径失效，需要人工复核。")
    invalid_valuation_pending_labels: set[str] = set()
    if profit_route_invalid:
        invalid_valuation_pending_labels.update({"PE历史分位", "PE/增长比", "PE/收入增长比", "PB/ROE"})
        valuation_redline_notes.append("盈利口径失效时，PE历史分位、PE/增长比等指标不可用，不按普通数据缺口处理。")
    valuation_note_items = [
        (label, score)
        for label, score, _ in valuation_grade_items
        if not (score is None and label in invalid_valuation_pending_labels)
    ]
    risk_checks = [
        ("未来 120 天无解禁批次", None if lockup_unavailable else not upcoming_lockups),
        ("股东户数环比不高于 10%", None if latest_holder.get("change_ratio") is None else float(latest_holder.get("change_ratio") or 0) <= 10),
        ("PE 为正或缺失", None if quote.get("pe_ttm") is None else quote.get("pe_ttm") > 0),
        ("最新年报净利润为正", None if latest_annual_profit is None else latest_annual_profit > 0),
        ("最新年报净利润未大幅下滑", None if latest_annual_profit_yoy is None else latest_annual_profit_yoy >= -0.30),
        ("经营现金流未明显背离利润", None if cash_profit_ratio is None else cash_profit_ratio >= 0.5),
    ]
    pe_risk_label = "TTM盈利口径" if pe_ttm_value is not None and pe_ttm_value <= 0 and latest_annual_profit is not None and latest_annual_profit > 0 else "PE异常"
    risk_grade_items = [
        ("未来解禁批次", None if lockup_unavailable else grade_lockup_count(len(upcoming_lockups)), 0.9),
        ("股东户数环比", grade_lower(to_float(latest_holder.get("change_ratio")), 5, 15), 0.7),
        (pe_risk_label, grade_positive_flag(quote.get("pe_ttm")), 0.6),
        ("年报盈利状态", grade_positive_flag(latest_annual_profit), 1.2),
        ("年报利润冲击", grade_profit_shock(latest_annual_profit_yoy), 1.0),
        ("现金流风险", grade_cash_profit_risk(cash_profit_ratio), 0.7),
    ]
    risk_score = weighted_grade([(score, weight) for _, score, weight in risk_grade_items])
    risk_alert = risk_alert_from_items(risk_grade_items)
    governance_card = governance_capital_card(
        income_statement,
        balance_sheet,
        cash_flow,
        extended,
        company_type_id,
    )

    return [
        {
            "id": "financial_resilience",
            "name": "财报抗压性",
            "method": f"类型化指标组合：{resilience_profile['name']}",
            "score": resilience_score,
            "confidence": confidence_from_data(resilience_available, len(resilience_profile["items"])),
            "metrics": resilience_metrics,
            "evidence": [
                f"公司类型：{company_type['name']}，{company_type['rationale']}。",
                f"抗压口径：{resilience_profile['name']}，使用指标：{resilience_item_text}。",
                f"指标权重：{resilience_weight_text}。",
                f"抗压现金流口径：多年平均经营现金流/净利润为 {safe_round(annual_cash_profit_avg) if annual_cash_profit_avg is not None else '待取数'}，最新年报为 {safe_round(cash_profit_ratio) if cash_profit_ratio is not None else '待取数'}。",
            ]
            + grade_notes([(label, score) for label, score, _ in resilience_grade_items]),
            "review_required": resilience_available < 3,
        },
        {
            "id": "growth",
            "name": "增长能力",
            "method": "类型化分档评分",
            "score": growth_score,
            "confidence": confidence_from_data(growth_available, 8),
            "metrics": {
                "十年营收CAGR": metric(revenue_long_cagr * 100 if revenue_long_cagr is not None else None, "%", source=long_growth_label),
                "十年净利润CAGR": metric(net_profit_long_cagr * 100 if net_profit_long_cagr is not None else None, "%", source=long_growth_label),
                "近三年营收CAGR": metric(revenue_cagr * 100 if revenue_cagr is not None else None, "%", source=recent_growth_label),
                "近三年净利润CAGR": metric(net_profit_cagr * 100 if net_profit_cagr is not None else None, "%", source=recent_growth_label),
                "营收趋势差": metric(trend_gap(revenue_cagr, revenue_long_cagr), "百分点", source=trend_growth_label),
                "净利趋势差": metric(trend_gap(net_profit_cagr, net_profit_long_cagr), "百分点", source=trend_growth_label),
                "营收正增长年占比": metric(revenue_growth_stability * 100 if revenue_growth_stability is not None else None, "%", source=annual_label),
                "净利正增长年占比": metric(profit_growth_stability * 100 if profit_growth_stability is not None else None, "%", source=annual_label),
            },
            "evidence": [
                f"公司类型：{company_type['name']}，同时看长期增长、近三年增长、趋势和稳定性。",
                f"营收 CAGR 阈值为 {safe_round(thresholds['revenue_cagr'] * 100)}%。",
            ]
            + growth_type_notes
            + grade_notes([(label, score) for label, score, _ in growth_grade_items]),
            "review_required": revenue_long_cagr is None and revenue_cagr is None,
        },
        {
            "id": "moat_proxy",
            "name": "护城河代理",
            "method": "类型化财务代理分档评分",
            "score": moat_score,
            "confidence": confidence_from_data(moat_available, 4),
            "metrics": {
                "多年平均毛利率": metric(annual_gross_margin_avg, "%", source=annual_label),
                "多年平均净利率": metric(annual_net_margin_avg, "%", source=annual_label),
                "最新年报ROE": metric(annual_roe_latest, "%", source=latest_annual_income_label),
                "多年现金利润比": metric(annual_cash_profit_avg, "倍", source=annual_label),
            },
            "evidence": [
                f"公司类型：{company_type['name']}，护城河代理使用年报/多年平均口径。",
                f"ROE 使用最新年报，不使用一季报；多年平均 ROE 为 {safe_round(annual_roe_avg)}%。",
                "真实护城河需要后续结合年报、公告、研报做 AI 证据评分。",
            ]
            + moat_type_notes
            + grade_notes([(label, score) for label, score, _ in moat_grade_items]),
            "review_required": True,
        },
        {
            "id": "valuation_safety",
            "name": "估值安全垫",
            "method": valuation_method.replace("规则", "分档"),
            "score": valuation_score,
            "confidence": confidence_from_data(valuation_available, len(valuation_components)),
            "metrics": {
                "PE TTM": metric(quote.get("pe_ttm"), "倍", source=quote_label),
                "PE历史分位": metric(pe_history_percentile, "%", source=pe_history.get("label", "")),
                "最新年报净利润": metric(
                    latest_annual_profit / 100000000 if latest_annual_profit is not None else None,
                    currency_amount_unit(latest_annual_income.get("_currency")),
                    source=latest_annual_income_label,
                ),
                "PB": metric(quote.get("pb"), "倍", source=quote_label),
                "股息率估算": metric(dividend_yield, "%", source="近12个月分红/现价"),
                "有效回购收益率": metric(buyback_yield, "%", source=shareholder_return.get("source", "")),
                "有效回购金额": metric(
                    effective_buyback_amount / 100000000 if effective_buyback_amount is not None else None,
                    currency_amount_unit(quote.get("currency")),
                    source=shareholder_return.get("source", ""),
                ),
                "股东现金回报率": metric(shareholder_cash_return_yield, "%", source="股息率 + 有效回购收益率"),
                pe_growth_ratio_label: metric(pe_growth_ratio, "倍", source=pe_growth_ratio_source),
                "PB/ROE": metric(pb_roe_ratio, "倍", source=latest_annual_income_label),
                "总市值": metric(
                    quote.get("market_cap_yi"),
                    currency_amount_unit(quote.get("currency")),
                    source=quote_label,
                ),
            },
            "valuation_components": valuation_components,
            "evidence": [
                f"公司类型：{company_type['name']}，PE 阈值为 {safe_round(thresholds['pe_max'])} 倍。",
                "估值只评价当前价格，不重复评价财务质量；缺失维度不扣分，权重按可用维度重新分配。",
                "前瞻估值暂由AI基于研报和最新报表解释，不使用未经结构化验证的预测数字参与规则分。",
                "股东现金回报使用股息率 + 有效回购收益率；计划型回购不计入，员工持股/股权激励用途只弱计入。",
            ]
            + valuation_redline_notes
            + grade_notes(valuation_note_items),
            "review_required": shareholder_cash_return_yield is None or profit_route_invalid,
        },
        governance_card,
        {
            "id": "risk",
            "name": "风险雷达",
            "method": "风险提示，不计入总分",
            "score": None,
            "risk_score": risk_score,
            "risk_level": risk_alert["level"],
            "risk_reasons": risk_alert["reasons"],
            "display_score": risk_alert["level"],
            "confidence": confidence_from_data(risk_available, 6),
            "metrics": {
                "未来解禁批次": {"value": "待取数" if lockup_unavailable else len(upcoming_lockups), "unit": "批" if not lockup_unavailable else "", "source": "未来120天"},
                "股东户数环比": metric(to_float(latest_holder.get("change_ratio")), "%", source=latest_holder.get("date", "")),
                "PE异常": {"value": "否" if quote.get("pe_ttm") is None or quote.get("pe_ttm") > 0 else "是", "unit": "", "source": quote_label},
                "年报净利润": metric(
                    latest_annual_profit / 100000000 if latest_annual_profit is not None else None,
                    currency_amount_unit(latest_annual_income.get("_currency")),
                    source=latest_annual_income_label,
                ),
                "年报净利增速": metric(latest_annual_profit_yoy * 100 if latest_annual_profit_yoy is not None else None, "%", source=latest_annual_income_label),
                "现金流风险": metric(cash_profit_ratio, "倍", source=f"{latest_annual_cash_label} / {latest_annual_income_label}"),
                "最新公告": {"value": latest_announcement.get("date") if latest_announcement else None, "unit": "", "source": latest_announcement.get("type", "") if latest_announcement else ""},
            },
            "evidence": [
                "风险模块只处理负面事件和红线信号，不重复给增长或护城河加分。",
                "未来 120 天解禁记录待取数。" if lockup_unavailable else f"未来 120 天解禁记录 {len(upcoming_lockups)} 条。",
            ]
            + ([f"风险提示：{'、'.join(risk_alert['reasons'])}"] if risk_alert["reasons"] else [])
            + grade_notes([(label, score) for label, score, _ in risk_grade_items]),
            "review_required": lockup_unavailable or bool(upcoming_lockups) or latest_annual_profit is None,
        },
        {
            "id": "ai_subjective",
            "name": "AI 主观评分",
            "method": "待接入",
            "score": None,
            "confidence": "低",
            "metrics": qualitative_metrics(qualitative),
            "evidence": qualitative["summary"][:2]
            + ["目标是评价真实护城河、管理层质量、行业格局和非标风险。"],
            "review_required": True,
        },
    ]


@dataclass
class ResearchBundle:
    quote: dict[str, Any]
    income_statement: list[dict[str, Any]]
    balance_sheet: list[dict[str, Any]]
    cash_flow: list[dict[str, Any]]
    extended_results: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        extended = {result["name"]: result["data"] for result in self.extended_results if result["ok"]}
        canonical_code = self.quote.get("canonical_code") or normalize_code(str(self.quote.get("code") or ""))
        company_type = classify_company(extended.get("company") or {}, extended.get("concepts") or {})
        scores = build_scorecards(
            self.quote,
            self.income_statement,
            self.balance_sheet,
            self.cash_flow,
            extended,
            company_type,
        )
        qualitative = build_qualitative_evidence(extended)
        risk_card = next((card for card in scores if card.get("id") == "risk"), {})
        numeric_scores = [card for card in scores if isinstance(card.get("score"), int)]
        short_flags = shortboard_flags(scores)
        total_weight = sum(company_type["weights"].get(card["id"], 1.0) for card in numeric_scores)
        total_score = (
            safe_round(
                sum(card["score"] * company_type["weights"].get(card["id"], 1.0) for card in numeric_scores)
                / total_weight,
                1,
            )
            if total_weight
            else None
        )
        status = [
            {
                "name": result["name"],
                "label": CACHE_LABELS.get(result["name"], result["name"]),
                "ok": result["ok"],
                "error": result["error"],
                "cached": result.get("cached", False),
                "cache_stale": result.get("cache_stale", False),
                "fallback": result.get("fallback", False),
                "as_of": result.get("as_of"),
            }
            for result in self.extended_results
        ]
        status_by_name = {item["name"]: item for item in status}
        core_missing = [name for name in CORE_SOURCE_NAMES if not status_by_name.get(name, {}).get("ok")]
        core_ready = not core_missing
        readiness = {
            "core_ready": core_ready,
            "core_missing": core_missing,
            "core_missing_labels": [CACHE_LABELS.get(name, name) for name in core_missing],
            "ok_count": sum(1 for item in status if item["ok"]),
            "total_count": len(status),
            "progress_percent": safe_round(sum(1 for item in status if item["ok"]) / len(status) * 100 if status else 0, 0),
        }
        display_score = total_score if core_ready else None
        display_conclusion = research_conclusion(display_score, len(numeric_scores), short_flags) if core_ready else "建档中，核心数据未齐"

        return {
            "code": canonical_code,
            "quote": self.quote,
            "company": extended.get("company") or {},
            "company_type": {
                "id": company_type["id"],
                "name": company_type["name"],
                "rationale": company_type["rationale"],
                "weights": company_type["weights"],
            },
            "scores": scores,
            "short_flags": short_flags,
            "risk_alert": {
                "level": risk_card.get("risk_level") or risk_card.get("display_score") or "待确认",
                "score": risk_card.get("risk_score"),
                "reasons": risk_card.get("risk_reasons") or [],
            },
            "raw_total_score": total_score,
            "total_score": display_score,
            "conclusion": display_conclusion,
            "readiness": readiness,
            "latest_financials": latest_financials(self.income_statement, self.balance_sheet, self.cash_flow),
            "latest_period_financials": latest_period_financials(
                extended.get("quarterly_income_statement") or [],
                extended.get("quarterly_balance_sheet") or [],
                extended.get("quarterly_cash_flow") or [],
            ),
            "valuation_history": pe_history_summary(extended.get("pe_history") or [], self.quote.get("pe_ttm")),
            "data_dates": data_dates(
                self.quote,
                self.income_statement,
                self.balance_sheet,
                self.cash_flow,
                extended,
            ),
            "statements": {
                "income_statement": self.income_statement,
                "balance_sheet": self.balance_sheet,
                "cash_flow": self.cash_flow,
                "quarterly_income_statement": extended.get("quarterly_income_statement") or [],
                "quarterly_balance_sheet": extended.get("quarterly_balance_sheet") or [],
                "quarterly_cash_flow": extended.get("quarterly_cash_flow") or [],
            },
            "external": {
                "financial_indicators": extended.get("financial_indicators") or {},
                "concepts": extended.get("concepts") or {"total": 0, "boards": [], "tags": []},
                "reports": extended.get("reports") or [],
                "dividends": extended.get("dividends") or [],
                "holders": extended.get("holders") or [],
                "lockup": extended.get("lockup") or {"history": [], "upcoming": []},
                "announcements": extended.get("announcements") or [],
                "news": extended.get("news") or [],
                "margin": extended.get("margin") or [],
                "block_trades": extended.get("block_trades") or [],
            },
            "qualitative_evidence": qualitative,
            "data_status": status,
            "model_notes": [
                "财务体检使用规则评分，强调可复现。",
                "护城河代理只看财务表现，真实护城河留给 AI 证据评分。",
                "总分是研究排序工具，不是投资建议。",
            ],
        }


def latest_financials(
    income_statement: list[dict[str, Any]],
    balance_sheet: list[dict[str, Any]],
    cash_flow: list[dict[str, Any]],
) -> dict[str, Any]:
    revenue = latest_value(income_statement, "营业收入")
    net_profit = first_existing(income_statement, ["归属于母公司所有者的净利润", "净利润"])
    operating_cash_flow = latest_value(cash_flow, "经营活动产生的现金流量净额")
    total_assets = latest_value(balance_sheet, "资产总计")
    total_liabilities = latest_value(balance_sheet, "负债合计")
    return {
        "revenue": safe_round(revenue, 0),
        "net_profit": safe_round(net_profit, 0),
        "operating_cash_flow": safe_round(operating_cash_flow, 0),
        "total_assets": safe_round(total_assets, 0),
        "total_liabilities": safe_round(total_liabilities, 0),
    }


def latest_period_financials(
    income_statement: list[dict[str, Any]],
    balance_sheet: list[dict[str, Any]],
    cash_flow: list[dict[str, Any]],
) -> dict[str, Any]:
    income = income_statement[0] if income_statement else {}
    balance = balance_sheet[0] if balance_sheet else {}
    cash = cash_flow[0] if cash_flow else {}
    report_date = max(
        (
            str(row.get("report_date") or "")
            for row in (income, balance, cash)
            if row
        ),
        default="",
    )
    fiscal_period = (
        income.get("_fiscal_period")
        or balance.get("_fiscal_period")
        or cash.get("_fiscal_period")
    )
    net_profit = first_existing(
        [income],
        ["归属于母公司所有者的净利润", "净利润"],
    )
    return {
        "report_date": report_date or None,
        "fiscal_year": income.get("_fiscal_year") or balance.get("_fiscal_year"),
        "fiscal_period": fiscal_period,
        "cumulative": fiscal_period in {"Q1", "Q2", "Q3"},
        "revenue": safe_round(to_float(income.get("营业收入")), 0),
        "net_profit": safe_round(net_profit, 0),
        "operating_cash_flow": safe_round(
            to_float(cash.get("经营活动产生的现金流量净额")),
            0,
        ),
        "total_assets": safe_round(to_float(balance.get("资产总计")), 0),
        "total_liabilities": safe_round(to_float(balance.get("负债合计")), 0),
        "source": "fuyao" if report_date else None,
    }


def data_dates(
    quote: dict[str, Any],
    income_statement: list[dict[str, Any]],
    balance_sheet: list[dict[str, Any]],
    cash_flow: list[dict[str, Any]],
    extended: dict[str, Any],
) -> dict[str, Any]:
    reports = extended.get("reports") or []
    announcements = extended.get("announcements") or []
    dividends = extended.get("dividends") or []
    holders = extended.get("holders") or []
    lockup = extended.get("lockup") or {}
    pe_history = extended.get("pe_history") or []
    news = extended.get("news") or []
    margin = extended.get("margin") or []
    block_trades_data = extended.get("block_trades") or []
    quarterly_income = extended.get("quarterly_income_statement") or []
    financial_indicators = extended.get("financial_indicators") or {}
    return {
        "quote_as_of": quote.get("as_of"),
        "income_statement": income_statement[0].get("report_date") if income_statement else None,
        "balance_sheet": balance_sheet[0].get("report_date") if balance_sheet else None,
        "cash_flow": cash_flow[0].get("report_date") if cash_flow else None,
        "latest_quarterly_statement": (
            quarterly_income[0].get("report_date") if quarterly_income else None
        ),
        "latest_financial_indicator": financial_indicators.get("latest_report"),
        "latest_report": reports[0].get("publish_date") if reports else None,
        "latest_announcement": announcements[0].get("date") if announcements else None,
        "latest_dividend": dividends[0].get("date") if dividends else None,
        "latest_holder": holders[0].get("date") if holders else None,
        "latest_lockup": (lockup.get("history") or [{}])[0].get("date") if lockup.get("history") else None,
        "latest_pe_history": pe_history[0].get("date") if pe_history else None,
        "latest_news": news[0].get("date") if news else None,
        "latest_margin": margin[0].get("date") if margin else None,
        "latest_block_trade": block_trades_data[0].get("date") if block_trades_data else None,
    }


SHORTBOARD_MODULE_NAMES = {
    "financial_resilience": "抗压短板",
    "growth": "增长短板",
    "moat_proxy": "质量短板",
    "valuation_safety": "估值短板",
    "risk": "风险红线",
}


REDLINE_RISK_LABELS = {"PE异常", "年报盈利状态"}
HIGH_RISK_LABELS = {"年报利润冲击", "现金流风险", "信用减值/营收", "资产/权益"}
OBSERVATION_RISK_LABELS = {"股东户数环比", "未来解禁批次", "TTM盈利口径"}


def risk_alert_from_items(items: list[tuple[str, int | None, float]]) -> dict[str, Any]:
    valid_items = [(label, score) for label, score, _ in items if isinstance(score, int)]
    if not valid_items:
        return {"level": "待确认", "reasons": []}

    redline_items = [
        (label, score)
        for label, score in valid_items
        if label in REDLINE_RISK_LABELS and score <= LOW_MODULE_THRESHOLD
    ]
    high_items = [
        (label, score)
        for label, score in valid_items
        if label in HIGH_RISK_LABELS and score <= LOW_MODULE_THRESHOLD
    ]
    watch_items = [
        (label, score)
        for label, score in valid_items
        if score <= 6 or (label in OBSERVATION_RISK_LABELS and score <= LOW_MODULE_THRESHOLD)
    ]

    if redline_items:
        level = "红线风险"
        reason_items = redline_items
    elif high_items:
        level = "高风险"
        reason_items = high_items
    elif watch_items:
        level = "关注"
        reason_items = watch_items
    else:
        level = "无明显风险"
        reason_items = []

    return {
        "level": level,
        "reasons": [f"{label}{score}分" for label, score in reason_items[:3]],
    }


def risk_level_from_score(score: int | None) -> str:
    if score is None:
        return "待确认"
    if score <= LOW_MODULE_THRESHOLD:
        return "红线风险"
    if score <= 6:
        return "高风险"
    if score <= 8:
        return "关注"
    return "无明显风险"


def shortboard_flags(score_cards: list[dict[str, Any]]) -> list[str]:
    flags: list[str] = []
    for card in score_cards:
        card_id = card.get("id")
        if card_id == "risk":
            if card.get("risk_level") == "红线风险":
                flags.append(SHORTBOARD_MODULE_NAMES.get(card_id, "风险红线"))
            continue
        score = card.get("risk_score") if card_id == "risk" else card.get("score")
        if card_id == "ai_subjective" or not isinstance(score, int):
            continue
        if score <= LOW_MODULE_THRESHOLD:
            flags.append(SHORTBOARD_MODULE_NAMES.get(card_id, f"{card.get('name', card_id)}短板"))
    return flags


def research_conclusion(score: float | None, scored_modules: int, flags: list[str] | None = None) -> str:
    if score is None or scored_modules < 3:
        return "数据不足，暂不评级"
    short_flags = flags or []
    if score >= HIGH_SCORE_THRESHOLD:
        conclusion = "值得跟踪" if short_flags else "值得重点研究"
    elif score >= WATCH_SCORE_THRESHOLD:
        conclusion = "值得跟踪"
    elif score >= NEUTRAL_SCORE_THRESHOLD:
        conclusion = "中性观察"
    else:
        conclusion = "谨慎，需人工复核"
    if "风险红线" in short_flags and conclusion in ("值得重点研究", "值得跟踪"):
        conclusion = "中性观察"
    if short_flags:
        visible_flags = short_flags[:2]
        if "风险红线" in short_flags and "风险红线" not in visible_flags:
            visible_flags = [visible_flags[0], "风险红线"] if visible_flags else ["风险红线"]
        return f"{conclusion}（{'、'.join(visible_flags)}）"
    return conclusion


def ai_config(*, model_override: str | None = None) -> dict[str, Any]:
    api_key = os.getenv("AI_API_KEY") or os.getenv("OPENAI_API_KEY")
    base_url = (os.getenv("AI_BASE_URL") or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    model = model_override or os.getenv("AI_MODEL") or "gpt-4o-mini"
    return {
        "configured": bool(api_key),
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
    }


def ai_subjective_config() -> dict[str, Any]:
    return ai_config(model_override=os.getenv("AI_SUBJECTIVE_MODEL") or "deepseek-v4-pro")


def compact_metric_payload(metrics: dict[str, Any], *, limit: int = 8) -> dict[str, Any]:
    compact: dict[str, Any] = {}
    for key, item in list((metrics or {}).items())[:limit]:
        if isinstance(item, dict):
            compact[key] = {
                "value": item.get("value"),
                "unit": item.get("unit", ""),
                "source": item.get("source", ""),
            }
        else:
            compact[key] = item
    return compact


def ai_research_payload(research: dict[str, Any]) -> dict[str, Any]:
    score_cards = []
    for card in research.get("scores") or []:
        if card.get("id") == "ai_subjective":
            continue
        score_cards.append(
            {
                "id": card.get("id"),
                "name": card.get("name"),
                "method": card.get("method"),
                "score": card.get("score"),
                "display_score": card.get("display_score"),
                "risk_level": card.get("risk_level"),
                "risk_reasons": card.get("risk_reasons") or [],
                "confidence": card.get("confidence"),
                "metrics": compact_metric_payload(card.get("metrics") or {}),
                "evidence": (card.get("evidence") or [])[:6],
            }
        )
    return {
        "company": {
            "code": (research.get("quote") or {}).get("code"),
            "name": (research.get("quote") or {}).get("name"),
            "type": research.get("company_type", {}).get("name"),
            "type_rationale": research.get("company_type", {}).get("rationale"),
        },
        "total_score": research.get("total_score"),
        "conclusion": research.get("conclusion"),
        "short_flags": research.get("short_flags") or [],
        "risk_alert": research.get("risk_alert") or {},
        "data_dates": research.get("data_dates") or {},
        "valuation_history": research.get("valuation_history") or {},
        "scores": score_cards,
    }


def ai_payload_signature(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def ai_explanation_prompt(payload: dict[str, Any]) -> list[dict[str, str]]:
    system = (
        "你是公司研究平台的财务解释助手。你只能解释规则评分，不得重新打分，不得修改分数，"
        "不得给出买入/卖出指令。回答必须基于输入指标，避免编造输入中没有的数据。"
        "输出必须是严格 JSON，不要使用 Markdown。"
    )
    user = {
        "task": "请解释当前规则评分结果。",
        "output_schema": {
            "overall": "一句话总结，60字以内",
            "module_explanations": [
                {
                    "id": "模块id",
                    "title": "模块名",
                    "summary": "一句话解释该模块分数",
                    "supports": ["主要支撑项，最多3条"],
                    "drags": ["主要拖累项，最多3条"],
                    "review_points": ["需要人工复核点，最多2条"],
                }
            ],
            "watch_points": ["全局需要继续研究的问题，最多4条"],
        },
        "rules": [
            "分数和评级以输入为准，不得改分。",
            "风险模块只解释风险提示，不参与总分。",
            "如果数据缺失，要明确说缺失，而不是推断。",
            "语言要直接、具体，避免空话。",
        ],
        "score_policy": {
            "scored_dimensions": ["moat", "industry", "management", "execution"],
            "alert_only_dimensions": ["risk"],
            "note": "risk/非财务风险只作为风险提示输出，不参与overall_score，不应作为第五个评分维度展示。",
        },
        "payload": payload,
    }
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]


def parse_ai_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        parsed = json.loads(cleaned)
    except Exception:
        return {
            "overall": cleaned[:300],
            "module_explanations": [],
            "watch_points": ["AI 返回内容不是标准 JSON，已按原文展示摘要。"],
        }
    if not isinstance(parsed, dict):
        return {"overall": str(parsed)[:300], "module_explanations": [], "watch_points": []}
    parsed = unwrap_embedded_ai_json(parsed)
    parsed.setdefault("overall", "")
    parsed.setdefault("module_explanations", [])
    parsed.setdefault("watch_points", [])
    return parsed


def parse_json_object_text(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    if not (cleaned.startswith("{") and cleaned.endswith("}")):
        return None
    try:
        parsed = json.loads(cleaned)
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None


def has_meaningful_ai_value(value: Any) -> bool:
    if value in (None, "", [], {}):
        return False
    if isinstance(value, dict):
        return any(has_meaningful_ai_value(item) for item in value.values())
    if isinstance(value, list):
        return any(has_meaningful_ai_value(item) for item in value)
    return True


def unwrap_embedded_ai_json(parsed: dict[str, Any]) -> dict[str, Any]:
    """Handle model responses that put the real JSON object inside a string field."""
    for key in ("overall", "content", "result", "data"):
        embedded = parse_json_object_text(parsed.get(key))
        if not embedded:
            continue
        merged = dict(embedded)
        for outer_key, outer_value in parsed.items():
            if outer_key == key:
                continue
            if has_meaningful_ai_value(outer_value) and outer_key not in merged:
                merged[outer_key] = outer_value
        return merged
    return parsed


def ai_http_error_message(status: int, body: str) -> str:
    error_message = ""
    error_code = ""
    error_type = ""
    try:
        parsed = json.loads(body)
        error = parsed.get("error") if isinstance(parsed, dict) else None
        if isinstance(error, dict):
            error_message = str(error.get("message") or "")
            error_code = str(error.get("code") or "")
            error_type = str(error.get("type") or "")
    except Exception:
        error_message = body.strip()

    lower_detail = " ".join([error_message, error_code, error_type]).lower()
    detail = f"（{error_message[:180]}）" if error_message else ""
    if status == 401:
        return f"AI 接口认证失败：API key 无效或没有正确加载。请重新检查 AI_API_KEY。{detail}"
    if status == 403:
        return f"AI 接口无权限：当前 key 或项目没有调用该模型的权限。{detail}"
    if status == 404:
        return f"AI 模型不存在或不可用：请检查 AI_MODEL 是否填对。当前模型可能没有权限或名称不正确。{detail}"
    if status == 429:
        if "insufficient_quota" in lower_detail or "quota" in lower_detail or "billing" in lower_detail:
            return f"AI 接口额度不足或计费未开通：请检查 OpenAI Platform 的 Billing / Usage。{detail}"
        return f"AI 接口被限流：请求过快或当前额度暂时不可用，请稍后重试。{detail}"
    if status >= 500:
        return f"AI 服务暂时异常：OpenAI 返回 {status}，稍后重试。{detail}"
    return f"AI 接口请求失败：OpenAI 返回 {status}。{detail}"


def call_ai_messages(
    messages: list[dict[str, str]],
    *,
    timeout: int = 45,
    config: dict[str, Any] | None = None,
    extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config = config or ai_config()
    if not config["configured"]:
        raise RuntimeError("未配置 AI_API_KEY。请先在环境变量中配置 AI_API_KEY；如使用非 OpenAI 兼容服务，再配置 AI_BASE_URL 和 AI_MODEL。")
    body = {
        "model": config["model"],
        "messages": messages,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    if extra_body:
        body.update(extra_body)
    request_data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    text = ""
    last_error: Exception | None = None
    for attempt in range(3):
        request = urllib.request.Request(
            f"{config['base_url']}/chat/completions",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {config['api_key']}",
            },
            data=request_data,
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                text = response.read().decode("utf-8", errors="ignore")
            break
        except urllib.error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="ignore")
            if attempt < 2 and (exc.code == 429 or exc.code >= 500):
                last_error = RuntimeError(ai_http_error_message(exc.code, error_body))
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(ai_http_error_message(exc.code, error_body)) from exc
        except urllib.error.URLError as exc:
            last_error = RuntimeError(f"AI 接口连接失败：{exc.reason}")
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise last_error from exc
        except Exception as exc:
            last_error = RuntimeError(f"AI 接口请求失败：{exc}")
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise last_error from exc
    if not text:
        raise last_error or RuntimeError("AI 接口未返回有效内容")
    data = json.loads(text)
    content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("AI 接口未返回有效内容")
    return parse_ai_json(content)


def call_ai_chat(payload: dict[str, Any]) -> dict[str, Any]:
    return call_ai_messages(ai_explanation_prompt(payload), timeout=45)


def event_evidence_categories(item: dict[str, Any]) -> list[str]:
    text = f"{item.get('category') or ''} {item.get('title') or ''} {item.get('detail') or ''}"
    categories: set[str] = set()
    if any(token in text for token in ["分红", "回购", "股权激励", "资本开支", "并购", "对外投资", "股东回报", "董事会", "高管", "薪酬", "治理"]):
        categories.add("management")
    if any(token in text for token in ["诉讼", "处罚", "监管", "问询", "担保", "质押", "减持", "解禁", "违约", "立案", "风险", "大宗交易", "融资融券", "融券"]):
        categories.add("risk")
    if any(token in text for token in ["股东户数", "筹码", "订单", "合同", "产能", "渠道", "库存", "销售", "客户", "供应商", "融资余额", "新闻线索"]):
        categories.add("execution")
    if any(token in text for token in ["行业", "价格", "需求", "竞争", "政策", "市场"]):
        categories.add("industry")
    if any(token in text for token in ["品牌", "专利", "技术", "资源", "牌照", "定价权", "市占率", "核心竞争力"]):
        categories.add("moat")
    if item.get("sentiment") == "risk":
        categories.add("risk")
    return sorted(categories)


def coverage_level_with_events(item: dict[str, Any]) -> str:
    total = int(item.get("total") or 0)
    annual_count = int(item.get("annual") or 0)
    research_count = int(item.get("research") or 0)
    source_count = int(item.get("source_count") or 0)
    event_count = int(item.get("event") or 0)
    base = evidence_coverage_level(total, annual_count, research_count, source_count)
    if base == "充足":
        return base
    if event_count >= 4 and total >= 12 and source_count >= 3:
        return "充足"
    if base in ("不足", "偏少") and (event_count >= 2 or total >= 8) and source_count >= 2:
        return "一般"
    return base


def merge_event_coverage(coverage: dict[str, Any], event_materials: dict[str, Any] | None) -> dict[str, Any]:
    merged = {key: dict(value or {}) for key, value in coverage.items()}
    source_sets: dict[str, set[str]] = {key: set() for key in merged}
    for item in (event_materials or {}).get("items") or []:
        event_categories = event_evidence_categories(item)
        if not event_categories:
            continue
        for category_id in event_categories:
            if category_id not in merged:
                continue
            bucket = merged[category_id]
            bucket["event"] = int(bucket.get("event") or 0) + 1
            bucket["total"] = int(bucket.get("total") or 0) + 1
            source_sets[category_id].add(str(item.get("source") or "事件材料"))
    for category_id, bucket in merged.items():
        if source_sets.get(category_id):
            bucket["source_count"] = int(bucket.get("source_count") or 0) + len(source_sets[category_id])
        else:
            bucket["event"] = int(bucket.get("event") or 0)
        bucket["level"] = coverage_level_with_events(bucket)
    return merged


GROWTH_TABLE_KEYWORDS = [
    "主营业务分产品",
    "主营业务分行业",
    "主营业务分销售模式",
    "分产品",
    "营业收入",
    "毛利率",
    "收入构成",
    "产品结构",
    "盈利预测",
    "财务摘要和估值指标",
    "增长率(%)",
    "增长率（%）",
]

VALUATION_TABLE_KEYWORDS = [
    "盈利预测和财务指标",
    "盈利预测与估值",
    "盈利预测",
    "主要财务指标预测",
    "每股收益(EPS)",
    "每股收益（EPS）",
    "每股净资产",
    "目标价",
]


def growth_table_snippets_from_documents(documents: dict[str, Any], *, limit: int = 8) -> list[dict[str, Any]]:
    snippets: list[dict[str, Any]] = []
    seen: set[str] = set()
    used_positions: dict[str, list[int]] = {}
    for doc in documents.get("documents") or []:
        text = str(doc.get("text") or "")
        if not text:
            continue
        doc_key = str(doc.get("title") or doc.get("source") or doc.get("kind") or "")
        used_positions.setdefault(doc_key, [])
        doc_added = 0
        max_per_doc = 1 if doc.get("kind") == "annual_report" else 2
        for keyword in GROWTH_TABLE_KEYWORDS:
            search_from = 0
            while len(snippets) < limit and doc_added < max_per_doc:
                pos = text.find(keyword, search_from)
                if pos < 0:
                    break
                search_from = pos + len(keyword)
                if any(abs(pos - used) < 1600 for used in used_positions[doc_key]):
                    continue
                start = max(0, pos - 300)
                end = min(len(text), pos + 1200)
                snippet = compact_whitespace(text[start:end])
                key = snippet[:180]
                if key in seen:
                    continue
                seen.add(key)
                used_positions[doc_key].append(pos)
                doc_added += 1
                snippets.append(
                    {
                        "document_kind": doc.get("kind"),
                        "document_title": doc.get("title"),
                        "document_date": doc.get("date"),
                        "source": doc.get("source"),
                        "keyword": keyword,
                        "snippet": snippet[:1200],
                    }
                )
                break
            if len(snippets) >= limit:
                break
            if doc_added >= max_per_doc:
                break
        if len(snippets) >= limit:
            break
    return snippets


def valuation_table_snippets_from_documents(
    documents: dict[str, Any],
    *,
    limit: int = 8,
) -> list[dict[str, Any]]:
    snippets: list[dict[str, Any]] = []
    seen: set[str] = set()
    used_positions: dict[str, list[int]] = {}
    for doc in documents.get("documents") or []:
        if doc.get("kind") not in {"research_report", "latest_periodic_report"}:
            continue
        text = str(doc.get("text") or "")
        if not text:
            continue
        doc_key = str(doc.get("title") or doc.get("source") or doc.get("kind") or "")
        used_positions.setdefault(doc_key, [])
        doc_added = 0
        max_per_doc = 2 if doc.get("kind") == "research_report" else 1
        for keyword in VALUATION_TABLE_KEYWORDS:
            search_from = 0
            while len(snippets) < limit and doc_added < max_per_doc:
                pos = text.find(keyword, search_from)
                if pos < 0:
                    break
                search_from = pos + len(keyword)
                if any(abs(pos - used) < 1400 for used in used_positions[doc_key]):
                    continue
                start = max(0, pos - 260)
                end = min(len(text), pos + 1500)
                snippet = compact_whitespace(text[start:end])
                key = snippet[:200]
                if key in seen:
                    continue
                seen.add(key)
                used_positions[doc_key].append(pos)
                doc_added += 1
                snippets.append(
                    {
                        "document_kind": doc.get("kind"),
                        "document_title": doc.get("title"),
                        "document_date": doc.get("date"),
                        "source": doc.get("source"),
                        "keyword": keyword,
                        "snippet": snippet[:1400],
                    }
                )
                break
            if len(snippets) >= limit or doc_added >= max_per_doc:
                break
        if len(snippets) >= limit:
            break
    return snippets


def ai_evidence_payload(documents: dict[str, Any], *, event_materials: dict[str, Any] | None = None, per_category: int = 20) -> dict[str, Any]:
    summary = documents.get("summary") or {}
    evidence_summary = documents.get("evidence_summary") or {}
    labels = evidence_summary.get("labels") or {}
    coverage = merge_event_coverage(evidence_summary.get("coverage") or {}, event_materials)
    examples: dict[str, list[dict[str, Any]]] = evidence_summary.get("examples") or {}
    candidates: list[dict[str, Any]] = []
    annual_topics: list[dict[str, Any]] = []
    research_topics: list[dict[str, Any]] = []
    for doc in documents.get("documents") or []:
        if doc.get("kind") in ("annual_report", "latest_periodic_report"):
            for topic in doc.get("annual_topics") or []:
                snippets = topic.get("snippets") or []
                annual_topics.append(
                    {
                        "document_kind": doc.get("kind"),
                        "document_title": doc.get("title"),
                        "document_date": doc.get("date"),
                        "source": doc.get("source"),
                        "id": topic.get("id"),
                        "name": topic.get("name"),
                        "coverage": topic.get("coverage"),
                        "hit_count": topic.get("hit_count"),
                        "snippets": [
                            {
                                "keyword": snippet.get("keyword"),
                                "snippet": snippet.get("snippet"),
                            }
                            for snippet in snippets[:4]
                        ],
                    }
                )
        elif doc.get("kind") == "research_report":
            for topic in doc.get("research_topics") or []:
                snippets = topic.get("snippets") or []
                if not snippets:
                    continue
                research_topics.append(
                    {
                        "document_title": doc.get("title"),
                        "document_date": doc.get("date"),
                        "source": doc.get("source"),
                        "id": topic.get("id"),
                        "name": topic.get("name"),
                        "coverage": topic.get("coverage"),
                        "hit_count": topic.get("hit_count"),
                        "snippets": [
                            {
                                "keyword": snippet.get("keyword"),
                                "snippet": snippet.get("snippet"),
                            }
                            for snippet in snippets[:3]
                        ],
                    }
                )
    for category_id, label in labels.items():
        for item in (examples.get(category_id) or [])[:per_category]:
            candidates.append(
                {
                    "category": category_id,
                    "category_name": label,
                    "document_kind": item.get("document_kind"),
                    "document_title": item.get("document_title"),
                    "document_date": item.get("document_date"),
                    "section_name": item.get("section_name"),
                    "keyword": item.get("keyword"),
                    "snippet": item.get("snippet"),
                }
            )
    return {
        "code": documents.get("code"),
        "document_summary": {
            "total": summary.get("total"),
            "text_ready": summary.get("text_ready"),
            "annual_reports": summary.get("annual_reports"),
            "latest_periodic_reports": summary.get("latest_periodic_reports"),
            "research_reports": summary.get("research_reports"),
            "announcement_reports": summary.get("announcement_reports"),
            "sections": summary.get("sections"),
            "candidate_evidence": summary.get("evidence"),
        },
        "categories": labels,
        "coverage": coverage,
        "annual_topics": annual_topics,
        "research_topic_summary": documents.get("research_topic_summary") or {},
        "research_topics": research_topics[:40],
        "growth_table_snippets": growth_table_snippets_from_documents(documents),
        "valuation_table_snippets": valuation_table_snippets_from_documents(documents),
        "event_materials": event_materials or {"items": [], "counts": {}, "total": 0},
        "candidates": candidates,
    }


def ai_evidence_review_prompt(payload: dict[str, Any]) -> list[dict[str, str]]:
    system = (
        "你是公司研究平台的证据审稿助手。你的任务不是给投资建议，也不是修改财务规则分，"
        "而是审查候选证据是否真的能支持后续主观评分。只能依据输入候选证据判断，"
        "不要补充输入之外的事实。输出必须是严格 JSON，不要使用 Markdown。"
    )
    user = {
        "task": "请清洗并分级候选证据。",
        "output_schema": {
            "overall": "一句话说明证据质量，80字以内",
            "categories": [
                {
                    "id": "类别id",
                    "name": "类别名",
                    "evidence_strength": "1-5整数，表示该类别证据对后续主观评分的可用程度",
                    "conclusion": "一句话说明这类证据目前支持什么判断",
                    "positive": ["正面有效证据摘要，最多3条"],
                    "negative": ["负面有效证据摘要，最多3条"],
                    "neutral": ["中性或背景证据摘要，最多2条"],
                    "noise": ["误召回或信息量低的证据说明，最多2条"],
                    "selected_evidence": [
                        {
                            "snippet": "原候选证据中的关键片段，不要改写成长文",
                            "direction": "positive/negative/neutral/noise",
                            "importance": "1-5整数",
                            "reason": "为什么保留或剔除"
                        }
                    ],
                }
            ],
            "watch_points": ["仍需补充核验的问题，最多5条"],
        },
        "rules": [
            "证据强度不是公司质量分，只代表材料是否足够支持判断。",
            "必须参考 payload.coverage。覆盖度为“不足”或“偏少”的类别，应降低置信度并说明证据缺口；不要仅因材料数量少就机械压低证据强度。",
            "必须优先参考 payload.annual_topics 中的年报事实；年报专题能直接支持判断时，优先级高于研报观点。",
            "payload.research_topics 是研报精读结果，用来识别外部观点、盈利预测、风险假设、催化剂和多篇研报共识。",
            "payload.event_materials 是公告、分红、股东户数、解禁等事件材料；非财务风险和资本配置判断必须优先检查这些事件。",
            "如果 candidates 中存在 document_kind=announcement 的公告原文证据，优先级高于 event_materials 中的标题级线索。",
            "新增事件材料只增加材料覆盖，不应反向惩罚 evidence_strength；如果事件材料只是中性或普通事项，可以说明结论有限，但不要因此下调材料强度。",
            "出现风险词不等于负面，必须结合片段含义判断。",
            "券商研报观点可以作为参考，但年报事实优先。",
            "多来源一致的事实或判断，重要性高于单一研报观点。",
            "广告式、模板式、缺少具体事实的片段应标为 noise 或 neutral。",
            "不得在 conclusion 或 reason 中新增候选证据没有出现的具体事件，例如回购、处罚、诉讼、减持、质押、担保、问询等。",
            "如果某类证据不足，evidence_strength 给低分，并说明缺口。",
        ],
        "payload": payload,
    }
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]


def bounded_int(value: Any, default: int, low: int, high: int) -> int:
    try:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("non-finite score")
        parsed = math.floor(number + 0.5) if number >= 0 else math.ceil(number - 0.5)
    except Exception:
        parsed = default
    return max(low, min(high, parsed))


MATERIAL_EVENT_GUARD_KEYWORDS = [
    "回购",
    "处罚",
    "诉讼",
    "仲裁",
    "减持",
    "增持",
    "质押",
    "解禁",
    "关联交易",
    "担保",
    "股权激励",
    "员工持股",
    "并购",
    "收购",
    "问询",
    "立案",
    "融资",
    "融券",
    "大宗交易",
    "ESG",
    "提价",
    "地缘政治",
    "国际贸易",
    "监管环境",
    "出口管制",
    "制裁",
    "生物安全",
    "生物安全法案",
    "BIOSECURE",
    "美国",
]


def support_text_by_category(payload: dict[str, Any]) -> dict[str, str]:
    support: dict[str, list[str]] = {str(category_id): [] for category_id in (payload.get("categories") or {})}
    for item in payload.get("candidates") or []:
        category_id = str(item.get("category") or "")
        if category_id in support:
            support[category_id].append(
                " ".join(
                    str(item.get(key) or "")
                    for key in ["document_title", "section_name", "keyword", "snippet"]
                )
            )
    for item in (payload.get("event_materials") or {}).get("items") or []:
        event_categories = event_evidence_categories(item)
        text = " ".join(str(item.get(key) or "") for key in ["category", "title", "detail", "source"])
        for category_id in event_categories:
            if category_id in support:
                support[category_id].append(text)
    return {category_id: "\n".join(parts) for category_id, parts in support.items()}


def unsupported_guard_keywords(text: str, support_text: str) -> list[str]:
    unsupported = [keyword for keyword in MATERIAL_EVENT_GUARD_KEYWORDS if keyword in text and keyword not in support_text]
    if "回购" in text:
        valid_buyback_support = any(phrase in support_text for phrase in ["回购完成", "完成回购", "实施回购", "回购股份方案", "股份回购", "回购注销", "已回购"])
        weak_buyback_only = "回购专用证券账户" in support_text and not valid_buyback_support
        if weak_buyback_only or not valid_buyback_support:
            unsupported.append("回购")
    return sorted(set(unsupported))


def strip_unsupported_event_claims(text: str, support_text: str, fallback: str) -> str:
    value = str(text or "")
    unsupported = unsupported_guard_keywords(value, support_text)
    if not unsupported:
        return value[:180]
    pieces = re.split(r"(?<=[。；;])", value)
    kept = [piece for piece in pieces if piece.strip() and not any(keyword in piece for keyword in unsupported)]
    cleaned = "".join(kept).strip()
    return (cleaned or fallback)[:180]


def normalize_ai_evidence_review(raw: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    labels = payload.get("categories") or {}
    coverage = payload.get("coverage") or {}
    support_by_category = support_text_by_category(payload)
    raw_categories = raw.get("categories") if isinstance(raw.get("categories"), list) else []
    by_id = {
        str(item.get("id")): item
        for item in raw_categories
        if isinstance(item, dict) and item.get("id")
    }
    categories: list[dict[str, Any]] = []
    for category_id, name in labels.items():
        item = by_id.get(str(category_id), {})
        coverage_item = coverage.get(category_id) or {}
        support_text = support_by_category.get(str(category_id), "")
        ai_strength = bounded_int(item.get("evidence_strength"), 1, 1, 5)
        selected = item.get("selected_evidence") if isinstance(item.get("selected_evidence"), list) else []
        conclusion = strip_unsupported_event_claims(
            str(item.get("conclusion") or ""),
            support_text,
            "当前材料覆盖已整理，具体事项以下方证据片段为准。",
        )
        categories.append(
            {
                "id": category_id,
                "name": item.get("name") or name,
                "coverage": coverage_item,
                "evidence_strength": ai_strength,
                "ai_evidence_strength": ai_strength,
                "conclusion": conclusion or "证据不足，需人工复核",
                "positive": [str(x)[:160] for x in (item.get("positive") or [])[:3]],
                "negative": [str(x)[:160] for x in (item.get("negative") or [])[:3]],
                "neutral": [str(x)[:160] for x in (item.get("neutral") or [])[:2]],
                "noise": [str(x)[:160] for x in (item.get("noise") or [])[:2]],
                "selected_evidence": [
                    {
                        "snippet": str(ev.get("snippet") or "")[:260],
                        "direction": ev.get("direction") if ev.get("direction") in ("positive", "negative", "neutral", "noise") else "neutral",
                        "importance": bounded_int(ev.get("importance"), 1, 1, 5),
                        "reason": strip_unsupported_event_claims(
                            str(ev.get("reason") or ""),
                            support_text,
                            str(ev.get("snippet") or "")[:140],
                        ),
                    }
                    for ev in selected[:5]
                    if isinstance(ev, dict)
                ],
            }
        )
    return {
        "overall": str(raw.get("overall") or "AI 已完成候选证据清洗。")[:220],
        "categories": categories,
        "watch_points": [str(x)[:160] for x in (raw.get("watch_points") or [])[:5]],
    }


SUBJECTIVE_SCORE_WEIGHTS = {
    "moat": 0.375,
    "industry": 0.25,
    "management": 0.25,
    "execution": 0.125,
    "risk": 0.0,
}


def subjective_score_prompt(payload: dict[str, Any], evidence_review: dict[str, Any] | None) -> list[dict[str, str]]:
    system = (
        "你是公司研究平台的主观评分助手。你的任务是基于已提取的年报、研报、公告和事件证据，"
        "对公司进行非财务规则之外的主观质量评分。只能使用输入材料，不要补充外部事实。"
        "输出必须是严格 JSON，不要使用 Markdown。"
    )
    user = {
        "task": "请基于证据对五类主观维度进行 10 分制评分。",
        "scoring_scale": {
            "10": "非常强，证据充分且正面一致",
            "8": "较强，主要证据正面，存在少量需要跟踪的问题",
            "6": "中性偏好，有一定支撑但优势不够突出",
            "4": "偏弱，证据有限或正负混杂",
            "2": "明显较弱，存在重要负面证据或材料严重不足",
        },
        "categories": [
            {"id": "moat", "name": "真实护城河", "meaning": "品牌、定价权、渠道、规模、技术、客户粘性等是否形成长期优势"},
            {"id": "industry", "name": "行业格局与空间", "meaning": "行业需求、竞争烈度、价格环境、政策和长期空间"},
            {"id": "management", "name": "管理层与资本配置", "meaning": "治理、分红回购、激励、战略执行和资本开支质量"},
            {"id": "execution", "name": "业务质量与执行", "meaning": "产品、渠道、库存、订单、运营效率和经营落地能力"},
            {"id": "risk", "name": "非财务风险", "meaning": "10 分表示风险低；诉讼、处罚、质押、减持、问询、负面新闻、外部政策、地缘政治、国际贸易、监管环境等风险越大分越低"},
        ],
        "output_schema": {
            "overall_score": "1-10数字，可带1位小数",
            "rating": "优秀/良好/中性/偏弱/高风险",
            "summary": "80字以内总结",
            "categories": [
                {
                    "id": "类别id",
                    "name": "类别名",
                    "score": "1-10整数",
                    "confidence": "高/中/低",
                    "reason": "一句话解释分数，必须基于证据",
                    "positive": ["正面依据，最多2条"],
                    "negative": ["负面或扣分依据，最多2条"],
                    "missing": ["缺口，最多2条"],
                }
            ],
            "watch_points": ["后续需要跟踪的问题，最多5条"],
        },
        "rules": [
            "这是主观质量评分，不是财务规则分，也不是投资建议。",
            "五类分数均为高分更好；risk 维度也一样，10 表示非财务风险低。",
            "必须参考 evidence_review.categories 中的证据强度和结论；证据强度低时可以给中性分，但置信度必须降低。",
            "不得因为材料多就自动高分，分数取决于材料方向和结论支撑力。",
            "不得新增输入材料没有出现的具体事件，例如回购、处罚、诉讼、减持、质押、担保、问询等。",
            "risk 维度不能只看已经发生的诉讼处罚；重大外部政策、地缘政治、国际贸易、监管环境、客户集中、行业监管变化等结构性风险也应实质扣分。",
            "如果只有模板化风险提示且没有业务相关性，risk 可以中性或偏高；如果风险直接影响公司客户、订单、海外业务、监管准入或经营前提，应按影响程度扣分并说明依据。",
            "真实护城河只评估竞争优势本身，不要因为外部政策风险而直接压低护城河；外部风险应主要反映在 industry 或 risk 维度。",
            "整体分按权重理解：真实护城河30%，行业20%，管理层20%，业务执行20%，非财务风险10%。",
        ],
        "evidence_review": evidence_review or {},
        "payload": payload,
    }
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]


def subjective_rating(score: float | None) -> str:
    if score is None:
        return "待评分"
    if score >= 8.5:
        return "优秀"
    if score >= 7:
        return "良好"
    if score >= 5.5:
        return "中性"
    if score >= 4:
        return "偏弱"
    return "高风险"


def normalize_subjective_score(raw: dict[str, Any], payload: dict[str, Any], evidence_review: dict[str, Any] | None) -> dict[str, Any]:
    labels = payload.get("categories") or {}
    coverage = payload.get("coverage") or {}
    support_by_category = support_text_by_category(payload)
    review_by_id = {
        str(item.get("id")): item
        for item in ((evidence_review or {}).get("categories") or [])
        if isinstance(item, dict) and item.get("id")
    }
    raw_categories = raw.get("categories") if isinstance(raw.get("categories"), list) else []
    raw_by_id = {
        str(item.get("id")): item
        for item in raw_categories
        if isinstance(item, dict) and item.get("id")
    }
    categories: list[dict[str, Any]] = []
    weighted_total = 0.0
    weight_sum = 0.0
    for category_id, name in labels.items():
        raw_item = raw_by_id.get(str(category_id), {})
        coverage_item = coverage.get(category_id) or {}
        review_item = review_by_id.get(str(category_id), {})
        score = bounded_int(raw_item.get("score"), 5, 1, 10)
        confidence = str(raw_item.get("confidence") or "").strip()
        if confidence not in ("高", "中", "低"):
            confidence = "高" if (coverage_item.get("level") == "充足" and int(review_item.get("evidence_strength") or 0) >= 4) else "中" if coverage_item.get("level") in ("充足", "一般") else "低"
        support_text = support_by_category.get(str(category_id), "")
        reason = strip_unsupported_event_claims(
            str(raw_item.get("reason") or review_item.get("conclusion") or ""),
            support_text,
            "当前主观判断以下方证据片段为准。",
        )
        positive_items = [
            strip_unsupported_event_claims(str(x), support_text, "")[:160]
            for x in (raw_item.get("positive") or [])[:2]
            if strip_unsupported_event_claims(str(x), support_text, "")
        ]
        negative_items = [
            strip_unsupported_event_claims(str(x), support_text, "")[:160]
            for x in (raw_item.get("negative") or [])[:2]
            if strip_unsupported_event_claims(str(x), support_text, "")
        ]
        categories.append(
            {
                "id": category_id,
                "name": raw_item.get("name") or name,
                "score": score,
                "confidence": confidence,
                "weight": SUBJECTIVE_SCORE_WEIGHTS.get(category_id, 0),
                "coverage": coverage_item,
                "evidence_strength": review_item.get("evidence_strength"),
                "reason": reason or "证据不足，需人工复核。",
                "positive": positive_items[:2],
                "negative": negative_items[:2],
                "missing": [str(x)[:120] for x in (raw_item.get("missing") or [])[:2]],
            }
        )
        weight = SUBJECTIVE_SCORE_WEIGHTS.get(category_id, 0)
        weighted_total += score * weight
        weight_sum += weight
    overall = round(weighted_total / weight_sum, 1) if weight_sum else None
    return {
        "overall_score": overall,
        "rating": subjective_rating(overall),
        "summary": str(raw.get("summary") or "")[:120],
        "categories": categories,
        "watch_points": [str(x)[:160] for x in (raw.get("watch_points") or [])[:5]],
        "weights": SUBJECTIVE_SCORE_WEIGHTS,
    }


def build_ai_subjective_score(code: str, *, force: bool = False) -> dict[str, Any]:
    normalized = normalize_code(code)
    documents = build_document_texts(normalized)
    research = build_research(normalized, schedule_updates=False)
    event_materials = build_event_materials(build_event_research_bundle(normalized, research))
    payload = ai_evidence_payload(documents, event_materials=event_materials)
    evidence_review_result = build_ai_evidence_review(normalized, force=False)
    evidence_review = evidence_review_result.get("review") or {}
    config = ai_subjective_config()
    subjective_extra_body = {"thinking": {"type": "enabled"}, "reasoning_effort": "high"} if str(config.get("model") or "").startswith("deepseek-v4-pro") else {}
    signature = ai_payload_signature(
        {
            "payload": payload,
            "evidence_review": evidence_review,
            "weights": SUBJECTIVE_SCORE_WEIGHTS,
            "model": config.get("model"),
            "extra_body": subjective_extra_body,
        }
    )
    cached = read_cache(normalized, "ai_subjective_score", allow_stale=False)
    if cached is not None and not force:
        data = cached.get("data") or {}
        if data.get("signature") == signature:
            return {**data, "cached": True, "as_of": cached.get("fetched_at_text")}

    if not config["configured"]:
        return {
            "code": normalized,
            "configured": False,
            "cached": False,
            "as_of": None,
            "model": config["model"],
            "message": "未配置 AI_API_KEY。配置后可生成 AI 主观评分。",
            "signature": signature,
            "score": None,
        }
    raw = call_ai_messages(
        subjective_score_prompt(payload, evidence_review),
        timeout=120,
        config=config,
        extra_body=subjective_extra_body,
    )
    score = normalize_subjective_score(raw, payload, evidence_review)
    result = {
        "code": normalized,
        "configured": True,
        "cached": False,
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "model": config["model"],
        "signature": signature,
        "payload_summary": {
            "candidate_count": len(payload.get("candidates") or []),
            "event_count": event_materials.get("total") or 0,
            "document_summary": payload.get("document_summary") or {},
        },
        "score": score,
    }
    write_cache(normalized, "ai_subjective_score", result)
    return result


V2_RUBRIC_VERSION = "v2.9.3"
V2_DIMENSION_WEIGHTS = {
    "financial_resilience": 0.20,
    "moat_quality": 0.25,
    "growth_potential": 0.20,
    "valuation_safety": 0.20,
    "governance_capital": 0.15,
}


def score_card_by_id(research: dict[str, Any], card_id: str) -> dict[str, Any]:
    return next((card for card in research.get("scores", []) if card.get("id") == card_id), {})


def card_score(card: dict[str, Any], *, risk: bool = False) -> int | float | None:
    value = card.get("risk_score") if risk else card.get("score")
    return value if isinstance(value, (int, float)) else None


def compact_score_card(card: dict[str, Any]) -> dict[str, Any]:
    metrics = {}
    for key, value in list((card.get("metrics") or {}).items())[:8]:
        if isinstance(value, dict):
            metrics[key] = {
                "value": value.get("value"),
                "unit": value.get("unit"),
                "source": value.get("source"),
            }
        else:
            metrics[key] = value
    compact = {
        "id": card.get("id"),
        "name": card.get("name"),
        "score": card.get("risk_score") if card.get("id") == "risk" else card.get("score"),
        "method": card.get("method"),
        "metrics": metrics,
        "evidence": (card.get("evidence") or [])[:6],
        "risk_reasons": card.get("risk_reasons") or [],
    }
    if card.get("id") == "valuation_safety":
        compact["valuation_components"] = card.get("valuation_components") or []
    if card.get("id") == "governance_capital":
        compact["governance_components"] = card.get("governance_components") or []
    return compact


def v2_ai_prompt(payload: dict[str, Any]) -> list[dict[str, str]]:
    system = (
        "你是公司估值平台的V2评分助手。你只基于输入中的规则分、财务指标、年报/研报/公告证据进行判断，"
        "不得补充输入之外的事实，不得给买入卖出建议。输出必须是严格JSON。"
    )
    user = {
        "task": "请先还原公司的商业模式，再对护城河质量、增长潜力、治理与资本配置给出AI证据分，并输出五维解释、增长质量和反向验证。",
        "rubric_version": V2_RUBRIC_VERSION,
        "score_scale": {
            "10": "证据充分且方向非常强",
            "8": "证据较强，少量缺口或风险",
            "6": "中性偏好，有一定支撑但优势不突出",
            "4": "偏弱，证据不足或正负混杂",
            "2": "明显较弱或存在重要负面证据",
        },
        "rules": [
            "ai_score必须是1到10的整数，不允许小数。",
            "护城河质量只评价竞争优势持续性，不因为估值贵便宜扣分。",
            "增长潜力要结合历史增长、分业务/产品线索、行业空间、竞争格局和研报预期。",
            "如果payload.document_summary.latest_periodic_reports大于0，必须把最新一期季报/半年报中的经营变化作为前瞻判断的重要依据。",
            "增长潜力历史拆解必须优先使用payload.growth_materials.table_snippets中的年报/研报表格片段，其次使用growth_materials.annual_topics和research_topics。",
            "增长潜力必须先识别核心产品/业务线；历史拆解优先使用年报披露的分产品/分行业收入、毛利率、毛利额/利润线索，缺失时明确写“材料未披露”，不得猜数。",
            "如果公司是金融、保险、银行或券商，增长拆解不得强行使用普通企业毛利率/产品毛利额口径；应改用保费、NBV、新业务价值率、综合成本率COR、净利差、手续费收入、投资收益、AUM、承保利润、ROE、净利润等金融行业口径。",
            "增长潜力的未来判断只做未来1-3年的区间/方向判断，不输出确定性单点预测；必须写清依据、风险和置信度。",
            "分产品利润默认按毛利额或利润贡献线索理解；除非输入材料明确披露产品级净利润，否则不得声称已取得分产品净利润。",
            "商业模式总览不参与评分。必须回答公司卖什么、谁付钱、如何形成收入、主要成本与资金占用在哪里、利润和现金流如何产生；证据不足时明确写材料未披露。",
            "增长质量必须评价增长对资本开支、营运资金和外部融资的依赖，以及经营现金流和自由现金流能否支持扩张；不得只根据收入增速判断增长质量。",
            "增长质量评价的是生意扩张的资金效率；治理与资本配置评价的是管理层如何选择和执行资金用途，二者不得重复扣分。",
            "没有可靠的增量投入资本回报数据时，只能使用资本开支/经营现金流、自由现金流保留率、净现比、应收和存货等代理证据，不得编造ROIC。",
            "资本开支后自由现金保留率只能证明经营现金流扣除资本开支后的保留程度，不能据此断言现金流覆盖分红、回购或全部扩张项目。",
            "留存利润增量回报代理不等于增量ROIC，也不能单独证明资本使用高效；在增长质量中只能标注为待与新增产能、利润增量和项目兑现交叉验证的代理线索。",
            "增长质量不得评价分红回购政策或管理层资金用途；这些内容属于治理与资本配置。不得使用“完全、零依赖、全部覆盖”等绝对结论，除非输入数据逐项直接支持。",
            "增长质量每一行的status必须包含输入中的明确指标或材料事实；如果没有应收、存货、借款或融资数据，必须写材料未披露，不能从商业模式常识推断。",
            "反向验证不参与评分。必须提出最有力的看空逻辑、可观察的投资逻辑失效条件和下一期需跟踪的指标；不得使用空泛的行业竞争风险作为失败条件。",
            "失败条件必须尽量写成可验证的经营信号；输入材料没有可靠阈值时使用连续恶化、显著偏离等方向条件，不得编造精确数值。",
            "治理与资本配置只评价管理层如何使用股东资金、保护股东利益、遵守治理规范并执行长期战略，不评价股票价格，也不把一般外部风险混入该分数。",
            "治理与资本配置必须结合近五年资本开支、自由现金流、留存利润转化、股本变化、分红连续性、商誉、回购、并购、募集资金、关联交易、处罚和管理层承诺兑现情况。",
            "“留存利润增量回报代理”的口径是近五年净利润增量除以未分配利润增量，只用于观察留存资金对应的盈利改善，不代表实际投资回报率，也不等于股东现金回报。",
            "不得仅凭“留存利润增量回报代理”推断资金已投向高回报项目或已返还股东；项目用途必须由年报、公告或研报材料单独支持。",
            "公告标题或输入材料未发现处罚、关联交易、资金占用等事件时，只能写“当前材料未发现”，不得断言公司不存在该事项或治理完全合规。",
            "当前股东现金回报率属于估值安全垫；治理与资本配置只能评价多年分红/回购政策的连续性、可持续性和公平性，不得重复评价当前现金回报率。",
            "不能因为没有发现负面公告就给治理满分；证据不足时保持中性，并明确指出缺少审计意见、关联交易、回购用途或项目兑现材料。",
            "政策、地缘、客户集中、技术替代、诉讼等重大风险应放入risk_alerts；除非它直接反映治理失职，否则不作为治理与资本配置的普通扣分项。",
            "估值安全垫和财务抗压性不由AI重新打分，只由规则分决定。",
            "估值安全垫只评价当前价格是否划算，不得把品牌、毛利率、资产负债率等公司质量再次作为估值加减分理由。",
            "估值安全垫点评必须覆盖历史估值位置、当前估值与增长匹配、前瞻估值、股东现金回报四个维度；没有可靠预测数字时明确写材料不足，不得编造预测PE、EPS或目标价。",
            "股东现金回报必须区分股息率、已实施且有效的回购、注销式回购、员工持股/股权激励用途回购；不得把计划回购额度当成已经实现的现金回报。",
            "前瞻估值需要优先使用多篇研报的盈利预测与估值专题、最新一期季报/半年报经营变化；区分盈利预测本身和估值倍数假设。",
            "情景估值必须优先使用payload.valuation_materials：先核对annual_fundamentals、latest_period和latest_growth_signals，再交叉验证analyst_eps_forecasts与forecast_table_snippets中的逐份预测、共识中位数、预测区间和分歧度，最后参考historical_valuation与专题证据。",
            "接口EPS预测与研报原文预测表不一致时，不得静默选择其中一个；必须在basis中说明冲突，并采用更保守或样本更多的口径。",
            "采用PB的金融企业，fundamental_change_pct只能表示每股净资产变化；应优先使用多年净资产轨迹、最新净资产变化及研报原文中的BVPS/ROE预测，不得用EPS增速直接替代。缺少可靠BVPS或净资产依据时返回null。",
            "基准情景的基本面变化应优先锚定多机构预测共识；悲观和乐观情景只能根据研报预测区间、历史波动、最新一期变化和明确风险/催化进行调整，不得凭空扩大区间。",
            "analyst_eps_forecasts少于2份时必须降低把握度并在basis中说明；没有数值预测且历史盈利轨迹不足时，fundamental_change_pct必须返回null。",
            "目标PE/PB必须与payload.valuation_materials.historical_valuation中的当前分位和历史区间相匹配；若认为历史估值制度发生变化，必须在basis中给出输入材料里的明确依据。",
            "PE情景必须同时输出forecast_target_year和fundamental_target_value（目标EPS）；PB情景对应目标BVPS。系统将以current_implied_eps或current_implied_bvps为基准重新计算fundamental_change_pct，因此目标值、年份和文字依据必须一致。",
            "悲观、基准、乐观三种情景必须使用同一个目标年份，优先选择至少3家机构都有预测的最远年度（通常为当前年度后2年）；只有远期预测不足时才能退回下一年度或历史趋势。",
            "如果目标EPS/BVPS超出券商预测区间，assumption_source必须写压力测试或超预期假设，basis必须明确说明这是AI基于风险/催化做的调整，绝不能声称它来自最保守或最乐观研报预测。",
            "三种情景必须分别给出probability_pct，表示基于当前材料的AI情景权重；概率只能使用5%的整数步长，三项合计必须为100%。判断时要结合最新经营变化、研报预测分歧、明确风险和催化，不得机械固定为常数。",
            "情景概率不是统计学胜率，也不参与五维总分；材料不足时应让概率更集中于基准情景，并在basis中说明不确定性，不能用伪精确概率掩盖证据缺口。",
            "估值情景只输出悲观、基准、乐观三种定性或区间判断，并分别写清触发条件、估值含义和主要风险，不得给出买入卖出建议。",
            "情景估值必须在PE或PB中选择一种可用口径：普通盈利企业优先PE，银行保险券商等金融企业优先PB；当前PE/PB不可用时不得强行估算。",
            "情景估值中的fundamental_change_pct表示未来1-3年每股收益或每股净资产相对当前基准的累计变化百分比，只能根据输入中的历史增长、最新定期报告和研报预测给出。",
            "target_multiple_low和target_multiple_high必须是合理估值倍数区间，参考当前倍数、历史估值位置和输入材料；不得直接输出目标价，目标价值由系统计算。",
            "情景估值假设必须保持悲观、基准、乐观顺序一致；材料不足时将数值字段返回null，不得为了完整而编造。",
            "财务抗压性只做解释，不重新打分：逐项解释核心指标数值形成原因、该数值对偿债/现金流安全的含义，以及它为什么支撑或拖累规则总分。",
            "财务抗压性点评的metric必须使用payload.rule_cards.financial_resilience.metrics里的指标名称；comment不能只复述数值，必须结合公司类型、商业模式、年报专题、研报专题、公告/事件材料解释这些指标为什么会形成。",
            "财务抗压性总结必须回答：抗压能力来自财务结构还是商业模式；哪些经营压力可能破坏这种抗压性；当前分数为什么合理。",
            "如果业务背景证据不足，必须明确说材料不足，不得编造预收款、渠道、库存、资本开支、客户结构等输入中没有的事实。",
            "护城河质量需要结合payload.rule_cards.moat_proxy.metrics中的财务代理指标，以及年报/研报/公告证据中的品牌、渠道、客户、产品、规模、成本、技术、监管、行业格局等业务特征。",
            "护城河质量点评可以使用财务指标名称，也可以使用业务维度名称；但业务特征必须来自输入材料，不得编造。",
        ],
        "output_schema": {
            "overall": "80字以内总结",
            "business_model": {
                "summary": "120字以内说明公司靠什么赚钱，以及利润和现金流的核心来源",
                "items": [
                    {
                        "dimension": "产品与服务/客户与需求/收入方式/成本与资金占用/利润与现金流引擎/商业模式特征",
                        "finding": "从年报、研报和公告中提炼的事实或材料未披露",
                        "comment": "60字以内解释其投资含义",
                    }
                ],
            },
            "financial_resilience_review": {
                "summary": "120字以内，解释财务抗压性总分及主要支撑/拖累因素",
                "metric_comments": [
                    {
                        "metric": "必须与财务抗压性核心指标名称一致",
                        "comment": "40字以内，解释该数值的原因和含义",
                    }
                ],
            },
            "moat_quality_review": {
                "summary": "120字以内，解释护城河质量总分及主要支撑/拖累因素",
                "metric_comments": [
                    {
                        "metric": "核心维度名称，例如多年平均毛利率/品牌力/渠道质量/客户粘性/规模优势",
                        "value": "数值或业务特点，40字以内",
                        "comment": "50字以内，解释它如何支撑或削弱护城河",
                    }
                ],
            },
            "growth_potential_review": {
                "summary": "120字以内，解释增长潜力总分及主要支撑/拖累因素",
                "historical_rows": [
                    {
                        "business": "产品或业务线名称",
                        "revenue_history": "过去几年营收表现；没有连续数据写材料未披露",
                        "gross_margin_history": "普通企业写毛利率表现；金融企业写NBV Margin/COR/净利差/投资收益质量等，不适用毛利率时不要写材料未披露",
                        "profit_history": "普通企业写毛利额/利润贡献线索；金融企业写NBV、承保利润、投资收益或净利润贡献线索",
                        "share_or_scale": "收入占比/规模地位；没有披露写材料未披露",
                        "comment": "50字以内，说明历史增长质量",
                    }
                ],
                "forecast_rows": [
                    {
                        "business": "产品或业务线名称",
                        "revenue_outlook": "未来1-3年收入方向或区间判断",
                        "margin_outlook": "普通企业写毛利率方向；金融企业写NBV Margin/COR/净利差/投资收益质量方向",
                        "basis": "来自年报/研报/公告的依据",
                        "risk": "主要不确定性",
                        "confidence": "高/中/低",
                    }
                ],
                "capital_quality_rows": [
                    {
                        "dimension": "资本开支强度/营运资金占用/现金流自我支持/增量回报线索/外部融资依赖",
                        "status": "相关指标、业务事实或材料未披露",
                        "comment": "60字以内说明它如何影响增长质量",
                    }
                ],
                "capital_quality_summary": "100字以内总结增长是否轻资本、能否自我造血以及最重要的资金约束",
            },
            "valuation_safety_review": {
                "summary": "120字以内，解释估值安全垫规则总分、主要支撑和最关键的估值假设",
                "metric_comments": [
                    {
                        "dimension": "历史估值位置/当前估值与增长匹配/前瞻估值/股东现金回报",
                        "status": "相关数值、估值状态或材料不足",
                        "comment": "60字以内，解释该维度为何支持或削弱估值安全垫",
                    }
                ],
                "scenarios": [
                    {
                        "scenario": "悲观/基准/乐观",
                        "probability_pct": "该情景AI权重，0到100的整数且为5的倍数；三种情景合计100",
                        "trigger": "该情景成立的经营或盈利条件",
                        "valuation_view": "该情景下当前估值的安全程度",
                        "risk": "最关键的不确定性",
                        "method": "PE/PB/无法估算",
                        "fundamental_change_pct": "未来1-3年EPS或每股净资产相对当前累计变化百分比；材料不足返回null",
                        "forecast_target_year": "采用的预测目标年份；材料不足返回null",
                        "fundamental_target_value": "PE填写目标EPS，PB填写目标BVPS；材料不足返回null",
                        "assumption_source": "研报共识/研报下沿/研报上沿/压力测试/超预期假设/历史趋势",
                        "target_multiple_low": "该情景合理PE或PB下限；材料不足返回null",
                        "target_multiple_high": "该情景合理PE或PB上限；材料不足返回null",
                        "basis": "假设依据；必须注明采用的年度基准、研报样本数或预测区间、最新一期变化和历史估值分位，缺失项也要明确说明",
                    }
                ],
            },
            "governance_capital_review": {
                "summary": "120字以内，解释治理与资本配置总分、资本使用效率和管理层行为质量",
                "metric_comments": [
                    {
                        "dimension": "资本配置效率/股东利益保护/治理规范性/战略执行能力",
                        "status": "相关数值、事实或材料不足",
                        "comment": "60字以内，解释该维度为何支持或削弱长期股东价值",
                    }
                ],
                "red_flags": ["重大治理红线；没有则返回空数组，最多3条"],
                "tracking": ["未来需要持续跟踪的资本配置或治理事项，最多3条"],
            },
            "dimensions": [
                {
                    "id": "moat_quality/growth_potential/governance_capital",
                    "ai_score": "1-10整数",
                    "reason": "一句话解释",
                    "evidence": ["关键证据，最多3条"],
                    "risks": ["扣分点或待复核点，最多3条"],
                }
            ],
            "risk_alerts": ["需要放到风险提示区的事项，最多5条"],
            "reverse_validation": {
                "bear_case": "150字以内，给出当前证据支持的最强看空逻辑",
                "failure_conditions": [
                    {
                        "signal": "需要观察的经营或财务信号",
                        "trigger": "投资逻辑需要重审的可验证条件",
                        "implication": "该条件会推翻哪一项核心判断",
                    }
                ],
                "next_report_checks": ["下一份定期报告最值得检查的事项，最多5条"],
            },
        },
        "payload": payload,
    }
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]


def normalize_v2_ai_score(raw: dict[str, Any]) -> dict[str, Any]:
    raw = unwrap_embedded_ai_json(raw)
    raw_dimensions = raw.get("dimensions") if isinstance(raw.get("dimensions"), list) else []
    allowed = {"moat_quality", "growth_potential", "governance_capital"}
    dimensions: dict[str, Any] = {}
    for item in raw_dimensions:
        if not isinstance(item, dict):
            continue
        dimension_id = str(item.get("id") or "")
        if dimension_id not in allowed:
            continue
        dimensions[dimension_id] = {
            "id": dimension_id,
            "ai_score": bounded_int(item.get("ai_score"), 6, 1, 10),
            "reason": str(item.get("reason") or "")[:180],
            "evidence": [str(x)[:160] for x in (item.get("evidence") or [])[:3]],
            "risks": [str(x)[:160] for x in (item.get("risks") or [])[:3]],
        }

    business_model_raw = raw.get("business_model") if isinstance(raw.get("business_model"), dict) else {}
    allowed_business_dimensions = {
        "产品与服务",
        "客户与需求",
        "收入方式",
        "成本与资金占用",
        "利润与现金流引擎",
        "商业模式特征",
    }
    business_dimension_aliases = {
        "产品与服务": ["产品", "服务", "业务"],
        "客户与需求": ["客户", "需求", "客群"],
        "收入方式": ["收入", "收费", "渠道", "变现"],
        "成本与资金占用": ["成本", "资金占用", "营运资金"],
        "利润与现金流引擎": ["利润", "现金流", "盈利引擎"],
        "商业模式特征": ["商业模式", "模式特征", "生意特征"],
    }
    business_model_items = []
    for item in business_model_raw.get("items") or []:
        if not isinstance(item, dict):
            continue
        dimension = str(item.get("dimension") or "").strip()
        finding = str(item.get("finding") or "").strip()
        if dimension not in allowed_business_dimensions:
            dimension = next(
                (
                    canonical
                    for canonical, aliases in business_dimension_aliases.items()
                    if any(alias in dimension for alias in aliases)
                ),
                "",
            )
        if not dimension or not finding:
            continue
        if any(existing.get("dimension") == dimension for existing in business_model_items):
            continue
        business_model_items.append(
            {
                "dimension": dimension,
                "finding": finding[:220],
                "comment": str(item.get("comment") or "")[:180],
            }
        )
    financial_review_raw = raw.get("financial_resilience_review") if isinstance(raw.get("financial_resilience_review"), dict) else {}
    raw_metric_comments = (
        financial_review_raw.get("metric_comments")
        if isinstance(financial_review_raw.get("metric_comments"), list)
        else []
    )
    metric_comments = {}
    for item in raw_metric_comments:
        if not isinstance(item, dict):
            continue
        metric_name = str(item.get("metric") or "").strip()
        comment = str(item.get("comment") or "").strip()
        if metric_name and comment:
            metric_comments[metric_name] = comment[:120]

    moat_review_raw = raw.get("moat_quality_review") if isinstance(raw.get("moat_quality_review"), dict) else {}
    raw_moat_comments = (
        moat_review_raw.get("metric_comments")
        if isinstance(moat_review_raw.get("metric_comments"), list)
        else []
    )
    moat_comments = []
    for item in raw_moat_comments:
        if not isinstance(item, dict):
            continue
        metric_name = str(item.get("metric") or "").strip()
        value = str(item.get("value") or "").strip()
        comment = str(item.get("comment") or "").strip()
        if metric_name and comment:
            moat_comments.append(
                {
                    "metric": metric_name[:80],
                    "value": value[:120],
                    "comment": comment[:160],
                }
            )

    growth_review_raw = raw.get("growth_potential_review") if isinstance(raw.get("growth_potential_review"), dict) else {}
    historical_rows = []
    raw_historical_rows = (
        growth_review_raw.get("historical_rows")
        if isinstance(growth_review_raw.get("historical_rows"), list)
        else []
    )
    for item in raw_historical_rows:
        if not isinstance(item, dict):
            continue
        business = str(item.get("business") or "").strip()
        if not business:
            continue
        historical_rows.append(
            {
                "business": business[:80],
                "revenue_history": str(item.get("revenue_history") or "材料未披露")[:140],
                "gross_margin_history": str(item.get("gross_margin_history") or "材料未披露")[:140],
                "profit_history": str(item.get("profit_history") or "材料未披露")[:140],
                "share_or_scale": str(item.get("share_or_scale") or "材料未披露")[:120],
                "comment": str(item.get("comment") or "")[:180],
            }
        )

    forecast_rows = []
    raw_forecast_rows = (
        growth_review_raw.get("forecast_rows")
        if isinstance(growth_review_raw.get("forecast_rows"), list)
        else []
    )
    for item in raw_forecast_rows:
        if not isinstance(item, dict):
            continue
        business = str(item.get("business") or "").strip()
        if not business:
            continue
        forecast_rows.append(
            {
                "business": business[:80],
                "revenue_outlook": str(item.get("revenue_outlook") or "")[:140],
                "margin_outlook": str(item.get("margin_outlook") or "")[:140],
                "basis": str(item.get("basis") or "")[:180],
                "risk": str(item.get("risk") or "")[:160],
                "confidence": str(item.get("confidence") or "")[:20],
            }
        )

    capital_quality_rows = []
    allowed_capital_quality_dimensions = {
        "资本开支强度",
        "营运资金占用",
        "现金流自我支持",
        "增量回报线索",
        "外部融资依赖",
    }
    raw_capital_quality_rows = (
        growth_review_raw.get("capital_quality_rows")
        if isinstance(growth_review_raw.get("capital_quality_rows"), list)
        else []
    )
    for item in raw_capital_quality_rows:
        if not isinstance(item, dict):
            continue
        dimension = str(item.get("dimension") or "").strip()
        comment = str(item.get("comment") or "").strip()
        if dimension not in allowed_capital_quality_dimensions or not comment:
            continue
        capital_quality_rows.append(
            {
                "dimension": dimension,
                "status": str(item.get("status") or "材料未披露")[:180],
                "comment": comment[:180],
            }
        )

    valuation_review_raw = raw.get("valuation_safety_review") if isinstance(raw.get("valuation_safety_review"), dict) else {}
    valuation_comments = []
    raw_valuation_comments = (
        valuation_review_raw.get("metric_comments")
        if isinstance(valuation_review_raw.get("metric_comments"), list)
        else []
    )
    allowed_valuation_dimensions = {
        "历史估值位置",
        "当前估值与增长匹配",
        "前瞻估值",
        "股东现金回报",
    }
    for item in raw_valuation_comments:
        if not isinstance(item, dict):
            continue
        dimension = str(item.get("dimension") or "").strip()
        comment = str(item.get("comment") or "").strip()
        if dimension not in allowed_valuation_dimensions or not comment:
            continue
        valuation_comments.append(
            {
                "dimension": dimension,
                "status": str(item.get("status") or "")[:140],
                "comment": comment[:180],
            }
        )

    valuation_scenarios = []
    raw_valuation_scenarios = (
        valuation_review_raw.get("scenarios")
        if isinstance(valuation_review_raw.get("scenarios"), list)
        else []
    )
    for item in raw_valuation_scenarios:
        if not isinstance(item, dict):
            continue
        scenario = str(item.get("scenario") or "").strip()
        if scenario not in {"悲观", "基准", "乐观"}:
            continue
        probability = to_float(item.get("probability_pct"))
        method = str(item.get("method") or "").strip().upper()
        if method not in {"PE", "PB"}:
            method = ""
        fundamental_change = to_float(item.get("fundamental_change_pct"))
        forecast_target_year = to_float(item.get("forecast_target_year"))
        fundamental_target_value = to_float(item.get("fundamental_target_value"))
        multiple_low = to_float(item.get("target_multiple_low"))
        multiple_high = to_float(item.get("target_multiple_high"))
        if multiple_low is not None and multiple_high is not None and multiple_low > multiple_high:
            multiple_low, multiple_high = multiple_high, multiple_low
        valuation_scenarios.append(
            {
                "scenario": scenario,
                "probability_pct": max(0.0, min(100.0, probability))
                if probability is not None
                else None,
                "trigger": str(item.get("trigger") or "")[:180],
                "valuation_view": str(item.get("valuation_view") or "")[:180],
                "risk": str(item.get("risk") or "")[:160],
                "method": method,
                "fundamental_change_pct": (
                    max(-80.0, min(300.0, fundamental_change)) if fundamental_change is not None else None
                ),
                "forecast_target_year": int(forecast_target_year)
                if forecast_target_year is not None and 2000 <= forecast_target_year <= 2100
                else None,
                "fundamental_target_value": (
                    max(0.001, min(1000000.0, fundamental_target_value))
                    if fundamental_target_value is not None
                    else None
                ),
                "assumption_source": str(item.get("assumption_source") or "")[:40],
                "target_multiple_low": (
                    max(0.1, min(200.0, multiple_low)) if multiple_low is not None else None
                ),
                "target_multiple_high": (
                    max(0.1, min(200.0, multiple_high)) if multiple_high is not None else None
                ),
                "basis": str(item.get("basis") or "")[:360],
            }
        )
    raw_probabilities = [
        to_float(item.get("probability_pct"))
        for item in valuation_scenarios
    ]
    if (
        len(valuation_scenarios) == 3
        and all(value is not None for value in raw_probabilities)
        and sum(value for value in raw_probabilities if value is not None) > 0
    ):
        total_probability = sum(value for value in raw_probabilities if value is not None)
        exact_units = [
            float(value) / total_probability * 20
            for value in raw_probabilities
            if value is not None
        ]
        units = [int(math.floor(value)) for value in exact_units]
        remaining = 20 - sum(units)
        order = sorted(
            range(len(exact_units)),
            key=lambda index: exact_units[index] - units[index],
            reverse=True,
        )
        for index in order[:remaining]:
            units[index] += 1
        for item, probability_units in zip(valuation_scenarios, units):
            item["probability_pct"] = probability_units * 5

    governance_review_raw = raw.get("governance_capital_review") if isinstance(raw.get("governance_capital_review"), dict) else {}
    governance_comments = []
    raw_governance_comments = (
        governance_review_raw.get("metric_comments")
        if isinstance(governance_review_raw.get("metric_comments"), list)
        else []
    )
    allowed_governance_dimensions = {
        "资本配置效率",
        "股东利益保护",
        "治理规范性",
        "战略执行能力",
    }
    for item in raw_governance_comments:
        if not isinstance(item, dict):
            continue
        dimension = str(item.get("dimension") or "").strip()
        comment = str(item.get("comment") or "").strip()
        if dimension not in allowed_governance_dimensions or not comment:
            continue
        governance_comments.append(
            {
                "dimension": dimension,
                "status": str(item.get("status") or "")[:160],
                "comment": comment[:180],
            }
        )

    reverse_validation_raw = raw.get("reverse_validation") if isinstance(raw.get("reverse_validation"), dict) else {}
    failure_conditions = []
    for item in reverse_validation_raw.get("failure_conditions") or []:
        if not isinstance(item, dict):
            continue
        signal = str(item.get("signal") or "").strip()
        trigger = str(item.get("trigger") or "").strip()
        if not signal or not trigger:
            continue
        failure_conditions.append(
            {
                "signal": signal[:140],
                "trigger": trigger[:220],
                "implication": str(item.get("implication") or "")[:180],
            }
        )

    return {
        "overall": str(raw.get("overall") or "")[:220],
        "business_model": {
            "summary": str(business_model_raw.get("summary") or "")[:260],
            "items": business_model_items[:6],
        },
        "financial_resilience_review": {
            "summary": str(financial_review_raw.get("summary") or "")[:220],
            "metric_comments": dict(list(metric_comments.items())[:8]),
        },
        "moat_quality_review": {
            "summary": str(moat_review_raw.get("summary") or "")[:220],
            "metric_comments": moat_comments[:8],
        },
        "growth_potential_review": {
            "summary": str(growth_review_raw.get("summary") or "")[:240],
            "historical_rows": historical_rows[:8],
            "forecast_rows": forecast_rows[:8],
            "capital_quality_rows": capital_quality_rows[:5],
            "capital_quality_summary": str(growth_review_raw.get("capital_quality_summary") or "")[:220],
        },
        "valuation_safety_review": {
            "summary": str(valuation_review_raw.get("summary") or "")[:240],
            "metric_comments": valuation_comments[:4],
            "scenarios": valuation_scenarios[:3],
        },
        "governance_capital_review": {
            "summary": str(governance_review_raw.get("summary") or "")[:240],
            "metric_comments": governance_comments[:4],
            "red_flags": [str(x)[:180] for x in (governance_review_raw.get("red_flags") or [])[:3]],
            "tracking": [str(x)[:180] for x in (governance_review_raw.get("tracking") or [])[:3]],
        },
        "dimensions": dimensions,
        "risk_alerts": [str(x)[:160] for x in (raw.get("risk_alerts") or [])[:5]],
        "reverse_validation": {
            "bear_case": str(reverse_validation_raw.get("bear_case") or "")[:320],
            "failure_conditions": failure_conditions[:5],
            "next_report_checks": [
                str(x)[:180] for x in (reverse_validation_raw.get("next_report_checks") or [])[:5]
            ],
        },
    }


def is_malformed_v2_ai_score(score: Any) -> bool:
    if not isinstance(score, dict):
        return True
    overall = str(score.get("overall") or "").strip()
    if overall.startswith("{") and any(
        token in overall
        for token in [
            '"financial_resilience_review"',
            '"moat_quality_review"',
            '"growth_potential_review"',
            '"valuation_safety_review"',
            '"governance_capital_review"',
            '"dimensions"',
        ]
    ):
        return True
    review_keys = [
        "financial_resilience_review",
        "moat_quality_review",
        "growth_potential_review",
        "valuation_safety_review",
        "governance_capital_review",
    ]
    has_review = any(has_meaningful_ai_value(score.get(key)) for key in review_keys)
    has_dimensions = has_meaningful_ai_value(score.get("dimensions"))
    return bool(overall) and not has_review and not has_dimensions


def valid_cached_v2_ai_score(data: dict[str, Any]) -> bool:
    return data.get("rubric_version") == V2_RUBRIC_VERSION and not is_malformed_v2_ai_score(data.get("score"))


def compact_topic_payload(topics: list[dict[str, Any]], *, limit: int, snippet_limit: int = 2, snippet_chars: int = 260) -> list[dict[str, Any]]:
    compacted: list[dict[str, Any]] = []
    for topic in topics[:limit]:
        if not isinstance(topic, dict):
            continue
        compacted.append(
            {
                "document_title": topic.get("document_title"),
                "document_date": topic.get("document_date"),
                "source": topic.get("source"),
                "id": topic.get("id"),
                "name": topic.get("name"),
                "coverage": topic.get("coverage"),
                "hit_count": topic.get("hit_count"),
                "snippets": [
                    {
                        "keyword": snippet.get("keyword"),
                        "snippet": str(snippet.get("snippet") or "")[:snippet_chars],
                    }
                    for snippet in (topic.get("snippets") or [])[:snippet_limit]
                    if isinstance(snippet, dict)
                ],
            }
        )
    return compacted


def compact_event_materials(event_materials: dict[str, Any] | None, *, limit: int = 12) -> dict[str, Any]:
    payload = event_materials or {}
    items = []
    for item in (payload.get("items") or [])[:limit]:
        if not isinstance(item, dict):
            continue
        items.append(
            {
                "sentiment": item.get("sentiment"),
                "category": item.get("category"),
                "title": item.get("title"),
                "date": item.get("date"),
                "source": item.get("source"),
                "detail": str(item.get("detail") or "")[:180],
            }
        )
    return {
        "items": items,
        "counts": payload.get("counts") or {},
        "total": payload.get("total") or 0,
    }


def selected_topics_for_growth(evidence_payload: dict[str, Any] | None) -> dict[str, Any]:
    payload = evidence_payload or {}
    annual_ids = {"business_model", "revenue_structure", "production_inventory", "rd_innovation", "industry_position", "risk_factors"}
    research_ids = {"earnings_review", "growth_drivers", "industry_view", "forecast_valuation", "catalysts", "risk_assumptions"}
    annual_topics = [
        topic
        for topic in payload.get("annual_topics") or []
        if topic.get("id") in annual_ids and (topic.get("snippets") or [])
    ]
    research_topics = [
        topic
        for topic in payload.get("research_topics") or []
        if topic.get("id") in research_ids and (topic.get("snippets") or [])
    ]
    return {
        "table_snippets": (payload.get("growth_table_snippets") or [])[:8],
        "annual_topics": compact_topic_payload(annual_topics, limit=8, snippet_limit=2, snippet_chars=260),
        "research_topics": compact_topic_payload(research_topics, limit=10, snippet_limit=2, snippet_chars=260),
        "event_materials": compact_event_materials(payload.get("event_materials"), limit=8),
    }


def compact_annual_valuation_trajectory(research: dict[str, Any], *, limit: int = 6) -> dict[str, Any]:
    statements = research.get("statements") or {}
    income_rows = annual_records(statements.get("income_statement") or [])
    balance_rows = annual_records(statements.get("balance_sheet") or [])
    balance_by_year = {
        str(row.get("report_date") or "")[:4]: row
        for row in balance_rows
        if str(row.get("report_date") or "")[:4].isdigit()
    }
    rows = []
    for income in income_rows[:limit]:
        year = str(income.get("report_date") or "")[:4]
        if not year.isdigit():
            continue
        balance = balance_by_year.get(year) or {}
        revenue = to_float(income.get("营业收入"))
        net_profit = first_existing_in_record(
            income,
            ["归属于母公司所有者的净利润", "归属于母公司股东的净利润", "净利润"],
        )
        net_assets = first_existing_in_record(
            balance,
            ["归属于母公司所有者权益合计", "归属于母公司股东权益合计", "所有者权益合计", "股东权益合计"],
        )
        net_profit_yoy = to_float(
            income.get("归属于母公司所有者的净利润_yoy")
            or income.get("归属于母公司股东的净利润_yoy")
            or income.get("净利润_yoy")
        )
        rows.append(
            {
                "year": int(year),
                "report_date": income.get("report_date"),
                "revenue_yi": safe_round(revenue / 100000000, 2) if revenue is not None else None,
                "parent_net_profit_yi": safe_round(net_profit / 100000000, 2) if net_profit is not None else None,
                "basic_eps": safe_round(to_float(income.get("基本每股收益")), 4),
                "net_assets_yi": safe_round(net_assets / 100000000, 2) if net_assets is not None else None,
                "revenue_yoy_pct": safe_round(to_float(income.get("营业收入_yoy")) * 100, 1)
                if to_float(income.get("营业收入_yoy")) is not None
                else None,
                "net_profit_yoy_pct": safe_round(net_profit_yoy * 100, 1)
                if net_profit_yoy is not None
                else None,
                "eps_yoy_pct": safe_round(to_float(income.get("基本每股收益_yoy")) * 100, 1)
                if to_float(income.get("基本每股收益_yoy")) is not None
                else None,
                "net_assets_yoy_pct": safe_round(to_float(balance.get("所有者权益合计_yoy")) * 100, 1)
                if to_float(balance.get("所有者权益合计_yoy")) is not None
                else None,
            }
        )
    net_profit_key = next(
        (
            key
            for key in ["归属于母公司所有者的净利润", "归属于母公司股东的净利润", "净利润"]
            if any(isinstance(row.get(key), (int, float)) for row in income_rows)
        ),
        "净利润",
    )
    net_assets_key = next(
        (
            key
            for key in ["归属于母公司所有者权益合计", "归属于母公司股东权益合计", "所有者权益合计", "股东权益合计"]
            if any(isinstance(row.get(key), (int, float)) for row in balance_rows)
        ),
        "所有者权益合计",
    )

    def growth_percent(records: list[dict[str, Any]], key: str, years: int) -> float | None:
        value = cagr_span(records, key, max_years=years)
        return safe_round(value * 100, 1) if value is not None else None

    return {
        "currency": (income_rows[0].get("_currency") if income_rows else None)
        or (research.get("quote") or {}).get("currency")
        or "CNY",
        "unit": "亿元（每股收益除外）",
        "rows": rows,
        "trend": {
            "revenue_3y_cagr_pct": growth_percent(income_rows, "营业收入", 3),
            "net_profit_3y_cagr_pct": growth_percent(income_rows, net_profit_key, 3),
            "eps_3y_cagr_pct": growth_percent(income_rows, "基本每股收益", 3),
            "net_assets_3y_cagr_pct": growth_percent(balance_rows, net_assets_key, 3),
            "revenue_5y_cagr_pct": growth_percent(income_rows, "营业收入", 5),
            "net_profit_5y_cagr_pct": growth_percent(income_rows, net_profit_key, 5),
            "net_assets_5y_cagr_pct": growth_percent(balance_rows, net_assets_key, 5),
        },
    }


def analyst_eps_forecast_snapshot(research: dict[str, Any], *, limit: int = 10) -> dict[str, Any]:
    reports = []
    seen = set()
    grouped: dict[int, list[float]] = {}
    grouped_orgs: dict[int, set[str]] = {}
    for item in ((research.get("external") or {}).get("reports") or [])[:limit]:
        if not isinstance(item, dict):
            continue
        key = (
            str(item.get("org") or ""),
            str(item.get("publish_date") or ""),
            str(item.get("title") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        publish_date = str(item.get("publish_date") or "")
        publish_year = int(publish_date[:4]) if publish_date[:4].isdigit() else None
        forecasts = []
        for offset, field in enumerate(["eps_this_year", "eps_next_year", "eps_next_two_year"]):
            value = to_float(item.get(field))
            target_year = publish_year + offset if publish_year is not None else None
            forecasts.append({"target_year": target_year, "eps": safe_round(value, 4)})
            if value is not None and target_year is not None:
                grouped.setdefault(target_year, []).append(value)
                grouped_orgs.setdefault(target_year, set()).add(str(item.get("org") or "未知机构"))
        if any(row["eps"] is not None for row in forecasts):
            reports.append(
                {
                    "date": publish_date,
                    "institution": item.get("org"),
                    "title": item.get("title"),
                    "rating": item.get("rating"),
                    "forecasts": forecasts,
                }
            )

    latest_actual = (compact_annual_valuation_trajectory(research, limit=1).get("rows") or [{}])[0]
    latest_actual_eps = to_float(latest_actual.get("basic_eps"))
    quote = research.get("quote") or {}
    current_price = to_float(quote.get("price"))
    current_pe = to_float(quote.get("pe_ttm"))
    current_implied_eps = (
        current_price / current_pe
        if current_price is not None and current_pe is not None and current_pe > 0
        else None
    )
    consensus = []
    for target_year in sorted(grouped):
        values = sorted(grouped[target_year])
        middle = len(values) // 2
        median = values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2
        dispersion = (max(values) - min(values)) / abs(median) * 100 if median else None
        consensus.append(
            {
                "target_year": target_year,
                "sample_count": len(values),
                "institution_count": len(grouped_orgs.get(target_year) or set()),
                "eps_median": safe_round(median, 4),
                "eps_low": safe_round(min(values), 4),
                "eps_high": safe_round(max(values), 4),
                "dispersion_pct": safe_round(dispersion, 1),
                "change_vs_latest_actual_pct": safe_round((median / latest_actual_eps - 1) * 100, 1)
                if latest_actual_eps not in (None, 0)
                else None,
                "change_vs_current_implied_eps_pct": safe_round(
                    (median / current_implied_eps - 1) * 100,
                    1,
                )
                if current_implied_eps not in (None, 0)
                else None,
            }
        )
    return {
        "latest_actual_year": latest_actual.get("year"),
        "latest_actual_eps": latest_actual_eps,
        "current_implied_eps": safe_round(current_implied_eps, 4),
        "report_count": len(reports),
        "institution_count": len(
            {str(row.get("institution") or "") for row in reports if row.get("institution")}
        ),
        "reports": reports,
        "consensus": consensus,
        "coverage": "较充分"
        if len(reports) >= 5 and len(consensus) >= 2
        else "一般"
        if len(reports) >= 2
        else "不足",
    }


def historical_valuation_snapshot(research: dict[str, Any]) -> dict[str, Any]:
    code = str(research.get("code") or (research.get("quote") or {}).get("code") or "")
    cached = read_cache(code, "pe_history", allow_stale=True) if code else None
    records = (cached or {}).get("data") or []
    quote = research.get("quote") or {}
    dates = sorted(
        str(row.get("date") or "")
        for row in records
        if isinstance(row, dict) and row.get("date")
    )
    result: dict[str, Any] = {
        "period": f"{dates[0]}至{dates[-1]}" if dates else "",
        "sample_days": len(records),
    }
    for method, field, current_field in [("PE", "pe_ttm", "pe_ttm"), ("PB", "pb", "pb")]:
        values = sorted(
            value
            for value in (
                to_float(row.get(field)) for row in records if isinstance(row, dict)
            )
            if value is not None and 0.1 <= value <= 200
        )
        current = to_float(quote.get(current_field))
        percentile = (
            sum(1 for value in values if value <= current) / len(values) * 100
            if current is not None and current > 0 and len(values) >= 120
            else None
        )
        result[method.lower()] = {
            "current": safe_round(current, 2),
            "current_percentile": safe_round(percentile, 1),
            "valid_sample_days": len(values),
            "p05": safe_round(numeric_quantile(values, 0.05), 2),
            "p25": safe_round(numeric_quantile(values, 0.25), 2),
            "p35": safe_round(numeric_quantile(values, 0.35), 2),
            "p50": safe_round(numeric_quantile(values, 0.50), 2),
            "p55": safe_round(numeric_quantile(values, 0.55), 2),
            "p70": safe_round(numeric_quantile(values, 0.70), 2),
            "p85": safe_round(numeric_quantile(values, 0.85), 2),
            "p90": safe_round(numeric_quantile(values, 0.90), 2),
        }
    return result


def valuation_materials_payload(
    research: dict[str, Any],
    evidence_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    evidence = evidence_payload or {}
    annual_ids = {
        "business_model",
        "revenue_structure",
        "production_inventory",
        "capital_allocation",
        "risk_factors",
    }
    research_ids = {
        "earnings_review",
        "industry_view",
        "forecast_valuation",
        "catalysts",
        "risk_assumptions",
    }
    annual_topics = [
        topic
        for topic in evidence.get("annual_topics") or []
        if topic.get("id") in annual_ids and (topic.get("snippets") or [])
    ]
    research_topics = [
        topic
        for topic in evidence.get("research_topics") or []
        if topic.get("id") in research_ids and (topic.get("snippets") or [])
    ]
    trajectory = compact_annual_valuation_trajectory(research)
    analyst_forecasts = analyst_eps_forecast_snapshot(research)
    historical_valuation = historical_valuation_snapshot(research)
    gaps = []
    if len(trajectory.get("rows") or []) < 3:
        gaps.append("多年年度盈利轨迹不足3期")
    if analyst_forecasts.get("report_count", 0) < 2:
        gaps.append("带数值EPS预测的研报不足2份")
    if (historical_valuation.get("pe") or {}).get("valid_sample_days", 0) < 120:
        gaps.append("PE历史有效样本不足120日")
    if (historical_valuation.get("pb") or {}).get("valid_sample_days", 0) < 120:
        gaps.append("PB历史有效样本不足120日")
    quote = research.get("quote") or {}
    financial_indicators = (research.get("external") or {}).get("financial_indicators") or {}
    latest_indicator = financial_indicators.get("latest") or {}
    latest_indicator_values = latest_indicator.get("values") or {}
    latest_period = dict(research.get("latest_period_financials") or {})
    latest_assets = to_float(latest_period.get("total_assets"))
    latest_liabilities = to_float(latest_period.get("total_liabilities"))
    if latest_assets is not None and latest_liabilities is not None:
        latest_period["net_assets"] = safe_round(latest_assets - latest_liabilities, 0)
    current_price = to_float(quote.get("price"))
    current_pe = to_float(quote.get("pe_ttm"))
    current_pb = to_float(quote.get("pb"))
    return {
        "current_market": {
            "price": quote.get("price"),
            "currency": quote.get("currency"),
            "as_of": quote.get("as_of"),
            "pe_ttm": quote.get("pe_ttm"),
            "pb": quote.get("pb"),
            "market_cap_yi": quote.get("market_cap_yi"),
            "current_implied_eps": safe_round(current_price / current_pe, 4)
            if current_price is not None and current_pe is not None and current_pe > 0
            else None,
            "current_implied_bvps": safe_round(current_price / current_pb, 4)
            if current_price is not None and current_pb is not None and current_pb > 0
            else None,
        },
        "annual_fundamentals": trajectory,
        "latest_period": latest_period,
        "latest_growth_signals": {
            "report": latest_indicator.get("report"),
            "revenue_yoy_pct": latest_indicator_values.get(
                "calculate_operating_income_yoy_growth_ratio"
            ),
            "operating_profit_yoy_pct": latest_indicator_values.get(
                "calculate_operating_profit_yoy_growth_ratio"
            ),
            "parent_net_profit_yoy_pct": latest_indicator_values.get(
                "calculate_parent_holder_net_profit_yoy_growth_ratio"
            ),
            "roe_pct": latest_indicator_values.get("index_weighted_avg_roe"),
        },
        "analyst_eps_forecasts": analyst_forecasts,
        "historical_valuation": historical_valuation,
        "forecast_table_snippets": (evidence.get("valuation_table_snippets") or [])[:8],
        "annual_and_periodic_evidence": compact_topic_payload(
            annual_topics,
            limit=10,
            snippet_limit=2,
            snippet_chars=300,
        ),
        "research_evidence": compact_topic_payload(
            research_topics,
            limit=10,
            snippet_limit=2,
            snippet_chars=300,
        ),
        "important_events": compact_event_materials(
            evidence.get("event_materials"),
            limit=8,
        ),
        "data_gaps": gaps,
    }


def v2_ai_payload(
    research: dict[str, Any],
    evidence_review: dict[str, Any] | None,
    evidence_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cards = {
        card_id: compact_score_card(score_card_by_id(research, card_id))
        for card_id in ["financial_resilience", "growth", "moat_proxy", "valuation_safety", "governance_capital", "risk"]
    }
    return {
        "company": research.get("company") or {},
        "company_type": research.get("company_type") or {},
        "data_dates": research.get("data_dates") or {},
        "latest_period_financials": research.get("latest_period_financials") or {},
        "financial_indicators": (research.get("external") or {}).get("financial_indicators") or {},
        "rule_cards": cards,
        "qualitative_evidence": research.get("qualitative_evidence") or {},
        "evidence_review": evidence_review or {},
        "document_summary": (evidence_payload or {}).get("document_summary") or {},
        "annual_topics": compact_topic_payload(((evidence_payload or {}).get("annual_topics") or []), limit=12, snippet_limit=2, snippet_chars=240),
        "research_topic_summary": (evidence_payload or {}).get("research_topic_summary") or {},
        "research_topics": compact_topic_payload(((evidence_payload or {}).get("research_topics") or []), limit=12, snippet_limit=2, snippet_chars=240),
        "growth_materials": selected_topics_for_growth(evidence_payload),
        "valuation_materials": valuation_materials_payload(research, evidence_payload),
        "event_materials": compact_event_materials((evidence_payload or {}).get("event_materials"), limit=12),
    }


def build_ai_v2_score(code: str, research: dict[str, Any], *, force: bool = False) -> dict[str, Any]:
    normalized = normalize_code(code)
    evidence_result = build_ai_evidence_review(normalized, force=False)
    evidence_review = evidence_result.get("review") or {}
    documents = build_document_texts(normalized)
    event_materials = evidence_result.get("event_materials")
    if not event_materials:
        event_materials = build_event_materials(build_event_research_bundle(normalized, research))
    evidence_payload = ai_evidence_payload(documents, event_materials=event_materials)
    payload = v2_ai_payload(research, evidence_review, evidence_payload)
    config = ai_subjective_config()
    extra_body = {"thinking": {"type": "enabled"}, "reasoning_effort": "high"} if str(config.get("model") or "").startswith("deepseek-v4-pro") else {}
    signature = ai_payload_signature(
        {
            "rubric_version": V2_RUBRIC_VERSION,
            "payload": payload,
            "model": config.get("model"),
            "extra_body": extra_body,
        }
    )
    cached = read_cache(normalized, "ai_v2_score", allow_stale=False)
    if cached is not None and not force:
        data = cached.get("data") or {}
        if data.get("signature") == signature and valid_cached_v2_ai_score(data):
            return {**data, "cached": True, "as_of": cached.get("fetched_at_text")}

    if not config["configured"]:
        return {
            "code": normalized,
            "configured": False,
            "cached": False,
            "as_of": None,
            "model": config["model"],
            "message": "未配置AI接口，暂不能生成V2 AI评分。",
            "signature": signature,
            "score": None,
        }
    raw = call_ai_messages(v2_ai_prompt(payload), timeout=120, config=config, extra_body=extra_body)
    score = normalize_v2_ai_score(raw)
    result = {
        "code": normalized,
        "configured": True,
        "cached": False,
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "model": config["model"],
        "rubric_version": V2_RUBRIC_VERSION,
        "signature": signature,
        "score": score,
    }
    write_cache(normalized, "ai_v2_score", result)
    return result


def combine_rule_ai(rule_score: int | float | None, ai_score: int | float | None, rule_weight: float) -> int | None:
    if rule_score is None and ai_score is None:
        return None
    if rule_score is None:
        return bounded_int(ai_score, 6, 1, 10) if ai_score is not None else None
    if ai_score is None:
        return bounded_int(rule_score, 6, 1, 10)
    return bounded_int(float(rule_score) * rule_weight + float(ai_score) * (1 - rule_weight), 6, 1, 10)


def v2_dimension(
    *,
    dimension_id: str,
    name: str,
    method: str,
    rule_score: int | float | None,
    ai_item: dict[str, Any] | None = None,
    rule_weight: float = 1.0,
    metrics: dict[str, Any] | None = None,
    evidence: list[str] | None = None,
) -> dict[str, Any]:
    ai_score = ai_item.get("ai_score") if isinstance(ai_item, dict) else None
    score = combine_rule_ai(rule_score, ai_score, rule_weight)
    return {
        "id": dimension_id,
        "name": name,
        "weight": V2_DIMENSION_WEIGHTS[dimension_id],
        "score": score,
        "rule_score": rule_score,
        "ai_score": ai_score,
        "method": method,
        "metrics": metrics or {},
        "evidence": evidence or [],
        "ai_reason": (ai_item.get("reason") or "") if isinstance(ai_item, dict) else "",
        "ai_evidence": (ai_item.get("evidence") or []) if isinstance(ai_item, dict) else [],
        "ai_risks": (ai_item.get("risks") or []) if isinstance(ai_item, dict) else [],
        "ai_metric_comments": (ai_item.get("metric_comments") or {}) if isinstance(ai_item, dict) else {},
        "ai_summary": (ai_item.get("summary") or "") if isinstance(ai_item, dict) else "",
    }


def moat_quality_rows(moat_card: dict[str, Any], moat_review: dict[str, Any]) -> list[dict[str, str]]:
    review_rows = moat_review.get("metric_comments") if isinstance(moat_review, dict) else []
    rows: list[dict[str, str]] = []
    if isinstance(review_rows, list):
        for item in review_rows:
            if not isinstance(item, dict):
                continue
            metric_name = str(item.get("metric") or "").strip()
            comment = str(item.get("comment") or "").strip()
            if not metric_name or not comment:
                continue
            rows.append(
                {
                    "metric": metric_name,
                    "value": str(item.get("value") or "").strip(),
                    "comment": comment,
                }
            )
    if rows:
        return rows[:8]

    fallback_rows = []
    for key, value in list((moat_card.get("metrics") or {}).items())[:6]:
        fallback_rows.append(
            {
                "metric": str(key),
                "value": metric_display_text(value),
                "comment": "生成 AI 评分后显示该维度的护城河解释。",
            }
        )
    return fallback_rows


def is_financial_growth_card(growth_card: dict[str, Any]) -> bool:
    text = f"{growth_card.get('name') or ''} {growth_card.get('method') or ''}"
    return any(term in text for term in ("金融", "保险", "银行", "券商", "综合金融"))


def is_missing_disclosure_text(value: Any) -> bool:
    text = str(value or "").strip()
    return not text or text in {"材料未披露", "未披露", "-"} or "材料未披露" in text


def normalize_growth_history_row_for_financial(row: dict[str, Any]) -> dict[str, str]:
    normalized = {
        "business": str(row.get("business") or "-"),
        "revenue_history": str(row.get("revenue_history") or "材料未披露"),
        "gross_margin_history": str(row.get("gross_margin_history") or ""),
        "profit_history": str(row.get("profit_history") or ""),
        "share_or_scale": str(row.get("share_or_scale") or "材料未披露"),
        "comment": str(row.get("comment") or ""),
    }
    if is_missing_disclosure_text(normalized["gross_margin_history"]):
        normalized["gross_margin_history"] = "金融业务不适用毛利率，改看NBV Margin/COR/净利差等"
    if is_missing_disclosure_text(normalized["profit_history"]):
        normalized["profit_history"] = "需结合NBV、承保利润、投资收益或净利润贡献判断"
    if is_missing_disclosure_text(normalized["revenue_history"]):
        normalized["revenue_history"] = "需使用保费、净利息收入、手续费或AUM等金融规模口径"
    return normalized


def growth_historical_rows(growth_card: dict[str, Any], growth_review: dict[str, Any]) -> list[dict[str, str]]:
    rows = growth_review.get("historical_rows") if isinstance(growth_review, dict) else []
    if isinstance(rows, list) and rows:
        clean_rows = [row for row in rows if isinstance(row, dict)][:8]
        if is_financial_growth_card(growth_card):
            return [normalize_growth_history_row_for_financial(row) for row in clean_rows]
        return clean_rows

    metrics = growth_card.get("metrics") or {}
    if is_financial_growth_card(growth_card):
        return [
            {
                "business": "公司整体",
                "revenue_history": metric_display_text(metrics.get("十年营收CAGR")),
                "gross_margin_history": "金融业务不适用毛利率，改看NBV Margin/COR/净利差等",
                "profit_history": metric_display_text(metrics.get("十年净利润CAGR")),
                "share_or_scale": "公司层面",
                "comment": "生成 AI 评分后，将优先拆解保费、NBV、承保利润、投资收益等金融增长口径。",
            },
            {
                "business": "近三年趋势",
                "revenue_history": metric_display_text(metrics.get("近三年营收CAGR")),
                "gross_margin_history": "关注价值率、综合成本率、净利差和投资收益波动",
                "profit_history": metric_display_text(metrics.get("近三年净利润CAGR")),
                "share_or_scale": "公司层面",
                "comment": "当前为金融规则指标兜底，不等同于普通产品毛利率拆解。",
            },
        ]
    return [
        {
            "business": "公司整体",
            "revenue_history": metric_display_text(metrics.get("十年营收CAGR")),
            "gross_margin_history": "材料未披露",
            "profit_history": metric_display_text(metrics.get("十年净利润CAGR")),
            "share_or_scale": "公司层面",
            "comment": "生成 AI 评分后，将优先展示分产品/分业务历史拆解。",
        },
        {
            "business": "近三年趋势",
            "revenue_history": metric_display_text(metrics.get("近三年营收CAGR")),
            "gross_margin_history": "材料未披露",
            "profit_history": metric_display_text(metrics.get("近三年净利润CAGR")),
            "share_or_scale": "公司层面",
            "comment": "当前为规则指标兜底，不代表产品线数据已完整提取。",
        },
    ]


def growth_forecast_rows(growth_review: dict[str, Any], growth_card: dict[str, Any] | None = None) -> list[dict[str, str]]:
    rows = growth_review.get("forecast_rows") if isinstance(growth_review, dict) else []
    if isinstance(rows, list) and rows:
        return [row for row in rows if isinstance(row, dict)][:8]
    if growth_card and is_financial_growth_card(growth_card):
        return [
            {
                "business": "待生成",
                "revenue_outlook": "生成 AI 评分后显示保费、净利息收入、手续费或AUM等规模判断",
                "margin_outlook": "生成 AI 评分后显示NBV Margin、COR、净利差或投资收益质量判断",
                "basis": "优先使用年报、最新季报、研报和监管/经营数据",
                "risk": "材料不足时会明确标注",
                "confidence": "-",
            }
        ]
    return [
        {
            "business": "待生成",
            "revenue_outlook": "生成 AI 评分后显示未来1-3年收入判断",
            "margin_outlook": "生成 AI 评分后显示毛利率判断",
            "basis": "优先使用年报分业务披露、研报预期和公告事件",
            "risk": "材料不足时会明确标注",
            "confidence": "-",
        }
    ]


def valuation_analysis_rows(valuation_card: dict[str, Any], valuation_review: dict[str, Any]) -> list[dict[str, Any]]:
    review_rows = (valuation_review.get("metric_comments") or []) if isinstance(valuation_review, dict) else []
    review_by_dimension = {
        str(item.get("dimension") or ""): item
        for item in review_rows
        if isinstance(item, dict) and item.get("dimension")
    }
    metrics = valuation_card.get("metrics") or {}
    metric_aliases = {
        "PE": "PE TTM",
        "股息率": "股息率估算",
        "股东现金回报": "股东现金回报率",
    }
    rows = []
    for component in valuation_card.get("valuation_components") or []:
        if not isinstance(component, dict):
            continue
        name = str(component.get("name") or "")
        ai_item = review_by_dimension.get(name) or {}
        metric_texts = []
        for metric_name in component.get("metric_names") or []:
            display_name = metric_aliases.get(metric_name, metric_name)
            value = metrics.get(display_name)
            display = metric_display_text(value)
            if display != "-":
                metric_texts.append(f"{display_name} {display}")
        status = str(ai_item.get("status") or "").strip()
        status = "；".join(metric_texts) if metric_texts else status
        if not status:
            status = "材料不足，暂不参与规则分"
        rows.append(
            {
                "dimension": name,
                "status": status,
                "comment": str(ai_item.get("comment") or "").strip(),
                "score": component.get("score"),
                "weight": component.get("weight"),
            }
        )
    return rows


def valuation_scenario_rows(valuation_review: dict[str, Any]) -> list[dict[str, str]]:
    scenarios = (valuation_review.get("scenarios") or []) if isinstance(valuation_review, dict) else []
    if isinstance(scenarios, list) and scenarios:
        return [item for item in scenarios if isinstance(item, dict)][:3]
    return [
        {
            "scenario": "悲观",
            "trigger": "生成AI解读后显示盈利低于预期的触发条件",
            "valuation_view": "待判断",
            "risk": "材料不足",
        },
        {
            "scenario": "基准",
            "trigger": "生成AI解读后显示市场一致预期成立的条件",
            "valuation_view": "待判断",
            "risk": "材料不足",
        },
        {
            "scenario": "乐观",
            "trigger": "生成AI解读后显示增长超预期的触发条件",
            "valuation_view": "待判断",
            "risk": "材料不足",
        },
    ]


def numeric_quantile(values: list[float], quantile: float) -> float | None:
    cleaned = sorted(value for value in values if math.isfinite(value))
    if not cleaned:
        return None
    position = max(0.0, min(1.0, quantile)) * (len(cleaned) - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return cleaned[lower]
    weight = position - lower
    return cleaned[lower] * (1 - weight) + cleaned[upper] * weight


def historical_multiple_band(
    code: str,
    method: str,
    scenario: str,
    current_multiple: float | None,
) -> dict[str, Any] | None:
    cached = read_cache(code, "pe_history", allow_stale=True)
    records = (cached or {}).get("data") or []
    field = "pe_ttm" if method == "PE" else "pb" if method == "PB" else ""
    if not field or not isinstance(records, list):
        return None
    values = [
        value
        for value in (to_float(item.get(field)) for item in records if isinstance(item, dict))
        if value is not None and 0.1 <= value <= 200
    ]
    if len(values) < 120:
        return None
    if scenario == "悲观":
        historical_low = numeric_quantile(values, 0.05)
        historical_high = numeric_quantile(values, 0.25)
        low = min(historical_low, current_multiple * 0.8) if current_multiple and historical_low else historical_low
        high = min(historical_high, current_multiple) if current_multiple and historical_high else historical_high
    elif scenario == "乐观":
        low = numeric_quantile(values, 0.70)
        high = numeric_quantile(values, 0.85)
    else:
        low = numeric_quantile(values, 0.35)
        high = numeric_quantile(values, 0.55)
    dates = sorted(str(item.get("date") or "") for item in records if isinstance(item, dict) and item.get("date"))
    if low is None or high is None:
        return None
    return {
        "low": min(low, high),
        "high": max(low, high),
        "floor": numeric_quantile(values, 0.05),
        "ceiling": numeric_quantile(values, 0.90),
        "sample_size": len(values),
        "period": f"{dates[0]}至{dates[-1]}" if dates else "",
        "source": f"历史{method}分位",
    }


def build_scenario_valuation(
    code: str,
    valuation_review: dict[str, Any],
    quote: dict[str, Any],
) -> dict[str, Any]:
    current_price = to_float(quote.get("price"))
    current_pe = to_float(quote.get("pe_ttm"))
    current_pb = to_float(quote.get("pb"))
    rows = []
    for item in valuation_scenario_rows(valuation_review):
        scenario = str(item.get("scenario") or "")
        probability = to_float(item.get("probability_pct"))
        method = str(item.get("method") or "").upper()
        fundamental_change = to_float(item.get("fundamental_change_pct"))
        forecast_target_year = item.get("forecast_target_year")
        fundamental_target_value = to_float(item.get("fundamental_target_value"))
        assumption_source = str(item.get("assumption_source") or "")
        multiple_low = to_float(item.get("target_multiple_low"))
        multiple_high = to_float(item.get("target_multiple_high"))
        current_multiple = current_pe if method == "PE" else current_pb if method == "PB" else None
        current_fundamental_value = (
            current_price / current_multiple
            if current_price is not None
            and current_price > 0
            and current_multiple is not None
            and current_multiple > 0
            else None
        )
        fundamental_change_source = "AI累计变化假设"
        if (
            fundamental_target_value is not None
            and fundamental_target_value > 0
            and current_fundamental_value is not None
            and current_fundamental_value > 0
        ):
            fundamental_change = (
                fundamental_target_value / current_fundamental_value - 1
            ) * 100
            fundamental_change_source = "目标EPS/BVPS反算"
        historical_band = historical_multiple_band(code, method, scenario, current_multiple)
        if historical_band:
            if multiple_low is not None and multiple_high is not None:
                floor = historical_band.get("floor")
                ceiling = historical_band.get("ceiling")
                if scenario == "悲观" and current_multiple:
                    floor = min(floor, current_multiple * 0.8) if floor is not None else current_multiple * 0.8
                    ceiling = min(ceiling, current_multiple) if ceiling is not None else current_multiple
                if floor is not None and ceiling is not None:
                    multiple_low = max(floor, min(ceiling, multiple_low))
                    multiple_high = max(floor, min(ceiling, multiple_high))
                if multiple_low > multiple_high:
                    multiple_low, multiple_high = multiple_high, multiple_low
                multiple_source = "AI情景假设（历史分位约束）"
            else:
                multiple_low = historical_band["low"]
                multiple_high = historical_band["high"]
                multiple_source = historical_band["source"]
        else:
            multiple_source = "AI情景假设"
        value_low = None
        value_high = None
        upside_low = None
        upside_high = None
        if (
            current_price is not None
            and current_price > 0
            and current_multiple is not None
            and current_multiple > 0
            and fundamental_change is not None
            and multiple_low is not None
            and multiple_high is not None
            and multiple_low > 0
            and multiple_high > 0
        ):
            factor = max(0.05, 1 + fundamental_change / 100)
            value_low = current_price * factor * min(multiple_low, multiple_high) / current_multiple
            value_high = current_price * factor * max(multiple_low, multiple_high) / current_multiple
            upside_low = (value_low / current_price - 1) * 100
            upside_high = (value_high / current_price - 1) * 100
        rows.append(
            {
                "scenario": scenario,
                "probability_pct": probability,
                "trigger": str(item.get("trigger") or ""),
                "risk": str(item.get("risk") or ""),
                "method": method or "无法估算",
                "fundamental_label": "每股盈利累计变化" if method == "PE" else "每股净资产累计变化" if method == "PB" else "基本面变化",
                "fundamental_change_pct": fundamental_change,
                "fundamental_change_source": fundamental_change_source,
                "current_fundamental_value": safe_round(current_fundamental_value, 4),
                "fundamental_target_value": safe_round(fundamental_target_value, 4),
                "forecast_target_year": forecast_target_year,
                "assumption_source": assumption_source,
                "target_multiple_low": multiple_low,
                "target_multiple_high": multiple_high,
                "current_multiple": current_multiple,
                "value_low": safe_round(value_low, 2),
                "value_high": safe_round(value_high, 2),
                "upside_low_pct": safe_round(upside_low, 1),
                "upside_high_pct": safe_round(upside_high, 1),
                "basis": (
                    (
                        (
                            f"{historical_band['period']}的{historical_band['source']}区间，"
                            f"样本{historical_band['sample_size']}日；"
                        )
                        if historical_band
                        else ""
                    )
                    + (
                        f"{forecast_target_year or '目标期'}"
                        f"{'EPS' if method == 'PE' else 'BVPS' if method == 'PB' else '基本面'}"
                        f"{safe_round(fundamental_target_value, 4)}，"
                        f"相对当前隐含值{safe_round(current_fundamental_value, 4)}反算；"
                        if fundamental_target_value is not None
                        and current_fundamental_value is not None
                        else ""
                    )
                    + (f"假设类型：{assumption_source}；" if assumption_source else "")
                    + f"基本面依据：{str(item.get('basis') or '材料不足')}"
                )[:460],
                "multiple_source": multiple_source,
                "available": value_low is not None and value_high is not None,
            }
        )
    return {
        "current_price": current_price,
        "currency": quote.get("currency") or "CNY",
        "horizon": "未来1-3年",
        "method_note": "目标价值由当前每股盈利/净资产、情景基本面变化和目标估值倍数统一计算；情景概率为AI基于当前证据给出的相对权重，不代表统计学胜率。",
        "rows": rows,
    }


def governance_analysis_rows(
    governance_card: dict[str, Any],
    governance_review: dict[str, Any],
) -> list[dict[str, Any]]:
    review_rows = (governance_review.get("metric_comments") or []) if isinstance(governance_review, dict) else []
    review_by_dimension = {
        str(item.get("dimension") or ""): item
        for item in review_rows
        if isinstance(item, dict) and item.get("dimension")
    }
    metrics = governance_card.get("metrics") or {}
    rows = []
    for component in governance_card.get("governance_components") or []:
        if not isinstance(component, dict):
            continue
        name = str(component.get("name") or "")
        ai_item = review_by_dimension.get(name) or {}
        metric_texts = []
        for metric_name in component.get("metric_names") or []:
            display = metric_display_text(metrics.get(metric_name))
            if display != "-":
                metric_texts.append(f"{metric_name} {display}")
        status = str(ai_item.get("status") or "").strip()
        if not status:
            status = "；".join(metric_texts) if metric_texts else "需要AI结合多年材料判断"
        rows.append(
            {
                "dimension": name,
                "status": status,
                "comment": str(ai_item.get("comment") or "").strip(),
                "score": component.get("score"),
            }
        )
    return rows


def metric_display_text(value: Any) -> str:
    if not isinstance(value, dict):
        return str(value) if value not in (None, "") else "-"
    raw_value = value.get("value")
    if raw_value in (None, ""):
        return "-"
    unit = value.get("unit") or ""
    if isinstance(raw_value, (int, float)):
        return f"{safe_round(float(raw_value), 2)}{unit}"
    return f"{raw_value}{unit}"


def growth_capital_quality_rows(
    growth_review: dict[str, Any],
    financial_card: dict[str, Any],
    governance_card: dict[str, Any],
) -> list[dict[str, Any]]:
    raw_rows = growth_review.get("capital_quality_rows") or []
    rows_by_dimension = {
        str(item.get("dimension") or ""): dict(item)
        for item in raw_rows
        if isinstance(item, dict) and item.get("dimension")
    }
    financial_metrics = financial_card.get("metrics") or {}
    governance_metrics = governance_card.get("metrics") or {}

    capex = metric_display_text(governance_metrics.get("近五年资本开支/经营现金流"))
    cash_retention = metric_display_text(governance_metrics.get("资本开支后自由现金保留率"))
    cash_conversion = metric_display_text(financial_metrics.get("经营现金流/净利润"))
    retained_return = metric_display_text(governance_metrics.get("留存利润增量回报代理"))
    leverage = metric_display_text(financial_metrics.get("资产负债率"))
    cash_to_liabilities = metric_display_text(financial_metrics.get("现金/负债"))

    objective_status = {
        "资本开支强度": f"近五年资本开支/经营现金流 {capex}" if capex != "-" else "",
        "现金流自我支持": "；".join(
            text
            for text in [
                f"资本开支后自由现金保留率 {cash_retention}" if cash_retention != "-" else "",
                f"经营现金流/净利润 {cash_conversion}" if cash_conversion != "-" else "",
            ]
            if text
        ),
        "增量回报线索": (
            f"留存利润增量回报代理 {retained_return}（仅为代理线索，不等于增量ROIC）"
            if retained_return != "-"
            else ""
        ),
        "外部融资依赖": "；".join(
            text
            for text in [
                f"资产负债率 {leverage}" if leverage != "-" else "",
                f"现金/负债 {cash_to_liabilities}" if cash_to_liabilities != "-" else "",
            ]
            if text
        ),
    }
    ordered_dimensions = [
        "资本开支强度",
        "营运资金占用",
        "现金流自我支持",
        "增量回报线索",
        "外部融资依赖",
    ]
    rows = []
    for dimension in ordered_dimensions:
        raw = rows_by_dimension.get(dimension) or {}
        status = objective_status.get(dimension) or str(raw.get("status") or "材料未披露")
        comment = str(raw.get("comment") or "")
        if dimension == "资本开支强度" and capex != "-":
            comment = "该比率用于观察扩张的资本强度，仍需结合维护性资本开支、在建工程和未来产能计划复核。"
        if dimension == "现金流自我支持" and cash_retention != "-":
            comment = "自由现金保留率反映扣除资本开支后的现金余量；仍需结合净现比和营运资金变化判断自我造血质量。"
        if dimension == "增量回报线索":
            comment = "该指标只提供留存资金与利润改善的代理线索，需结合新增产能、项目兑现和真实增量回报交叉验证。"
        if dimension == "外部融资依赖" and objective_status.get(dimension):
            comment = "现有资产负债指标可用于观察融资压力，是否依赖外部融资仍需结合有息负债和融资现金流明细复核。"
        rows.append(
            {
                "dimension": dimension,
                "status": status,
                "comment": comment or "当前材料不足，需结合后续定期报告继续验证。",
            }
        )
    return rows


def growth_capital_quality_summary(
    growth_review: dict[str, Any],
    financial_card: dict[str, Any],
    governance_card: dict[str, Any],
) -> str:
    financial_metrics = financial_card.get("metrics") or {}
    governance_metrics = governance_card.get("metrics") or {}
    capex = metric_display_text(governance_metrics.get("近五年资本开支/经营现金流"))
    cash_retention = metric_display_text(governance_metrics.get("资本开支后自由现金保留率"))
    cash_conversion = metric_display_text(financial_metrics.get("经营现金流/净利润"))
    if any(value != "-" for value in [capex, cash_retention, cash_conversion]):
        facts = []
        if capex != "-":
            facts.append(f"近五年资本开支/经营现金流为{capex}")
        if cash_retention != "-":
            facts.append(f"资本开支后自由现金保留率为{cash_retention}")
        if cash_conversion != "-":
            facts.append(f"经营现金流/净利润为{cash_conversion}")
        return (
            "，".join(facts)
            + "。这些指标用于判断增长的资金负担和现金自给能力；营运资金、外部融资及真实增量回报仍需结合明细持续验证。"
        )[:220]
    return str(growth_review.get("capital_quality_summary") or "")[:220]


def build_v2_score(
    code: str,
    *,
    generate_ai: bool = False,
    force: bool = False,
    schedule_updates: bool = True,
) -> dict[str, Any]:
    normalized = normalize_code(code)
    research = build_research(normalized, schedule_updates=schedule_updates)
    cards = {card.get("id"): card for card in research.get("scores", [])}
    ai_result = None
    cached = read_cache(normalized, "ai_v2_score", allow_stale=False)
    if cached is not None and not force:
        cached_data = cached.get("data") or {}
        if valid_cached_v2_ai_score(cached_data):
            ai_result = {**cached_data, "cached": True, "as_of": cached.get("fetched_at_text")}
    if generate_ai:
        ai_result = build_ai_v2_score(normalized, research, force=force)
    ai_score = (ai_result or {}).get("score") or {}
    ai_dimensions = ai_score.get("dimensions") or {}
    financial_ai_review = ai_score.get("financial_resilience_review") or {}
    moat_ai_review = ai_score.get("moat_quality_review") or {}
    growth_ai_review = ai_score.get("growth_potential_review") or {}
    valuation_ai_review = ai_score.get("valuation_safety_review") or {}
    governance_ai_review = ai_score.get("governance_capital_review") or {}

    financial_card = cards.get("financial_resilience", {})
    moat_card = cards.get("moat_proxy", {})
    growth_card = cards.get("growth", {})
    valuation_card = cards.get("valuation_safety", {})
    governance_card = cards.get("governance_capital", {})
    risk_card = cards.get("risk", {})

    dimensions = [
        v2_dimension(
            dimension_id="financial_resilience",
            name="财务抗压性",
            method=financial_card.get("method") or "类型化规则评分",
            rule_score=card_score(financial_card),
            ai_item=financial_ai_review,
            rule_weight=1.0,
            metrics=financial_card.get("metrics") or {},
            evidence=(financial_card.get("evidence") or [])[:4],
        ),
        v2_dimension(
            dimension_id="moat_quality",
            name="护城河质量",
            method="护城河代理指标50% + AI证据50%",
            rule_score=card_score(moat_card),
            ai_item=ai_dimensions.get("moat_quality"),
            rule_weight=0.5,
            metrics=moat_card.get("metrics") or {},
            evidence=(moat_card.get("evidence") or [])[:4],
        ),
        v2_dimension(
            dimension_id="growth_potential",
            name="增长潜力",
            method="历史增长规则40% + AI增长证据60%",
            rule_score=card_score(growth_card),
            ai_item=ai_dimensions.get("growth_potential"),
            rule_weight=0.4,
            metrics=growth_card.get("metrics") or {},
            evidence=(growth_card.get("evidence") or [])[:4],
        ),
        v2_dimension(
            dimension_id="valuation_safety",
            name="估值安全垫",
            method="类型化估值规则评分",
            rule_score=card_score(valuation_card),
            ai_item=valuation_ai_review,
            rule_weight=1.0,
            metrics=valuation_card.get("metrics") or {},
            evidence=(valuation_card.get("evidence") or [])[:4],
        ),
        v2_dimension(
            dimension_id="governance_capital",
            name="治理与资本配置",
            method="客观规则60% + AI证据40%",
            rule_score=card_score(governance_card),
            ai_item=ai_dimensions.get("governance_capital"),
            rule_weight=0.6,
            metrics=governance_card.get("metrics") or {},
            evidence=(governance_card.get("evidence") or [])[:4],
        ),
    ]
    for item in dimensions:
        if item.get("id") == "moat_quality":
            item["analysis_rows"] = moat_quality_rows(moat_card, moat_ai_review)
            item["ai_summary"] = (
                moat_ai_review.get("summary")
                or item.get("ai_reason")
                or ""
            )
        if item.get("id") == "growth_potential":
            item["is_financial_growth"] = is_financial_growth_card(growth_card)
            item["historical_rows"] = growth_historical_rows(growth_card, growth_ai_review)
            item["forecast_rows"] = growth_forecast_rows(growth_ai_review, growth_card)
            item["capital_quality_rows"] = growth_capital_quality_rows(
                growth_ai_review,
                financial_card,
                governance_card,
            )
            item["capital_quality_summary"] = growth_capital_quality_summary(
                growth_ai_review,
                financial_card,
                governance_card,
            )
            item["ai_summary"] = (
                growth_ai_review.get("summary")
                or item.get("ai_reason")
                or ""
            )
        if item.get("id") == "valuation_safety":
            item["analysis_rows"] = valuation_analysis_rows(valuation_card, valuation_ai_review)
            item["scenario_rows"] = valuation_scenario_rows(valuation_ai_review)
            item["ai_summary"] = valuation_ai_review.get("summary") or ""
        if item.get("id") == "governance_capital":
            item["analysis_rows"] = governance_analysis_rows(governance_card, governance_ai_review)
            item["ai_summary"] = governance_ai_review.get("summary") or item.get("ai_reason") or ""
            item["red_flags"] = governance_ai_review.get("red_flags") or []
            item["tracking"] = governance_ai_review.get("tracking") or []
    total_weight = sum(item["weight"] for item in dimensions if item.get("score") is not None)
    total = (
        sum(float(item["score"]) * item["weight"] for item in dimensions if item.get("score") is not None) / total_weight
        if total_weight
        else None
    )
    risk_alerts = []
    risk_alert = research.get("risk_alert") or {}
    risk_alerts.extend(risk_alert.get("reasons") or [])
    if ai_score.get("risk_alerts"):
        risk_alerts.extend(ai_score.get("risk_alerts") or [])
    for item in dimensions:
        if item["id"] == "governance_capital":
            risk_alerts.extend(item.get("red_flags") or [])

    return {
        "code": normalized,
        "rubric_version": V2_RUBRIC_VERSION,
        "quote": research.get("quote") or {},
        "company": research.get("company") or {},
        "company_type": research.get("company_type") or {},
        "data_dates": research.get("data_dates") or {},
        "total_score": total,
        "conclusion": v2_conclusion(total),
        "investment_overview": {
            "overall": str(ai_score.get("overall") or "")[:220],
            "as_of": (ai_result or {}).get("as_of"),
        },
        "business_model": ai_score.get("business_model") or {"summary": "", "items": []},
        "dimensions": dimensions,
        "risk_alerts": list(dict.fromkeys(str(item) for item in risk_alerts if item))[:8],
        "reverse_validation": ai_score.get("reverse_validation")
        or {"bear_case": "", "failure_conditions": [], "next_report_checks": []},
        "scenario_valuation": build_scenario_valuation(
            normalized,
            valuation_ai_review,
            research.get("quote") or {},
        ),
        "ai": ai_result or {"configured": None, "cached": False, "score": None},
        "refresh": research.get("refresh") or {},
    }


def v2_conclusion(score: float | None) -> str:
    if score is None:
        return "待建档"
    if score >= 8.5:
        return "综合质量强，估值与风险仍需复核"
    if score >= 7:
        return "整体较稳，适合继续跟踪关键变量"
    if score >= 5.5:
        return "中性，需要明确优势和风险边界"
    if score >= 4:
        return "偏弱，需谨慎复核主要短板"
    return "高风险，暂不适合依赖自动评分"


def build_ai_evidence_review(code: str, *, force: bool = False) -> dict[str, Any]:
    normalized = normalize_code(code)
    documents = build_document_texts(normalized)
    research = build_research(normalized, schedule_updates=False)
    event_materials = build_event_materials(build_event_research_bundle(normalized, research))
    payload = ai_evidence_payload(documents, event_materials=event_materials)
    signature = ai_payload_signature(payload)
    cached = read_cache(normalized, "ai_evidence_review", allow_stale=False)
    if cached is not None and not force:
        data = cached.get("data") or {}
        if data.get("signature") == signature:
            return {**data, "cached": True, "as_of": cached.get("fetched_at_text")}

    config = ai_config()
    if not config["configured"]:
        return {
            "code": normalized,
            "configured": False,
            "cached": False,
            "as_of": None,
            "model": config["model"],
            "message": "未配置 AI_API_KEY。配置后可进行 AI 证据精筛。",
            "signature": signature,
            "review": None,
        }
    if not payload.get("candidates"):
        return {
            "code": normalized,
            "configured": True,
            "cached": False,
            "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "model": config["model"],
            "message": "当前没有可供 AI 精筛的候选证据。",
            "signature": signature,
            "review": {
                "overall": "候选证据不足，暂不能进行证据精筛。",
                "categories": [],
                "watch_points": ["需要先成功提取年报或研报正文。"],
            },
        }

    raw = call_ai_messages(ai_evidence_review_prompt(payload), timeout=75)
    review = normalize_ai_evidence_review(raw, payload)
    result = {
        "code": normalized,
        "configured": True,
        "cached": False,
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "model": config["model"],
        "signature": signature,
        "payload_summary": {
            "candidate_count": len(payload.get("candidates") or []),
            "event_count": event_materials.get("total") or 0,
            "document_summary": payload.get("document_summary") or {},
        },
        "event_materials": event_materials,
        "review": review,
    }
    write_cache(normalized, "ai_evidence_review", result)
    return result


def build_ai_explanation(code: str, *, force: bool = False) -> dict[str, Any]:
    normalized = normalize_code(code)
    research = build_research(normalized, schedule_updates=False)
    payload = ai_research_payload(research)
    signature = ai_payload_signature(payload)
    cached = read_cache(normalized, "ai_explanation", allow_stale=False)
    if cached is not None and not force:
        data = cached.get("data") or {}
        if data.get("signature") == signature:
            return {**data, "cached": True, "as_of": cached.get("fetched_at_text")}

    config = ai_config()
    if not config["configured"]:
        return {
            "configured": False,
            "cached": False,
            "as_of": None,
            "model": config["model"],
            "message": "未配置 AI_API_KEY。配置后可生成 AI 解读。",
            "signature": signature,
            "explanation": None,
        }

    explanation = call_ai_chat(payload)
    result = {
        "configured": True,
        "cached": False,
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "model": config["model"],
        "signature": signature,
        "explanation": explanation,
    }
    write_cache(normalized, "ai_explanation", result)
    return result


def build_research(code: str, *, schedule_updates: bool = True) -> dict[str, Any]:
    normalized = normalize_code(code)
    register_watch_code(normalized)
    refresh_needed = needs_refresh(normalized)
    refresh_scheduled = schedule_refresh(normalized) if schedule_updates and refresh_needed else False
    results = cache_snapshot(normalized)
    result_map = {item["name"]: item for item in results}
    if not result_map["quote"]["ok"] and result_map.get("pe_history", {}).get("ok"):
        company_data = (result_map.get("company") or {}).get("data") or {}
        if not company_data.get("name"):
            company_data = {**company_data, "name": infer_company_name_from_results(results)}
        fallback_quote = quote_from_pe_history(
            normalized,
            result_map["pe_history"].get("data") or [],
            company_data,
        )
        if fallback_quote:
            result_map["quote"] = {
                "name": "quote",
                "ok": True,
                "data": fallback_quote,
                "error": "实时行情暂未取得，使用PE历史最新收盘兜底",
                "cached": True,
                "cache_stale": False,
                "fallback": True,
                "as_of": fallback_quote.get("as_of"),
            }
    elif result_map["quote"]["ok"]:
        quote_data = result_map["quote"].get("data") or {}
        if quote_data.get("name") in (None, "", display_code(normalized)):
            inferred_name = infer_company_name_from_results(results)
            if inferred_name:
                result_map["quote"] = {
                    **result_map["quote"],
                    "data": {**quote_data, "name": inferred_name},
                }
    quote = (
        result_map["quote"]["data"]
        if result_map["quote"]["ok"]
        else {
            "code": display_code(normalized),
            "canonical_code": normalized,
            "market": "HK" if is_hk_code(normalized) else market_prefix(normalized).upper(),
            "currency": "HKD" if is_hk_code(normalized) else "CNY",
            "name": display_code(normalized),
        }
    )
    income_statement = result_map["income_statement"]["data"] if result_map["income_statement"]["ok"] else []
    balance_sheet = result_map["balance_sheet"]["data"] if result_map["balance_sheet"]["ok"] else []
    cash_flow = result_map["cash_flow"]["data"] if result_map["cash_flow"]["ok"] else []

    extended_names = (
        "quarterly_income_statement",
        "quarterly_balance_sheet",
        "quarterly_cash_flow",
        "financial_indicators",
        "pe_history",
        "company",
        "concepts",
        "reports",
        "dividends",
        "buybacks",
        "holders",
        "lockup",
        "announcements",
        "news",
        "margin",
        "block_trades",
    )
    extended_results = [
        result_map[name]
        for name in extended_names
        if name in result_map
    ]
    extended_results = [
        result_map[name]
        for name in ("quote", "income_statement", "balance_sheet", "cash_flow")
    ] + extended_results

    payload = ResearchBundle(
        quote=quote,
        income_statement=income_statement,
        balance_sheet=balance_sheet,
        cash_flow=cash_flow,
        extended_results=extended_results,
    ).to_dict()
    payload["refresh"] = {
        "mode": "cache_only",
        "needed": refresh_needed,
        "scheduled": refresh_scheduled,
        "queue_size": REFRESH_QUEUE.qsize(),
        "message": "后台更新中，当前展示缓存数据" if refresh_scheduled else "缓存有效",
    }
    return payload


def build_valuation(code: str) -> dict[str, Any]:
    return build_research(code)


def build_calibration_diagnostics(research: dict[str, Any]) -> dict[str, Any]:
    score_cards = [card for card in research.get("scores", []) if card.get("id") != "ai_subjective"]
    numeric_cards = [card for card in score_cards if isinstance(card.get("score"), int)]
    low_cards = [card for card in numeric_cards if int(card.get("score") or 0) <= LOW_MODULE_THRESHOLD]
    pending_cards = [card for card in score_cards if card.get("score") is None and card.get("id") != "risk"]
    review_cards = [
        card
        for card in score_cards
        if card.get("review_required") and card not in low_cards and card not in pending_cards
        and card.get("id") != "moat_proxy"
    ]

    def module_label(card: dict[str, Any]) -> str:
        return f"{card.get('name', '-')}{card.get('score') if card.get('score') is not None else '待评'}"

    def first_action_note(card: dict[str, Any]) -> str | None:
        for item in card.get("evidence") or []:
            if item.startswith(("未达标", "待取数")):
                return item
        return None

    issues: list[str] = []
    readiness = research.get("readiness") or {}
    missing = readiness.get("core_missing_labels") or []
    if missing:
        issues.append(f"核心数据缺口：{'、'.join(missing[:3])}")
    short_flags = research.get("short_flags") or shortboard_flags(score_cards)
    if short_flags:
        issues.append(f"短板标签：{'、'.join(short_flags[:3])}")
    if low_cards:
        issues.append(f"低分模块：{'、'.join(module_label(card) for card in low_cards[:3])}")
    for card in low_cards[:2]:
        note = first_action_note(card)
        if note:
            issues.append(f"{card.get('name', '-')}: {note}")
    for card in score_cards:
        for item in card.get("evidence") or []:
            if item.startswith("估值红线"):
                issues.append(f"{card.get('name', '-')}: {item}")
                break
    if pending_cards:
        issues.append(f"待评模块：{'、'.join(card.get('name', '-') for card in pending_cards[:3])}")
    if not issues:
        issues.append("核心财务规则暂无明显异常")

    company_type = research.get("company_type") or {}
    strengths = sorted(numeric_cards, key=lambda card: int(card.get("score") or 0), reverse=True)[:2]
    spread = None
    if numeric_cards:
        scores = [int(card.get("score") or 0) for card in numeric_cards]
        spread = max(scores) - min(scores)

    return {
        "issues": issues[:4],
        "strengths": [module_label(card) for card in strengths],
        "low_modules": [card.get("id") for card in low_cards],
        "pending_modules": [card.get("id") for card in pending_cards],
        "review_modules": [card.get("id") for card in review_cards],
        "short_flags": short_flags,
        "score_spread": spread,
        "type_rationale": company_type.get("rationale", ""),
    }


CALIBRATION_MODULE_NAMES = {
    "financial_resilience": "抗压",
    "growth": "增长",
    "moat_proxy": "质量",
    "valuation_safety": "估值",
}


def calibration_metric(score_card: dict[str, Any] | None, name: str) -> dict[str, Any]:
    if not score_card:
        return {}
    metric_value = (score_card.get("metrics") or {}).get(name)
    return metric_value if isinstance(metric_value, dict) else {}


def build_calibration_report(rows: list[dict[str, Any]], group_summary: dict[str, dict[str, Any]]) -> dict[str, Any]:
    scored = [row for row in rows if isinstance(row.get("total_score"), (int, float))]
    overall_avg = (
        sum(float(row["total_score"]) for row in scored) / len(scored)
        if scored
        else None
    )
    module_report: list[dict[str, Any]] = []
    for module_id, module_name in CALIBRATION_MODULE_NAMES.items():
        values = [
            row.get("scores", {}).get(module_id)
            for row in rows
            if isinstance(row.get("scores", {}).get(module_id), (int, float))
        ]
        low_rows = [
            row for row in rows
            if isinstance(row.get("scores", {}).get(module_id), (int, float))
            and float(row.get("scores", {}).get(module_id)) <= LOW_MODULE_THRESHOLD
        ]
        pending_rows = [
            row for row in rows
            if row.get("scores", {}).get(module_id) is None
            or module_id in (row.get("diagnostics") or {}).get("pending_modules", [])
        ]
        review_rows = [
            row for row in rows
            if module_id in (row.get("diagnostics") or {}).get("review_modules", [])
        ]
        if module_id == "moat_proxy":
            review_rows = []
        module_report.append(
            {
                "id": module_id,
                "name": module_name,
                "avg_score": safe_round(sum(float(value) for value in values) / len(values), 2) if values else None,
                "scored": len(values),
                "low_count": len(low_rows),
                "pending_count": len(pending_rows),
                "review_count": len(review_rows),
                "low_samples": [
                    {"code": row.get("code"), "name": row.get("name"), "score": row.get("scores", {}).get(module_id)}
                    for row in low_rows[:5]
                ],
            }
        )
    module_report.sort(
        key=lambda item: (
            -(item.get("low_count") or 0),
            item.get("avg_score") if item.get("avg_score") is not None else 99,
        )
    )

    group_alerts: list[dict[str, Any]] = []
    for group_name, item in group_summary.items():
        avg_score = item.get("avg_score")
        low_modules = sorted((item.get("low_module_counts") or {}).items(), key=lambda value: value[1], reverse=True)
        reasons: list[str] = []
        severity = "normal"
        if item.get("complete", 0) < item.get("total", 0):
            reasons.append(f"建档未完成 {item.get('complete', 0)}/{item.get('total', 0)}")
        if avg_score is not None and overall_avg is not None:
            if avg_score <= overall_avg - 0.7:
                severity = "low"
                reasons.append(f"均分低于总体 {safe_round(overall_avg - avg_score, 2)}")
            elif avg_score >= overall_avg + 0.7:
                severity = "high"
                reasons.append(f"均分高于总体 {safe_round(avg_score - overall_avg, 2)}")
        if item.get("low_count", 0) > 0:
            severity = "low"
            reasons.append(f"低分样本 {item.get('low_count', 0)} 只")
        if low_modules:
            reasons.append(
                "集中低分：" + "、".join(f"{CALIBRATION_MODULE_NAMES.get(module_id, module_id)} {count}" for module_id, count in low_modules[:2])
            )
        if reasons:
            group_alerts.append(
                {
                    "name": group_name,
                    "severity": severity,
                    "avg_score": avg_score,
                    "low_count": item.get("low_count", 0),
                    "complete": item.get("complete", 0),
                    "total": item.get("total", 0),
                    "reasons": reasons[:3],
                }
            )
    group_alerts.sort(
        key=lambda item: (
            0 if item.get("severity") == "low" else 1,
            -(item.get("low_count") or 0),
            item.get("avg_score") if item.get("avg_score") is not None else 99,
        )
    )

    pe_rows = [row for row in rows if isinstance(row.get("pe_percentile"), (int, float))]
    high_pe_rows = sorted(
        [row for row in pe_rows if float(row.get("pe_percentile")) > 70],
        key=lambda row: float(row.get("pe_percentile")),
        reverse=True,
    )
    valuation_low_rows = [
        row for row in rows
        if isinstance(row.get("scores", {}).get("valuation_safety"), (int, float))
        and float(row.get("scores", {}).get("valuation_safety")) <= LOW_MODULE_THRESHOLD
    ]
    valuation_report = {
        "sample_count": len(pe_rows),
        "missing_count": len(rows) - len(pe_rows),
        "avg_percentile": safe_round(sum(float(row["pe_percentile"]) for row in pe_rows) / len(pe_rows), 1) if pe_rows else None,
        "high_percentile_count": len(high_pe_rows),
        "low_valuation_count": len(valuation_low_rows),
        "high_percentile_samples": [
            {
                "code": row.get("code"),
                "name": row.get("name"),
                "pe_percentile": row.get("pe_percentile"),
                "valuation_score": row.get("scores", {}).get("valuation_safety"),
            }
            for row in high_pe_rows[:6]
        ],
    }

    review_candidates = sorted(
        [
            row for row in rows
            if isinstance(row.get("total_score"), (int, float))
            and (
                float(row.get("total_score")) < WATCH_SCORE_THRESHOLD
                or (row.get("diagnostics") or {}).get("score_spread", 0) >= 5
                or (row.get("diagnostics") or {}).get("pending_modules")
            )
        ],
        key=lambda row: (float(row.get("total_score") or 0), -float((row.get("diagnostics") or {}).get("score_spread") or 0)),
    )
    review_samples = [
        {
            "code": row.get("code"),
            "name": row.get("name"),
            "group": row.get("sample_group"),
            "score": row.get("total_score"),
            "reason": "；".join((row.get("diagnostics") or {}).get("issues", [])[:2]),
        }
        for row in review_candidates[:8]
    ]

    recommendations: list[str] = []
    top_module = module_report[0] if module_report else None
    if top_module and top_module.get("low_count"):
        recommendations.append(f"优先复核{top_module['name']}模块，低分样本 {top_module['low_count']} 只。")
    if valuation_report["high_percentile_count"]:
        recommendations.append(f"PE 历史分位高于 70% 的样本 {valuation_report['high_percentile_count']} 只，需分行业复核估值适配性。")
    if group_alerts:
        recommendations.append(f"优先查看 {group_alerts[0]['name']} 样本组：{'；'.join(group_alerts[0]['reasons'][:2])}。")
    readiness_missing = sum(1 for row in rows if not (row.get("readiness") or {}).get("core_ready"))
    if readiness_missing:
        recommendations.append(f"仍有 {readiness_missing} 只样本核心数据未齐，暂缓基于全样本下结论。")
    if not recommendations:
        recommendations.append("当前样本池未发现明显集中异常，下一步可扩大样本或微调阈值。")

    return {
        "overall": {
            "sample_count": len(rows),
            "scored_count": len(scored),
            "avg_score": safe_round(overall_avg, 2),
            "high_count": sum(1 for row in scored if float(row["total_score"]) >= HIGH_SCORE_THRESHOLD),
            "watch_count": sum(1 for row in scored if WATCH_SCORE_THRESHOLD <= float(row["total_score"]) < HIGH_SCORE_THRESHOLD),
            "low_count": sum(1 for row in scored if float(row["total_score"]) < WATCH_SCORE_THRESHOLD),
        },
        "module_report": module_report,
        "group_alerts": group_alerts[:8],
        "valuation_report": valuation_report,
        "review_samples": review_samples,
        "recommendations": recommendations[:4],
    }


def build_backtest() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for code in BACKTEST_SAMPLE_CODES:
        sample_group = BACKTEST_SAMPLE_GROUP_BY_CODE.get(code, "未分组")
        try:
            research = build_research(code, schedule_updates=False)
            if needs_refresh(code):
                schedule_refresh(code)
            valuation_card = next(
                (card for card in research.get("scores", []) if card.get("id") == "valuation_safety"),
                {},
            )
            risk_card = next(
                (card for card in research.get("scores", []) if card.get("id") == "risk"),
                {},
            )
            pe_percentile_metric = calibration_metric(valuation_card, "PE历史分位")
            score_map = {
                card["id"]: card.get("score")
                for card in research.get("scores", [])
                if card.get("id") != "ai_subjective"
            }
            rows.append(
                {
                    "code": code,
                    "name": research.get("quote", {}).get("name") or code,
                    "sample_group": sample_group,
                    "company_type": research.get("company_type", {}).get("name", ""),
                    "type_rationale": research.get("company_type", {}).get("rationale", ""),
                    "total_score": research.get("total_score"),
                    "raw_total_score": research.get("raw_total_score"),
                    "conclusion": research.get("conclusion", ""),
                    "readiness": research.get("readiness", {}),
                    "scores": score_map,
                    "short_flags": research.get("short_flags", []),
                    "risk_alert": {
                        "level": risk_card.get("risk_level") or risk_card.get("display_score") or "待确认",
                        "score": risk_card.get("risk_score"),
                        "reasons": risk_card.get("risk_reasons") or [],
                    },
                    "pe_percentile": pe_percentile_metric.get("value"),
                    "pe_percentile_source": pe_percentile_metric.get("source", ""),
                    "valuation_method": valuation_card.get("method", ""),
                    "diagnostics": build_calibration_diagnostics(research),
                }
            )
        except Exception as exc:
            rows.append(
                {
                    "code": code,
                    "name": code,
                    "sample_group": sample_group,
                    "company_type": "",
                    "type_rationale": "",
                    "total_score": None,
                    "raw_total_score": None,
                    "conclusion": f"回测失败：{exc}",
                    "readiness": {"core_ready": False},
                    "scores": {},
                    "short_flags": [],
                    "risk_alert": {"level": "待确认", "score": None, "reasons": []},
                    "pe_percentile": None,
                    "pe_percentile_source": "",
                    "valuation_method": "",
                    "diagnostics": {"issues": [f"回测失败：{exc}"], "strengths": [], "low_modules": [], "pending_modules": []},
                }
            )
    scored = [row for row in rows if isinstance(row.get("total_score"), (int, float))]
    low_module_counts: dict[str, int] = {}
    for row in rows:
        for module_id in (row.get("diagnostics") or {}).get("low_modules", []):
            low_module_counts[module_id] = low_module_counts.get(module_id, 0) + 1
    missing_source_counts: dict[str, int] = {}
    complete_count = 0
    for row in rows:
        readiness = row.get("readiness") or {}
        if readiness.get("core_ready"):
            complete_count += 1
        for label in readiness.get("core_missing_labels") or []:
            missing_source_counts[label] = missing_source_counts.get(label, 0) + 1
    group_summary: dict[str, dict[str, Any]] = {}
    for group in BACKTEST_SAMPLE_GROUPS:
        group_rows = [row for row in rows if row.get("sample_group") == group]
        group_scored = [row for row in group_rows if isinstance(row.get("total_score"), (int, float))]
        group_low_module_counts: dict[str, int] = {}
        for row in group_rows:
            for module_id in (row.get("diagnostics") or {}).get("low_modules", []):
                group_low_module_counts[module_id] = group_low_module_counts.get(module_id, 0) + 1
        group_summary[group] = {
            "total": len(group_rows),
            "scored": len(group_scored),
            "complete": sum(1 for row in group_rows if (row.get("readiness") or {}).get("core_ready")),
            "completion_percent": safe_round(
                sum(1 for row in group_rows if (row.get("readiness") or {}).get("core_ready")) / len(group_rows) * 100
                if group_rows
                else 0,
                0,
            ),
            "avg_score": safe_round(sum(float(row["total_score"]) for row in group_scored) / len(group_scored), 2)
            if group_scored
            else None,
            "high_count": sum(1 for row in group_scored if float(row["total_score"]) >= HIGH_SCORE_THRESHOLD),
            "watch_count": sum(1 for row in group_scored if WATCH_SCORE_THRESHOLD <= float(row["total_score"]) < HIGH_SCORE_THRESHOLD),
            "low_count": sum(1 for row in group_scored if float(row["total_score"]) < WATCH_SCORE_THRESHOLD),
            "low_module_counts": group_low_module_counts,
        }
    calibration_report = build_calibration_report(rows, group_summary)
    return {
        "samples": rows,
        "summary": {
            "total": len(rows),
            "scored": len(scored),
            "avg_score": safe_round(sum(float(row["total_score"]) for row in scored) / len(scored), 2) if scored else None,
            "high_count": sum(1 for row in scored if float(row["total_score"]) >= HIGH_SCORE_THRESHOLD),
            "watch_count": sum(1 for row in scored if WATCH_SCORE_THRESHOLD <= float(row["total_score"]) < HIGH_SCORE_THRESHOLD),
            "low_count": sum(1 for row in scored if float(row["total_score"]) < WATCH_SCORE_THRESHOLD),
            "low_module_counts": low_module_counts,
            "group_summary": group_summary,
            "calibration_report": calibration_report,
            "readiness": {
                "complete": complete_count,
                "building": len(rows) - complete_count,
                "completion_percent": safe_round(complete_count / len(rows) * 100 if rows else 0, 0),
                "missing_source_counts": missing_source_counts,
                "queue_size": REFRESH_QUEUE.qsize(),
            },
        },
    }
