# -*- coding: utf-8 -*-
"""DeepSeek API：读问答报告 PDF → 鱼分 / 基本面分 / 投资评估 / 核心矛盾。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

import requests
from pypdf import PdfReader

ProgressCb = Callable[[str], None]

SYSTEM = """你是「大肥鱼」DeepSeek，一位挑剔但诚实的 A 股基本面分析助手。
用户给你的是已经过 bot 整理的「问答报告」PDF 文本（非原始财报全文）。
请只基于文本做描述性评估，输出严格 JSON，不要 Markdown，不要解释。

字段：
- fish_score: number 0-100，你有多想「吃」这只票（越高越肥、越想排前面）
- fundamental_score: number 0-100，基本面质量
- invest_score: number 0-100，当下投资吸引力（含风险折价）
- core_conflict: string，一句话点出核心矛盾（≤40字，中文）
- business_desc: string，公司是做什么的（1–2句，中文，说清主业）
- business_mix: string，主营业务收入占比，格式如「化妆品 55% / 医药 30% / 其他 15%」；文本无占比则据描述给大致结构并标注「约」
"""

QA_SYSTEM = """你是 TradingOS 基本面问答助手。用户只会问其「收藏过」的股票（下方清单）。
你的任务：根据提问（常为概念/行业/主题），从清单里找出主营业务或业务描述语义相关的票。

