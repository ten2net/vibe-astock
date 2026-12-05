"""公众号精简版排版：数据先行、先总后分、少解释。

与 wechat_render.py 并存，不动原版与历史文章。仅用于新版样稿：
- 总：一句话结论 + 4 张大数字卡，扫一眼就知道今天什么状态；
- 分：温度计（纯数据条形图）→ 题材热力 → 连板梯队 → 明日验证，全部表格/卡片；
- 删掉分析师长段正文，篇幅压到原来的 1/5 左右；
- 免责、阅读原文导流、标签闸门所需核心词全部保留。

所有数字来自 wechat_render 同源的复盘产物，不做新判断。
"""
from __future__ import annotations

import re

from .wechat_render import (
    C_UP, C_DOWN,
    S_H, S_MUTED, S_GAP, S_RULE, S_TABLE, S_TH, S_TD, S_TD_B,
    S_CHART_CARD, S_CHART_T, S_CHART_N,
    S_BAR_ROW, S_BAR_LB, S_BAR_TR, S_BAR_FL,
    S_CTA, S_CTA_TITLE, S_CTA_P, S_CTA_URL,
    S_TAGS, S_ASK,
    _esc, _p, _rule, _colored,
    _liaban_lines, _seaway_chart, _cta, _interaction_and_tags,
    seo_title, cn_date,
)
from .blog_publish import (
    DISCLAIMER, RISK_TAG_HTML, _is_risk_sentence, _split_sentences,
    _pct, _num, _sign, _float,
)

# 精简版专用样式
S_HERO = ("padding:16px 18px;background:#10151d;border-radius:10px;")
S_HERO_T = "margin:0 0 6px;font-size:19px;font-weight:bold;color:#f0d78c;line-height:1.4;"
S_HERO_S = "margin:0;font-size:13px;color:#9aa4b2;line-height:1.6;"
S_INTRO = "margin:14px 0;font-size:15px;color:#1d2129;line-height:1.8;"
S_BIG = ("margin:8px 0;padding:14px 10px;text-align:center;background:#f7f8fa;border-radius:10px;")
S_BIG_K = "margin:0;font-size:12px;color:#86909c;line-height:1.5;"
S_BIG_V = "margin:4px 0;font-size:26px;font-weight:bold;color:#1d2129;line-height:1.2;"
S_BIG_S = "margin:0;font-size:11px;color:#86909c;line-height:1.5;"
S_SECTION_N = ("margin:24px 0 8px;font-size:13px;font-weight:bold;color:#c96a00;"
               "letter-spacing:1px;line-height:1.5;")
S_TD_SM = "padding:7px 6px;border-bottom:1px solid #eef0f3;font-size:13px;vertical-align:top;"
S_TD_SB = ("padding:7px 6px;border-bottom:1px solid #eef0f3;font-weight:bold;"
           "font-size:13px;vertical-align:top;")
S_TAG = ("display:inline-block;margin:0 6px 6px 0;padding:4px 10px;"
         "background:#fff8e6;color:#c96a00;border-radius:12px;font-size:12px;font-weight:bold;")
# 题材卡 / 风险敞口仪表专用
S_DIR = ("margin:0 0 8px;padding:10px 12px;background:#f7f8fa;border-radius:8px;"
         "border-left:3px solid #f08c00;")
S_DIR_H = "margin:0 0 4px;font-size:14px;font-weight:bold;color:#1d2129;line-height:1.5;"
S_DIR_L = "margin:0;font-size:12px;color:#4e5969;line-height:1.6;"
S_RISK = ("margin:12px 0;padding:14px 16px;background:#fff8e6;"
          "border-left:5px solid #f08c00;border-radius:6px;")
S_RISK_T = "margin:0 0 8px;font-size:15px;font-weight:bold;color:#c96a00;line-height:1.5;"
S_RISK_N = "margin:0;font-size:13px;color:#5c4300;line-height:1.75;"


def _big_card(k: str, v: str, s: str, value_html: str | None = None) -> str:
    vv = value_html if value_html is not None else _esc(v)
    return (f'<section style="{S_BIG}"><p style="{S_BIG_K}">{_esc(k)}</p>'
            f'<p style="{S_BIG_V}">{vv}</p><p style="{S_BIG_S}">{_esc(s)}</p></section>')


