from __future__ import annotations

import re
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from . import llm, retrieval, websearch
from .config import settings
from .prompts import QA_SYSTEM, VERIFY_SYSTEM

MODES = {"explain", "socratic", "selftest"}


def normalize_mode(mode: Optional[str]) -> str:
    return mode if mode in MODES else "explain"


def _qa_messages(
    question: str,
    mode: str,
    history: Sequence[Dict[str, Any]],
    context: str,
) -> List[Dict[str, str]]:
    system = QA_SYSTEM.replace("{mode}", mode).replace("{context}", context)
    messages: List[Dict[str, str]] = [{"role": "system", "content": system}]
    for item in list(history)[-6:]:
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:4000]})
    messages.append({"role": "user", "content": question})
    return messages


def verify_answer(
    answer: str,
    refs: Sequence[Dict[str, Any]],
    context: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    known = {
        str(ref.get("key") or f"S{index}")
        for index, ref in enumerate(refs, start=1)
        if isinstance(ref, dict)
    }
    pattern = re.compile(r"\[([SW])(\d+)\]")
    used: List[str] = []
    for prefix, number in pattern.findall(answer):
        key = f"{prefix}{int(number)}"
        if key not in used:
            used.append(key)
    valid = sorted(key for key in used if key in known)
    invalid = sorted(key for key in used if key not in known)
    total = len(refs)
    result: Dict[str, Any] = {
        "status": "pass" if valid else ("warn" if total else "no_context"),
        "cited": valid,
        "invalid": invalid,
        "checked_by": "rule",
    }
    if total and not valid:
        result["message"] = "回答未引用任何资料或联网来源，请谨慎使用"
    if settings.verify_llm and total and context:
        prompt = VERIFY_SYSTEM.replace("{context}", context).replace("{answer}", answer)
        try:
            data = llm.parse_json(
                llm.chat(
                    [{"role": "system", "content": prompt}],
                    provider=provider,
                    model=model,
                    temperature=0.0,
                    json_mode=True,
                )
            )
            result["checked_by"] = "llm"
            result["grounded"] = bool(data.get("grounded"))
            result["unsupported"] = list(data.get("unsupported") or [])[:5]
            result["notes"] = str(data.get("notes") or "")[:200]
            if not result["grounded"]:
                result["status"] = "warn"
        except Exception as exc:  # 校验失败不阻断主流程
            result["verify_error"] = str(exc)[:200]
    return result


def qa_events(
    question: str,
    mode: str,
    history: Sequence[Dict[str, Any]],
    doc_ids: Optional[Sequence[str]] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    web_search: bool = False,
) -> Iterator[Tuple[str, Any]]:
    """答疑 Agent 的流式事件：sources -> (web) -> token* -> verify。"""
    mode = normalize_mode(mode)
    context, refs = retrieval.build_context(question, doc_ids)
    refs = list(refs)

    web_info: Dict[str, Any] = {
        "enabled": bool(web_search),
        "provider": None,
        "count": 0,
        "error": None,
    }
    if web_search:
        if not settings.web_search_enabled:
            web_info["error"] = "联网搜索已在配置中关闭"
        else:
            try:
                payload = websearch.search(question)
                web_context, web_refs = websearch.format_context(payload.get("results") or [])
                if web_refs:
                    context = f"{context}\n\n【联网搜索结果】\n{web_context}"
                    refs.extend(web_refs)
                    web_info["provider"] = payload.get("provider")
                    web_info["count"] = len(web_refs)
                else:
                    web_info["error"] = "没有搜索到相关网页"
            except Exception as exc:  # 联网失败不阻断答疑，退化为纯资料回答
                web_info["error"] = str(exc)[:200]

    yield "sources", refs
    if web_info["enabled"]:
        yield "web", web_info
    messages = _qa_messages(question, mode, history, context)
    parts: List[str] = []
    for piece in llm.stream_chat(messages, provider=provider, model=model):
        parts.append(piece)
        yield "token", piece
    answer = "".join(parts)
    yield "verify", verify_answer(answer, refs, context, provider, model)
