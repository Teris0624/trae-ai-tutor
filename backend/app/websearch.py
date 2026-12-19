"""联网搜索：抓取搜索引擎结果页并提取网页正文，供答疑与独立搜索页使用。

不依赖第三方库与 API Key：优先 Bing（HTML 结果页），失败时依次降级到
Bing RSS、百度、360 搜索。结果带内存缓存，避免重复请求。
"""

from __future__ import annotations

import base64
import html as html_lib
import logging
import re
import ssl
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any, Dict, List, Optional, Tuple

from . import llm
from .config import settings

logger = logging.getLogger(__name__)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

MAX_PAGE_CHARS = 1200
FETCH_TOP_N = 4
MAX_CONTEXT_CHARS = 1000
CACHE_TTL = 300
MAX_CACHE_ENTRIES = 64

_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}


class SearchError(RuntimeError):
    """搜索或网页抓取失败。"""


# ---------------- 基础工具 ----------------
def _http_get(
    url: str,
    timeout: float,
    max_bytes: int = 900_000,
    insecure: bool = False,
) -> Tuple[str, str]:
    request = urllib.request.Request(url, headers=HEADERS)
    context = ssl._create_unverified_context() if insecure else None
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            content_type = response.headers.get("Content-Type", "") or ""
            charset = response.headers.get_content_charset()
            raw = response.read(max_bytes)
    except Exception as exc:  # 网络错误、超时、HTTP 错误统一包装
        raise SearchError(f"请求失败：{exc}") from exc

    for encoding in (charset, "utf-8", "gbk"):
        if not encoding:
            continue
        try:
            return raw.decode(encoding, errors="replace"), content_type
        except LookupError:
            continue
    return raw.decode("utf-8", errors="replace"), content_type


def _clean_text(fragment: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", fragment, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    text = text.replace("\u200b", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", text).strip()


