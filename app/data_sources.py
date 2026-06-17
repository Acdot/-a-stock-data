from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from queue import Empty, Queue
from typing import Any, Callable
from concurrent.futures import ThreadPoolExecutor
import json
import math
import re
import threading
import time
import urllib.parse
import urllib.request


UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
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
    "company": 86400,
    "concepts": 86400,
    "reports": 21600,
    "dividends": 86400,
    "holders": 86400,
    "lockup": 21600,
    "announcements": 21600,
}
CACHE_LABELS = {
    "quote": "行情",
    "pe_history": "PE历史估值",
    "income_statement": "利润表",
    "balance_sheet": "资产负债表",
    "cash_flow": "现金流量表",
    "company": "公司资料",
    "concepts": "概念板块",
    "reports": "研报",
    "dividends": "分红",
    "holders": "股东户数",
    "lockup": "解禁",
    "announcements": "公告",
}
CORE_SOURCE_NAMES = ["quote", "income_statement", "balance_sheet", "cash_flow", "company"]
BACKTEST_SAMPLE_GROUPS = {
    "消费品牌": ["600519", "000858", "000568", "600887", "603288", "000651"],
    "制造成长": ["300750", "002594", "601012", "300274", "002371", "300124"],
    "半导体科技": ["688981", "603501", "688012", "002475", "300782", "002415"],
    "医药医疗": ["603259", "300760", "600276", "000538", "300015", "688235"],
    "周期资源": ["601899", "600028", "601088", "600309", "600019", "600031"],
    "公用分红": ["600900", "600886", "600674", "600795", "601985", "600027"],
    "金融": ["000001", "601318", "600030", "300059", "600036", "601166", "601688", "601601"],
    "地产基建": ["600512", "601668", "601390", "601186", "600048", "000002"],
}
BACKTEST_SAMPLE_CODES = [code for codes in BACKTEST_SAMPLE_GROUPS.values() for code in codes]
BACKTEST_SAMPLE_GROUP_BY_CODE = {
    code: group for group, codes in BACKTEST_SAMPLE_GROUPS.items() for code in codes
}
FINANCIAL_REPORT_PERIODS = 12
FINANCIAL_REPORT_TYPE = "4"
WATCHLIST_FILE = CACHE_DIR / "watchlist.json"
REFRESH_QUEUE: Queue[str] = Queue()
REFRESHING_CODES: set[str] = set()
REFRESH_LOCK = threading.Lock()
BACKGROUND_STARTED = False
CACHE_VERSION = 3
CACHE_ITEM_VERSIONS = {
    "income_statement": 4,
    "balance_sheet": 4,
    "cash_flow": 4,
}


def cache_version_for(name: str) -> int:
    return CACHE_ITEM_VERSIONS.get(name, CACHE_VERSION)


def market_prefix(code: str) -> str:
    code = code.strip()
    if code.startswith(("6", "9")):
        return "sh"
    if code.startswith(("8", "4")):
        return "bj"
    return "sz"


def market_id(code: str) -> int:
    return 1 if code.startswith(("6", "9")) else 0


def normalize_code(code: str) -> str:
    digits = re.sub(r"\D", "", code)
    if len(digits) != 6:
        raise ValueError("股票代码需要是 6 位数字")
    return digits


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


def cached_call(code: str, name: str, fn: Callable[[], Any]) -> dict[str, Any]:
    fresh_cache = read_cache(code, name, allow_stale=False)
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
    return [
        ("quote", lambda: tencent_quote(normalized)),
        ("pe_history", lambda: eastmoney_pe_history(normalized, 3000)),
        ("income_statement", lambda: sina_financial_report(normalized, "lrb", FINANCIAL_REPORT_PERIODS)),
        ("balance_sheet", lambda: sina_financial_report(normalized, "fzb", FINANCIAL_REPORT_PERIODS)),
        ("cash_flow", lambda: sina_financial_report(normalized, "llb", FINANCIAL_REPORT_PERIODS)),
        ("company", lambda: eastmoney_stock_info(normalized)),
        ("concepts", lambda: eastmoney_concept_blocks(normalized)),
        ("reports", lambda: eastmoney_reports(normalized, 12)),
        ("dividends", lambda: dividend_history(normalized, 8)),
        ("holders", lambda: holder_num_change(normalized, 8)),
        ("lockup", lambda: lockup_expiry(normalized, 120)),
        ("announcements", lambda: cninfo_announcements(normalized, 8)),
    ]


