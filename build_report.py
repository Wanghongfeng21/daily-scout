"""
Daily Web & X Scout — 本地高颜值 HTML 早报生成器（纯 Python 标准库）

用法：
  python build_report.py                # 用最新一天的素材生成 reports/daily_YYYY-MM-DD.html
  python build_report.py --date 2026-12-21
  python build_report.py --open         # 生成后自动用浏览器打开
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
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


def render_highlights_html(summary_data: dict[str, Any] | None) -> str:
    if not summary_data or not summary_data.get("highlights"):
        return """
        <section class="callout">
          <div class="callout-title">⚡ 自动更新版早报已就绪（当前为原文模式）</div>
          <p>今天的最新动态已自动抓好。想每天早上自动变成<strong>全中文总结</strong>？只要把免费的 <strong>Gemini API Key</strong>（或 DeepSeek Key）填进 GitHub 仓库 Secrets（名称 <code>SCOUT_LLM_API_KEY</code>），云端就会每天自动翻译并精选中文卡片。</p>
        </section>
        """
    cards = []
    for h in summary_data["highlights"]:
        tag = html.escape(h.get("category_label", "重点"))
        title = html.escape(h.get("title", ""))
        why = html.escape(h.get("summary", ""))
        url = html.escape(h.get("url", "#"))
        cards.append(
            f"""
            <article class="hl-card">
              <span class="badge">{tag}</span>
              <h3><a href="{url}" target="_blank" rel="noopener noreferrer">{title}</a></h3>
              <p>{why}</p>
            </article>
            """
        )
    intro = html.escape(summary_data.get("intro", ""))
    intro_html = f'<p class="hl-intro">{intro}</p>' if intro else ""
    return f"""
    <section class="hl-section">
      <h2>✨ 今日必看精选（中文速览）</h2>
      {intro_html}
      <div class="hl-grid">{''.join(cards)}</div>
    </section>
    """


def build_html(payload: dict[str, Any], summary_data: dict[str, Any] | None = None) -> str:
    date_str = html.escape(payload["date"])
    fetched_at = html.escape(payload["fetched_at"])
    stats = payload["stats"]
    categories = payload.get("categories", [])
    items = payload.get("items", [])
    errors = payload.get("errors", [])

    cat_map = {c["id"]: c for c in categories}
    items_zh = (summary_data or {}).get("items_zh", {}) or {}

    # 筛选按钮
    filter_btns = [f'<button class="filter-btn active" data-cat="all">全部 ({len(items)})</button>']
    for c in categories:
        cnt = sum(1 for it in items if it["category"] == c["id"])
        emoji = html.escape(c.get("emoji", ""))
        name = html.escape(c["name"])
        cid = html.escape(c["id"])
        filter_btns.append(f'<button class="filter-btn" data-cat="{cid}">{emoji} {name} ({cnt})</button>')

    # 资讯卡片（优先展示中文翻译与总结，原文放小字备查）
    item_cards = []
    for it in items:
        c = cat_map.get(it["category"], {"name": it["category"], "emoji": "📰", "color": "#64748b"})
        cid = html.escape(it["category"])
        cname = html.escape(f"{c.get('emoji', '')} {c['name']}".strip())
        color = html.escape(c.get("color", "#4f46e5"))
        raw_title = it.get("title", "")
        raw_summary = it.get("summary", "")
        zh = items_zh.get(it.get("id", "")) or {}
        zh_title = (zh.get("title") or "").strip()
        zh_summary = (zh.get("summary") or "").strip()

        display_title = html.escape(zh_title or raw_title)
        display_summary = html.escape(zh_summary or raw_summary)
        orig_html = (
            f'<div class="orig-title">原文：{html.escape(raw_title)}</div>'
            if zh_title and zh_title != raw_title
            else ""
        )
        url = html.escape(it.get("url", "#"))
        source = html.escape(it.get("source", ""))
        published = html.escape(it.get("published", ""))
        pub_html = f'<span class="meta-dot">·</span><span>{published}</span>' if published else ""
        sum_html = f'<p class="card-summary">{display_summary}</p>' if display_summary else ""
        search_blob = html.escape((zh_title + " " + zh_summary + " " + raw_title + " " + source + " " + raw_summary).lower())

        item_cards.append(
            f"""
            <article class="card" data-cat="{cid}" data-search="{search_blob}">
              <div class="card-top">
                <span class="cat-pill" style="--accent: {color}">{cname}</span>
                <span class="source-name">{source}{pub_html}</span>
              </div>
              <h3 class="card-title"><a href="{url}" target="_blank" rel="noopener noreferrer">{display_title}</a></h3>
              {sum_html}
              {orig_html}
            </article>
            """
        )

    err_html = ""
    if errors:
        lis = "".join(
            f"<li><strong>{html.escape(e['source'])}</strong>：{html.escape(e['error'])}</li>" for e in errors
        )
        err_html = f"""
        <details class="err-box">
          <summary>本次有 {len(errors)} 个信息源暂时没连上（点击展开）</summary>
          <ul>{lis}</ul>
        </details>
        """

    highlights_html = render_highlights_html(summary_data)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>每日情报早报 · {date_str}</title>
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
      line-height: 1.6;
    }}
    .wrap {{
      max-width: 1120px;
      margin: 0 auto;
      padding: 28px 20px 64px;
    }}
    header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: flex-end;
      gap: 16px;
      margin-bottom: 24px;
    }}
    h1 {{
      margin: 0;
      font-size: 28px;
      letter-spacing: -0.02em;
    }}
    .subtitle {{
      margin: 6px 0 0;
      color: var(--muted);
      font-size: 14px;
    }}
    .stats {{
      display: flex;
      gap: 12px;
      flex-wrap: wrap;
    }}
    .stat {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 8px 14px;
      font-size: 13px;
      box-shadow: var(--shadow);
    }}
    .stat strong {{ color: var(--accent); margin-right: 4px; }}
    .callout {{
      background: var(--surface);
      border: 1px dashed var(--accent);
      border-radius: 16px;
      padding: 16px 20px;
      margin-bottom: 24px;
    }}
    .callout-title {{ font-weight: 700; margin-bottom: 6px; }}
    .callout p {{ margin: 0; font-size: 14px; color: var(--muted); }}
    .callout code {{
      background: rgba(79, 70, 229, 0.12);
      color: var(--accent);
      padding: 2px 6px;
      border-radius: 6px;
    }}
    .hl-section {{ margin-bottom: 28px; }}
    .hl-section h2 {{ font-size: 20px; margin: 0 0 8px; }}
    .hl-intro {{ color: var(--muted); margin: 0 0 14px; font-size: 14px; }}
    .hl-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
      gap: 14px;
    }}
    .hl-card {{
      background: linear-gradient(135deg, rgba(79, 70, 229, 0.08), rgba(5, 150, 105, 0.05));
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 16px;
    }}
    .hl-card h3 {{ margin: 8px 0 6px; font-size: 16px; line-height: 1.4; }}
    .hl-card h3 a {{ color: var(--text); text-decoration: none; }}
    .hl-card h3 a:hover {{ color: var(--accent); }}
    .hl-card p {{ margin: 0; font-size: 13.5px; color: var(--muted); }}
    .badge {{
      display: inline-block;
      font-size: 12px;
      font-weight: 600;
      padding: 2px 8px;
      border-radius: 999px;
      background: var(--accent);
      color: #fff;
    }}
    .toolbar {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 18px;
      position: sticky;
      top: 0;
      z-index: 10;
      padding: 12px 0;
      background: var(--bg);
    }}
    .filters {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    .filter-btn {{
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      padding: 7px 14px;
      border-radius: 999px;
      font-size: 13px;
      cursor: pointer;
      transition: all 0.15s ease;
    }}
    .filter-btn:hover {{ border-color: var(--accent); }}
    .filter-btn.active {{
      background: var(--accent);
      color: #fff;
      border-color: var(--accent);
    }}
    #searchBox {{
      padding: 8px 14px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      min-width: 220px;
      font-size: 13px;
      outline: none;
    }}
    #searchBox:focus {{ border-color: var(--accent); }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
      gap: 14px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 16px 18px;
      box-shadow: var(--shadow);
      display: flex;
      flex-direction: column;
      gap: 8px;
      transition: transform 0.12s ease, border-color 0.12s ease;
    }}
    .card:hover {{ transform: translateY(-2px); border-color: var(--accent); }}
    .card.hidden {{ display: none; }}
    .card-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
      font-size: 12px;
      color: var(--muted);
    }}
    .cat-pill {{
      font-weight: 600;
      color: var(--accent);
      background: color-mix(in srgb, var(--accent) 12%, transparent);
      padding: 2px 9px;
      border-radius: 999px;
      font-size: 12px;
    }}
    .source-name {{
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      max-width: 210px;
    }}
    .meta-dot {{ margin: 0 4px; }}
    .card-title {{ margin: 0; font-size: 15.5px; line-height: 1.45; }}
    .card-title a {{ color: var(--text); text-decoration: none; }}
    .card-title a:hover {{ color: var(--accent); text-decoration: underline; }}
    .card-summary {{
      margin: 0;
      font-size: 13.5px;
      color: var(--muted);
      display: -webkit-box;
      -webkit-line-clamp: 4;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}
    .orig-title {{
      font-size: 11.5px;
      color: var(--muted);
      opacity: 0.72;
      line-height: 1.35;
      margin-top: auto;
      padding-top: 4px;
      border-top: 1px dashed var(--border);
    }}
    .err-box {{
      margin-top: 28px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 16px;
      font-size: 13px;
      color: var(--muted);
    }}
    .err-box summary {{ cursor: pointer; font-weight: 600; }}
    footer {{
      margin-top: 32px;
      text-align: center;
      font-size: 12.5px;
      color: var(--muted);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>📰 每日情报早报</h1>
        <p class="subtitle">日期：{date_str} · 更新时间：{fetched_at}</p>
      </div>
      <div class="stats">
        <div class="stat"><strong>{stats['sources_ok']}/{stats['sources_total']}</strong> 信息源连通</div>
        <div class="stat"><strong>{stats['items_total']}</strong> 条今日动态</div>
      </div>
    </header>

    {highlights_html}

    <div class="toolbar">
      <div class="filters">{''.join(filter_btns)}</div>
      <input id="searchBox" type="search" placeholder="输入关键词实时筛选…" />
    </div>

    <main class="grid" id="cardsGrid">
      {''.join(item_cards)}
    </main>

    {err_html}

    <footer>
      由本地小助理 Daily Web &amp; X Scout 生成 · 所有数据仅保存在你的电脑里
    </footer>
  </div>

  <script>
    const buttons = document.querySelectorAll('.filter-btn');
    const cards = document.querySelectorAll('#cardsGrid .card');
    const searchBox = document.getElementById('searchBox');
    let currentCat = 'all';

    function applyFilter() {{
      const q = (searchBox.value || '').trim().toLowerCase();
      cards.forEach(card => {{
        const matchCat = currentCat === 'all' || card.dataset.cat === currentCat;
        const matchQ = !q || (card.dataset.search || '').includes(q);
        card.classList.toggle('hidden', !(matchCat && matchQ));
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
    parser = argparse.ArgumentParser(description="生成本地 HTML 早报")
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
    print(f"早报网页已生成：{out_path}")

    if args.open:
        webbrowser.open(out_path.as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