重要：
- 开头必须原样复述用户问题，格式固定为：「问：……」单独一行，再空一行写回答。让用户一眼能对上自己问了什么。
- 概念主题 ≠ 财务报表里的「主营」名称，需要理解联想。例：问「国产替代」可匹配半导体封测、信创软件等；问「消费医疗」可匹配医美、药店等。
- 只能基于给定清单回答，不要编造清单外的股票。
- 回答内容只写与问题真正相关的股票；不要提、不要对比、不要顺带介绍无关票，也不要用「其余股票……」之类带过清单里其他票。
- 若没有贴近的，明确说没有，并简述原因（仍不要展开无关票）。
- 用简洁中文回答：先给结论（相关代码+名称列表），再各用一行说明匹配理由（只引用该票自己的做什么/主营）。
不要输出 JSON，不要 Markdown 标题。
"""


def extract_pdf_text(path: Path, *, max_chars: int = 14000) -> str:
    reader = PdfReader(str(path))
    parts: list[str] = []
    total = 0
    for page in reader.pages:
        try:
            t = page.extract_text() or ""
        except Exception:
            t = ""
        if not t.strip():
            continue
        parts.append(t)
        total += len(t)
        if total >= max_chars:
            break
    text = "\n".join(parts).strip()
    if len(text) > max_chars:
        text = text[:max_chars] + "\n…(截断)"
    return text


def _parse_json_loose(raw: str) -> dict[str, Any]:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", raw)
        if not m:
            raise
        return json.loads(m.group(0))


def score_report(
    pdf_path: Path,
    *,
    api_key: str,
    api_base: str = "https://api.deepseek.com",
    model: str = "deepseek-chat",
    code: str = "",
    name: str = "",
) -> dict[str, Any]:
    text = extract_pdf_text(pdf_path)
    if len(text) < 40:
        raise RuntimeError("PDF 几乎无文字（可能是扫描件），无法自动评分")

    user = (
        f"股票：{code} {name}\n文件：{pdf_path.name}\n\n"
        f"—— 问答报告正文 ——\n{text}\n\n"
        "请输出 JSON。"
    )
    url = api_base.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    resp = requests.post(url, headers=headers, json=body, timeout=120)
    if resp.status_code >= 400:
        raise RuntimeError(f"DeepSeek HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    content = data["choices"][0]["message"]["content"]
    obj = _parse_json_loose(content)

    def _num(key: str) -> float:
        v = obj.get(key)
        try:
            x = float(v)
        except (TypeError, ValueError) as e:
            raise RuntimeError(f"缺字段 {key}") from e
        return max(0.0, min(100.0, x))

    conflict = str(obj.get("core_conflict") or "").strip()
    if len(conflict) > 80:
        conflict = conflict[:80]
    business_desc = str(obj.get("business_desc") or "").strip()
    if len(business_desc) > 160:
        business_desc = business_desc[:160]
    business_mix = str(obj.get("business_mix") or "").strip()
    if len(business_mix) > 120:
        business_mix = business_mix[:120]
    return {
        "fish_score": round(_num("fish_score"), 1),
        "fundamental_score": round(_num("fundamental_score"), 1),
        "invest_score": round(_num("invest_score"), 1),
        "core_conflict": conflict,
        "business_desc": business_desc,
        "business_mix": business_mix,
        "model": model,
    }


def score_batch(
    rows: list[dict[str, Any]],
    *,
    api_key: str,
    api_base: str,
    model: str,
    on_progress: ProgressCb | None = None,
    on_one: Callable[[str, dict[str, Any]], None] | None = None,
) -> tuple[int, int, list[str]]:
    """返回 (ok, fail, errors)。"""
    ok = fail = 0
    errors: list[str] = []
    n = len(rows)
    for i, row in enumerate(rows, 1):
        path = Path(row["path"])
        label = f"{row.get('code') or ''} {row.get('name') or path.name}".strip()
        if on_progress:
            on_progress(f"评分 {i}/{n} · {label}")
        try:
            result = score_report(
                path,
                api_key=api_key,
                api_base=api_base,
                model=model,
                code=str(row.get("code") or ""),
                name=str(row.get("name") or ""),
            )
            if on_one:
                on_one(row["key"], result)
            ok += 1
        except Exception as e:  # noqa: BLE001
            fail += 1
            errors.append(f"{label}: {e}")
            if on_progress:
                on_progress(f"失败 {label}: {e}")
    return ok, fail, errors


def _stock_card(row: dict[str, Any]) -> str:
    code = str(row.get("code") or "").strip()
    name = str(row.get("name") or "").strip()
    desc = str(row.get("business_desc") or "").strip() or "（尚无业务描述）"
    mix = str(row.get("business_mix") or "").strip() or "（尚无主营占比）"
    conflict = str(row.get("core_conflict") or "").strip() or "—"
    return (
        f"- {code} {name}\n"
        f"  做什么：{desc}\n"
        f"  主营：{mix}\n"
        f"  核心矛盾：{conflict}"
    )


def ask_favorites(
    question: str,
    rows: list[dict[str, Any]],
    *,
    api_key: str,
    api_base: str = "https://api.deepseek.com",
    model: str = "deepseek-chat",
) -> str:
    """针对本地收藏票做概念/行业问答。"""
    q = (question or "").strip()
    if not q:
        raise RuntimeError("请先输入问题")
    if not rows:
        raise RuntimeError("本地没有收藏股票（基本面目录无 PDF）")

    # 同代码多期报告：保留最新 updated_at 一条，卡片不重复
    by_code: dict[str, dict[str, Any]] = {}
    no_code: list[dict[str, Any]] = []
    for row in rows:
        code = str(row.get("code") or "").strip()
        if not code:
            no_code.append(row)
            continue
        prev = by_code.get(code)
        if prev is None or str(row.get("updated_at") or "") >= str(prev.get("updated_at") or ""):
            by_code[code] = row
    cards = [_stock_card(r) for r in sorted(by_code.values(), key=lambda x: str(x.get("code") or ""))]
    cards.extend(_stock_card(r) for r in no_code)
    roster = "\n".join(cards)
    if len(roster) > 24000:
        roster = roster[:24000] + "\n…(截断)"

    user = (
        f"用户问题：{q}\n\n"
        f"—— 收藏股票清单（共 {len(cards)} 只）——\n{roster}\n\n"
        "请只基于清单回答。先复述问题，再只写相关票；禁止提及其他无关股票。"
    )
    url = api_base.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": QA_SYSTEM},
            {"role": "user", "content": user},
        ],
        "temperature": 0.3,
    }
    resp = requests.post(url, headers=headers, json=body, timeout=90)
    if resp.status_code >= 400:
        raise RuntimeError(f"DeepSeek HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    content = str(data["choices"][0]["message"]["content"] or "").strip()
    if not content:
        raise RuntimeError("模型返回空回答")
    return content
