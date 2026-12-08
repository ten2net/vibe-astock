"""公众号精简复盘：移动阅读、分享摘要与互动结构。"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_blog_publish import DATE, payload  # noqa: E402

from review_agent import wechat_publish as wp  # noqa: E402
from review_agent import wechat_render_lite as wrl  # noqa: E402


def _text(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value)


def test_first_screen_answers_search_intent_with_real_metrics():
    html = wrl.article_html_lite(payload(), DATE, "")

    assert "9月23日A股复盘" in html
    assert "30秒看懂今天" in html
    assert "1757" in html and "3366" in html
    assert "整体晋级率" in html
    assert "公开数据" in html and "模型输出可能出错" in html
    assert "阅读原文" not in html and "完整图表版复盘" not in html
    assert "https://" not in html and "http://" not in html


def test_mobile_layout_has_no_wide_tables_and_deduplicates_stocks():
    p = payload(market_facts={
        "theme_structure": {"themes": [
            {"sector": "出版", "limit_up": 5, "highest": 3, "broken": 1},
        ]},
        "theme_tree": {"themes": [
            {"tag": "IP经济", "limit_up": 4, "first_boards": 2,
             "consec_boards": 1, "continuation_rate": 0.5, "broken_rate": 0.1,
             "members": [{"code": "601811", "name": "新华文轩", "boards": 3}]},
            {"tag": "文化传媒", "limit_up": 3, "first_boards": 1,
             "consec_boards": 1, "continuation_rate": 0.5, "broken_rate": 0.1,
             "members": [{"code": "601811", "name": "新华文轩", "boards": 3}]},
        ]},
    })
    p["focus"]["focus_directions"] = [{"direction": "IP经济", "risk": "样本有限"}]
    html = wrl.article_html_lite(p, DATE, "")

    for table in re.findall(r"<table.*?</table>", html, flags=re.S):
        assert len(re.findall(r"<th(?:\s|>)", table)) <= 4
    theme_html = wrl._new_themes(p)
    assert _text(theme_html).count("新华文轩") == 1
    assert "个股 · 题材 · 板位" not in theme_html


def test_verification_keeps_baseline_reason_and_reader_interaction():
    p = payload()
    p["emotion_metrics"]["promotion"].update({
        "limit_up_count": 88, "tiers": {"1进2": {"rate": 0.164}},
    })
    p["emotion_metrics"]["money_effect"]["median"] = 1.12
    p["market_facts"]["seal_quality"] = {"available": True, "broken_rate": 0.235}
    p["focus"]["verification_items"] = [
        {"metric": "limit_up_count", "direction": "下降", "reason": "若不再下降，需重估弱势判断。"},
        {"metric": "promotion_1to2", "direction": "上升", "reason": "晋级改善才支持修复。"},
        {"metric": "money_effect_median", "direction": "上升", "reason": "体验改善才支持修复。"},
        {"metric": "broken_rate", "direction": "下降", "reason": "分歧下降才支持修复。"},
    ]
    html = wrl.article_html_lite(p, DATE, "")

    assert "基准：今日 88 家" in html
    assert "基准：今日 16.4%" in html
    assert "基准：今日 +1.12%" in html
    assert "基准：今日 23.5%" in html
    assert "前日 63" not in html and "前日 88" not in html
    assert "若不再下降，需重估弱势判断。" in html
    assert "评论区聊聊你的判断依据" in html
    assert "#A股复盘" in html and "#涨停复盘" in html


def test_digest_uses_limit_up_count_not_rising_stock_count():
    p = payload()
    p["emotion_metrics"]["promotion"]["limit_up_count"] = 37
    p["market_facts"]["breadth"]["up"] = 456

    digest = wp._digest_focus(p, DATE)

    assert "涨停37家" in digest
    assert "上涨456家" in digest
    assert "涨停家数456" not in digest


def test_ladder_uses_two_line_cards_instead_of_a_table():
    p = payload(market_facts={"theme_tree": {"themes": [{
        "tag": "IP经济", "members": [{
            "code": "601811", "name": "新华文轩", "boards": 3,
            "first_seal": "093026", "label": "3板",
        }],
    }]}})

    html = wrl._ladder_table(p)
    text = _text(html)

    assert "<table" not in html
    assert "新华文轩 601811" in text
    assert "3 板" in text and "首封 09:30:26" in text and "IP经济" in text


def test_risk_table_reserves_numeric_column_and_prevents_wrapping():
    p = payload()
    p["emotion_metrics"]["cycle"] = {"pctile": 0.73, "current_score": 0.8, "trend": "转强"}

    html = wrl._risk_budget(p)

    assert "table-layout:fixed" in html
    assert "width:30%" in html and "white-space:nowrap" in html
    assert "73.0%" in html
