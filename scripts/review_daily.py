"""自动生成当日复盘：向本机后端提交一份「每日复盘」任务，等它跑完，成功后按需发布博客。

定时任务用（宿主 cron 或容器内均可）：

    python scripts/review_daily.py                    # 生成最近已收盘交易日的复盘
    python scripts/review_daily.py --publish          # 生成成功后顺手发布博客
    python scripts/review_daily.py --wait 3600        # 单次等待上限（秒），默认 5400
    python scripts/review_daily.py --force            # 那天已复盘也重跑
    python scripts/review_daily.py --trading-day-only # 今天非交易日则直接跳过（cron 用）

日期默认取「最近已收盘交易日」（trade_calendar.latest_session），所以周末、节假日、
还没收盘时跑都只会落到上一个真正收盘的交易日，不会为没收盘的今天开跑。
宿主 cron 只在周一到周五触发，遇到法定节假日仍会空跑一次；加 --trading-day-only
后，明确判定今天不是真实交易日就直接退出，连空跑都不做。取不到交易日历（网络故障）
时不拦截，交回脚本原有逻辑，避免因守卫误判而漏发。

失败重试：订阅侧偶尔会出现「思考了很久但没出正文」被上游中断（CLI 日志里是
Empty stream / finish_reason=error）。这种情况换一个模型重跑通常能过，所以
--fallback-models 里的模型会依次作为重试来源；每个模型只试一次。

后端地址：--base（默认取 REVIEW_BASE，否则 http://127.0.0.1:8910）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# WorkBuddy 网关按账号下发可用模型清单，旧 ID 会被上游 400 拒绝
# （「model is only available for authorized users」）。以下 ID 来自本机
# CLI 当前 catalog（codebuddy 日志 InitializeHandler 的 cliModelIds），
# 换账号/大版本升级后如果重试全部 400，先核对这份清单再改这里。
DEFAULT_FALLBACK = "kimi-k3.1-pro,deepseek-v4-pro,glm-5.3"


def _api(base: str, path: str, body: dict | None = None, timeout: float = 30,
         direct: bool = False) -> dict:
    url = base.rstrip("/") + path
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    if data:
        req.add_header("Content-Type", "application/json")
    if direct:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        open_url = opener.open
    else:
        open_url = urllib.request.urlopen
    with open_url(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _status(base: str) -> dict:
    try:
        return _api(base, "/api/review-agent/daily")
    except (urllib.error.URLError, OSError, ValueError):
        return {}


def _cancel(base: str, job_id: str) -> None:
    if not job_id:
        return
    try:
        _api(base, "/api/review-agent/daily/cancel", {"job_id": job_id})
    except (urllib.error.HTTPError, urllib.error.URLError, OSError):
        pass


def _wait(base: str, wait: float, poll: float, log) -> tuple[str, dict]:
    """等到任务结束；返回 (status, snapshot)。超时返回 ('timeout', snapshot)。"""
    deadline = time.time() + wait
    snap: dict = {}
    while time.time() < deadline:
        time.sleep(poll)
        snap = _status(base)
        status = str(snap.get("status") or "")
        log(f"状态：{status} · {snap.get('stage') or ''} · 已用 {snap.get('elapsed') or 0}s")
        if status in ("complete", "failed", "cancelled", "interrupted"):
            return status, snap
    return "timeout", snap


def _run_once(base: str, date: str, provider: str, model: str, force: bool,
              wait: float, poll: float, log) -> tuple[str, dict]:
    body = {"date": date, "request_id": uuid.uuid4().hex, "force": force,
            "llm": {"provider": provider, "model": model, "baseURL": "", "apiKey": ""}}
    log(f"提交复盘：{date}（{provider}/{model}）")
    try:
        started = _api(base, "/api/review-agent/daily", body)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:200]
        log(f"提交失败：HTTP {exc.code} {detail}")
        return "rejected", {}
    except (urllib.error.URLError, OSError) as exc:
        log(f"连不上后端 {base}：{exc}")
        return "unreachable", {}
    log(f"已受理：{json.dumps(started, ensure_ascii=False)[:200]}")
    if started.get("already_done") or started.get("status") == "complete":
        return "complete", started
    return _wait(base, wait, poll, log)


def _bark_notify(log, date: str, blog_ok: bool = True) -> None:
    key = os.environ.get("BARK_DEVICE_KEY", "").strip()
    if not key:
        return
    server = os.environ.get("BARK_SERVER", "https://api.day.app").strip().rstrip("/")
    body = (f"{date} 博客与微信公众号均已发布。" if blog_ok
            else f"{date} 微信公众号草稿已发布；博客待补发（可手动跑 scripts/publish_review.py --recent 3）。")
    try:
        _api(server, "/push", {
            "device_key": key,
            "title": "每日复盘发布成功" if blog_ok else "每日复盘：公众号已发，博客待补",
            "body": body,
            "url": f"https://ten2net.github.io/post/{date}-每日复盘/",
        }, timeout=15, direct=True)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        log(f"Bark 通知失败（不影响发布）：{exc}")
        return
    log("Bark 通知已发送")


def _publish(log, date: str) -> int:
    """生成成功后立刻发布：博客（最近几篇增量）+ 微信公众号草稿箱。

    微信侧失败不阻塞、不改变博客发布的结果：博客已上线，草稿次日可补
    （scripts/wechat_daily.py --date <日期>）。凭据走 env_file 注入的
    WECHAT_APPID / WECHAT_SECRET；未配置就跳过这一步。两边都成功后发 Bark；
    未配置或通知失败不影响发布结果。
    """
    import subprocess
    env = dict(os.environ)
    # 发布只是读写本地文件 + git，不该被数据源的 no_proxy 口径连带影响；
    # GitHub 大对象走通用代理会挂死（实测直连 6s、代理 180s+ 超时），显式直连。
    env.pop("no_proxy", None)
    env.pop("NO_PROXY", None)
    for _k in ("http_proxy", "https_proxy", "all_proxy",
               "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env.pop(_k, None)
    log("发布博客…")
    blog_ok = False
    try:
        proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "publish_review.py"), "--recent", "3"],
                              cwd=str(ROOT), capture_output=True, text=True, env=env,
                              timeout=int(os.environ.get("ASTOCK_BLOG_PUBLISH_TIMEOUT", "900")))
    except subprocess.TimeoutExpired:
        # git 通道停滞时不能让整条链（公众号草稿 + Bark）一起挂死；
        # 博客可事后补发，但公众号草稿当天必须落库。
        log("发布博客超时，继续写公众号草稿（博客可稍后补：scripts/publish_review.py --recent 3）")
        proc = None
    else:
        for line in (proc.stdout or "").strip().splitlines()[-6:]:
            log("  " + line)
        if proc.returncode != 0:
            log(f"发布失败（{proc.returncode}）：{(proc.stderr or '').strip()[:300]}")
            return proc.returncode
        blog_ok = True
    log("写入微信公众号…")
    try:
        from review_agent import wechat_publish as wp
        from duanxian.paths import data_path
        # 默认只进草稿箱人工群发；WECHAT_AUTOPUBLISH=1 的部署跳过人工直接群发
        auto = os.environ.get("WECHAT_AUTOPUBLISH", "").strip() not in ("", "0", "false")
        log("  模式：" + ("自动群发" if auto else "草稿箱（后台人工点群发）"))
        wp.publish_review(data_path("reviews"), date, draft_only=not auto, log=log)
    except Exception as exc:  # noqa: BLE001  微信失败不翻盘已完成的博客发布
        log(f"微信失败（博客状态：{'已发布' if blog_ok else '未发布'}，可稍后补：scripts/wechat_daily.py --date {date}）：{exc}")
    else:
        _bark_notify(log, date, blog_ok=blog_ok)
    return 0


def _is_trading_day_today() -> bool | None:
    """今天是否为真实 A 股交易日。

    True=是 / False=明确不是（节假日等）/ None=取不到交易日历（网络故障）。
    判据走全系统唯一入口 trade_calendar 的真实交易日序列，不靠 weekday 猜。
    """
    from duanxian import trade_calendar
    from duanxian.util import china_today

    dates = trade_calendar.last_trade_dates(1)
    if not dates:
        return None
    return dates[-1] == china_today()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="提交并等待当日复盘")
    ap.add_argument("--base", default=os.environ.get("REVIEW_BASE", "http://127.0.0.1:8910"),
                    help="后端地址（默认取 REVIEW_BASE 环境变量，否则 127.0.0.1:8910）")
    ap.add_argument("--date", default="", help="指定日期（YYYY-MM-DD）；默认最近已收盘交易日")
    ap.add_argument("--provider", default="codebuddy", help="模型来源：codebuddy / claude / codex-private 等")
    ap.add_argument("--model", default="default", help="模型名，订阅类来源填 default")
    ap.add_argument("--fallback-models", default=os.environ.get("REVIEW_FALLBACK_MODELS", DEFAULT_FALLBACK),
                    help="失败后依次换用的模型（逗号分隔，空串=不重试）")
    ap.add_argument("--force", action="store_true", help="已复盘过也重跑")
    ap.add_argument("--wait", type=int, default=5400, help="单次等待上限秒数")
    ap.add_argument("--poll", type=float, default=20.0, help="轮询间隔秒数")
    ap.add_argument("--publish", action="store_true", help="复盘成功后顺带发布博客")
    ap.add_argument("--trading-day-only", action="store_true",
                    help="今天非交易日则直接跳过（供宿主 cron 精确到交易日使用）")
    ap.add_argument("--dry-run", action="store_true", help="只打印将要提交的内容")
    args = ap.parse_args(argv)

    def log(m: str) -> None:
        print(m, file=sys.stderr, flush=True)

    if args.trading_day_only:
        verdict = _is_trading_day_today()
        if verdict is False:
            log("今天非交易日，按 --trading-day-only 跳过本次生成与发布")
            return 0
        # verdict 为 True 或 None（判不出）都继续；取不到日历时不拦截，避免漏发

    date = args.date.strip()
    if not date:
        from duanxian import trade_calendar
        date = trade_calendar.latest_session() or ""
    if not date:
        print("判不出最近已收盘交易日，放弃", file=sys.stderr)
        return 2

    if args.dry_run:
        print(json.dumps({"date": date, "provider": args.provider, "model": args.model,
                          "fallback": args.fallback_models, "publish": args.publish},
                         ensure_ascii=False))
        return 0

    # 上一轮如果还挂着（卡住/失败未清），先让位，否则新提交会被 400 挡回来
    snap = _status(args.base)
    if snap.get("running"):
        log(f"上一轮仍在跑：{snap.get('date')} · {snap.get('stage')}，先取消")
        _cancel(args.base, str(snap.get("job_id") or ""))
        time.sleep(3)

    models = [args.model] + [m.strip() for m in str(args.fallback_models).split(",") if m.strip()]
    seen: list[str] = []
    for model in models:
        if model in seen:
            continue
        seen.append(model)
        status, snap = _run_once(args.base, date, args.provider, model, args.force, args.wait, args.poll, log)
        if status == "complete":
            log(f"复盘完成（{args.provider}/{model}）")
            if args.publish:
                return _publish(log, date)
            return 0
        if status == "rejected":
            # 400/409 这类是服务端明确拒绝（比如正在跑别的任务），换模型也没用
            return 1
        if status == "timeout":
            log(f"等待超时（{args.wait}s），任务仍在后台跑，不再换模型")
            return 1
        log(f"{model} 失败：{snap.get('error') or status}")
        _cancel(args.base, str(snap.get("job_id") or ""))
    log("所有模型都失败")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
