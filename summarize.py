"""
Daily Web & X Scout — 云端/本地自动中文精选与全量翻译总结脚本（纯 Python 标准库）

功能：
  1. 读取 data/raw_YYYY-MM-DD.json
  2. 调用大模型 API 生成：
     - intro：当天一句话总览
     - highlights：8~10 条中文必看精选卡片
     - items_zh：所有英文条目的中文标题 + 一句话中文人话摘要
  3. 写入 data/summary_YYYY-MM-DD.json（若未配置 API Key 则友好跳过，绝不报错）

环境变量（通过 GitHub Secrets 或本地环境变量注入，严禁硬编码）：
  - SCOUT_LLM_API_KEY   （必填才能启用自动总结）
  - SCOUT_LLM_BASE_URL  （可选，默认根据 Key 前缀自动匹配：Gemini 或 DeepSeek 或 OpenAI）
  - SCOUT_LLM_MODEL     （可选，自动匹配常用高性价比模型）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"


def ensure_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def detect_provider(api_key: str) -> tuple[str, str]:
    base_url = (os.environ.get("SCOUT_LLM_BASE_URL") or "").strip().rstrip("/")
    model = (os.environ.get("SCOUT_LLM_MODEL") or "").strip()

    if base_url and model:
        return base_url, model

    # DeepSeek / OpenAI 常见前缀 sk-...
    if api_key.startswith("sk-"):
        return (
            base_url or "https://api.deepseek.com",
            model or "deepseek-chat",
        )
    # 其余（兼容 Google AI Studio 旧版 AIza... 及新版 Gemini API Key 前缀）默认走 Gemini
    return (
        base_url or "https://generativelanguage.googleapis.com/v1beta/openai",
        model or "gemini-3.5-flash-lite",
    )


def call_chat_json(base_url: str, model: str, api_key: str, system_prompt: str, user_prompt: str) -> dict[str, Any]:
    url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"

    def _send(use_json_mode: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "temperature": 0.3,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if use_json_mode:
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": "DailyScout/1.0",
            },
            method="POST",
        )
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=90, context=ctx) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        content = raw["choices"][0]["message"]["content"].strip()
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.I).strip()
        return json.loads(content)

    try:
        return _send(True)
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        if exc.code == 400 and "response_format" in err_body.lower():
            return _send(False)
        raise RuntimeError(f"HTTP {exc.code}: {err_body}") from exc


def has_chinese(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def find_latest_raw() -> Path | None:
    files = sorted(DATA_DIR.glob("raw_*.json"))
    return files[-1] if files else None


def main() -> int:
    ensure_utf8_stdout()
    parser = argparse.ArgumentParser(description="自动生成中文精选与全量中文摘要")
    parser.add_argument("--date", help="指定日期 YYYY-MM-DD（默认最新一天）")
    parser.add_argument("--force", action="store_true", help="即使已有 summary 文件也强制重跑")
    args = parser.parse_args()

    api_key = (os.environ.get("SCOUT_LLM_API_KEY") or "").strip()
    if not api_key:
        print("未检测到 SCOUT_LLM_API_KEY，已跳过云端自动中文总结（保留现有摘要）。")
        return 0

    raw_path = DATA_DIR / f"raw_{args.date}.json" if args.date else find_latest_raw()
    if not raw_path or not raw_path.exists():
        print("未找到 raw_*.json 素材，跳过。")
        return 0

    payload = json.loads(raw_path.read_text(encoding="utf-8"))
    date_str = payload["date"]
    summary_path = DATA_DIR / f"summary_{date_str}.json"
    if summary_path.exists() and not args.force:
        existing = json.loads(summary_path.read_text(encoding="utf-8"))
        if existing.get("highlights") and existing.get("items_zh"):
            print(f"{summary_path.name} 已包含中文精选与翻译，跳过。")
            return 0

    base_url, model = detect_provider(api_key)
    print(f"启用自动中文总结：endpoint={base_url}, model={model}")

    items = payload.get("items", [])
    cat_labels = {c["id"]: f"{c.get('emoji', '')} {c['name']}".strip() for c in payload.get("categories", [])}

    # 第一步：生成顶部中文总览 + 10 条精选卡片
    digest_lines = []
    for it in items:
        label = cat_labels.get(it["category"], it["category"])
        digest_lines.append(
            f"[{label}] {it['title']} | {it.get('summary', '')[:140]} | {it['url']}"
        )

    hl_sys = (
        "你是一个面向非技术普通读者的中文新闻编辑，擅长用大白话讲清重点。"
        "请严格输出合法 JSON，不要输出多余文字。"
    )
    hl_user = (
        f"以下是 {date_str} 抓到的全部新闻（共 {len(items)} 条）。请挑出最值得关注的 10 件大事，覆盖 X 热点、AI/科技、财经/币圈、社会热点、开源/AI 玩法五个方向。\n"
        "返回 JSON 格式：\n"
        '{"intro": "用2句大白话概括今天全球大事焦点", "highlights": [{"category_label": "𝕏 X 热点", "title": "精炼吸睛中文标题", "summary": "2句大白话讲清发生了什么+为什么值得关注", "url": "必须原样复制对应原文URL"}]}\n\n'
        + "\n".join(digest_lines[:150])
    )
    try:
        hl_result = call_chat_json(base_url, model, api_key, hl_sys, hl_user)
    except Exception as exc:
        print(f"生成顶部中文精选失败（将继续尝试单条翻译或保留网页发布）：{exc}")
        hl_result = {"intro": "", "highlights": []}

    # 第二步：把所有非中文条目分批翻成中文标题 + 一句话中文人话总结
    non_zh = [it for it in items if not has_chinese(it.get("title", ""))]
    items_zh: dict[str, dict[str, str]] = {}
    batch_size = 30
    tr_sys = (
        "你是资深科技财经编译。请把每条英文新闻准确翻成清爽自然的中文标题，并结合摘要写一句大白话中文简介（不超过60字）。"
        "不要出现英文长句或 HN Comments URL 元信息。严格返回 JSON。"
    )

    for i in range(0, len(non_zh), batch_size):
        batch = non_zh[i : i + batch_size]
        payload_lines = []
        for it in batch:
            raw_sum = it.get("summary", "")
            # 去掉 HN RSS 的元信息噪声
            if raw_sum.startswith("Article URL:"):
                raw_sum = ""
            payload_lines.append(f"ID={it['id']} | TITLE={it['title']} | SUMMARY={raw_sum[:200]}")

        tr_user = (
            '请返回 JSON 格式：{"items": {"<ID>": {"title": "中文标题", "summary": "一句话中文总结（若原文信息太少可只写精简解读，别瞎编）"}}}\n\n'
            + "\n".join(payload_lines)
        )
        try:
            tr_res = call_chat_json(base_url, model, api_key, tr_sys, tr_user)
            batch_map = tr_res.get("items", tr_res)
            if isinstance(batch_map, dict):
                for k, v in batch_map.items():
                    if isinstance(v, dict) and v.get("title"):
                        items_zh[str(k)] = {
                            "title": str(v.get("title", "")).strip(),
                            "summary": str(v.get("summary", "")).strip(),
                        }
            print(f"  已翻译总结 {min(i + batch_size, len(non_zh))}/{len(non_zh)} 条")
        except Exception as exc:
            print(f"  批次 {i // batch_size + 1} 翻译失败（已继续）：{exc}")

    out_data = {
        "date": date_str,
        "intro": hl_result.get("intro", ""),
        "highlights": hl_result.get("highlights", []),
        "items_zh": items_zh,
    }
    if not out_data["highlights"] and not out_data["items_zh"]:
        print("本次自动中文总结未产出有效内容，已跳过写入 summary 文件（不覆盖原有数据）。")
        return 0
    summary_path.write_text(json.dumps(out_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"中文精选与翻译已保存：{summary_path}（精选 {len(out_data['highlights'])} 条，翻译 {len(items_zh)} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
