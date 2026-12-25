"""
Daily Web & X Scout — 核心网页与新闻源采集脚本（纯 Python 标准库，零额外依赖）

用法：
  1. 抓取关注清单里的全部信息源并保存到 data/：
     python scout.py
  2. 抓取任意单个网页并清洗成干净正文：
     python scout.py --url https://example.com
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import html
import hashlib
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
SOURCES_FILE = ROOT_DIR / "sources.json"
DATA_DIR = ROOT_DIR / "data"
PAGES_DIR = DATA_DIR / "pages"


def ensure_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def shorten(text: str, max_len: int = 260) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"


def fetch_bytes(url: str, timeout: int = 15, user_agent: str | None = None) -> tuple[bytes, str, str]:
    headers = {
        "User-Agent": user_agent
        or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    req = urllib.request.Request(url, headers=headers)
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        data = resp.read()
        content_type = resp.headers.get("Content-Type", "")
        final_url = resp.geturl()
        return data, content_type, final_url


def decode_bytes(data: bytes, content_type: str = "") -> str:
    charset = None
    m = re.search(r"charset=([\w\-]+)", content_type, flags=re.I)
    if m:
        charset = m.group(1)
    candidates = [c for c in [charset, "utf-8", "gb18030", "latin-1"] if c]
    for enc in candidates:
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", errors="replace")


def local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def parse_feed(xml_text: str, source: dict[str, Any], max_items: int) -> list[dict[str, Any]]:
    # 去掉偶发的前导空白/BOM
    cleaned = xml_text.lstrip("\ufeff \t\r\n")
    root = ET.fromstring(cleaned.encode("utf-8", errors="replace"))
    items: list[dict[str, Any]] = []

    tag_name = local_name(root.tag)
    entries = []
    if tag_name == "feed":  # Atom
        for child in root:
            if local_name(child.tag) == "entry":
                entries.append(child)
    else:  # RSS 2.0 / RDF
        for elem in root.iter():
            if local_name(elem.tag) == "item":
                entries.append(elem)

    for entry in entries[:max_items]:
        title = ""
        link = ""
        summary = ""
        published = ""

        for child in entry:
            name = local_name(child.tag)
            text = (child.text or "").strip()
            if name == "title" and not title:
                title = strip_html(text)
            elif name == "link":
                href = child.attrib.get("href", "").strip()
                rel = child.attrib.get("rel", "alternate").strip()
                if href and (not link or rel == "alternate"):
                    link = href
                elif text and not link:
                    link = text
            elif name in ("description", "summary", "encoded", "content") and len(text) > len(summary):
                summary = strip_html(text)
            elif name in ("pubdate", "published", "updated", "date") and not published:
                published = text

        if not title and not link:
            continue

        items.append(
            {
                "id": hashlib.md5(f"{link}|{title}".encode("utf-8", errors="ignore")).hexdigest()[:12],
                "source": source["name"],
                "category": source["category"],
                "title": title or "(无标题)",
                "url": link or source["url"],
                "summary": shorten(summary, 280),
                "published": published,
            }
        )
    return items


class CleanPageParser(HTMLParser):
    SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "aside", "form", "button", "iframe"}
    BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "li", "blockquote", "pre", "tr", "div", "article", "section", "br"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.in_title = False
        self.title_parts: list[str] = []
        self.meta_desc = ""
        self.chunks: list[str] = []
        self.links: list[dict[str, str]] = []
        self._cur_href: str | None = None
        self._cur_link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t in self.SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return
        if t == "title":
            self.in_title = True
        elif t == "meta":
            name = (attr_map.get("name") or attr_map.get("property") or "").lower()
            if name in ("description", "og:description", "twitter:description") and not self.meta_desc:
                self.meta_desc = attr_map.get("content", "").strip()
        elif t == "a":
            href = attr_map.get("href", "").strip()
            if href and not href.startswith(("javascript:", "#", "mailto:")):
                self._cur_href = href
                self._cur_link_text = []
        elif t in self.BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS and self.skip_depth > 0:
            self.skip_depth -= 1
            return
        if self.skip_depth > 0:
            return
        if t == "title":
            self.in_title = False
        elif t == "a" and self._cur_href is not None:
            txt = re.sub(r"\s+", " ", "".join(self._cur_link_text)).strip()
            if len(txt) >= 8:
                self.links.append({"text": txt, "href": self._cur_href})
            self._cur_href = None
            self._cur_link_text = []
        elif t in self.BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        if self.in_title:
            self.title_parts.append(data)
        if self._cur_href is not None:
            self._cur_link_text.append(data)
        self.chunks.append(data)

    def get_result(self, base_url: str) -> dict[str, Any]:
        title = re.sub(r"\s+", " ", "".join(self.title_parts)).strip()
        raw_text = "".join(self.chunks)
        lines = []
        seen = set()
        for line in raw_text.splitlines():
            line = re.sub(r"\s+", " ", line).strip()
            if len(line) < 12:
                continue
            if line in seen:
                continue
            seen.add(line)
            lines.append(line)

        resolved_links = []
        seen_links = set()
        for item in self.links:
            full = urllib.parse.urljoin(base_url, item["href"])
            if full in seen_links:
                continue
            seen_links.add(full)
            resolved_links.append({"text": shorten(item["text"], 120), "url": full})
            if len(resolved_links) >= 40:
                break

        return {
            "url": base_url,
            "title": title or base_url,
            "description": self.meta_desc,
            "paragraphs": lines[:120],
            "text": "\n\n".join(lines[:120]),
            "links": resolved_links,
        }


def scrape_single_url(url: str, timeout: int = 15, user_agent: str | None = None) -> dict[str, Any]:
    data, content_type, final_url = fetch_bytes(url, timeout=timeout, user_agent=user_agent)
    text = decode_bytes(data, content_type)
    parser = CleanPageParser()
    parser.feed(text)
    result = parser.get_result(final_url)
    result["fetched_at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return result


def fetch_source(source: dict[str, Any], settings: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], str | None]:
    max_items = int(settings.get("max_items_per_source", 12))
    timeout = int(settings.get("request_timeout_seconds", 15))
    ua = settings.get("user_agent")

    try:
        if source.get("type", "rss") == "rss":
            raw, ctype, _ = fetch_bytes(source["url"], timeout=timeout, user_agent=ua)
            xml_text = decode_bytes(raw, ctype)
            items = parse_feed(xml_text, source, max_items=max_items)
            return source, items, None
        else:
            page = scrape_single_url(source["url"], timeout=timeout, user_agent=ua)
            items = []
            for lnk in page["links"][:max_items]:
                items.append(
                    {
                        "id": hashlib.md5(f"{lnk['url']}|{lnk['text']}".encode("utf-8", errors="ignore")).hexdigest()[:12],
                        "source": source["name"],
                        "category": source["category"],
                        "title": lnk["text"],
                        "url": lnk["url"],
                        "summary": "",
                        "published": "",
                    }
                )
            return source, items, None
    except Exception as exc:
        return source, [], str(exc)


def save_raw_markdown(payload: dict[str, Any], out_path: Path) -> None:
    cat_map = {c["id"]: f"{c.get('emoji', '')} {c['name']}".strip() for c in payload.get("categories", [])}
    lines = [
        f"# 每日原始素材 — {payload['date']}",
        "",
        f"- 抓取时间：{payload['fetched_at']}",
        f"- 成功源：{payload['stats']['sources_ok']} / {payload['stats']['sources_total']}",
        f"- 总条数（去重后）：{payload['stats']['items_total']}",
        "",
    ]

    for cat in payload.get("categories", []):
        cat_items = [it for it in payload["items"] if it["category"] == cat["id"]]
        if not cat_items:
            continue
        lines.append(f"## {cat_map.get(cat['id'], cat['id'])} ({len(cat_items)} 条)")
        lines.append("")
        for it in cat_items:
            pub = f" · {it['published']}" if it.get("published") else ""
            lines.append(f"- **[{it['title']}]({it['url']})**  — *{it['source']}{pub}*")
            if it.get("summary"):
                lines.append(f"  - {it['summary']}")
        lines.append("")

    if payload.get("errors"):
        lines.append("## 本次未连通的信息源")
        lines.append("")
        for err in payload["errors"]:
            lines.append(f"- {err['source']}（{err['url']}）：{err['error']}")
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")


def run_daily_fetch() -> int:
    if not SOURCES_FILE.exists():
        print(f"找不到关注清单：{SOURCES_FILE}")
        return 1

    cfg = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    settings = cfg.get("settings", {})
    categories = cfg.get("categories", [])
    sources = [s for s in cfg.get("sources", []) if s.get("enabled", True)]

    print(f"开始抓取 {len(sources)} 个信息源……")
    all_items: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    ok_count = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(fetch_source, src, settings) for src in sources]
        for fut in concurrent.futures.as_completed(futures):
            src, items, err = fut.result()
            if err:
                print(f"  [失败] {src['name']}: {err}")
                errors.append({"source": src["name"], "url": src["url"], "error": err})
            else:
                added = 0
                for it in items:
                    if it["id"] in seen_ids:
                        continue
                    seen_ids.add(it["id"])
                    all_items.append(it)
                    added += 1
                ok_count += 1
                print(f"  [成功] {src['name']}: 抓到 {added} 条")

    # 保持类别顺序
    cat_order = {c["id"]: idx for idx, c in enumerate(categories)}
    all_items.sort(key=lambda x: (cat_order.get(x["category"], 99), x["source"]))

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    payload = {
        "date": today,
        "fetched_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "categories": categories,
        "stats": {
            "sources_total": len(sources),
            "sources_ok": ok_count,
            "items_total": len(all_items),
        },
        "items": all_items,
        "errors": errors,
    }

    json_path = DATA_DIR / f"raw_{today}.json"
    md_path = DATA_DIR / f"raw_{today}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    save_raw_markdown(payload, md_path)

    print(f"\n完成！成功 {ok_count}/{len(sources)} 个源，共保存 {len(all_items)} 条内容。")
    print(f"  - JSON 素材：{json_path}")
    print(f"  - Markdown 素材：{md_path}")
    return 0


def run_url_fetch(url: str) -> int:
    if not re.match(r"^https?://", url, flags=re.I):
        url = "https://" + url
    print(f"正在抓取并清洗网页：{url}")
    try:
        result = scrape_single_url(url)
    except Exception as exc:
        print(f"抓取失败：{exc}")
        print("常见原因：网站开启了反爬/登录墙/人机验证，或证书/网络异常。该类网页将在第二阶段使用本机浏览器模式打开。")
        return 1
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^\w\-]+", "_", urllib.parse.urlparse(url).netloc or "page")[:40]
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    md_path = PAGES_DIR / f"{ts}_{slug}.md"

    lines = [
        f"# {result['title']}",
        "",
        f"- 原文链接：{result['url']}",
        f"- 抓取时间：{result['fetched_at']}",
        "",
    ]
    if result.get("description"):
        lines.extend([f"> {result['description']}", ""])
    lines.append("## 干净正文")
    lines.append("")
    lines.append(result["text"] or "（未提取到明显正文，该网页可能是重 JS 动态页面，后续阶段会用浏览器模式处理）")
    if result["links"]:
        lines.extend(["", "## 页面内主要链接", ""])
        for lnk in result["links"][:20]:
            lines.append(f"- [{lnk['text']}]({lnk['url']})")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"已保存干净版网页内容到：{md_path}")
    print(f"标题：{result['title']}")
    print(f"提取段落数：{len(result['paragraphs'])}，提取链接数：{len(result['links'])}")
    return 0


def main() -> int:
    ensure_utf8_stdout()
    parser = argparse.ArgumentParser(description="每日新闻与任意网页抓取小助理")
    parser.add_argument("--url", help="抓取单个任意网页并清洗保存为干净 Markdown")
    args = parser.parse_args()

    if args.url:
        return run_url_fetch(args.url)
    return run_daily_fetch()


if __name__ == "__main__":
    raise SystemExit(main())
