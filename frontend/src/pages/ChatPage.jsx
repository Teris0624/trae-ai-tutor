import { useCallback, useEffect, useRef, useState } from 'react';
import { api, streamChat } from '../api.js';
import Markdown from '../components/Markdown.jsx';
import SourceList from '../components/SourceList.jsx';
import VerifyBadge from '../components/VerifyBadge.jsx';
import SummaryModal from '../components/SummaryModal.jsx';

const MODES = [
  { id: 'explain', label: '讲解', hint: '结论 + 步骤 + 例子' },
  { id: 'socratic', label: '启发', hint: '用问题引导思考，不直接给答案' },
  { id: 'selftest', label: '自测', hint: '先出题，作答后逐题批改' },
];

const SUGGESTIONS = [
  '用三句话解释这份资料的核心概念',
  '帮我梳理最重要的三个知识点，并标注引用',
  '出 3 道自测题检验我是否理解了',
];

function modeLabel(modeId) {
  return MODES.find((item) => item.id === modeId)?.label || '讲解';
}

function formatTime(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

function fromStoredMessage(message) {
  const citations = message.citations || [];
  const webCount = citations.filter((item) => item && item.source === 'web').length;
  return {
    id: message.id,
    role: message.role,
    content: message.content,
    sources: citations,
    verification: null,
    mode: message.mode,
    web: webCount ? { count: webCount } : null,
  };
}

function Typing() {
  return (
    <div className="typing" aria-label="正在生成">
      <span />
      <span />
      <span />
    </div>
  );
}

export default function ChatPage({ active }) {
  const [docs, setDocs] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [sessionId, setSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [mode, setMode] = useState('explain');
  const [selectedDocs, setSelectedDocs] = useState([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState('');
  const [showSessions, setShowSessions] = useState(false);
  const [summary, setSummary] = useState(null);
  const [summarizing, setSummarizing] = useState(false);
  const [webSearch, setWebSearch] = useState(false);
  const [webAvailable, setWebAvailable] = useState(true);
  const abortRef = useRef(null);
  const scrollRef = useRef(null);
  const textareaRef = useRef(null);

  const loadDocs = useCallback(async () => {
    try {
      const data = await api.listDocuments();
      setDocs(data.filter((doc) => doc.status === 'ready'));
    } catch {
      // 知识库加载失败不阻塞答疑
    }
  }, []);

  const loadSessions = useCallback(async () => {
    try {
      setSessions(await api.listSessions());
    } catch {
      // 会话列表失败不阻塞当前对话
    }
  }, []);

  useEffect(() => {
    if (!active) return;
    loadDocs();
    loadSessions();
    api
      .health()
      .then((data) => setWebAvailable(data?.web_search !== false))
      .catch(() => {
        // 健康检查失败时保留默认可用状态
      });
  }, [active, loadDocs, loadSessions]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element) {
      element.scrollTop = element.scrollHeight;
    }
  }, [messages]);

  function newChat() {
    if (streaming) return;
    setSessionId(null);
    setMessages([]);
    setError('');
    setShowSessions(false);
  }

  async function openSession(session) {
    if (streaming) return;
    try {
      const stored = await api.listMessages(session.id);
      setSessionId(session.id);
      setMode(session.mode || 'explain');
      setMessages(stored.filter((item) => item.role !== 'system').map(fromStoredMessage));
      setError('');
      setShowSessions(false);
    } catch (err) {
      setError(err.message);
    }
  }

  async function removeSession(event, session) {
    event.stopPropagation();
    if (streaming) {
      setError('请先停止当前回答，再删除会话');
      return;
    }
    if (!window.confirm('删除该会话及其消息？')) return;
    try {
      await api.deleteSession(session.id);
      if (sessionId === session.id) newChat();
      await loadSessions();
    } catch (err) {
      setError(err.message);
    }
  }

  async function openSummary() {
    if (!sessionId || streaming || summarizing) return;
    setSummarizing(true);
    setError('');
    try {
      setSummary(await api.summarizeSession(sessionId));
    } catch (err) {
      setError(err.message);
    } finally {
      setSummarizing(false);
    }
  }

  function toggleDoc(docId) {    setSelectedDocs((prev) =>
      prev.includes(docId) ? prev.filter((item) => item !== docId) : [...prev, docId]
    );
  }

  function handleInput(event) {
    setInput(event.target.value);
    const element = event.target;
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, 160)}px`;
  }

  async function send() {
    const question = input.trim();
    if (!question || streaming) return;

    setInput('');
    setError('');
    if (textareaRef.current) textareaRef.current.style.height = 'auto';

    const stamp = Date.now();
    const assistantId = `local-a-${stamp}`;
    setMessages((prev) => [
      ...prev,
      {
        id: `local-u-${stamp}`,
        role: 'user',
        content: question,
        sources: [],
      },
      {
        id: assistantId,
        role: 'assistant',
        content: '',
        sources: [],
        verification: null,
        web: webSearch ? { pending: true } : null,
        mode,
        streaming: true,
      },
    ]);

    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;
    const patch = (updater) =>
      setMessages((prev) =>
        prev.map((message) => {
          if (message.id !== assistantId) return message;
          return typeof updater === 'function'
            ? updater(message)
            : { ...message, ...updater };
        })
      );

    try {
      await streamChat(
        {
          question,
          mode,
          session_id: sessionId || undefined,
          doc_ids: selectedDocs.length > 0 ? selectedDocs : undefined,
          web_search: webSearch,
        },
        {
          signal: controller.signal,
          onEvent(event) {
            switch (event.type) {
              case 'meta':
                setSessionId(event.session_id);
                break;
              case 'sources':
                patch({ sources: event.items || [] });
                break;
              case 'web':
                patch({ web: event.data || null });
                break;
              case 'token':
                patch((message) => ({
                  ...message,
                  content: message.content + event.content,
                }));
                break;
              case 'verify':
                patch({ verification: event.data });
                break;
              case 'error':
                setError(event.message);
                patch({ error: event.message });
                break;
              case 'done':
                patch({ streaming: false });
                break;
              default:
                break;
            }
          },
        }
      );
    } catch (err) {
      if (err.name === 'AbortError') {
        patch((message) => ({
          ...message,
          streaming: false,
          stopped: true,
          content: message.content || '已停止生成。',
        }));
      } else {
        setError(err.message);
        patch({ streaming: false, error: err.message });
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
      patch({ streaming: false });
      loadSessions();
    }
  }

  function stop() {
    abortRef.current?.abort();
  }

  function onKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  }

  const activeMode = MODES.find((item) => item.id === mode) || MODES[0];

  return (
    <div className="chat-page">
      <aside className={`sessions ${showSessions ? 'open' : ''}`}>
        <div className="sessions-head">
          <h2>历史会话</h2>
          <button
            className="icon-btn sessions-close"
            onClick={() => setShowSessions(false)}
            aria-label="关闭会话列表"
          >
            ×
          </button>
        </div>
        <button className="primary-btn new-chat" onClick={newChat} disabled={streaming}>
          + 新对话
        </button>
        <div className="session-list">
          {sessions.length === 0 ? (
            <p className="muted small-text">暂无会话，提一个问题开始吧。</p>
          ) : (
            sessions.map((session) => (
              <div
                key={session.id}
                className={`session-item ${sessionId === session.id ? 'active' : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => openSession(session)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') openSession(session);
                }}
              >
                <span className="session-title">{session.title || '未命名会话'}</span>
                <span className="session-meta">
                  {modeLabel(session.mode)} · {formatTime(session.created_at)}
                </span>
                <button
                  className="session-delete"
                  title="删除会话"
                  onClick={(event) => removeSession(event, session)}
                >
                  ×
                </button>
              </div>
            ))
          )}
        </div>
        <div className="sessions-foot">本地存储 · SQLite</div>
      </aside>

      <section className="chat-main">
        <header className="chat-header">
          <button
            className="icon-btn sessions-toggle"
            onClick={() => setShowSessions((value) => !value)}
            aria-label="打开会话列表"
          >
            ☰
          </button>
          <div className="chat-title">
            <h1>智能答疑</h1>
            <p>
              {sessionId ? '继续当前会话' : '新会话'} · {activeMode.label}模式
            </p>
          </div>
          <button className="ghost-btn" onClick={newChat} disabled={streaming}>
            + 新对话
          </button>
          <button
            className="ghost-btn summary-trigger"
            onClick={openSummary}
            disabled={!sessionId || streaming || summarizing}
            title={sessionId ? '把当前对话总结成知识点' : '当前还没有可总结的对话'}
          >
            {summarizing ? '总结中…' : '总结知识点'}
          </button>
        </header>

        {error && (
          <div className="banner error chat-banner">
            <span>{error}</span>
            <button className="link-btn" onClick={() => setError('')}>
              关闭
            </button>
          </div>
        )}

        <div className="messages" ref={scrollRef}>
          {messages.length === 0 ? (
            <div className="chat-empty">
              <div className="empty-mark">✦</div>
              <h2>开始一次基于资料的学习对话</h2>
              <p>回答会流式生成，并标注 [S1] 引用到知识库中的具体分块。</p>
              <div className="suggestion-grid">
                {SUGGESTIONS.map((text) => (
                  <button
                    key={text}
                    className="suggestion"
                    onClick={() => {
                      setInput(text);
                      textareaRef.current?.focus();
                    }}
                  >
                    {text}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="message-list">
              {messages.map((message) =>
                message.role === 'user' ? (
                  <div className="message user" key={message.id}>
                    <div className="avatar user-avatar">我</div>
                    <div className="bubble user-bubble">{message.content}</div>
                  </div>
                ) : (
                  <div className="message assistant" key={message.id}>
                    <div className="avatar ai-avatar">AI</div>
                    <div className="message-body">
                      <div className="message-meta">
                        <span>答疑 Agent</span>
                        <span className="mode-tag">{modeLabel(message.mode || mode)}</span>
                        {message.web?.count > 0 && (
                          <span className="web-tag">联网 {message.web.count} 条</span>
                        )}
                      </div>
                      <div className="bubble assistant-bubble">
                        {message.content ? (
                          <Markdown text={message.content} />
                        ) : message.streaming ? (
                          <Typing />
                        ) : (
                          <p className="muted">没有返回内容。</p>
                        )}
                        {message.error && <p className="form-error">{message.error}</p>}
                        {message.web?.error && (
                          <p className="muted small-text">
                            联网搜索未生效：{message.web.error}
                          </p>
                        )}
                        {message.stopped && <p className="muted small-text">已手动停止</p>}
                        <SourceList sources={message.sources} />
                        <VerifyBadge verification={message.verification} />
                      </div>
                    </div>
                  </div>
                )
              )}
            </div>
          )}
        </div>

        <div className="composer">
          <div className="composer-inner">
            <div className="composer-tools">
              <div className="mode-switch">
                {MODES.map((item) => (
                  <button
                    key={item.id}
                    className={mode === item.id ? 'mode active' : 'mode'}
                    onClick={() => setMode(item.id)}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
              <span className="mode-hint">{activeMode.hint}</span>
              <button
                type="button"
                className={webSearch ? 'web-toggle active' : 'web-toggle'}
                onClick={() => setWebSearch((value) => !value)}
                disabled={!webAvailable}
                title={
                  !webAvailable
                    ? '联网搜索已在配置中关闭'
                    : webSearch
                      ? '已开启：回答前先联网搜索实时资料'
                      : '开启后先联网搜索，再结合资料回答'
                }
              >
                <span className="web-dot" />
                {webSearch ? '联网搜索：开' : '联网搜索：关'}
              </button>
            </div>

            <div className="doc-filter">
              <span className="doc-filter-label">资料</span>
              <button
                className={`doc-chip ${selectedDocs.length === 0 ? 'active' : ''}`}
                onClick={() => setSelectedDocs([])}
              >
                全部资料
              </button>
              {docs.map((doc) => (
                <button
                  key={doc.id}
                  className={`doc-chip ${selectedDocs.includes(doc.id) ? 'active' : ''}`}
                  title={doc.filename}
                  onClick={() => toggleDoc(doc.id)}
                >
                  {doc.filename}
                </button>
              ))}
              {docs.length === 0 && (
                <span className="muted small-text">知识库暂无已解析资料</span>
              )}
              <button className="icon-btn" title="刷新资料" onClick={loadDocs}>
                ↻
              </button>
            </div>

            <div className="composer-box">
              <textarea
                ref={textareaRef}
                rows={1}
                value={input}
                placeholder="输入你的问题，Enter 发送，Shift+Enter 换行"
                onChange={handleInput}
                onKeyDown={onKeyDown}
              />
              {streaming ? (
                <button className="send stop" onClick={stop}>
                  ■ 停止
                </button>
              ) : (
                <button className="send" onClick={send} disabled={!input.trim()}>
                  发送 ↑
                </button>
              )}
            </div>
          </div>
        </div>

        {summary && (
          <SummaryModal
            data={summary}
            onClose={() => setSummary(null)}
            onSaved={() => loadDocs()}
          />
        )}
      </section>
    </div>
  );
}