def _clean_url(raw: str) -> str:
    url = html_lib.unescape(raw or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    if "bing.com/ck/a" in url:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        encoded = (query.get("u") or [""])[0]
        if encoded.startswith("a1"):
            encoded = encoded[2:]
            try:
                padding = "=" * (-len(encoded) % 4)
                decoded = base64.urlsafe_b64decode(encoded + padding).decode(
                    "utf-8", "replace"
                )
                if decoded.startswith("http"):
                    url = decoded
            except Exception:
                pass
    return url


def _domain(url: str) -> str:
    netloc = urllib.parse.urlparse(url).netloc.lower()
    return netloc[4:] if netloc.startswith("www.") else netloc or "网页"


# ---------------- 搜索引擎解析 ----------------
def _parse_bing_html(query: str, limit: int) -> List[Dict[str, str]]:
    url = "https://cn.bing.com/search?" + urllib.parse.urlencode(
        {"q": query, "count": 20, "setlang": "zh-Hans"}
    )
    html, _ = _http_get(url, settings.web_search_timeout)
    blocks = re.findall(r'<li class="b_algo".*?</li>', html, re.S)
    results: List[Dict[str, str]] = []
    for block in blocks:
        anchor = re.search(
            r'<h2[^>]*>[\s\S]*?<a[^>]*href="([^"]+)"[^>]*>([\s\S]*?)</a>', block
        )
        if not anchor:
            continue
        link = _clean_url(anchor.group(1))
        title = _clean_text(anchor.group(2))
        if not link.startswith("http") or not title:
            continue
        snippet_match = re.search(r"<p[^>]*>([\s\S]*?)</p>", block)
        snippet = _clean_text(snippet_match.group(1)) if snippet_match else ""
        results.append({"title": title, "url": link, "snippet": snippet})
        if len(results) >= limit:
            break
    return results


def _parse_bing_rss(query: str, limit: int) -> List[Dict[str, str]]:
    url = "https://cn.bing.com/search?" + urllib.parse.urlencode(
        {"q": query, "format": "rss", "count": 20}
    )
    xml, _ = _http_get(url, settings.web_search_timeout)
    results: List[Dict[str, str]] = []
    for item in re.findall(r"<item>([\s\S]*?)</item>", xml):
        title = re.search(r"<title>([\s\S]*?)</title>", item)
        link = re.search(r"<link>([\s\S]*?)</link>", item)
        desc = re.search(r"<description>([\s\S]*?)</description>", item)
        if not title or not link:
            continue
        cleaned_title = _clean_text(title.group(1))
        cleaned_link = _clean_url(link.group(1))
        if not cleaned_title or not cleaned_link.startswith("http"):
            continue
        results.append(
            {
                "title": cleaned_title,
                "url": cleaned_link,
                "snippet": _clean_text(desc.group(1)) if desc else "",
            }
        )
        if len(results) >= limit:
            break
    return results


def _parse_baidu(query: str, limit: int) -> List[Dict[str, str]]:
    url = "https://www.baidu.com/s?" + urllib.parse.urlencode({"wd": query})
    html, _ = _http_get(url, settings.web_search_timeout)
    if "安全验证" in html[:3000] or "百度安全验证" in html:
        raise SearchError("百度返回安全验证页")
    blocks = re.split(r'<div[^>]*class="[^"]*c-container[^"]*"', html)[1:]
    results: List[Dict[str, str]] = []
    for block in blocks:
        anchor = re.search(
            r'<h3[^>]*>[\s\S]*?<a[^>]*href="([^"]+)"[^>]*>([\s\S]*?)</a>', block
        )
        if not anchor:
            continue
        link = _clean_url(anchor.group(1))
        title = _clean_text(anchor.group(2))
        if not link.startswith("http") or not title:
            continue
        snippet_match = re.search(
            r'<div[^>]*class="[^"]*(?:c-abstract|content-right|c-span-last)[^"]*"[^>]*>([\s\S]*?)</div>',
            block,
        ) or re.search(r"<span[^>]*>([\s\S]*?)</span>", block)
        snippet = _clean_text(snippet_match.group(1)) if snippet_match else ""
        results.append({"title": title, "url": link, "snippet": snippet[:400]})
        if len(results) >= limit:
            break
    return results


def _parse_so(query: str, limit: int) -> List[Dict[str, str]]:
    url = "https://www.so.com/s?" + urllib.parse.urlencode({"q": query})
    html, _ = _http_get(url, settings.web_search_timeout)
    blocks = re.split(r'<li class="res-list"', html)[1:]
    results: List[Dict[str, str]] = []
    for block in blocks:
        anchor = re.search(
            r'<h3[^>]*>[\s\S]*?<a[^>]*href="([^"]+)"[^>]*>([\s\S]*?)</a>', block
        )
        if not anchor:
            continue
        real = re.search(r'data-mdurl="([^"]+)"', block)
        link = _clean_url(real.group(1) if real else anchor.group(1))
        title = _clean_text(anchor.group(2))
        if not link.startswith("http") or not title:
            continue
        snippet_match = re.search(
            r'<p[^>]*class="[^"]*res-desc[^"]*"[^>]*>([\s\S]*?)</p>', block
        ) or re.search(r"<p[^>]*>([\s\S]*?)</p>", block)
        snippet = _clean_text(snippet_match.group(1)) if snippet_match else ""
        results.append({"title": title, "url": link, "snippet": snippet[:400]})
        if len(results) >= limit:
            break
    return results


PROVIDERS = {
    "bing": _parse_bing_html,
    "bing_rss": _parse_bing_rss,
    "baidu": _parse_baidu,
    "so": _parse_so,
}


def _provider_order(query: str) -> List[str]:
    """中文为主的查询优先 360（中文结果更贴题），英文/代码为主的查询优先 Bing。"""
    cjk = len(re.findall(r"[\u4e00-\u9fff]", query))
    ascii_words = len(re.findall(r"[A-Za-z0-9]", query))
    if cjk > ascii_words:
        return ["so", "bing", "bing_rss", "baidu"]
    return ["bing", "bing_rss", "so", "baidu"]


JUNK_HOSTS = ("so.com", "360.cn", "360.com", "hao.360.com")
STOP_BIGRAMS = {
    "什么", "怎么", "如何", "为什么", "哪些", "哪个", "是谁", "多少", "请问",
    "一下", "告诉", "介绍", "解释", "说明", "主要", "可以", "能否", "是否",
    "怎样", "有哪", "以及", "关于", "这个", "那个",
}


def _is_junk_url(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(host == item or host.endswith("." + item) for item in JUNK_HOSTS)


def _query_terms(query: str) -> set[str]:
    """提取查询关键词（中文二元组 + 英文单词），用于过滤与问题无关的结果。"""
    terms: set[str] = set()
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", query):
        for index in range(len(run) - 1):
            bigram = run[index : index + 2]
            if bigram not in STOP_BIGRAMS:
                terms.add(bigram)
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_.+#-]{1,}", query):
        terms.add(word.lower())
    return terms


def _drop_irrelevant(query: str, results: List[Dict[str, str]]) -> List[Dict[str, str]]:
    terms = _query_terms(query)
    if not terms or len(results) <= 3:
        return results
    matched = [
        item
        for item in results
        if any(
            term in f"{item.get('title', '')} {item.get('snippet', '')}".lower()
            for term in terms
        )
    ]
    return matched if len(matched) >= 3 else results


def _collect(
    query: str, limit: int, filter_query: Optional[str] = None
) -> Tuple[str, List[Dict[str, str]], List[str]]:
    errors: List[str] = []
    collected: List[Dict[str, str]] = []
    seen: set[str] = set()
    seen_titles: set[str] = set()
    used: List[str] = []
    started = time.monotonic()
    budget = max(6, settings.web_search_timeout) + 3
    for name in _provider_order(query):
        if len(collected) >= limit:
            break
        if time.monotonic() - started > budget:
            errors.append("已超过搜索时间预算")
            break
        if name == "bing_rss" and "bing" in used:
            continue  # Bing HTML 已成功时无需再查 RSS
        try:
            items = PROVIDERS[name](query, limit)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            continue
        if not items:
            errors.append(f"{name}: 无结果")
            continue
        used.append(name)
        for item in items:
            if _is_junk_url(item["url"]):
                continue
            title_key = item["title"].strip().lower()
            if title_key in seen_titles:
                continue
            key = item["url"].rstrip("/")
            if key in seen:
                continue
            seen.add(key)
            seen_titles.add(title_key)
            collected.append(item)
            if len(collected) >= limit:
                break
    collected = _drop_irrelevant(filter_query or query, collected)
    if not collected:
        raise SearchError("联网搜索失败：" + "；".join(errors[:3]))
    label = "+".join(used) if used else "unknown"
    return label, collected, used


# ---------------- 网页正文抓取 ----------------
def _fetch_page(url: str) -> str:
    timeout = min(6, settings.web_search_timeout)
    try:
        html, content_type = _http_get(url, timeout=timeout, max_bytes=400_000)
    except SearchError as first:
        if "CERTIFICATE_VERIFY_FAILED" not in str(first):
            return ""
        try:  # 部分站点证书链不完整，正文抓取允许降级为不校验
            html, content_type = _http_get(
                url, timeout=timeout, max_bytes=400_000, insecure=True
            )
        except SearchError:
            return ""
    lowered = content_type.lower()
    if lowered and not any(
        item in lowered for item in ("text/html", "text/plain", "application/xhtml")
    ):
        return ""
    html = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
    html = re.sub(r"<style[\s\S]*?</style>", " ", html, flags=re.I)
    html = re.sub(r"<noscript[\s\S]*?</noscript>", " ", html, flags=re.I)
    html = re.sub(r"<!--[\s\S]*?-->", " ", html)
    html = re.sub(r"</?(?:p|div|br|li|h[1-6]|tr|article|section)[^>]*>", "\n", html, flags=re.I)
    text = _clean_text(html)
    return text[:MAX_PAGE_CHARS]


def _attach_contents(results: List[Dict[str, Any]], count: int = FETCH_TOP_N) -> None:
    targets = [
        item for item in results[:count] if not (item.get("content") or "").strip()
    ]
    if not targets:
        return
    pool = ThreadPoolExecutor(max_workers=min(4, len(targets)))
    try:
        futures = {pool.submit(_fetch_page, item["url"]): item for item in targets}
        done, _pending = wait(futures, timeout=min(7, settings.web_search_timeout))
        for future in done:
            try:
                futures[future]["content"] = future.result() or ""
            except Exception:
                futures[future]["content"] = ""
    finally:
        pool.shutdown(wait=False)


# ---------------- 查询改写 ----------------
QUESTION_HINTS = re.compile(
    r"[?？]|如何|怎么|怎样|为什么|为何|是什么|什么是|哪些|哪个|是谁|多少|请问|"
    r"介绍|解释|讲讲|对比|区别|最新|进展|有哪些|吗"
)


def _needs_rewrite(text: str) -> bool:
    """问句或较长查询才需要改写；短关键词直接搜索，省去一次模型调用。"""
    if QUESTION_HINTS.search(text):
        return True
    return len(text) > 18


REWRITE_SYSTEM = """你是搜索查询改写助手。请把用户的问题改写成适合搜索引擎的关键词查询。

规则：
1. 保留问题中的核心实体、时间、限定词，不改变原意，不回答问题。
2. 去掉口语化虚词与疑问句式，用空格分隔关键词，主查询不超过 20 字。
3. 最多再给出 2 条互补的补充查询（换同义词，或拆分并列的子问题）。
4. 只输出 JSON，不要输出其他内容：{"query": "主查询", "alternates": ["补充查询1", "补充查询2"]}"""

REWRITE_USER = """用户的问题：{question}

请输出改写后的 JSON。"""


def rewrite_query(
    question: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """用 LLM 把自然语言问题改写成搜索引擎友好的关键词查询，失败时回退原文。"""
    text = (question or "").strip()
    if not text:
        raise ValueError("搜索关键词不能为空")
    result: Dict[str, Any] = {
        "original": text,
        "query": text,
        "alternates": [],
        "rewritten": False,
    }
    if not _needs_rewrite(text):
        return result

    try:
        raw = llm.chat(
            [
                {"role": "system", "content": REWRITE_SYSTEM},
                {"role": "user", "content": REWRITE_USER.format(question=text)},
            ],
            provider=provider,
            model=model,
            temperature=0.1,
            json_mode=True,
        )
        data = llm.parse_json(raw)
    except Exception as exc:  # 模型不可用不应阻断搜索
        logger.warning("查询改写失败，使用原始查询: %s", exc)
        return result

    if not isinstance(data, dict):
        return result
    main = str(data.get("query") or "").strip()
    alternates: List[str] = []
    raw_alternates = data.get("alternates")
    if isinstance(raw_alternates, list):
        for item in raw_alternates:
            value = str(item or "").strip()
            if value and value != main and value != text and value not in alternates:
                alternates.append(value[:60])
    if not main:
        main = text
    return {
        "original": text,
        "query": main[:60],
        "alternates": alternates[:2],
        "rewritten": main != text,
    }


# ---------------- 对外接口 ----------------
def search(
    query: str,
    limit: Optional[int] = None,
    fetch_pages: Optional[bool] = None,
    rewrite: Optional[bool] = None,
) -> Dict[str, Any]:
    """搜索关键词，返回结构化结果（含网页正文节选）。

    rewrite 为 None 时遵循 WEB_SEARCH_REWRITE 配置；开启后先用 LLM 把问句
    改写成关键词查询再检索，payload 中返回 search_query / rewritten。
    """
    text = (query or "").strip()
    if not text:
        raise ValueError("搜索关键词不能为空")

    max_results = max(1, min(int(limit or settings.web_search_limit), 15))
    want_pages = settings.web_search_fetch_pages if fetch_pages is None else bool(fetch_pages)
    want_rewrite = settings.web_search_rewrite if rewrite is None else bool(rewrite)
    cache_key = f"{text}|{max_results}|{int(want_pages)}|{int(want_rewrite)}"

    now = time.time()
    cached = _CACHE.get(cache_key)
    if cached and now - cached[0] < CACHE_TTL:
        return cached[1]

    started = time.time()
    search_query = text
    rewritten = False
    if want_rewrite:
        rewrite_info = rewrite_query(text)
        search_query = rewrite_info["query"]
        rewritten = rewrite_info["rewritten"]

    provider, items, used = _collect(search_query, max_results, filter_query=text)

    results: List[Dict[str, Any]] = []
    for index, item in enumerate(items, start=1):
        results.append(
            {
                "index": index,
                "key": f"W{index}",
                "title": item["title"],
                "url": item["url"],
                "domain": _domain(item["url"]),
                "snippet": item.get("snippet") or "",
                "content": "",
            }
        )

    if want_pages:
        _attach_contents(results)

    payload = {
        "query": text,
        "search_query": search_query,
        "rewritten": rewritten,
        "provider": provider,
        "providers": used,
        "results": results,
        "elapsed_ms": int((time.time() - started) * 1000),
        "fetched": sum(1 for item in results if item.get("content")),
    }

    if len(_CACHE) >= MAX_CACHE_ENTRIES:
        oldest = min(_CACHE.items(), key=lambda pair: pair[1][0])[0]
        _CACHE.pop(oldest, None)
    _CACHE[cache_key] = (now, payload)
    return payload


def format_context(
    results: List[Dict[str, Any]], max_items: int = 6
) -> Tuple[str, List[Dict[str, Any]]]:
    """把搜索结果转成带 [W1] 编号的上下文与引用条目。"""
    blocks: List[str] = []
    refs: List[Dict[str, Any]] = []
    for item in results[:max_items]:
        key = item.get("key") or f"W{len(refs) + 1}"
        title = item.get("title") or "网页"
        domain = item.get("domain") or _domain(item.get("url") or "")
        snippet = (item.get("snippet") or "").strip()
        content = (item.get("content") or "").strip()
        lines = [f"[{key}] {title}（{domain}）"]
        if snippet:
            lines.append(f"摘要：{snippet}")
        if content:
            lines.append(f"正文节选：{content[:MAX_CONTEXT_CHARS]}")
        blocks.append("\n".join(lines))
        refs.append(
            {
                "key": key,
                "chunk_id": f"web-{key}",
                "source": "web",
                "doc_id": None,
                "doc_name": title,
                "location": domain,
                "url": item.get("url") or "",
                "preview": snippet[:120] or content[:120],
                "score": None,
            }
        )
    return "\n\n".join(blocks), refs


SUMMARY_SYSTEM = """你是「Trae AI 学习助手」的联网搜索助手，请基于给出的【联网搜索结果】回答用户的问题。

规则：
1. 只依据给出的搜索结果作答，不要编造结果里没有的信息。
2. 每个关键结论后标注来源编号，格式为 [W1]、[W2]，编号必须来自搜索结果。
3. 若搜索结果不足以回答，明确说明还缺少什么信息。
4. 使用中文，可用短标题与列表，保持简洁；不使用表格。
5. 数学公式使用纯文本或 LaTeX 行内写法。"""

SUMMARY_USER = """用户的问题：{question}

【联网搜索结果】
{context}

请基于以上搜索结果回答用户的问题，并标注 [W#] 来源编号。"""


def summarize(
    query: str,
    results: Optional[List[Dict[str, Any]]] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    rewrite: Optional[bool] = None,
) -> Dict[str, Any]:
    """让 AI 基于联网搜索结果总结回答。"""
    text = (query or "").strip()
    if not text:
        raise ValueError("搜索关键词不能为空")

    if results is None:
        payload = search(text, rewrite=rewrite)
        results = payload["results"]
    else:
        payload = {"provider": "custom", "results": results}

    if not results:
        raise ValueError("没有可用的搜索结果")

    context, refs = format_context(results)
    answer = llm.chat(
        [
            {"role": "system", "content": SUMMARY_SYSTEM},
            {
                "role": "user",
                "content": SUMMARY_USER.format(question=text, context=context),
            },
        ],
        provider=provider,
        model=model,
        temperature=0.25,
    ).strip()
    if not answer:
        raise llm.LLMError("模型没有返回内容")

    return {
        "query": text,
        "search_query": payload.get("search_query", text),
        "rewritten": bool(payload.get("rewritten")),
        "answer": answer,
        "sources": refs,
        "provider": payload.get("provider"),
    }


# ---------------- 深度搜索 ----------------
DEEP_GAP_SYSTEM = """你是深度搜索助手。根据用户的问题与已检索到的资料，找出仍缺失的关键信息，并生成下一轮检索查询。

规则：
1. 只关注回答用户问题还缺少的事实，例如具体时间、数字、名单、原因、影响或对比项。
2. 最多给出 2 条新的搜索查询，每条不超过 20 字，用空格分隔关键词；不要重复已使用的查询。
3. 若已有资料足以回答，queries 返回空数组。
4. 只输出 JSON，不要输出其他内容：{"missing": "一句话说明还缺什么，没有则为空字符串", "queries": ["查询1", "查询2"]}"""

DEEP_GAP_USER = """用户的问题：{question}
已使用的搜索查询：{used}
已有资料：
{context}

请判断信息缺口并输出 JSON。"""

MAX_DEEP_RESULTS = 15


def _merge_results(
    merged: List[Dict[str, Any]],
    seen_urls: set[str],
    seen_titles: set[str],
    items: List[Dict[str, Any]],
) -> int:
    added = 0
    for item in items:
        if len(merged) >= MAX_DEEP_RESULTS:
            break
        url_key = (item.get("url") or "").rstrip("/").lower()
        title_key = (item.get("title") or "").strip().lower()
        if not url_key or url_key in seen_urls or title_key in seen_titles:
            continue
        seen_urls.add(url_key)
        seen_titles.add(title_key)
        merged.append(dict(item))
        added += 1
    return added


def _plan_next_queries(
    question: str,
    used: List[str],
    results: List[Dict[str, Any]],
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Tuple[str, List[str]]:
    """让模型基于已有结果识别信息缺口，生成下一轮查询。"""
    context, _ = format_context(results, max_items=6)
    try:
        raw = llm.chat(
            [
                {"role": "system", "content": DEEP_GAP_SYSTEM},
                {
                    "role": "user",
                    "content": DEEP_GAP_USER.format(
                        question=question,
                        used="；".join(used) or question,
                        context=context[:7000],
                    ),
                },
            ],
            provider=provider,
            model=model,
            temperature=0.2,
            json_mode=True,
        )
        data = llm.parse_json(raw)
    except Exception as exc:
        logger.warning("深度搜索缺口分析失败: %s", exc)
        return "", []
    if not isinstance(data, dict):
        return "", []
    missing = str(data.get("missing") or "").strip()[:120]
    queries: List[str] = []
    raw_queries = data.get("queries")
    if isinstance(raw_queries, list):
        existing = {item.strip().lower() for item in used}
        for item in raw_queries:
            value = str(item or "").strip()
            if value and value.lower() not in existing and value not in queries:
                queries.append(value[:60])
    return missing, queries[:2]


def deep_search(
    query: str,
    limit: Optional[int] = None,
    rounds: int = 2,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    rewrite: Optional[bool] = None,
    fetch_pages: Optional[bool] = None,
) -> Dict[str, Any]:
    """深度搜索：查询改写 → 多轮检索与信息缺口补搜 → 合并去重 → AI 汇总。"""
    text = (query or "").strip()
    if not text:
        raise ValueError("搜索关键词不能为空")

    max_results = max(1, min(int(limit or settings.web_search_limit), 15))
    max_rounds = max(1, min(int(rounds or 2), 3))
    want_pages = settings.web_search_fetch_pages if fetch_pages is None else bool(fetch_pages)
    want_rewrite = settings.web_search_rewrite if rewrite is None else bool(rewrite)
    started = time.time()
    deadline = started + 75

    rewrite_info: Dict[str, Any] = {
        "original": text,
        "query": text,
        "alternates": [],
        "rewritten": False,
    }
    if want_rewrite:
        rewrite_info = rewrite_query(text, provider=provider, model=model)

    base_query = rewrite_info["query"]
    alternates: List[str] = list(rewrite_info.get("alternates") or [])
    pending: List[str] = [base_query]
    used_queries: List[str] = []
    merged: List[Dict[str, Any]] = []
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    round_logs: List[Dict[str, Any]] = []
    providers_used: List[str] = []
    missing = ""
    last_error = ""

    for round_index in range(1, max_rounds + 1):
        if not pending or time.time() > deadline:
            break
        queries = pending[:2]
        pending = []
        added = 0
        round_providers: List[str] = []
        succeeded = 0
        for item_query in queries:
            if item_query not in used_queries:
                used_queries.append(item_query)
            if time.time() > deadline:
                break
            try:
                payload = search(
                    item_query,
                    limit=max_results,
                    fetch_pages=want_pages,
                    rewrite=False,
                )
            except SearchError as exc:
                last_error = str(exc)
                continue
            except ValueError:
                continue
            succeeded += 1
            provider_label = payload.get("provider") or ""
            if provider_label:
                round_providers.append(provider_label)
                for name in provider_label.split("+"):
                    if name and name not in providers_used:
                        providers_used.append(name)
            added += _merge_results(
                merged, seen_urls, seen_titles, payload.get("results") or []
            )
        round_logs.append(
            {
                "round": round_index,
                "queries": queries,
                "missing": missing if round_index > 1 else "",
                "providers": round_providers,
                "added": added,
                "total": len(merged),
            }
        )
        if not succeeded and not merged:
            break
        if round_index >= max_rounds:
            break
        next_missing, next_queries = _plan_next_queries(
            text, used_queries, merged, provider=provider, model=model
        )
        missing = next_missing
        if not next_queries:
            used_lower = {item.lower() for item in used_queries}
            next_queries = [alt for alt in alternates if alt.lower() not in used_lower][:2]
            if next_queries:
                missing = missing or "使用改写补充查询扩展检索"
        if not next_queries:
            break
        pending = next_queries

    if not merged:
        raise SearchError(last_error or "深度搜索未获取到结果")

    results: List[Dict[str, Any]] = []
    for index, item in enumerate(merged, start=1):
        results.append(
            {
                "index": index,
                "key": f"W{index}",
                "title": item.get("title") or "",
                "url": item.get("url") or "",
                "domain": item.get("domain") or _domain(item.get("url") or ""),
                "snippet": item.get("snippet") or "",
                "content": item.get("content") or "",
            }
        )

    if want_pages:
        _attach_contents(results, count=min(6, len(results)))

    context, refs = format_context(results, max_items=8)
    answer = ""
    summary_error = ""
    try:
        answer = llm.chat(
            [
                {"role": "system", "content": SUMMARY_SYSTEM},
                {
                    "role": "user",
                    "content": SUMMARY_USER.format(question=text, context=context),
                },
            ],
            provider=provider,
            model=model,
            temperature=0.25,
        ).strip()
        if not answer:
            summary_error = "模型没有返回内容"
    except Exception as exc:
        summary_error = str(exc)
        logger.warning("深度搜索汇总失败: %s", exc)

    return {
        "query": text,
        "search_query": base_query,
        "rewritten": bool(rewrite_info.get("rewritten")),
        "provider": "+".join(providers_used) if providers_used else "unknown",
        "providers": providers_used,
        "rounds": round_logs,
        "results": results,
        "fetched": sum(1 for item in results if item.get("content")),
        "elapsed_ms": int((time.time() - started) * 1000),
        "answer": answer,
        "summary_error": summary_error,
        "sources": refs,
    }
