import { useCallback, useEffect, useRef, useState } from 'react';
import { api, streamNodeAsk } from '../api.js';
import Markdown from '../components/Markdown.jsx';
import SourceList from '../components/SourceList.jsx';
import VerifyBadge from '../components/VerifyBadge.jsx';

const DEPTHS = [
  { value: 2, label: '2 层' },
  { value: 3, label: '3 层' },
];

function formatDate(value) {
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

function countNodes(nodes) {
  return (nodes || []).reduce(
    (sum, node) => sum + 1 + countNodes(node.children),
    0
  );
}

function markExplored(nodes, nodeId) {
  return (nodes || []).map((node) => {
    if (node.id === nodeId) {
      return { ...node, status: 'explored' };
    }
    if (node.children?.length) {
      return { ...node, children: markExplored(node.children, nodeId) };
    }
    return node;
  });
}

function TreeNode({ node, selectedId, answers, onSelect }) {
  const explored = node.status === 'explored' || Boolean(answers[node.id]?.content);
  return (
    <div className="tree-node-wrap">
      <button
        className={`tree-node ${selectedId === node.id ? 'active' : ''}`}
        onClick={() => onSelect(node)}
      >
        <span className={`tree-dot ${explored ? 'explored' : ''}`} />
        <span className="tree-node-main">
          <strong>{node.title}</strong>
          <span>{node.question}</span>
        </span>
        <span className="tree-depth">L{node.depth}</span>
      </button>
      {node.children?.length > 0 && (
        <div className="tree-children">
          {node.children.map((child) => (
            <TreeNode
              key={child.id}
              node={child}
              selectedId={selectedId}
              answers={answers}
              onSelect={onSelect}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export default function TreePage({ active }) {
  const [topic, setTopic] = useState('');
  const [depth, setDepth] = useState(2);
  const [generating, setGenerating] = useState(false);
  const [history, setHistory] = useState([]);
  const [tree, setTree] = useState(null);
  const [selected, setSelected] = useState(null);
  const [answers, setAnswers] = useState({});
  const [error, setError] = useState('');
  const abortRef = useRef(null);
  const answerScrollRef = useRef(null);

  const loadHistory = useCallback(async () => {
    try {
      setHistory(await api.listTrees());
    } catch {
      // 历史记录加载失败不阻塞生成
    }
  }, []);

  useEffect(() => {
    if (active) loadHistory();
  }, [active, loadHistory]);

  const currentAnswer = selected ? answers[selected.id] : null;

  useEffect(() => {
    const element = answerScrollRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [currentAnswer?.content]);

  function patchAnswer(nodeId, updater) {
    setAnswers((prev) => {
      const current = prev[nodeId] || {
        content: '',
        sources: [],
        verification: null,
      };
      const next =
        typeof updater === 'function' ? updater(current) : { ...current, ...updater };
      return { ...prev, [nodeId]: next };
    });
  }

  async function generate() {
    const value = topic.trim();
    if (!value) {
      setError('请先输入一个学习兴趣或主题');
      return;
    }
    setGenerating(true);
    setError('');
    abortRef.current?.abort();
    try {
      const data = await api.createTree({ topic: value, depth });
      setTree(data);
      setSelected(data.nodes?.[0] || null);
      setAnswers({});
      await loadHistory();
    } catch (err) {
      setError(err.message);
    } finally {
      setGenerating(false);
    }
  }

  async function openTree(treeId) {
    setError('');
    try {
      const data = await api.getTree(treeId);
      setTree(data);
      setSelected(data.nodes?.[0] || null);
    } catch (err) {
      setError(err.message);
    }
  }

  function selectNode(node) {
    if (selected && answers[selected.id]?.streaming) {
      abortRef.current?.abort();
    }
    setSelected(node);
  }

  async function ask(node) {
    if (!node || answers[node.id]?.streaming) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    patchAnswer(node.id, {
      content: '',
      sources: [],
      verification: null,
      error: '',
      stopped: false,
      streaming: true,
    });

    try {
      await streamNodeAsk(
        node.id,
        { mode: 'explain' },
        {
          signal: controller.signal,
          onEvent(event) {
            switch (event.type) {
              case 'sources':
                patchAnswer(node.id, { sources: event.items || [] });
                break;
              case 'token':
                patchAnswer(node.id, (current) => ({
                  ...current,
                  content: current.content + event.content,
                }));
                break;
              case 'verify':
                patchAnswer(node.id, { verification: event.data });
                break;
              case 'error':
                patchAnswer(node.id, { error: event.message });
                break;
              default:
                break;
            }
          },
        }
      );
    } catch (err) {
      if (err.name === 'AbortError') {
        patchAnswer(node.id, (current) => ({
          ...current,
          stopped: true,
          content: current.content || '已停止生成。',
        }));
      } else {
        patchAnswer(node.id, { error: err.message });
      }
    } finally {
      patchAnswer(node.id, { streaming: false });
      abortRef.current = null;
      setTree((prev) =>
        prev ? { ...prev, nodes: markExplored(prev.nodes, node.id) } : prev
      );
      setSelected((prev) =>
        prev && prev.id === node.id ? { ...prev, status: 'explored' } : prev
      );
    }
  }

  function closeTree() {
    abortRef.current?.abort();
    setTree(null);
    setSelected(null);
  }

  return (
    <div className="tree-page">
      <div className="page-heading">
        <div>
          <h1>问题树</h1>
          <p>把学习兴趣拆成可探索的问题节点，点击节点直接向答疑 Agent 提问。</p>
        </div>
        {tree && (
          <div className="heading-stats">
            <span>{countNodes(tree.nodes)} 个节点</span>
            <span>深度 {tree.depth}</span>
          </div>
        )}
      </div>

      {error && (
        <div className="banner error">
          <span>{error}</span>
          <button className="link-btn" onClick={() => setError('')}>
            关闭
          </button>
        </div>
      )}

      <section className="panel tree-generator">
        <div className="tree-generator-row">
          <input
            className="text-input tree-topic-input"
            value={topic}
            placeholder="输入学习兴趣，例如：机器学习入门、量子力学、唐诗鉴赏"
            onChange={(event) => setTopic(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') generate();
            }}
          />
          <div className="count-switch">
            {DEPTHS.map((item) => (
              <button
                key={item.value}
                className={depth === item.value ? 'count active' : 'count'}
                onClick={() => setDepth(item.value)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <button className="primary-btn" onClick={generate} disabled={generating}>
            {generating ? '正在拆解…' : '生成问题树'}
          </button>
        </div>
        <p className="tree-generator-hint">
          一次生成 6~12 个节点；节点问题可直接用于答疑，探索结果会保存。
        </p>
      </section>

      {tree ? (
        <div className="tree-workspace">
          <section className="panel tree-canvas">
            <header className="panel-head">
              <div className="tree-canvas-title">
                <h2>{tree.topic}</h2>
                <span className="muted small-text">{formatDate(tree.created_at)}</span>
              </div>
              <button className="ghost-btn small" onClick={closeTree}>
                收起
              </button>
            </header>
            <div className="tree-body">
              {(tree.nodes || []).map((node) => (
                <TreeNode
                  key={node.id}
                  node={node}
                  selectedId={selected?.id}
                  answers={answers}
                  onSelect={selectNode}
                />
              ))}
            </div>
          </section>

          <aside className="panel tree-answer">
            {!selected ? (
              <div className="panel-empty">
                <p>点击左侧节点，查看问题并发起答疑。</p>
              </div>
            ) : (
              <>
                <header className="tree-answer-head">
                  <div>
                    <span className="eyebrow">节点答疑</span>
                    <h3>{selected.title}</h3>
                  </div>
                  <button
                    className="icon-btn"
                    onClick={() => setSelected(null)}
                    aria-label="关闭节点"
                  >
                    ×
                  </button>
                </header>
                <div className="tree-answer-body" ref={answerScrollRef}>
                  <blockquote className="tree-question">{selected.question}</blockquote>

                  {!currentAnswer ||
                  (!currentAnswer.content &&
                    !currentAnswer.streaming &&
                    !currentAnswer.error) ? (
                    <div className="tree-ask-cta">
                      <p>让答疑 Agent 基于知识库解释这个问题，并标注引用来源。</p>
                      <button className="primary-btn" onClick={() => ask(selected)}>
                        开始答疑
                      </button>
                    </div>
                  ) : (
                    <div className="tree-answer-content">
                      {currentAnswer.content ? (
                        <Markdown text={currentAnswer.content} />
                      ) : currentAnswer.streaming ? (
                        <div className="tree-loading">
                          <span className="spinner" />
                          正在生成…
                        </div>
                      ) : null}
                      {currentAnswer.error && (
                        <p className="form-error">{currentAnswer.error}</p>
                      )}
                      {currentAnswer.stopped && (
                        <p className="muted small-text">已停止生成</p>
                      )}
                      <SourceList sources={currentAnswer.sources} />
                      <VerifyBadge verification={currentAnswer.verification} />
                    </div>
                  )}
                </div>
                <footer className="tree-answer-foot">
                  {currentAnswer?.streaming ? (
                    <button className="send stop" onClick={() => abortRef.current?.abort()}>
                      ■ 停止
                    </button>
                  ) : (
                    <button className="ghost-btn" onClick={() => ask(selected)}>
                      {currentAnswer?.content ? '重新提问' : '开始答疑'}
                    </button>
                  )}
                  <span className="muted small-text">基于全部已解析资料</span>
                </footer>
              </>
            )}
          </aside>
        </div>
      ) : (
        <section className="panel tree-history">
          <header className="panel-head">
            <h2>最近的问题树</h2>
            <button className="ghost-btn small" onClick={loadHistory}>
              刷新
            </button>
          </header>
          {history.length === 0 ? (
            <div className="panel-empty">
              <p>还没有问题树。</p>
              <p className="muted">输入一个兴趣主题，生成你的第一棵探索树。</p>
            </div>
          ) : (
            <div className="tree-history-list">
              {history.map((item) => (
                <div className="tree-history-row" key={item.id}>
                  <div className="tree-history-main">
                    <strong>{item.topic}</strong>
                    <span>
                      {item.node_count} 个节点 · {formatDate(item.created_at)}
                    </span>
                  </div>
                  <button className="ghost-btn small" onClick={() => openTree(item.id)}>
                    打开
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