def refresh_code_data(code: str) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
    jobs = source_jobs(normalized)
    job_map = dict(jobs)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(cached_call, normalized, name, fn) for name, fn in jobs]
        results = [future.result() for future in futures]

    for index, result in enumerate(results):
        if result["ok"]:
            continue
        time.sleep(1)
        retry = cached_call(normalized, result["name"], job_map[result["name"]])
        if retry["ok"]:
            retry["error"] = f"首次失败后重试成功；首次错误：{result['error']}"
            results[index] = retry

    quote_result = next((item for item in results if item["name"] == "quote" and item["ok"]), None)
    for index, result in enumerate(results):
        if result["name"] == "company" and not result["ok"] and quote_result:
            quote_data = quote_result.get("data") or {}
            fallback = {
                "code": normalized,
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
    return [normalize_code(value) for value in values if re.fullmatch(r"\d{6}", str(value))]


def schedule_refresh(code: str) -> bool:
    normalized = normalize_code(code)
    register_watch_code(normalized)
    with REFRESH_LOCK:
        if normalized in REFRESHING_CODES:
            return False
        REFRESHING_CODES.add(normalized)
    REFRESH_QUEUE.put(normalized)
    return True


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
    symbol = f"{market_prefix(normalized)}{normalized}"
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

    return {
        "code": normalized,
        "name": values[1],
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "price": to_float(values[3]),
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
        "pb": to_float(values[46]),
        "limit_up": to_float(values[47]),
        "limit_down": to_float(values[48]),
        "volume_ratio": to_float(values[49]),
        "pe_static": to_float(values[52]),
    }


def eastmoney_realtime_quote(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    payload = eastmoney_json(
        "https://push2.eastmoney.com/api/qt/stock/get",
        {
            "fltt": "2",
            "invt": "2",
            "fields": "f57,f58,f43,f44,f45,f46,f48,f116,f117,f162,f167,f168,f169,f170",
            "secid": f"{market_id(normalized)}.{normalized}",
        },
    )
    data = payload.get("data", {}) or {}
    return {
        "code": normalized,
        "name": data.get("f58", ""),
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "price": to_float(data.get("f43")),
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


def eastmoney_stock_info(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    payload = eastmoney_json(
        "https://push2.eastmoney.com/api/qt/stock/get",
        {
            "fltt": "2",
            "invt": "2",
            "fields": "f57,f58,f84,f85,f127,f116,f117,f189,f43",
            "secid": f"{market_id(normalized)}.{normalized}",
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
            "code": normalized,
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
    payload = eastmoney_json(
        "https://push2.eastmoney.com/api/qt/slist/get",
        {
            "fltt": "2",
            "invt": "2",
            "secid": f"{market_id(normalized)}.{normalized}",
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


def holder_num_change(code: str, page_size: int = 8) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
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


def cninfo_ts_to_date(value: Any) -> str:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000).strftime("%Y-%m-%d")
    return str(value)[:10] if value else ""


def cninfo_orgid(code: str) -> str:
    global CNINFO_ORGID_MAP
    normalized = normalize_code(code)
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
    if normalized.startswith("6"):
        return f"gssh0{normalized}"
    if normalized.startswith(("8", "4")):
        return f"gsbj0{normalized}"
    return f"gssz0{normalized}"


def cninfo_announcements(code: str, page_size: int = 8) -> list[dict[str, Any]]:
    normalized = normalize_code(code)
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
            "url": f"https://www.cninfo.com.cn/new/disclosure/detail?annoId={item.get('announcementId', '')}",
        }
        for item in response.get("announcements", []) or []
    ]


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
    return min(5, max(1, round((passed / len(checks)) * 4 + 1)))


def score_or_pending(checks: list[bool], available: int, min_available: int = 2) -> int | None:
    if available < min_available:
        return None
    return score_from_checks(checks)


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
    "risk": 1.0,
}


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
        "weights": {"valuation_safety": 1.35, "risk": 1.25, "growth": 0.75},
    },
    "construction_infrastructure": {
        "name": "基建工程类",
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
        "weights": {"financial_resilience": 1.25, "valuation_safety": 1.25, "risk": 1.2, "growth": 0.8},
    },
}


TYPE_KEYWORDS = [
    ("financial", ["银行", "保险", "证券", "券商", "多元金融", "金融"]),
    ("cyclical", ["煤炭", "有色", "钢铁", "化工", "石油", "航运", "港口", "稀土", "金属", "采掘"]),
    ("construction_infrastructure", ["基础建设", "工程建设", "建筑", "基建", "装饰", "PPP", "水利建设"]),
    ("healthcare", ["医药", "医疗", "CXO", "创新药", "生物制品", "医疗器械", "化学制药"]),
    ("software_light_asset", ["软件", "互联网", "云计算", "人工智能", "信创", "游戏", "信息技术"]),
    ("manufacturing_growth", ["半导体", "新能源", "电池", "光伏", "机器人", "高端制造", "汽车零部件", "军工", "机械", "电子"]),
    ("utility_dividend", ["电力", "水务", "燃气", "高速", "公路", "铁路", "机场", "公用事业"]),
    ("consumer_brand", ["白酒", "食品", "饮料", "家电", "消费", "旅游", "酒店", "免税", "调味"]),
]

CONCEPT_FINANCIAL_KEYWORDS = ["证券Ⅱ", "证券Ⅲ", "非银金融", "券商概念", "银行Ⅱ", "银行Ⅲ", "保险Ⅱ", "保险Ⅲ", "多元金融"]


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
    tags = concepts.get("tags") or []
    tag_text = " ".join(str(tag) for tag in tags)
    for profile_id, keywords in TYPE_KEYWORDS:
        matched = [keyword for keyword in keywords if keyword in industry]
        if matched:
            return merge_profile(profile_id, f"行业命中关键词：{', '.join(matched[:3])}")
    for profile_id, keywords in TYPE_KEYWORDS:
        if profile_id == "financial":
            matched = [keyword for keyword in CONCEPT_FINANCIAL_KEYWORDS if keyword in tag_text]
            if matched:
                return merge_profile(profile_id, f"概念命中金融主业关键词：{', '.join(matched[:3])}")
            continue
        matched = [keyword for keyword in keywords if keyword in tag_text]
        if matched:
            return merge_profile(profile_id, f"概念命中关键词：{', '.join(matched[:3])}")
    return merge_profile("general", "未命中特定行业关键词，使用通用企业规则")


def metric(value: Any, unit: str = "", digits: int = 2, source: str = "") -> dict[str, Any]:
    return {"value": safe_round(to_float(value), digits), "unit": unit, "source": source}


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
    revenue_growth_stability = positive_ratio(revenue_yoy_values[:4])
    profit_growth_stability = positive_ratio(profit_yoy_values[:4])
    revenue_trend_ok = growth_trend_ok(revenue_cagr, revenue_long_cagr, revenue_yoy_values)
    profit_trend_ok = growth_trend_ok(profit_cagr, profit_long_cagr, profit_yoy_values)

    latest_announcement = (extended.get("announcements") or [{}])[0] if extended.get("announcements") else {}
    latest_report = (extended.get("reports") or [{}])[0] if extended.get("reports") else {}
    qualitative = build_qualitative_evidence(extended)
    pe_history = pe_history_summary(extended.get("pe_history") or [], quote.get("pe_ttm"))
    pe_history_percentile = pe_history.get("percentile")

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
    valuation_available = sum(v is not None for v in [quote.get("pe_ttm"), quote.get("pb"), roe_latest])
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
    elif subtype == "券商":
        resilience_checks = [
            ("资产/权益不高于 6 倍", None if leverage is None else leverage < 6),
            ("手续费收入占比不低于 25%", None if fee_revenue_ratio is None else fee_revenue_ratio > 25),
            ("投资收益占比不高于 55%", None if investment_revenue_ratio is None else investment_revenue_ratio < 55),
            ("年报 ROE 不低于 6%", None if roe_latest is None else roe_latest > 6),
        ]
        resilience_metrics = {
            "资产/权益": metric(leverage, "倍", source=latest_annual_income_label),
            "手续费收入占比": metric(fee_revenue_ratio, "%", source=latest_annual_income_label),
            "投资收益占比": metric(investment_revenue_ratio, "%", source=latest_annual_income_label),
            "年报ROE": metric(roe_latest, "%", source=latest_annual_income_label),
        }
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

    resilience_available = sum(item.get("value") is not None for item in resilience_metrics.values())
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
    if subtype == "银行":
        quality_checks = [
            ("年报 ROE 不低于 8%", None if roe_latest is None else roe_latest > 8),
            ("净利息收入占比不低于 50%", None if interest_revenue_ratio is None else interest_revenue_ratio > 50),
            ("手续费收入占比不低于 10%", None if fee_revenue_ratio is None else fee_revenue_ratio > 10),
            ("投资收益占比不高于 35%", None if investment_revenue_ratio is None else investment_revenue_ratio < 35),
        ]
    elif subtype == "券商":
        quality_checks = [
            ("年报 ROE 不低于 8%", None if roe_latest is None else roe_latest > 8),
            ("手续费收入占比不低于 25%", None if fee_revenue_ratio is None else fee_revenue_ratio > 25),
            ("投资收益占比不高于 55%", None if investment_revenue_ratio is None else investment_revenue_ratio < 55),
            ("资产/权益不高于 7 倍", None if leverage is None else leverage < 7),
        ]
    else:
        quality_checks = [
            ("年报 ROE 不低于 8%", None if roe_latest is None else roe_latest > 8),
            ("投资收益占比不低于 10%", None if investment_revenue_ratio is None else investment_revenue_ratio > 10),
            ("资产/权益不高于 14 倍", None if leverage is None else leverage < 14),
            ("经营现金流/净利润不低于 -2 倍", None if ocf_profit_ratio is None else ocf_profit_ratio > -2),
        ]
    quality_available = sum(passed is not None for _, passed in quality_checks)
    valuation_checks = [
        ("PE TTM 不高于 12 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < 12),
        ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
        ("PB 不高于 1.5 倍", None if quote.get("pb") is None else 0 < quote["pb"] < 1.5),
        ("年报 ROE 不低于 8%", None if roe_latest is None else roe_latest > 8),
    ]
    risk_checks = [
        ("信用减值/营收不高于 20%", None if credit_loss_revenue_ratio is None else credit_loss_revenue_ratio < 20),
        ("资产/权益不高于 16 倍", None if leverage is None else leverage < 16),
        ("PE 为正或缺失", None if quote.get("pe_ttm") is None else quote.get("pe_ttm") > 0),
    ]
    valuation_available = sum(passed is not None for _, passed in valuation_checks)

    return [
        {
            "id": "financial_resilience",
            "name": "金融稳健性",
            "method": f"{subtype}专用规则评分",
            "score": score_or_pending(check_values(resilience_checks), resilience_available),
            "confidence": confidence_from_data(resilience_available, 4),
            "metrics": resilience_metrics,
            "evidence": [
                f"识别为{subtype}，不使用普通企业资产负债率/流动比率模型。",
                "不良率、拨备覆盖率、资本充足率等监管口径待接入后替换代理指标。",
            ]
            + check_notes(resilience_checks),
            "review_required": subtype in ("金融", "综合金融"),
        },
        {
            "id": "growth",
            "name": "金融增长质量",
            "method": "多年年报规则评分",
            "score": score_or_pending(check_values(growth_checks), growth_available),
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
            "evidence": ["金融类增长看多年年报，避免单年投资收益或减值波动误导。"] + check_notes(growth_checks),
            "review_required": profit_cagr is None,
        },
        {
            "id": "moat_proxy",
            "name": "金融盈利质量",
            "method": f"{subtype}盈利结构代理评分",
            "score": score_or_pending(check_values(quality_checks), quality_available),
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
            + check_notes(quality_checks),
            "review_required": True,
        },
        {
            "id": "valuation_safety",
            "name": "金融估值安全垫",
            "method": "金融类估值规则评分",
            "score": score_or_pending(check_values(valuation_checks), valuation_available),
            "confidence": confidence_from_data(valuation_available, len(valuation_checks)),
            "metrics": {
                "PE TTM": metric(quote.get("pe_ttm"), "倍", source=quote_label),
                "PE历史分位": metric(pe_history_percentile, "%", source=pe_history.get("label", "")),
                "PB": metric(quote.get("pb"), "倍", source=quote_label),
                "年报ROE": metric(roe_latest, "%", source=latest_annual_income_label),
                "总市值": metric(quote.get("market_cap_yi"), "亿", source=quote_label),
            },
            "evidence": ["金融估值更重视 PB 与 ROE 配合，PE 仅作辅助。"] + check_notes(valuation_checks),
            "review_required": quote.get("pb") is None or roe_latest is None,
        },
        {
            "id": "risk",
            "name": "金融风险雷达",
            "method": "金融事件 + 代理风险评分",
            "score": score_or_pending(check_values(risk_checks), risk_available),
            "confidence": confidence_from_data(risk_available, 3),
            "metrics": {
                "信用减值/营收": metric(credit_loss_revenue_ratio, "%", source=latest_annual_income_label),
                "资产/权益": metric(leverage, "倍", source=latest_annual_income_label),
                "PE异常": {"value": "否" if quote.get("pe_ttm") is None or quote.get("pe_ttm") > 0 else "是", "unit": "", "source": quote_label},
                "最新公告": {"value": latest_announcement.get("date") if latest_announcement else None, "unit": "", "source": latest_announcement.get("type", "") if latest_announcement else ""},
            },
            "evidence": ["金融风险目前使用信用减值、杠杆和公告代理；监管专有风险指标待接入。"] + check_notes(risk_checks),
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

    debt_ratio = total_liabilities / total_assets * 100 if total_assets and total_liabilities else None
    current_ratio = current_assets / current_liabilities if current_assets and current_liabilities else None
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
    dividend_yield = None
    if extended.get("dividends") and quote.get("price"):
        cutoff = date.today() - timedelta(days=370)
        annual_dividend_per_share = 0.0
        for dividend in extended.get("dividends") or []:
            try:
                dividend_date = datetime.strptime(str(dividend.get("date", ""))[:10], "%Y-%m-%d").date()
            except ValueError:
                dividend_date = None
            bonus = to_float(dividend.get("bonus_rmb"))
            if bonus is None:
                continue
            if dividend_date is None or dividend_date >= cutoff:
                annual_dividend_per_share += bonus / 10
        if annual_dividend_per_share == 0 and extended.get("dividends"):
            latest_bonus = to_float((extended.get("dividends") or [{}])[0].get("bonus_rmb"))
            annual_dividend_per_share = (latest_bonus or 0) / 10
        dividend_yield = annual_dividend_per_share / float(quote["price"]) * 100 if annual_dividend_per_share else None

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
        v is not None for v in [quote.get("pe_ttm"), quote.get("pb"), dividend_yield]
    )
    risk_available = sum(
        v is not None
        for v in [
            None if lockup_unavailable else len(upcoming_lockups),
            to_float(latest_holder.get("change_ratio")),
            quote.get("pe_ttm"),
        ]
    )
    company_type_id = company_type["id"]
    pe_growth_ratio = None
    pb_roe_ratio = None
    best_growth = max(value for value in [revenue_cagr or None, net_profit_cagr or None] if value is not None) if any(value is not None for value in [revenue_cagr, net_profit_cagr]) else None
    if quote.get("pe_ttm") and best_growth and best_growth > 0:
        pe_growth_ratio = quote["pe_ttm"] / (best_growth * 100)
    if quote.get("pb") is not None and annual_roe_latest and annual_roe_latest > 0:
        pb_roe_ratio = quote["pb"] / annual_roe_latest
    resilience_checks = [
        (f"资产负债率不高于 {safe_round(thresholds['debt_good'])}%", None if debt_ratio is None else debt_ratio < thresholds["debt_good"]),
        (f"年报负债率上升不超过 {safe_round(thresholds['debt_trend_max'])} 个百分点", None if annual_debt_ratio_change is None else annual_debt_ratio_change <= thresholds["debt_trend_max"]),
        (f"流动比率不低于 {safe_round(thresholds['current_ratio'])} 倍", None if current_ratio is None else current_ratio > thresholds["current_ratio"]),
        (f"现金/负债不低于 {safe_round(thresholds['cash_debt'])} 倍", None if cash_debt_ratio is None else cash_debt_ratio > thresholds["cash_debt"]),
        (f"年报经营现金流/净利润不低于 {safe_round(thresholds['cash_profit'])} 倍", None if cash_profit_ratio is None else cash_profit_ratio > thresholds["cash_profit"]),
    ]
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
    moat_checks = [
        (f"多年平均毛利率不低于 {safe_round(thresholds['gross_margin'])}%", None if annual_gross_margin_avg is None else annual_gross_margin_avg > thresholds["gross_margin"]),
        (f"多年平均净利率不低于 {safe_round(thresholds['net_margin'])}%", None if annual_net_margin_avg is None else annual_net_margin_avg > thresholds["net_margin"]),
        (f"最新年报 ROE 不低于 {safe_round(thresholds['roe'])}%", None if annual_roe_latest is None else annual_roe_latest > thresholds["roe"]),
        (f"多年现金利润比不低于 {safe_round(thresholds['cash_profit'])} 倍", None if annual_cash_profit_avg is None else annual_cash_profit_avg > thresholds["cash_profit"]),
    ]
    if company_type_id in ("manufacturing_growth", "software_light_asset"):
        valuation_checks = [
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            ("PE/增长比不高于 2.5", None if pe_growth_ratio is None else pe_growth_ratio < 2.5),
            ("PB/ROE 不高于 0.5", None if pb_roe_ratio is None else pb_roe_ratio < 0.5),
            ("盈利为正", None if quote.get("pe_ttm") is None else quote["pe_ttm"] > 0),
        ]
        valuation_method = "成长估值规则"
    elif company_type_id == "healthcare":
        valuation_checks = [
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            ("PE/增长比不高于 3", None if pe_growth_ratio is None else pe_growth_ratio < 3),
            ("PB/ROE 不高于 0.6", None if pb_roe_ratio is None else pb_roe_ratio < 0.6),
        ]
        valuation_method = "医药估值规则"
    elif company_type_id == "cyclical":
        valuation_checks = [
            (f"PB 不高于 {safe_round(thresholds['pb_max'])} 倍", None if quote.get("pb") is None else 0 < quote["pb"] < thresholds["pb_max"]),
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            (f"股息率不低于 {safe_round(thresholds['dividend_yield'])}%", None if dividend_yield is None else dividend_yield > thresholds["dividend_yield"]),
        ]
        valuation_method = "周期估值规则"
    elif company_type_id == "construction_infrastructure":
        valuation_checks = [
            (f"PB 不高于 {safe_round(thresholds['pb_max'])} 倍", None if quote.get("pb") is None else 0 < quote["pb"] < thresholds["pb_max"]),
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            (f"股息率不低于 {safe_round(thresholds['dividend_yield'])}%", None if dividend_yield is None else dividend_yield > thresholds["dividend_yield"]),
        ]
        valuation_method = "工程估值规则"
    elif company_type_id in ("consumer_brand", "utility_dividend"):
        if company_type_id == "utility_dividend":
            valuation_checks = [
                (f"股息率不低于 {safe_round(thresholds['dividend_yield'])}%", None if dividend_yield is None else dividend_yield > thresholds["dividend_yield"]),
                (f"PB 不高于 {safe_round(thresholds['pb_max'])} 倍", None if quote.get("pb") is None else 0 < quote["pb"] < thresholds["pb_max"]),
                ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
                (f"年报现金利润比不低于 {safe_round(thresholds['cash_profit'])} 倍", None if cash_profit_ratio is None else cash_profit_ratio > thresholds["cash_profit"]),
            ]
            valuation_method = "公用分红估值规则"
        else:
            valuation_checks = [
                (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
                ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
                ("PE/增长比不高于 3.5", None if pe_growth_ratio is None else pe_growth_ratio < 3.5),
                (f"股息率不低于 {safe_round(thresholds['dividend_yield'])}%", None if dividend_yield is None else dividend_yield > thresholds["dividend_yield"]),
                ("PB/ROE 不高于 0.4", None if pb_roe_ratio is None else pb_roe_ratio < 0.4),
            ]
            valuation_method = "品牌估值规则"
    else:
        valuation_checks = [
            (f"PE 不高于 {safe_round(thresholds['pe_max'])} 倍", None if quote.get("pe_ttm") is None else 0 < quote["pe_ttm"] < thresholds["pe_max"]),
            ("PE 历史分位不高于 70%", None if pe_history_percentile is None else pe_history_percentile <= 70),
            (f"PB 不高于 {safe_round(thresholds['pb_max'])} 倍", None if quote.get("pb") is None else 0 < quote["pb"] < thresholds["pb_max"]),
            (f"股息率不低于 {safe_round(thresholds['dividend_yield'])}%", None if dividend_yield is None else dividend_yield > thresholds["dividend_yield"]),
        ]
        valuation_method = "通用估值规则"
    valuation_available = sum(passed is not None for _, passed in valuation_checks)
    valuation_raw_score = score_or_pending(check_values(valuation_checks), valuation_available)
    valuation_score_cap = None
    valuation_redline_notes: list[str] = []
    pe_ttm_value = to_float(quote.get("pe_ttm"))
    if latest_annual_profit is not None and latest_annual_profit < 0:
        valuation_score_cap = 2
        valuation_redline_notes.append("估值红线：最新年报净利润为负，估值安全垫最高 2 分。")
    elif pe_ttm_value is not None and pe_ttm_value <= 0:
        if latest_annual_profit is not None and latest_annual_profit > 0:
            valuation_score_cap = 3
            valuation_redline_notes.append("估值红线：PE TTM 为负但最新年报盈利为正，估值安全垫最高 3 分。")
        else:
            valuation_score_cap = 2
            valuation_redline_notes.append("估值红线：PE TTM 为负，盈利口径失效，估值安全垫最高 2 分。")
    valuation_score = (
        min(valuation_raw_score, valuation_score_cap)
        if valuation_raw_score is not None and valuation_score_cap is not None
        else valuation_raw_score
    )
    risk_checks = [
        ("未来 120 天无解禁批次", None if lockup_unavailable else not upcoming_lockups),
        ("股东户数环比不高于 10%", None if latest_holder.get("change_ratio") is None else float(latest_holder.get("change_ratio") or 0) <= 10),
        ("PE 为正或缺失", None if quote.get("pe_ttm") is None else quote.get("pe_ttm") > 0),
    ]

    return [
        {
            "id": "financial_resilience",
            "name": "财报抗压性",
            "method": "类型化规则评分",
            "score": score_or_pending(check_values(resilience_checks), 0 if is_financial else resilience_available),
            "confidence": "低" if is_financial else confidence_from_data(resilience_available, 4),
            "metrics": {
                "资产负债率": metric(debt_ratio, "%", source=latest_balance_label),
                "年报负债率变化": metric(annual_debt_ratio_change, "百分点", source=annual_label),
                "流动比率": metric(current_ratio, "倍", source=latest_balance_label),
                "现金/负债": metric(cash_debt_ratio, "倍", source=latest_balance_label),
                "经营现金流/净利润": metric(cash_profit_ratio, "倍", source=f"{latest_annual_cash_label} / {latest_annual_income_label}"),
            },
            "evidence": [
                f"公司类型：{company_type['name']}，{company_type['rationale']}。",
                "金融类暂不使用普通资产负债率/流动比率模型。" if is_financial else "只使用偿债与现金流指标，不参与增长和估值打分。",
                f"最新经营现金流/净利润为 {safe_round(cash_profit_ratio) if cash_profit_ratio is not None else '待取数'}。",
            ]
            + check_notes(resilience_checks),
            "review_required": is_financial or cash_profit_ratio is None or debt_ratio is None,
        },
        {
            "id": "growth",
            "name": "增长能力",
            "method": "类型化规则评分",
            "score": score_or_pending(check_values(growth_checks), growth_available),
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
            + check_notes(growth_checks),
            "review_required": revenue_long_cagr is None and revenue_cagr is None,
        },
        {
            "id": "moat_proxy",
            "name": "护城河代理",
            "method": "类型化财务代理评分",
            "score": score_or_pending(check_values(moat_checks), moat_available),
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
            + check_notes(moat_checks),
            "review_required": True,
        },
        {
            "id": "valuation_safety",
            "name": "估值安全垫",
            "method": valuation_method,
            "score": valuation_score,
            "confidence": confidence_from_data(valuation_available, len(valuation_checks)),
            "metrics": {
                "PE TTM": metric(quote.get("pe_ttm"), "倍", source=quote_label),
                "PE历史分位": metric(pe_history_percentile, "%", source=pe_history.get("label", "")),
                "最新年报净利润": metric(
                    latest_annual_profit / 100000000 if latest_annual_profit is not None else None,
                    "亿",
                    source=latest_annual_income_label,
                ),
                "PB": metric(quote.get("pb"), "倍", source=quote_label),
                "股息率估算": metric(dividend_yield, "%", source="近12个月分红/现价"),
                "PE/增长比": metric(pe_growth_ratio, "倍", source=annual_label),
                "PB/ROE": metric(pb_roe_ratio, "倍", source=latest_annual_income_label),
                "总市值": metric(quote.get("market_cap_yi"), "亿", source=quote_label),
            },
            "evidence": [
                f"公司类型：{company_type['name']}，PE 阈值为 {safe_round(thresholds['pe_max'])} 倍。",
                "只使用估值和分红指标，不参与财报质量判断。",
            ]
            + valuation_redline_notes
            + check_notes(valuation_checks),
            "review_required": dividend_yield is None or valuation_score_cap is not None,
        },
        {
            "id": "risk",
            "name": "风险雷达",
            "method": "规则 + 事件评分",
            "score": score_or_pending(check_values(risk_checks), risk_available),
            "confidence": confidence_from_data(risk_available, 3),
            "metrics": {
                "未来解禁批次": {"value": "待取数" if lockup_unavailable else len(upcoming_lockups), "unit": "批" if not lockup_unavailable else "", "source": "未来120天"},
                "股东户数环比": metric(to_float(latest_holder.get("change_ratio")), "%", source=latest_holder.get("date", "")),
                "PE异常": {"value": "否" if quote.get("pe_ttm") is None or quote.get("pe_ttm") > 0 else "是", "unit": "", "source": quote_label},
                "最新公告": {"value": latest_announcement.get("date") if latest_announcement else None, "unit": "", "source": latest_announcement.get("type", "") if latest_announcement else ""},
            },
            "evidence": [
                "风险模块只处理负面事件和异常信号，不重复给增长或护城河加分。",
                "未来 120 天解禁记录待取数。" if lockup_unavailable else f"未来 120 天解禁记录 {len(upcoming_lockups)} 条。",
            ]
            + check_notes(risk_checks),
            "review_required": lockup_unavailable or bool(upcoming_lockups),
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
        numeric_scores = [card for card in scores if isinstance(card.get("score"), int)]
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
        display_conclusion = research_conclusion(display_score, len(numeric_scores)) if core_ready else "建档中，核心数据未齐"

        return {
            "quote": self.quote,
            "company": extended.get("company") or {},
            "company_type": {
                "id": company_type["id"],
                "name": company_type["name"],
                "rationale": company_type["rationale"],
                "weights": company_type["weights"],
            },
            "scores": scores,
            "raw_total_score": total_score,
            "total_score": display_score,
            "conclusion": display_conclusion,
            "readiness": readiness,
            "latest_financials": latest_financials(self.income_statement, self.balance_sheet, self.cash_flow),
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
            },
            "external": {
                "concepts": extended.get("concepts") or {"total": 0, "boards": [], "tags": []},
                "reports": extended.get("reports") or [],
                "dividends": extended.get("dividends") or [],
                "holders": extended.get("holders") or [],
                "lockup": extended.get("lockup") or {"history": [], "upcoming": []},
                "announcements": extended.get("announcements") or [],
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
    return {
        "quote_as_of": quote.get("as_of"),
        "income_statement": income_statement[0].get("report_date") if income_statement else None,
        "balance_sheet": balance_sheet[0].get("report_date") if balance_sheet else None,
        "cash_flow": cash_flow[0].get("report_date") if cash_flow else None,
        "latest_report": reports[0].get("publish_date") if reports else None,
        "latest_announcement": announcements[0].get("date") if announcements else None,
        "latest_dividend": dividends[0].get("date") if dividends else None,
        "latest_holder": holders[0].get("date") if holders else None,
        "latest_lockup": (lockup.get("history") or [{}])[0].get("date") if lockup.get("history") else None,
        "latest_pe_history": pe_history[0].get("date") if pe_history else None,
    }


def research_conclusion(score: float | None, scored_modules: int) -> str:
    if score is None or scored_modules < 3:
        return "数据不足，暂不评级"
    if score >= 4.2:
        return "值得重点研究"
    if score >= 3.4:
        return "值得跟踪"
    if score >= 2.6:
        return "中性观察"
    return "谨慎，需人工复核"


def build_research(code: str, *, schedule_updates: bool = True) -> dict[str, Any]:
    normalized = normalize_code(code)
    register_watch_code(normalized)
    refresh_needed = needs_refresh(normalized)
    refresh_scheduled = schedule_refresh(normalized) if schedule_updates and refresh_needed else False
    results = cache_snapshot(normalized)
    result_map = {item["name"]: item for item in results}
    quote = result_map["quote"]["data"] if result_map["quote"]["ok"] else {"code": normalized, "name": normalized}
    income_statement = result_map["income_statement"]["data"] if result_map["income_statement"]["ok"] else []
    balance_sheet = result_map["balance_sheet"]["data"] if result_map["balance_sheet"]["ok"] else []
    cash_flow = result_map["cash_flow"]["data"] if result_map["cash_flow"]["ok"] else []

    extended_results = [
        result_map[name]
        for name in ("pe_history", "company", "concepts", "reports", "dividends", "holders", "lockup", "announcements")
    ]
    extended_results = [result_map[name] for name in ("quote", "income_statement", "balance_sheet", "cash_flow")] + extended_results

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
    low_cards = [card for card in numeric_cards if int(card.get("score") or 0) <= 2]
    pending_cards = [card for card in score_cards if card.get("score") is None]
    review_cards = [
        card
        for card in score_cards
        if card.get("review_required") and card not in low_cards and card not in pending_cards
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
        "score_spread": spread,
        "type_rationale": company_type.get("rationale", ""),
    }


def build_backtest() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for code in BACKTEST_SAMPLE_CODES:
        sample_group = BACKTEST_SAMPLE_GROUP_BY_CODE.get(code, "未分组")
        try:
            research = build_research(code, schedule_updates=False)
            if needs_refresh(code):
                schedule_refresh(code)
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
                    "valuation_method": next(
                        (card.get("method") for card in research.get("scores", []) if card.get("id") == "valuation_safety"),
                        "",
                    ),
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
            "high_count": sum(1 for row in group_scored if float(row["total_score"]) >= 4.2),
            "watch_count": sum(1 for row in group_scored if 3.4 <= float(row["total_score"]) < 4.2),
            "low_count": sum(1 for row in group_scored if float(row["total_score"]) < 3.4),
            "low_module_counts": group_low_module_counts,
        }
    return {
        "samples": rows,
        "summary": {
            "total": len(rows),
            "scored": len(scored),
            "avg_score": safe_round(sum(float(row["total_score"]) for row in scored) / len(scored), 2) if scored else None,
            "high_count": sum(1 for row in scored if float(row["total_score"]) >= 4.2),
            "watch_count": sum(1 for row in scored if 3.4 <= float(row["total_score"]) < 4.2),
            "low_count": sum(1 for row in scored if float(row["total_score"]) < 3.4),
            "low_module_counts": low_module_counts,
            "group_summary": group_summary,
            "readiness": {
                "complete": complete_count,
                "building": len(rows) - complete_count,
                "completion_percent": safe_round(complete_count / len(rows) * 100 if rows else 0, 0),
                "missing_source_counts": missing_source_counts,
                "queue_size": REFRESH_QUEUE.qsize(),
            },
        },
    }