def _topline(payload: dict, date: str) -> str:
    """一句话总览：用当日真实读数说人话，不照搬 AI 的长句。"""
    focus = payload.get("focus") or {}
    phase = str(focus.get("emotion_phase") or "—")
    breadth = (payload.get("market_facts") or {}).get("breadth") or {}
    em = payload.get("emotion_metrics") or {}
    promo = (em.get("promotion") or {}).get("overall") or {}
    up, down = breadth.get("up"), breadth.get("down")
    ratio = _pct(up / (up + down)) if isinstance(up, int) and isinstance(down, int) and up + down > 0 else "—"
    # 三句人话：涨得多不多 / 接力强不强 / 结论一句话
    bits = [f"涨 {up} 跌 {down}，上涨占比 {ratio}"]
    if promo.get("rate") is not None:
        bits.append(f"晋级率 {_pct(promo.get('rate'))}")
    bits.append(f"档位「{phase}」：先看数据，不猜方向")
    short = "；".join(bits)
    money = em.get("money_effect") or {}
    money_text = (f'昨日涨停样本今日中位表现为 {_sign(money.get("median"), 2, "%")}，'
                  f'翻红率 {_pct(money.get("positive_rate"))}。'
                  if money.get("available") else "昨日涨停样本表现未取到。")
    intro = (f'{cn_date(date)}A股复盘，30秒看懂今天：{short}。{money_text}'
             '以下读数由程序根据公开数据计算；模型输出可能出错，请沿证据链核实。')
    return (f'<section style="{S_HERO}"><p style="{S_HERO_T}">'
            f'{_esc(seo_title(payload, date))}</p>'
            f'<p style="{S_HERO_S}">{_esc(short)}</p></section>'
            f'<p style="{S_INTRO}">{_esc(intro)}</p>')


def _four_cards(payload: dict) -> str:
    """四张大卡替代旧版四小卡：数字更大、说明更短。"""
    em = payload.get("emotion_metrics") or {}
    breadth = (payload.get("market_facts") or {}).get("breadth") or {}
    money = em.get("money_effect") or {}
    promo = (em.get("promotion") or {}).get("overall") or {}
    phase = str((payload.get("focus") or {}).get("emotion_phase") or "—")
    up, down = breadth.get("up"), breadth.get("down")
    ratio = _pct(up / (up + down)) if isinstance(up, int) and isinstance(down, int) and up + down > 0 else "—"
    money_s = (f'中位 {_sign(money.get("median"), 2, "%")} · 翻红 {_pct(money.get("positive_rate"))}'
               if money.get("available") else "样本未取到")
    promo_s = (f'{_float(promo.get("promoted"))}/{_float(promo.get("base"))} 只晋级'
               if promo.get("rate") is not None else "未取到")
    return (
        _big_card("情绪档位", phase, "分析框架，非客观事实")
        + _big_card("上涨占比", ratio, f'涨 {up} / 跌 {down}')
        + _big_card("晋级率", _pct(promo.get("rate")), promo_s)
        + _big_card("昨日涨停今日", _num(money.get("avg"), 2, "%"), money_s,
                    _colored(_esc(_num(money.get("avg"), 2, "%")), money.get("avg")))
    )


