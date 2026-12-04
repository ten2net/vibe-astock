"""把手工专题 Markdown 转成公众号草稿（不改母版复盘链路）。

用法（仓库根目录）：

    WECHAT_PROXY=http://127.0.0.1:13128 .venv/bin/python scripts/wechat_topic_draft.py \
        --md blog/content/post/2026-11-29-普涨亢奋之后.md

与 scripts/wechat_daily.py 的区别：
- 那篇从复盘 json 经 wechat_render 渲染，标题由 stance_title 生成；
- 本脚本读手工 Markdown（含 frontmatter），转微信内联样式 HTML，标题可按平台微调，
  再复用 wechat_publish 的标签闸门 / 封面 / add_draft 发草稿。

默认只进草稿箱，不群发（本账号群发 API 被拒 48001）。
"""
from __future__ import annotations

import argparse
import html
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from review_agent import wechat_publish as wp  # noqa: E402
from review_agent import wechat_render as wr  # noqa: E402

# 公众号标题：核心词「A股」前置，满足标签闸门「标题前12字核心词 ≥1」；
# 其余保持「态度 + 可操作」的阅读量导向。
TOPIC_TITLE = "A股普涨亢奋别追高：接下来三天，盯这五条验证线"
COVER_DATE = "2026-11-27"  # 与文章主题一致的周五横版卡片


def _inline(text: str) -> str:
    """行内标记：**加粗** → <strong>，其余转义。"""
    parts = re.split(r"(\*\*.*?\*\*)", text)
    out = []
    for part in parts:
        if part.startswith("**") and part.endswith("**"):
            out.append(f"<strong>{html.escape(part[2:-2])}</strong>")
        else:
            out.append(html.escape(part))
    return "".join(out)


def md_to_wechat_html(md: str) -> str:
    """手工 Markdown → 微信内联样式 HTML（不依赖第三方 markdown 库）。

    复用 wechat_render 的样式常量，保证与自动复盘的排版观感一致。
    HTML 原文块（引导卡等）原样保留；风险警示段落用醒目样式。
    """
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    paragraph: list[str] = []

    def flush() -> None:
        if not paragraph:
            return
        text = " ".join(x.strip() for x in paragraph if x.strip())
        paragraph.clear()
        if not text:
            return
        if text.startswith("**风险警示：**"):
            style = (wr.S_ASK + "background:#fff4e8;")
            out.append(f'<p style="{style}">{_inline(text)}</p>')
        else:
            out.append(f'<p style="{wr.S_P}">{_inline(text)}</p>')

    while i < len(lines):
        line = lines[i]
        s = line.strip()

        if not s:
            flush()
            i += 1
            continue

        # 原始 HTML 块：博客专用的「关注公众号」引导卡在公众号正文里无意义，
        # 且里面的 /img/lanbao.png 是博客相对路径，微信侧会显示破图 → 跳过。
        if s.startswith("<"):
            flush()
            block = []
            while i < len(lines) and lines[i].strip():
                block.append(lines[i].strip())
                i += 1
            joined = "".join(block)
            if "va-follow" not in joined:
                out.append(joined)
            continue

        # 表格：连续以 | 开头的行
        if s.startswith("|"):
            flush()
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                head, body = rows[0], rows[1:]
                th = "".join(f'<th style="{wr.S_TH}">{_inline(c)}</th>' for c in head)
                trs = []
                for r in body:
                    tds = "".join(
                        f'<td style="{wr.S_TD_B if k == 0 else wr.S_TD}">{_inline(c)}</td>'
                        for k, c in enumerate(r))
                    trs.append(f"<tr>{tds}</tr>")
                out.append(
                    f'<table style="{wr.S_TABLE}"><thead><tr>{th}</tr></thead>'
                    f'<tbody>{"".join(trs)}</tbody></table>')
            continue

        if s.startswith("## "):
            flush()
            out.append(f'<p style="{wr.S_H}">{_inline(s[3:])}</p>')
            i += 1
            continue

        if s.startswith("### "):
            flush()
            out.append(f'<p style="{wr.S_H}">{_inline(s[4:])}</p>')
            i += 1
            continue

        if s.startswith("- "):
            flush()
            out.append(f'<p style="{wr.S_LINE}">• {_inline(s[2:])}</p>')
            i += 1
            continue

        paragraph.append(s)
        i += 1

    flush()
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="专题 Markdown → 微信公众号草稿")
    ap.add_argument("--md", required=True, help="专题 Markdown 路径（含 frontmatter）")
    ap.add_argument("--title", default=TOPIC_TITLE, help="公众号标题（默认已含 A股 核心词）")
    ap.add_argument("--cover", default=None, help="封面图；默认用周五横版卡片")
    ap.add_argument("--dry-run", action="store_true", help="只渲染与门禁校验，不调微信接口")
    args = ap.parse_args(argv)

    log = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
    src = Path(args.md)
    raw = src.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", raw, re.S)
    if not m:
        log("缺少 frontmatter")
        return 1
    body = raw[m.end():]

    # frontmatter 摘要（微信 digest 120 字）
    summary = ""
    for line in m.group(1).splitlines():
        if line.startswith("summary:"):
            summary = line.split(":", 1)[1].strip().strip('"')
            break

    content = md_to_wechat_html(body)
    log(f"正文 {len(content)} 字符")

    # 产品政策：剔除免责声明后扫（与 social_publish.compliance_ok 同一技巧）
    from review_agent.blog_publish import DISCLAIMER
    from review_agent.product_policy import has_trade_recommendation
    plain = re.sub(r"<[^>]+>", " ", content)
    scan = plain.replace(DISCLAIMER, "")
    # 风险警示段落里的免责口径词（「不推荐个股」等）会被 has_trade_recommendation
    # 的「推荐.{0,12}个股」模式误杀，与 social_publish.compliance_ok 同一技巧：
    # 扫描前剔除这些固定免责短语，只扫实际陈述。
    for _phrase in ("不推荐个股", "不预测涨跌", "不构成投资建议", "不提供买卖或仓位建议"):
        scan = scan.replace(_phrase, "")
    if has_trade_recommendation(scan):
        log("产品政策闸门未通过（含买卖/推荐表达），已阻止发布")
        return 1

    # 标签闸门：与自动复盘同一道，确保帮账号打准 A股投研标签
    import importlib.util
    core = ROOT / "wechat-article" / "tag_calibration.py"
    spec = importlib.util.spec_from_file_location("astock_tag_calibration", core)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    gate = mod.check_text(mod.strip_html(content), title=args.title)
    for note in gate.notes:
        log(f"  [标签校准] {note}")
    if not gate.passed:
        log("标签校准未通过，已阻止发布")
        return 1

    if args.dry_run:
        log("dry-run：未调微信接口")
        print(f"# {args.title}\n")
        print(content)
        return 0

    token = wp.get_access_token()
    cover = Path(args.cover) if args.cover else wp.card_cover(COVER_DATE)
    thumb = wp.upload_cover(token, cover)
    draft_id = wp.add_draft(
        token,
        title=args.title,
        content=content,
        digest=summary[:120],
        source_url=wp.BLOG_HOME_URL,  # 阅读原文只到博客首页
        thumb_media_id=thumb,
    )
    log(f"已写入公众号草稿箱 {draft_id}（标题：{args.title}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
