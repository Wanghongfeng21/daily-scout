"""
Daily Web & X Scout — 纯中文简报式 HTML 早报生成器（纯 Python 标准库）

设计理念（按用户要求）：
  - 点进去直接就是干干净净的中文总结简报，不铺英文原文、标题不强制跳走打断阅读
  - 顶部：今日总览 + 必看重点（中文大白话）
  - 主体：按栏目分类整理的纯中文简报（支持按栏目筛选与关键词搜索）
  - 底部：默认收起的「全部原始来源链接」，平时眼不见心不烦，需要核对出处再展开
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import webbrowser
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
REPORTS_DIR = ROOT_DIR / "reports"


def ensure_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def find_latest_raw() -> Path | None:
    files = sorted(DATA_DIR.glob("raw_*.json"))
    return files[-1] if files else None


def has_chinese(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def clean_zh_summary(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    # 过滤掉纯英文摘要和 HN RSS 元信息，保持页面纯中文清爽
    if t.startswith("Article URL:"):
        return ""
    if not has_chinese(t):
        return ""
    # 去掉过于冗长的中文导语前缀
    t = re.sub(r"^IT之家\s*\d+\s*月\s*\d+\s*日消息，", "", t).strip()
    return t


def build_html(payload: dict[str, Any], summary_data: dict[str, Any] | None = None) -> str:
    date_str = html.escape(payload["date"])
    fetched_at = html.escape(payload["fetched_at"])
    stats = payload["stats"]
    categories = payload.get("categories", [])
    items = payload.get("items", [])

    sm = summary_data or {}
    intro = html.escape(sm.get("intro", "").strip())
    highlights = sm.get("highlights", []) or []
    items_zh = sm.get("items_zh", {}) or {}

    cat_map = {c["id"]: c for c in categories}

    # 1. 顶部总览 & 必看重点（无跳转链接，直接沉浸式阅读中文总结）
    if highlights:
        hl_cards = []
        for idx, h in enumerate(highlights, start=1):
            tag = html.escape(h.get("category_label", "重点"))
            title = html.escape(h.get("title", ""))
            why = html.escape(h.get("summary", ""))
            hl_cards.append(
                f"""
                <article class="hl-card">
                  <div class="hl-head">
                    <span class="hl-num">{idx}</span>
                    <span class="badge">{tag}</span>
                  </div>
                  <h3>{title}</h3>
                  <p>{why}</p>
                </article>
                """
            )
        intro_html = f'<p class="hl-intro">{intro}</p>' if intro else ""
        highlights_html = f"""
        <section class="hl-section">
          <h2>✨ 今日必看总结（3 分钟读完）</h2>
          {intro_html}
          <div class="hl-grid">{''.join(hl_cards)}</div>
        </section>
        """
    else:
        highlights_html = """
        <section class="callout">
          <div class="callout-title">⚡ 自动总结生成中</div>
          <p>今天的新闻素材已抓好，但尚未生成中文总结。确认 GitHub Secrets 中的 <code>SCOUT_LLM_API_KEY</code> 可用后，云端会在次日早上 08:00 自动出纯中文简报。</p>
        </section>
        """

    # 2. 按栏目分组整理纯中文简报条目（不再显示英文原文，也不强制点去外站）
    grouped: dict[str, list[dict[str, str]]] = {c["id"]: [] for c in categories}
    source_links_html: list[str] = []

    for it in items:
        cid = it.get("category", "other")
        raw_title = it.get("title", "")
        raw_summary = it.get("summary", "")
        zh = items_zh.get(it.get("id", "")) or {}
        zh_title = (zh.get("title") or "").strip()
        zh_summary = (zh.get("summary") or "").strip()

        final_title = zh_title if zh_title else (raw_title if has_chinese(raw_title) else "")
        final_summary = zh_summary if zh_summary else clean_zh_summary(raw_summary)

        # 收集到默认折叠的「出处索引」里
        link_label = html.escape(final_title or raw_title)
        link_url = html.escape(it.get("url", "#"))
        src_name = html.escape(it.get("source", ""))
        source_links_html.append(
            f'<li><a href="{link_url}" target="_blank" rel="noopener noreferrer">{link_label}</a> <span class="src-tag">— {src_name}</span></li>'
        )

        # 主页面只展示中文内容，彻底杜绝满屏英文
        if not final_title:
            continue

        grouped.setdefault(cid, []).append(
            {
                "title": final_title,
                "summary": final_summary,
                "source": it.get("source", ""),
            }
        )

    # 筛选按钮
    total_zh = sum(len(v) for v in grouped.values())
    filter_btns = [f'<button class="filter-btn active" data-cat="all">全部 ({total_zh})</button>']
    for c in categories:
        cnt = len(grouped.get(c["id"], []))
        if cnt == 0:
            continue
        emoji = html.escape(c.get("emoji", ""))
        name = html.escape(c["name"])
        cid = html.escape(c["id"])
        filter_btns.append(f'<button class="filter-btn" data-cat="{cid}">{emoji} {name} ({cnt})</button>')

    # 分栏目简报块
    sections_html = []
    for c in categories:
        cid = c["id"]
        entries = grouped.get(cid, [])
        if not entries:
            continue
        cname = html.escape(f"{c.get('emoji', '')} {c['name']}".strip())
        color = html.escape(c.get("color", "#4f46e5"))
        rows = []
        for e in entries:
            t_esc = html.escape(e["title"])
            s_esc = html.escape(e["summary"])
            src_esc = html.escape(e["source"])
            search_blob = html.escape((e["title"] + " " + e["summary"] + " " + e["source"]).lower())
            sum_p = f'<p class="brief-desc">{s_esc}</p>' if s_esc else ""
            rows.append(
                f"""
                <div class="brief-item" data-search="{search_blob}">
                  <div class="brief-title">{t_esc}</div>
                  {sum_p}
                  <div class="brief-src">来源：{src_esc}</div>
                </div>
                """
            )
        sections_html.append(
            f"""
            <section class="cat-section" data-cat="{html.escape(cid)}" style="--accent: {color}">
              <h3 class="cat-heading"><span class="cat-dot"></span>{cname}<span class="cat-count">{len(entries)} 条</span></h3>
              <div class="brief-list">{''.join(rows)}</div>
            </section>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>每日中文简报 · {date_str}</title>
  <style>
    :root {{
      --bg: #f6f7fb;
      --surface: #ffffff;
      --text: #111827;
      --muted: #6b7280;
      --border: #e5e7eb;
      --accent: #4f46e5;
      --shadow: 0 4px 18px rgba(15, 23, 42, 0.05);
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0f1117;
        --surface: #181b24;
        --text: #f3f4f6;
        --muted: #9ca3af;
        --border: #2a2f3d;
        --accent: #818cf8;
        --shadow: 0 4px 18px rgba(0, 0, 0, 0.35);
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.65;
    }}
    .wrap {{
      max-width: 820px;
      margin: 0 auto;
      padding: 24px 16px 64px;
    }}
    header {{ margin-bottom: 22px; }}
    h1 {{ margin: 0; font-size: 27px; letter-spacing: -0.02em; }}
    .subtitle {{ margin: 6px 0 0; color: var(--muted); font-size: 13.5px; }}
    .callout {{
      background: var(--surface);
      border: 1px dashed var(--accent);
      border-radius: 16px;
      padding: 16px 18px;
      margin-bottom: 24px;
    }}
    .callout-title {{ font-weight: 700; margin-bottom: 6px; }}
    .callout p {{ margin: 0; font-size: 14px; color: var(--muted); }}
    .hl-section {{ margin-bottom: 28px; }}
    .hl-section h2 {{ font-size: 20px; margin: 0 0 8px; }}
    .hl-intro {{
      color: var(--text);
      opacity: 0.88;
      margin: 0 0 16px;
      font-size: 14.5px;
      background: var(--surface);
      border-left: 4px solid var(--accent);
      padding: 12px 15px;
      border-radius: 10px;
    }}
    .hl-grid {{
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .hl-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 15px 16px;
      box-shadow: var(--shadow);
    }}
    .hl-head {{
      display: flex;
      align-items: center;
      gap: 8px;
      margin-bottom: 6px;
    }}
    .hl-num {{
      width: 22px;
      height: 22px;
      border-radius: 999px;
      background: var(--accent);
      color: #fff;
      font-size: 12px;
      font-weight: 700;
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }}
    .badge {{
      font-size: 12px;
      font-weight: 600;
      color: var(--accent);
      background: rgba(79, 70, 229, 0.12);
      padding: 2px 9px;
      border-radius: 999px;
    }}
    .hl-card h3 {{ margin: 0 0 6px; font-size: 16px; line-height: 1.45; }}
    .hl-card p {{ margin: 0; font-size: 14px; color: var(--muted); }}
    .divider-title {{
      font-size: 18px;
      margin: 30px 0 10px;
      padding-top: 12px;
      border-top: 1px solid var(--border);
    }}
    .toolbar {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 16px;
      padding: 8px 0;
    }}
    .filters {{ display: flex; flex-wrap: wrap; gap: 7px; }}
    .filter-btn {{
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 12.5px;
      cursor: pointer;
    }}
    .filter-btn.active {{
      background: var(--accent);
      color: #fff;
      border-color: var(--accent);
    }}
    #searchBox {{
      padding: 7px 13px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      min-width: 190px;
      font-size: 13px;
      outline: none;
    }}
    .cat-section {{ margin-bottom: 24px; }}
    .cat-section.hidden {{ display: none; }}
    .cat-heading {{
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 16px;
      margin: 0 0 10px;
    }}
    .cat-dot {{
      width: 10px;
      height: 10px;
      border-radius: 999px;
      background: var(--accent);
      display: inline-block;
    }}
    .cat-count {{
      margin-left: auto;
      font-size: 12px;
      font-weight: 500;
      color: var(--muted);
    }}
    .brief-list {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      overflow: hidden;
      box-shadow: var(--shadow);
    }}
    .brief-item {{
      padding: 13px 16px;
      border-bottom: 1px solid var(--border);
    }}
    .brief-item:last-child {{ border-bottom: none; }}
    .brief-item.hidden {{ display: none; }}
    .brief-title {{ font-weight: 600; font-size: 14.5px; line-height: 1.45; }}
    .brief-desc {{ margin: 4px 0 0; font-size: 13.5px; color: var(--muted); }}
    .brief-src {{ margin-top: 4px; font-size: 11.5px; color: var(--muted); opacity: 0.72; }}
    .sources-fold {{
      margin-top: 28px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 12px 16px;
      font-size: 13px;
      color: var(--muted);
    }}
    .sources-fold summary {{ cursor: pointer; font-weight: 600; }}
    .sources-fold ul {{ margin: 10px 0 0; padding-left: 18px; }}
    .sources-fold li {{ margin-bottom: 5px; line-height: 1.4; }}
    .sources-fold a {{ color: var(--accent); text-decoration: none; }}
    .sources-fold a:hover {{ text-decoration: underline; }}
    .src-tag {{ opacity: 0.7; font-size: 12px; }}
    footer {{
      margin-top: 28px;
      text-align: center;
      font-size: 12px;
      color: var(--muted);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>📰 每日中文简报</h1>
      <p class="subtitle">{date_str} · 更新于 {fetched_at} · 已浓缩 {stats['items_total']} 条动态</p>
    </header>

    {highlights_html}

    <h2 class="divider-title">📋 分栏目中文速览</h2>
    <div class="toolbar">
      <div class="filters">{''.join(filter_btns)}</div>
      <input id="searchBox" type="search" placeholder="搜索中文关键词…" />
    </div>

    <main id="briefContainer">
      {''.join(sections_html)}
    </main>

    <details class="sources-fold">
      <summary>📎 展开核对原始出处链接（共 {len(source_links_html)} 条，默认收起）</summary>
      <ul>{''.join(source_links_html)}</ul>
    </details>

    <footer>由 Daily Web &amp; X Scout 自动总结生成 · 读完就走，省时省心</footer>
  </div>

  <script>
    const buttons = document.querySelectorAll('.filter-btn');
    const sections = document.querySelectorAll('.cat-section');
    const searchBox = document.getElementById('searchBox');
    let currentCat = 'all';

    function applyFilter() {{
      const q = (searchBox.value || '').trim().toLowerCase();
      sections.forEach(sec => {{
        const matchCat = currentCat === 'all' || sec.dataset.cat === currentCat;
        if (!matchCat) {{
          sec.classList.add('hidden');
          return;
        }}
        let visibleCount = 0;
        sec.querySelectorAll('.brief-item').forEach(item => {{
          const matchQ = !q || (item.dataset.search || '').includes(q);
          item.classList.toggle('hidden', !matchQ);
          if (matchQ) visibleCount++;
        }});
        sec.classList.toggle('hidden', visibleCount === 0);
      }});
    }}

    buttons.forEach(btn => {{
      btn.addEventListener('click', () => {{
        buttons.forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentCat = btn.dataset.cat;
        applyFilter();
      }});
    }});
    searchBox.addEventListener('input', applyFilter);
  </script>
</body>
</html>
"""


def main() -> int:
    ensure_utf8_stdout()
    parser = argparse.ArgumentParser(description="生成纯中文简报式 HTML 早报")
    parser.add_argument("--date", help="指定日期 YYYY-MM-DD（默认最新一天）")
    parser.add_argument("--open", action="store_true", help="生成后用默认浏览器打开")
    args = parser.parse_args()

    raw_path = DATA_DIR / f"raw_{args.date}.json" if args.date else find_latest_raw()
    if not raw_path or not raw_path.exists():
        print("还没找到抓取素材，请先运行 scout.py")
        return 1

    payload = json.loads(raw_path.read_text(encoding="utf-8"))
    summary_path = DATA_DIR / f"summary_{payload['date']}.json"
    summary_data = None
    if summary_path.exists():
        try:
            summary_data = json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"提示：读取精选摘要失败（已跳过）：{exc}")

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS_DIR / f"daily_{payload['date']}.html"
    out_path.write_text(build_html(payload, summary_data), encoding="utf-8")
    print(f"纯中文简报已生成：{out_path}")

    if args.open:
        webbrowser.open(out_path.as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
