"""用精简版排版把某日复盘发到公众号草稿箱（不动历史文章）。

用法（仓库根目录）：

    WECHAT_PROXY=http://127.0.0.1:13128 .venv/bin/python scripts/wechat_lite_draft.py --date 2026-12-03
    .venv/bin/python scripts/wechat_lite_draft.py --date 2026-12-03 --dry-run

正文走 review_agent.wechat_render_lite.article_html_lite，其余（不荐股闸门、
标签校准、封面、两融图、阅读原文）全部复用 wechat_publish.publish_review。
默认只进草稿箱，不群发。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from duanxian.paths import data_path  # noqa: E402
from review_agent import blog_publish as bp  # noqa: E402
from review_agent import wechat_publish as wp  # noqa: E402
from review_agent import wechat_render_lite as wrl  # noqa: E402
from review_agent.wechat_render import seo_title  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="精简版排版发公众号草稿")
    ap.add_argument("--date", required=True, help="复盘日期，如 2026-12-03")
    ap.add_argument("--reviews", default=data_path("reviews"))
    ap.add_argument("--dry-run", action="store_true", help="只渲染并跑闸门，不调微信接口")
    args = ap.parse_args(argv)

    log = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
    reviews = Path(args.reviews)
    payload = bp.load_review(reviews, args.date)
    bp.check_public_text(payload)
    html = wrl.article_html_lite(payload, args.date, wp.blog_post_url(args.date))
    title = seo_title(payload, args.date)
    log(f"标题：{title}")
    log(f"精简版正文：{len(html)} 字符")

    if args.dry_run:
        print(f"# {title}\n")
        print(html)
        return 0

    wp.publish_review(reviews, args.date, draft_only=True,
                      render=wrl.article_html_lite, log=log)
    print(f"{args.date} → 微信公众号草稿箱（精简版）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
