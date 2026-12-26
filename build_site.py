"""
Daily Web & X Scout — 手机端早报网站打包器（用于发布到 GitHub Pages）

作用：
  1. 只提取 reports/daily_*.html 这些公开早报网页（绝不打包 data/、.env、脚本或个人文件）
  2. 生成漂亮的手机端首页 site/index.html（支持「添加到主屏幕」像 App 一样打开）
  3. 给每份早报副本顶部加上「← 返回全部早报」快捷按钮
  4. 生成 site/manifest.json 与 site/.nojekyll

用法：
  python build_site.py
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
import shutil
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
REPORTS_DIR = ROOT_DIR / "reports"
# 在 GitHub Actions 仓库根目录直接运行时，直接输出到当前目录；在本地 D:\oss-lab 运行时输出到 site/
SITE_DIR = ROOT_DIR if (ROOT_DIR / ".github").exists() else (ROOT_DIR / "site")


def ensure_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def extract_date(filename: str) -> str:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", filename)
    return m.group(1) if m else filename


def inject_back_bar(page_html: str) -> str:
    bar = """
    <div style="position:sticky;top:0;z-index:99;background:rgba(15,17,23,0.92);backdrop-filter:blur(8px);padding:10px 16px;border-bottom:1px solid rgba(255,255,255,0.12);display:flex;align-items:center;justify-content:space-between;gap:12px;">
      <a href="./index.html" onclick="this.href='./index.html?t='+Date.now()" style="color:#a5b4fc;text-decoration:none;font-weight:600;font-size:14px;">← 返回全部早报</a>
      <button type="button" onclick="location.replace(location.pathname+'?t='+Date.now())" style="background:rgba(129,140,248,0.18);color:#e0e7ff;border:1px solid rgba(129,140,248,0.45);border-radius:999px;padding:4px 12px;font-size:12.5px;font-weight:600;cursor:pointer;">🔄 刷新</button>
    </div>
    """
    cache_meta = (
        '  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" />\n'
        '  <meta http-equiv="Pragma" content="no-cache" />\n'
        '  <meta http-equiv="Expires" content="0" />\n'
    )
    if "<head>" in page_html and "Cache-Control" not in page_html:
        page_html = page_html.replace("<head>", "<head>\n" + cache_meta, 1)
    if "<body>" in page_html:
        return page_html.replace("<body>", "<body>\n" + bar, 1)
    return bar + page_html


def build_index_html(entries: list[dict[str, str]]) -> str:
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    if entries:
        latest = entries[0]
        latest_card = f"""
        <a class="hero" href="./{html.escape(latest['file'])}">
          <div class="hero-tag">最新一期 · {html.escape(latest['date'])}</div>
          <h2>打开今日情报早报 →</h2>
          <p>{html.escape(latest['intro'])}</p>
          <div class="hero-meta">共 {html.escape(latest['count'])} 条动态 · {html.escape(latest['hl_count'])} 条中文精选</div>
        </a>
        """
    else:
        latest_card = """
        <div class="hero empty">
          <h2>还没有可发布的早报</h2>
          <p>请先双击 run_daily.bat 抓取并生成至少一份早报。</p>
        </div>
        """

    archive_items = []
    for item in entries:
        archive_items.append(
            f"""
            <a class="archive-card" href="./{html.escape(item['file'])}">
              <div class="archive-date">📅 {html.escape(item['date'])}</div>
              <div class="archive-desc">{html.escape(item['intro'])}</div>
              <div class="archive-meta">{html.escape(item['count'])} 条动态 · {html.escape(item['hl_count'])} 条精选</div>
            </a>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" />
  <meta http-equiv="Pragma" content="no-cache" />
  <meta http-equiv="Expires" content="0" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-title" content="每日早报" />
  <meta name="theme-color" content="#0f1117" />
  <link rel="manifest" href="./manifest.json" />
  <title>每日情报早报</title>
  <style>
    :root {{
      --bg: #f6f7fb;
      --surface: #ffffff;
      --text: #111827;
      --muted: #6b7280;
      --border: #e5e7eb;
      --accent: #4f46e5;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0f1117;
        --surface: #181b24;
        --text: #f3f4f6;
        --muted: #9ca3af;
        --border: #2a2f3d;
        --accent: #818cf8;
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
      max-width: 720px;
      margin: 0 auto;
      padding: 28px 18px 56px;
    }}
    header {{
      margin-bottom: 22px;
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 12px;
    }}
    h1 {{ margin: 0; font-size: 26px; letter-spacing: -0.02em; }}
    .sub {{ margin: 6px 0 0; color: var(--muted); font-size: 13.5px; }}
    .refresh-btn {{
      flex-shrink: 0;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      padding: 8px 14px;
      border-radius: 999px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
    }}
    .refresh-btn:active {{ transform: scale(0.96); }}
    .hero {{
      display: block;
      text-decoration: none;
      color: #fff;
      background: linear-gradient(135deg, #4f46e5, #0f766e);
      border-radius: 20px;
      padding: 22px 20px;
      margin-bottom: 26px;
      box-shadow: 0 10px 30px rgba(79, 70, 229, 0.25);
    }}
    .hero.empty {{ background: var(--surface); color: var(--text); border: 1px dashed var(--border); box-shadow: none; }}
    .hero-tag {{
      display: inline-block;
      background: rgba(255, 255, 255, 0.2);
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      margin-bottom: 10px;
    }}
    .hero h2 {{ margin: 0 0 8px; font-size: 21px; }}
    .hero p {{ margin: 0 0 12px; font-size: 14px; opacity: 0.92; }}
    .hero-meta {{ font-size: 12.5px; opacity: 0.85; }}
    .sec-title {{ font-size: 16px; margin: 0 0 12px; color: var(--muted); }}
    .archive-list {{ display: flex; flex-direction: column; gap: 12px; }}
    .archive-card {{
      display: block;
      text-decoration: none;
      color: var(--text);
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 15px 16px;
    }}
    .archive-card:active {{ transform: scale(0.99); }}
    .archive-date {{ font-weight: 700; font-size: 15px; margin-bottom: 4px; color: var(--accent); }}
    .archive-desc {{
      font-size: 13.5px;
      color: var(--muted);
      margin-bottom: 6px;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}
    .archive-meta {{ font-size: 12px; color: var(--muted); }}
    .tip {{
      margin-top: 28px;
      padding: 14px 16px;
      border-radius: 14px;
      background: var(--surface);
      border: 1px solid var(--border);
      font-size: 13px;
      color: var(--muted);
    }}
    footer {{
      margin-top: 22px;
      text-align: center;
      font-size: 12px;
      color: var(--muted);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>📰 每日情报早报</h1>
        <p class="sub">AI / 科技 · 财经 / 币圈 · 社会热点 · 开源玩法</p>
      </div>
      <button type="button" class="refresh-btn" onclick="location.replace(location.pathname+'?t='+Date.now())">🔄 刷新</button>
    </header>

    {latest_card}

    <h3 class="sec-title">往期归档</h3>
    <div class="archive-list">
      {''.join(archive_items)}
    </div>

    <div class="tip">
      <strong>📱 放手机桌面小技巧：</strong>在手机浏览器打开此页面，点击菜单里的「<strong>添加到主屏幕</strong>」，以后就像 App 一样一点即开。
    </div>

    <footer>最后更新：{now_str} · 由 Daily Web &amp; X Scout 自动生成</footer>
  </div>
  <script>
    // 主屏幕 App 模式下，自动把点开的链接加上时间戳参数，绕过浏览器旧缓存
    document.querySelectorAll('a[href^="./daily_"]').forEach(a => {{
      const base = a.getAttribute('href').split('?')[0];
      a.setAttribute('href', base + '?t=' + Date.now());
    }});
    // 从后台切回 App 时，如果距离上次打开超过 10 分钟，自动强刷一次
    const loadedAt = Date.now();
    document.addEventListener('visibilitychange', () => {{
      if (document.visibilityState === 'visible' && Date.now() - loadedAt > 600000) {{
        location.replace(location.pathname + '?t=' + Date.now());
      }}
    }});
  </script>
</body>
</html>
"""


def main() -> int:
    ensure_utf8_stdout()
    preserve = {
        ".git",
        ".github",
        "data",
        "reports",
        "scripts",
        "README.md",
        ".gitignore",
        "scout.py",
        "summarize.py",
        "build_report.py",
        "build_site.py",
        "sources.json",
    }
    if SITE_DIR.exists():
        for child in SITE_DIR.iterdir():
            if child.name in preserve:
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    else:
        SITE_DIR.mkdir(parents=True, exist_ok=True)

    report_files = sorted(REPORTS_DIR.glob("daily_*.html"), reverse=True)
    entries: list[dict[str, str]] = []

    for rf in report_files:
        date_str = extract_date(rf.name)
        raw_path = DATA_DIR / f"raw_{date_str}.json"
        sum_path = DATA_DIR / f"summary_{date_str}.json"

        count = "?"
        if raw_path.exists():
            try:
                raw_data = json.loads(raw_path.read_text(encoding="utf-8"))
                count = str(raw_data.get("stats", {}).get("items_total", "?"))
            except Exception:
                pass

        intro = "AI/科技、财经/币圈、社会热点与开源玩法速览。"
        hl_count = "0"
        if sum_path.exists():
            try:
                sum_data = json.loads(sum_path.read_text(encoding="utf-8"))
                intro = sum_data.get("intro") or intro
                hl_count = str(len(sum_data.get("highlights", [])))
            except Exception:
                pass
        elif count != "?":
            intro = f"云端自动抓取完成，涵盖 AI/科技、财经/币圈、社会热点与开源玩法共 {count} 条最新动态。"

        out_file = SITE_DIR / rf.name
        page_html = rf.read_text(encoding="utf-8")
        out_file.write_text(inject_back_bar(page_html), encoding="utf-8")

        entries.append(
            {
                "date": date_str,
                "file": rf.name,
                "intro": intro,
                "count": count,
                "hl_count": hl_count,
            }
        )

    (SITE_DIR / "index.html").write_text(build_index_html(entries), encoding="utf-8")
    (SITE_DIR / ".nojekyll").write_text("", encoding="utf-8")
    manifest = {
        "name": "每日情报早报",
        "short_name": "每日早报",
        "start_url": "./index.html",
        "display": "standalone",
        "background_color": "#0f1117",
        "theme_color": "#4f46e5",
    }
    (SITE_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"手机端早报网站已打包完成：{SITE_DIR}")
    print(f"共收录 {len(entries)} 期早报，首页：{SITE_DIR / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
