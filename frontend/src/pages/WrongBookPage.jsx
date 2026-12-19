import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import QuizCard from '../components/QuizCard.jsx';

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

function normalize(item) {
  return {
    ...item,
    id: item.id || item.question_id,
    tags: item.tags || [],
    options: item.options || [],
  };
}

export default function WrongBookPage({ active, onNavigate }) {
  const [tab, setTab] = useState('due');
  const [due, setDue] = useState([]);
  const [wrong, setWrong] = useState([]);
  const [loading, setLoading] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState('');
  const [expanded, setExpanded] = useState(null);
  const autoTabRef = useRef(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [dueData, wrongData] = await Promise.all([
        api.reviewDue(20),
        api.wrongbook(50),
      ]);
      setDue(dueData.map(normalize));
      setWrong(wrongData.map(normalize));
      setDirty(false);
      if (!autoTabRef.current) {
        autoTabRef.current = true;
        if (dueData.length === 0 && wrongData.length > 0) {
          setTab('wrong');
        }
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (active) load();
  }, [active, load]);

  return (
    <div className="wrongbook-page">
      <div className="page-heading">
        <div>
          <h1>错题本</h1>
          <p>按 SM-2 间隔重复安排复习；答错的题会自动进入队列。</p>
        </div>
        <div className="heading-stats">
          <span>到期 {due.length} 题</span>
          <span>错题 {wrong.length} 题</span>
        </div>
      </div>

      {error && (
        <div className="banner error">
          <span>{error}</span>
          <button className="link-btn" onClick={() => setError('')}>
            关闭
          </button>
        </div>
      )}

      {dirty && (
        <div className="banner success">
          <span>复习计划已更新，列表需要刷新后才会移除到期题目。</span>
          <button className="link-btn" onClick={load}>
            刷新列表
          </button>
        </div>
      )}

      <div className="review-tabs">
        <button
          className={tab === 'due' ? 'review-tab active' : 'review-tab'}
          onClick={() => setTab('due')}
        >
          到期复习
          <span className="count-pill">{due.length}</span>
        </button>
        <button
          className={tab === 'wrong' ? 'review-tab active' : 'review-tab'}
          onClick={() => setTab('wrong')}
        >
          全部错题
          <span className="count-pill">{wrong.length}</span>
        </button>
        <button className="ghost-btn small refresh-btn" onClick={load} disabled={loading}>
          {loading ? '刷新中…' : '刷新'}
        </button>
      </div>

      {tab === 'due' ? (
        due.length === 0 ? (
          <section className="panel panel-empty review-empty">
            <p>今天没有到期复习题。</p>
            <p className="muted">
              答错的题目会在 1 天后进入到期队列；连续答对后间隔按 1 天、6 天、再按 ease 递增。
            </p>
            <button className="ghost-btn" onClick={() => onNavigate?.('practice')}>
              去练习
            </button>
          </section>
        ) : (
          <div className="review-list">
            {due.map((item) => (
              <div className="review-item" key={item.id}>
                <div className="review-strip">
                  <span>到期复习</span>
                  <span>已错 {item.lapses} 次</span>
                  <span>间隔 {item.interval} 天</span>
                  <span>到期 {formatDate(item.due_at)}</span>
                </div>
                <QuizCard question={item} onResult={() => setDirty(true)} />
              </div>
            ))}
          </div>
        )
      ) : wrong.length === 0 ? (
        <section className="panel panel-empty review-empty">
          <p>还没有错题。</p>
          <p className="muted">练习中答错的题目会自动进入错题本，并按 SM-2 安排复习。</p>
          <button className="ghost-btn" onClick={() => onNavigate?.('practice')}>
            去练习
          </button>
        </section>
      ) : (
        <div className="panel wrong-list">
          {wrong.map((item) => (
            <div className="wrong-row" key={item.id}>
              <div
                className="wrong-main"
                role="button"
                tabIndex={0}
                onClick={() => setExpanded(expanded === item.id ? null : item.id)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    setExpanded(expanded === item.id ? null : item.id);
                  }
                }}
              >
                <div className="wrong-stem">{item.stem}</div>
                <div className="wrong-meta">
                  <span>已错 {item.lapses} 次</span>
                  <span>连续答对 {item.repetitions} 次</span>
                  <span>下次复习 {formatDate(item.due_at)}</span>
                </div>
              </div>
              <button
                className="ghost-btn small"
                onClick={() => setExpanded(expanded === item.id ? null : item.id)}
              >
                {expanded === item.id ? '收起' : '重新作答'}
              </button>
              {expanded === item.id && (
                <div className="wrong-expand">
                  <QuizCard question={item} onResult={() => setDirty(true)} />
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
