"""精简版公众号用的个股行情取数（离线缓存，失败降级）。

复盘产物 event_ledger 自带换手率但只覆盖少数事件股，不含全部强势股成交额。
这里按交易日从 Tushare 取 pct_chg / amount（千元→元）/ turnover_rate，
结果落盘缓存，渲染时读取。取不到（token 缺失 / 非交易日 / 网络失败）时
返回空字典，渲染层显示「—」。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_CACHE_DIR = Path(os.environ.get("ASTOCK_DATA_HOME", str(Path.home() / ".duanxian-agents"))) / "cache" / "lite_turnover"


def _cache_path(date: str) -> Path:
    return _CACHE_DIR / f"{date}.json"


def load_cached(date: str) -> dict[str, dict[str, float]]:
    """读取缓存：{6位代码: {amount: 元, pct: %, turnover: %}}；不存在返回空。"""
    p = _cache_path(date)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    # 兼容旧格式 {code: float}（只有成交额）
    if data and all(isinstance(v, (int, float)) for v in data.values()):
        return {str(k): {"amount": float(v)} for k, v in data.items()}
    out: dict[str, dict[str, float]] = {}
    for code, vals in data.items():
        if isinstance(vals, dict):
            out[str(code)] = {k: float(v) for k, v in vals.items()
                              if isinstance(v, (int, float))}
    return out


def ensure_codes(date: str, codes: list[str], log=lambda _m: None) -> dict[str, dict[str, float]]:
    """确保给定代码在缓存里；缺则整日取一次 Tushare 并落盘。返回当日全部个股行情。"""
    codes = [c for c in codes if c and str(c).isdigit()]
    if not codes:
        return {}
    cached = load_cached(date)
    if all(c in cached and {"amount", "pct", "turnover"} <= set(cached[c]) for c in codes):
        return cached
    token = os.environ.get("TUSHARE_TOKEN", "")
    if not token:
        log("lite_market_data：TUSHARE_TOKEN 未设置，个股行情降级为「—」")
        return cached
    try:
        import tushare as ts
        pro = ts.pro_api(token)
        day = str(date).replace("-", "")
        df = pro.daily(trade_date=day, fields="ts_code,pct_chg,amount")
        basic = pro.daily_basic(trade_date=day, fields="ts_code,turnover_rate")
        if df is None or df.empty:
            log(f"lite_market_data：{date} 无日线数据，个股行情降级")
            return cached
        to_map: dict[str, float] = {}
        if basic is not None and not basic.empty:
            for row in basic.itertuples(index=False):
                v = getattr(row, "turnover_rate", None)
                if isinstance(v, (int, float)):
                    to_map[str(row.ts_code).split(".")[0]] = float(v)
        fresh: dict[str, dict[str, float]] = {}
        for row in df.itertuples(index=False):
            code = str(row.ts_code).split(".")[0]
            vals: dict[str, float] = {}
            amount = getattr(row, "amount", None)
            pct = getattr(row, "pct_chg", None)
            if isinstance(amount, (int, float)):
                vals["amount"] = float(amount) * 1000  # 千元 → 元
            if isinstance(pct, (int, float)):
                vals["pct"] = float(pct)
            if code in to_map:
                vals["turnover"] = to_map[code]
            if vals:
                fresh[code] = vals
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _cache_path(date).write_text(json.dumps(fresh, ensure_ascii=False), encoding="utf-8")
        log(f"lite_market_data：{date} 缓存 {len(fresh)} 只个股行情")
        return fresh
    except Exception as exc:  # noqa: BLE001  取数是增强项，失败不影响发布
        log(f"lite_market_data：取数失败（{type(exc).__name__}），个股行情降级")
        return cached
