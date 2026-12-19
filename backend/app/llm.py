from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

import numpy as np
from openai import OpenAI

from .config import settings

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """模型或向量化调用失败。"""


def resolve(
    provider: Optional[str] = None, model: Optional[str] = None
) -> Tuple[str, str, str, str]:
    name, base_url, api_key, default_model = settings.provider_conf(provider)
    if not api_key:
        raise LLMError(
            f"未配置 {name} 的 API Key，请在 backend/.env 中设置 {name.upper()}_API_KEY"
        )
    if model:
        chosen = model
    elif name == settings.chat_provider and settings.chat_model_override:
        chosen = settings.chat_model_override
    else:
        chosen = default_model
    return name, base_url, api_key, chosen


def _client(base_url: str, api_key: str) -> OpenAI:
    return OpenAI(base_url=base_url, api_key=api_key, timeout=settings.llm_timeout)


def chat(
    messages: List[Dict[str, str]],
    provider: Optional[str] = None,
    model: Optional[str] = None,
    temperature: float = 0.3,
    json_mode: bool = False,
) -> str:
    name, base_url, api_key, model_name = resolve(provider, model)
    kwargs: Dict[str, Any] = {}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    client = _client(base_url, api_key)
    try:
        resp = client.chat.completions.create(
            model=model_name, messages=messages, temperature=temperature, **kwargs
        )
    except Exception as exc:
        if json_mode:
            logger.warning("JSON 模式调用失败，降级为普通模式: %s", exc)
            try:
                resp = client.chat.completions.create(
                    model=model_name, messages=messages, temperature=temperature
                )
            except Exception as retry_exc:
                raise LLMError(f"{name} 调用失败: {retry_exc}") from retry_exc
        else:
            raise LLMError(f"{name} 调用失败: {exc}") from exc
    if not resp.choices:
        raise LLMError(f"{name} 返回空结果")
    return (resp.choices[0].message.content or "").strip()


def stream_chat(
    messages: List[Dict[str, str]],
    provider: Optional[str] = None,
    model: Optional[str] = None,
    temperature: float = 0.3,
) -> Iterator[str]:
    name, base_url, api_key, model_name = resolve(provider, model)
    try:
        stream = _client(base_url, api_key).chat.completions.create(
            model=model_name, messages=messages, temperature=temperature, stream=True
        )
        for event in stream:
            if not event.choices:
                continue
            delta = event.choices[0].delta
            text = getattr(delta, "content", None)
            if text:
                yield text
    except LLMError:
        raise
    except Exception as exc:
        raise LLMError(f"{name} 流式调用失败: {exc}") from exc


def _normalize(vec: List[float]) -> List[float]:
    arr = np.asarray(vec, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm > 0:
        arr = arr / norm
    return arr.tolist()


def local_embed(text: str) -> List[float]:
    """本地哈希向量：字符 + 相邻二元组，零积分，用于离线开发与降级。"""
    dim = settings.embedding_dim
    vec = np.zeros(dim, dtype=np.float32)
    tokens = re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9_]+", text.lower())
    grams = tokens + [a + b for a, b in zip(tokens, tokens[1:])]
    for token in grams:
        digest = hashlib.md5(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[index] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm
    return vec.tolist()


def _api_embeddings(texts: List[str]) -> List[List[float]]:
    client = _client(settings.embedding_base_url, settings.embedding_api_key)
    result: List[List[float]] = []
    for start in range(0, len(texts), 16):
        batch = texts[start : start + 16]
        try:
            resp = client.embeddings.create(model=settings.embedding_model, input=batch)
            result.extend([_normalize(item.embedding) for item in resp.data])
        except Exception as exc:
            if len(batch) == 1:
                raise LLMError(f"向量化失败: {exc}") from exc
            for text in batch:
                resp = client.embeddings.create(
                    model=settings.embedding_model, input=[text]
                )
                result.extend([_normalize(item.embedding) for item in resp.data])
    return result


def embed_texts(texts: List[str]) -> List[List[float]]:
    if not texts:
        return []
    if settings.embedding_provider == "local":
        return [local_embed(text) for text in texts]
    if not settings.embedding_api_key:
        raise LLMError(
            "未配置 EMBEDDING_API_KEY，可将 EMBEDDING_PROVIDER 设为 local 使用本地向量"
        )
    return _api_embeddings(texts)


def parse_json(text: str) -> Any:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    for pattern in (r"\[[\s\S]*\]", r"\{[\s\S]*\}"):
        match = re.search(pattern, cleaned)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                continue
    raise LLMError("模型返回内容不是合法 JSON")
