import { useState } from 'react';
import { api } from '../api.js';
import Markdown from '../components/Markdown.jsx';
import SourceList from '../components/SourceList.jsx';

const EXAMPLES = [
  '2026年诺贝尔物理学奖 获奖者',
  'Python 3.14 新特性',
  '大模型 RAG 最新进展',
];

export default function WebSearchPage({ active }) {
  const [query, setQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [deepSearching, setDeepSearching] = useState(false);
  const [data, setData] = useState(null);
  const [deepInfo, setDeepInfo] = useState(null);
  const [summarizing, setSummarizing] = useState(false);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState('');
  const busy = searching || deepSearching;

  async function runSearch(text) {
    const keyword = (text ?? query).trim();
    if (!keyword || busy) return;
    setSearching(true);
    setError('');
    setSummary(null);
    setDeepInfo(null);
    try {
      const payload = await api.webSearch(keyword, 8);
      setData(payload);
    } catch (err) {
      setError(err.message);
      setData(null);
    } finally {
      setSearching(false);
    }
  }

  async function runDeep(text) {
    const keyword = (text ?? query).trim();
    if (!keyword || busy) return;
    setDeepSearching(true);
    setError('');
    setSummary(null);
    setDeepInfo(null);
    try {
      const payload = await api.webDeep({ query: keyword, limit: 8, rounds: 2 });
      setData(payload);
      setDeepInfo(payload.rounds || []);
      if (payload.answer) {
        setSummary({ answer: payload.answer, sources: payload.sources || [] });
      }
      if (payload.summary_error) {
        setError(`AI 汇总失败：${payload.summary_error}`);
      }
    } catch (err) {
      setError(err.message);
      setData(null);
    } finally {
      setDeepSearching(false);
    }
  }

  async function runSummary() {
    if (!data || summarizing) return;
    setSummarizing(true);
    setError('');
    try {
      setSummary(await api.webSummary({ query: data.query }));
    } catch (err) {
      setError(err.message);
    } finally {
      setSummarizing(false);
    }
  }

  const results = data?.results || [];

  return (
    <div className="web-page">
      <div className="page-heading">
        <div>
          <h1>联网搜索</h1>
          <p>直接搜索实时网页资料（Bing / 360，免 Key），抓取正文后还可以让 AI 基于结果总结回答；「深度搜索」会自动改写问题并多轮补搜。</p>
        </div>
        <span className="web-live">
          <span className="web-dot" />
          实时联网
        </span>
      </div>

      {error && (
        <div className="banner error">
          <span>{error}</span>
          <button className="link-btn" onClick={() => setError('')}>
            关闭
          </button>
        </div>
      )}

      <form
        className="web-searchbar"
        onSubmit={(event) => {
          event.preventDefault();
          runSearch();
        }}
      >
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="输入关键词或问题，例如：2026年诺贝尔物理学奖 获奖者"
          aria-label="搜索关键词"
        />
        <button className="primary-btn" type="submit" disabled={!query.trim() || busy}>
          {searching ? '搜索中…' : '搜索'}
        </button>
        <button
          className="ghost-btn deep-btn"
          type="button"
          onClick={() => runDeep()}
          disabled={!query.trim() || busy}
        >
          {deepSearching ? '深度搜索中…' : '深度搜索'}
        </button>
      </form>

      {!data && !busy && (
        <div className="web-empty">
          <div className="empty-mark">◎</div>
          <h2>从网络上获取实时资料</h2>
          <p>搜索会返回网页标题、摘要与正文节选；「深度搜索」会改写问题、多轮补搜并自动汇总；点「让 AI 总结」可得到带 [W#] 引用的回答。</p>
          <div className="suggestion-grid">
            {EXAMPLES.map((text) => (
              <button
                key={text}
                className="suggestion"
                onClick={() => {
                  setQuery(text);
                  runSearch(text);
                }}
              >
                {text}
              </button>
            ))}
          </div>
        </div>
      )}

      {busy && (
        <div className="web-loading">
          <div className="typing">
            <span />
            <span />
            <span />
          </div>
          <span>
            {deepSearching
              ? '正在深度搜索：改写问题 → 多轮检索 → 合并去重 → AI 汇总…'
              : '正在搜索并抓取网页正文…'}
          </span>
        </div>
      )}

      {data && !busy && (
        <>
          <div className="web-toolbar">
            <span>
              共 <strong>{results.length}</strong> 条结果 · 来源 {data.provider || '—'} · 抓取正文{' '}
              {data.fetched || 0} 条 · {data.elapsed_ms} ms
            </span>
            <button
              className="primary-btn small"
              onClick={runSummary}
              disabled={results.length === 0 || summarizing}
            >
              {summarizing ? 'AI 总结中…' : '让 AI 总结'}
            </button>
          </div>

          {data.rewritten && data.search_query && (
            <div className="web-rewrite">
              <span className="web-rewrite-tag">查询改写</span>
              <span className="web-rewrite-text">{data.search_query}</span>
              <span className="muted small-text">原问题：{data.query}</span>
            </div>
          )}

          {deepInfo && deepInfo.length > 0 && (
            <div className="web-deep">
              <div className="web-deep-head">
                <span className="web-rewrite-tag">深度搜索</span>
                <span className="muted small-text">
                  共 {deepInfo.length} 轮检索 · 合并去重后 {results.length} 条
                </span>
              </div>
              {deepInfo.map((item) => (
                <div className="web-deep-round" key={item.round}>
                  <span className="web-deep-no">第 {item.round} 轮</span>
                  <span className="web-deep-queries">{(item.queries || []).join(' / ')}</span>
                  {item.missing && (
                    <span className="muted small-text">补搜原因：{item.missing}</span>
                  )}
                  <span className="muted small-text">新增 {item.added} 条</span>
                </div>
              ))}
            </div>
          )}

          {summary && (
            <section className="web-answer">
              <header>
                <span className="mode-tag">{deepInfo ? '深度汇总' : 'AI 总结'}</span>
                <span className="muted small-text">基于下方 {summary.sources?.length || 0} 条网页</span>
              </header>
              <Markdown text={summary.answer} />
              <SourceList sources={summary.sources} />
            </section>
          )}

          <div className="web-results">
            {results.map((item) => (
              <article className="web-result" key={item.key}>
                <div className="web-result-head">
                  <span className="cite-chip web">{item.key}</span>
                  <a href={item.url} target="_blank" rel="noreferrer" title={item.title}>
                    {item.title}
                  </a>
                </div>
                <p className="web-result-meta">
                  {item.domain}
                  <span>·</span>
                  <a href={item.url} target="_blank" rel="noreferrer">
                    打开原文 ↗
                  </a>
                </p>
                {item.snippet && <p className="web-result-snippet">{item.snippet}</p>}
                {item.content && (
                  <details className="web-result-content">
                    <summary>正文节选</summary>
                    <p>{item.content}</p>
                  </details>
                )}
              </article>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
