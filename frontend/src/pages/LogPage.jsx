import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../api.js';

const KIND_TONE = {
  chat: 'blue',
  quiz_generate: 'green',
  quiz_submit: 'green',
  summary_save: 'amber',
  code_generate: 'blue',
  code_grade: 'green',
  tree_create: 'blue',
  explorer: 'amber',
};

function groupByDate(items) {
  const groups = [];
  for (const item of items) {
    const date = item.local_date || '未知日期';
    const last = groups[groups.length - 1];
    if (last && last.date === date) {
      last.items.push(item);
    } else {
      groups.push({ date, items: [item] });
    }
  }
  return groups;
}

export default function LogPage({ active, onNavigate }) {
  const [logs, setLogs] = useState([]);
  const [stat, setStat] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [items, data] = await Promise.all([api.listLogs(150), api.logsSummary()]);
      setLogs(items);
      setStat(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (active) load();
  }, [active, load]);

  const groups = useMemo(() => groupByDate(logs), [logs]);
  const today = stat?.today || { total: 0, chat_count: 0, quiz_count: 0, avg_score: null };
  const due = stat?.due || { count: 0 };
  const todayKey = new Date().toISOString().slice(0, 10);

  return (
    <div className="log-page">
      <div className="page-heading">
        <div>
          <h1>学习日志</h1>
          <p>答疑、出题、判分与总结都会自动记录，遗忘曲线在这里提醒你该复习什么。</p>
        </div>
        <button className="ghost-btn small" onClick={load} disabled={loading}>
          {loading ? '刷新中…' : '刷新'}
        </button>
      </div>

      {error && (
        <div className="banner error">
          <span>{error}</span>
          <button className="link-btn" onClick={() => setError('')}>
            关闭
          </button>
        </div>
      )}

      <div className="log-stats">
        <div className="log-stat">
          <span>今日学习</span>
          <strong>{today.total}</strong>
          <em>条记录</em>
        </div>
        <div className="log-stat">
          <span>今日答题</span>
          <strong>{today.quiz_count}</strong>
          <em>{today.avg_score === null ? '暂无得分' : `平均 ${today.avg_score.toFixed(2)}`}</em>
        </div>
        <div className={`log-stat ${due.count > 0 ? 'due' : ''}`}>
          <span>待复习</span>
          <strong>{due.count}</strong>
          <em>{due.count > 0 ? '按 SM-2 到期' : '暂无到期'}</em>
        </div>
      </div>

      {due.count > 0 && (
        <div className="log-due-card">
          <div>
            <strong>今天有 {due.count} 道题到期</strong>
            <span>按遗忘曲线安排，现在复习记忆效果最好。</span>
          </div>
          <button className="primary-btn" onClick={() => onNavigate?.('practice')}>
            去复习
          </button>
        </div>
      )}

      <div className="log-timeline">
        {groups.map((group) => (
          <section className="log-day" key={group.date}>
            <h3>
              {group.date}
              {group.date === todayKey && <span className="log-today">今天</span>}
              <span className="log-count">{group.items.length} 条</span>
            </h3>
            <ul>
              {group.items.map((item) => (
                <li key={item.id}>
                  <span className={`log-kind ${KIND_TONE[item.kind] || ''}`}>
                    {item.kind_label}
                  </span>
                  <div className="log-body">
                    <p>{item.title}</p>
                    {item.detail && <span>{item.detail}</span>}
                  </div>
                  <time>{item.local_time ? item.local_time.slice(11) : ''}</time>
                </li>
              ))}
            </ul>
          </section>
        ))}

        {!loading && logs.length === 0 && (
          <div className="panel-empty">
            <p>还没有学习记录。</p>
            <p className="muted">去提一个问题或做一次练习，这里会自动记下来。</p>
          </div>
        )}
      </div>
    </div>
  );
}