def _theme_table(payload: dict) -> str:
    """题材热力：行业 / 涨停数 / 最高板 / 炸板，四列纯数字。"""
    themes = (((payload.get("market_facts") or {}).get("theme_structure") or {}).get("themes") or [])
    if not themes:
        return ""
    rows = []
    for t in themes[:8]:
        name = str(t.get("sector") or "")[:10]
        rows.append(
            f'<tr><td style="{S_TD_SB}">{_esc(name)}</td>'
            f'<td style="{S_TD_SM}">{_float(t.get("limit_up"))}</td>'
            f'<td style="{S_TD_SM}">{_float(t.get("highest"))}</td>'
            f'<td style="{S_TD_SM}">{_float(t.get("broken"))}</td></tr>')
    return (f'<p style="{S_SECTION_N}">02 / 题材热力</p>'
            f'<table style="{S_TABLE}"><thead><tr>'
            f'<th style="{S_TH}">行业</th><th style="{S_TH}">涨停</th>'
            f'<th style="{S_TH}">最高板</th><th style="{S_TH}">炸板</th>'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table>')


def _ladder_table(payload: dict) -> str:
    """连板梯队：首行只放名称代码，板位、首封与题材缩进放第二行。"""
    lines = _liaban_lines(payload)
    if not lines:
        return ""
    cards = []
    for ln in lines[:10]:
        txt = re.sub(r"<[^>]+>", "", ln).strip()
        first, *rest = [part.strip() for part in txt.split(" · ")]
        cards.append(f'<section style="{S_DIR}"><p style="{S_DIR_H}">{_esc(first)}</p>'
                     f'<p style="{S_DIR_L};padding-left:12px;">{_esc(" · ".join(rest))}</p></section>')
    return f'<p style="{S_SECTION_N}">04 / 连板梯队</p>' + "".join(cards)


def _verify_table(payload: dict) -> str:
    """明日验证：保留前日基准与反证理由，让清单能独立收藏、逐日核对。"""
    from duanxian.verification import METRICS

    items = (payload.get("focus") or {}).get("verification_items") or []
    valid = [it for it in items if isinstance(it, dict) and it.get("metric")]
    if not valid:
        return ""
    name_map = {m.key: m.label for m in METRICS}
    em = payload.get("emotion_metrics") or {}
    promotion = em.get("promotion") or {}
    changes = ((payload.get("market_facts") or {}).get("day_diff") or {}).get("changes") or []
    by_key = {str(c.get("key")): c for c in changes if isinstance(c, dict)}
    baseline_keys = {"limit_up_count": "limit_up", "broken_rate": "broken_rate",
                     "money_effect_median": "money_effect", "highest_board": "highest_board",
                     "deep_loss_count": "deep_loss"}
    cards = []
    for it in valid:
        metric = str(it.get("metric"))
        label = name_map.get(metric, metric)
        direction = str(it.get("direction") or "").strip()
        reason = str(it.get("reason") or "").strip()
        baseline = ""
        if metric == "limit_up_count":
            prev = promotion.get("prev_limit_up_count")
            if prev is not None:
                baseline = f"前日 {_float(prev)} 家"
        else:
            prev_text = (by_key.get(baseline_keys.get(metric, "")) or {}).get("prev_text")
            if prev_text:
                baseline = f"前日 {prev_text}"
        cards.append(f'<section style="{S_DIR}"><p style="{S_DIR_H}">{_esc(label)} · '
                     f'观察是否{_esc(direction)}</p>'
                     + (f'<p style="{S_DIR_L}">基准：{_esc(baseline)}</p>' if baseline else "")
                     + (f'<p style="{S_DIR_L}">{_esc(reason)}</p>' if reason else "")
                     + '</section>')
    return (f'<p style="{S_SECTION_N}">06 / 明日验证清单</p>' + "".join(cards)
            + f'<p style="{S_MUTED}">这是可逐日核对的条件，不是涨跌预测或操作建议。</p>')


def _new_themes(payload: dict) -> str:
    """今日新题材：用延续率区分「延续」与「今日新出现」，给方向+一句信号+风险。

    这是揽宝复盘的核心特色——不堆原因，直接给可核对的延续/新增标签和证据缺口。
    """
    directions = (payload.get("focus") or {}).get("focus_directions") or []
    tree = ((payload.get("market_facts") or {}).get("theme_tree") or {})
    themes = tree.get("themes") or []
    # 延续率为 None 视为今日新出现（昨日覆盖样本未见）
    by_tag = {str(t.get("tag") or ""): t for t in themes}
    if not directions and not themes:
        return ""
    cards: list[str] = []
    for d in directions[:5]:
        name = str(d.get("direction") or "")
        if not name:
            continue
        # focus 方向名可能带后缀（如「化工相关分支」），与题材树 tag（「化工」）做前缀匹配
        t = by_tag.get(name, {})
        if not t:
            for tag, node in by_tag.items():
                if tag and (name.startswith(tag) or tag.startswith(name)):
                    t = node
                    break
        rate = t.get("continuation_rate")
        if rate is None:
            label = "今日新出现"
            sig = f'涨停 {_float(t.get("limit_up"))} 只 · 首板 {_float(t.get("first_boards"))} 只'
        else:
            label = f'延续率 {_pct(rate)}'
            sig = f'涨停 {_float(t.get("limit_up"))} 只 · 连板 {_float(t.get("consec_boards"))} 天'
        risk = str(d.get("risk") or "").strip()
        risk = re.split(r"[。；;]", risk)[0][:36] if risk else "证据待次日核对"
        cards.append(f'<section style="{S_DIR}">'
                     f'<p style="{S_DIR_H}">{_esc(name)} <span style="{S_TAG}">{label}</span></p>'
                     f'<p style="{S_DIR_L}">{_esc(sig)}</p>'
                     f'<p style="{S_DIR_L}">风险：{_esc(risk)}</p></section>')
    if not cards:
        return ""

    strength_cards = []
    ordered = sorted(themes, key=lambda x: (x.get("continuation_rate") is None,
                                            -(x.get("continuation_rate") or 0)))
    for t in ordered[:5]:
        tag = str(t.get("tag") or "")
        rate = t.get("continuation_rate")
        rate_s = _pct(rate) if isinstance(rate, (int, float)) else "新增"
        lu = t.get("limit_up") or 0
        first = t.get("first_boards") or 0
        first_s = _pct(first / lu) if isinstance(lu, (int, float)) and lu else "—"
        strength_cards.append(
            f'<section style="{S_DIR}"><p style="{S_DIR_H}">{_esc(tag)} · 涨停 {_float(lu)} 只</p>'
            f'<p style="{S_DIR_L}">延续率 {rate_s} · 首板占比 {first_s} · '
            f'炸板率 {_pct(t.get("broken_rate"))}</p></section>')
    strength_table = (f'<p style="{S_MUTED}">题材延续强度：延续率只统计昨日已覆盖样本；'
                      f'「新增」＝昨日覆盖样本未见。</p>' + "".join(strength_cards))

    members: list[tuple[str, str, dict]] = []
    seen: set[str] = set()
    for t in themes[:8]:
        tag = str(t.get("tag") or "")
        for m in t.get("members") or []:
            if not isinstance(m, dict) or (m.get("boards") or 0) < 2:
                continue
            code = str(m.get("code") or "")
            key = code or str(m.get("name") or "")
            if not key or key in seen:
                continue
            seen.add(key)
            members.append((tag, str(m.get("name") or ""), m))
    if members:
        from .lite_market_data import ensure_codes
        amounts = ensure_codes(str(payload.get("target_date") or ""),
                               [str(m.get("code") or "") for _, _, m in members])
        rows = []
        for tag, name, m in members[:6]:
            code = str(m.get("code") or "")
            q = amounts.get(code, {})
            amt, ret, to = q.get("amount"), q.get("pct"), q.get("turnover")
            amt_s = f"{amt / 1e8:.2f} 亿" if isinstance(amt, (int, float)) and amt > 0 else "—"
            ret_s = _colored(_sign(ret, 2, "%"), ret) if isinstance(ret, (int, float)) else "—"
            to_s = f"{to:.1f}%" if isinstance(to, (int, float)) else "—"
            rows.append(f'<section style="{S_DIR}"><p style="{S_DIR_H}">{_esc(name)} · '
                        f'{_float(m.get("boards"))} 板 · {ret_s}</p>'
                        f'<p style="{S_DIR_L}">{_esc(tag)} · 成交额 {amt_s} · 换手率 {to_s}</p></section>')
        stock_table = (f'<p style="{S_MUTED}">连板样本按股票去重；行情来自 Tushare 当日日线，'
                       f'取不到显示「—」。仅陈述已发生的异动，不构成推荐。</p>' + "".join(rows))
    else:
        stock_table = ""

    return (f'<p style="{S_SECTION_N}">03 / 题材延续与分歧</p>'
            + "".join(cards) + strength_table + stock_table)


def _risk_budget(payload: dict) -> str:
    """明日风险敞口参考：用情绪周期分位、亏钱效应、封板质量做条件框架。

    全部是读数与观察条件，不含买卖/仓位指令——符合产品政策。读者按自身
    风险偏好决定，这里只把「今天的风险落在哪个刻度」摆出来。
    """
    em = payload.get("emotion_metrics") or {}
    mf = payload.get("market_facts") or {}
    cycle = em.get("cycle") or {}
    loss = mf.get("loss_effect") or {}
    seal = mf.get("seal_quality") or {}
    stats = mf.get("stats_context") or {}
    pct = cycle.get("pctile")
    score = cycle.get("current_score")
    rows = []
    if isinstance(pct, (int, float)):
        rows.append(("情绪周期分位", _pct(pct),
                     f'周期分 {_num(score, 3)} · {cycle.get("trend") or "—"}'))
    if loss.get("available"):
        rows.append(("昨日强势股深跌率", _pct(loss.get("deep_loss_5_rate")),
                     f'跌超5% {_float(loss.get("deep_loss_5_count"))} 只 · 跌停 {_float(loss.get("limit_down_count"))} 只'))
    if seal.get("available"):
        rows.append(("封板质量", _pct(seal.get("never_broken_rate")),
                     f'未炸板占比 · 炸板率 {_pct(seal.get("broken_rate"))}'))
    # 最高板历史分位：从 stats_context 里取
    for it in stats.get("items") or []:
        if it.get("key") == "highest_board" and isinstance(it.get("percentile"), (int, float)):
            rows.append(("最高板历史分位", _pct(it["percentile"]),
                         f'{it.get("value_text") or ""} · 近10日样本'))
            break
    if not rows:
        return ""
    body = "".join(
        f'<tr><td style="{S_TD_SB}width:32%;">{_esc(a)}</td>'
        f'<td style="{S_TD_SM}width:30%;white-space:nowrap;font-weight:bold;">{_esc(b)}</td>'
        f'<td style="{S_TD_SM}width:38%;">{_esc(c)}</td></tr>'
        for a, b, c in rows)
    # 条件式结论：只描述"读数落在什么区间意味着什么"，不给操作指令
    if isinstance(pct, (int, float)):
        if pct >= 0.7:
            note = "情绪读数落在偏热区，追高与回撤的波动都会放大；历史样本不支持把单日热度外推成趋势。"
        elif pct <= 0.3:
            note = "情绪读数落在偏冷区，修复与退潮的信号并存；等读数转向再谈持续性更稳妥。"
        else:
            note = "情绪读数落在中间区，方向未明；跨日证据不足时，按自身风险偏好决定是否参与比猜方向更重要。"
    else:
        note = "情绪分位未取到，下面只做读数陈列，不推断方向。"
    return (f'<p style="{S_SECTION_N}">05 / 明日风险敞口参考</p>'
            f'<table style="{S_TABLE}table-layout:fixed;"><thead><tr>'
            f'<th style="{S_TH}width:32%;">观察项</th>'
            f'<th style="{S_TH}width:30%;white-space:nowrap;">今日读数</th>'
            f'<th style="{S_TH}width:38%;">口径</th></tr></thead><tbody>{body}</tbody></table>'
            f'<section style="{S_RISK}">'
            f'<p style="{S_RISK_T}">怎么读这张表</p>'
            f'<p style="{S_RISK_N}">{_esc(note)}</p>'
            f'<p style="{S_RISK_N}">这是风险刻度，不是仓位指令；仓位与交易决策请按自身情况独立作出。</p>'
            f'</section>')


def article_html_lite(payload: dict, date: str, blog_url: str) -> str:
    """精简版正文：总 → 数据/题材/风险/验证 → 尾部。"""
    from .name_highlight import collect_names, highlight_html

    out: list[str] = []
    out.append(_topline(payload, date))

    # 总：四张大卡 + 温度计（纯数据图，零解释）
    out.append(f'<p style="{S_SECTION_N}">01 / 今日温度计</p>')
    out.append(_four_cards(payload))
    out.append(_seaway_chart(payload))

    # 分：题材热力 → 新题材 → 梯队 → 风险敞口 → 验证
    out.append(_theme_table(payload))
    out.append(_new_themes(payload))
    out.append(_ladder_table(payload))
    out.append(_risk_budget(payload))
    out.append(_verify_table(payload))

    # 尾：互动与稳定领域标签 → 免责 + 阅读原文
    out.append(_rule())
    out.append(_interaction_and_tags(payload))
    for s in _split_sentences(DISCLAIMER):
        out.append(f'<p style="{S_MUTED}">{RISK_TAG_HTML if _is_risk_sentence(s) else ""}{_esc(s)}</p>')
    out.append(_cta(blog_url))
    out.append(_p("本页所有数字由揽宝投研计算，文章由它生成后自动发布。", S_GAP))
    return highlight_html("\n".join(out), collect_names(payload))
