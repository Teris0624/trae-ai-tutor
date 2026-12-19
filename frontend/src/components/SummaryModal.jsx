import { useEffect, useState } from 'react';
import { api } from '../api.js';

function withTitle(content, title) {
  if (!content) return content;
  return content.replace(/^#\s.*(\r?\n)?/, `# ${title}\n`);
}

/**
 * 对话总结弹窗：展示 AI 提炼的知识点，用户确认后可写入知识库参与检索。
 */
export default function SummaryModal({ data, onClose, onSaved }) {
  const [title, setTitle] = useState(data?.title || '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(null);

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === 'Escape' && !saving) onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose, saving]);

  if (!data) return null;

  const points = data.points || [];
  const keywords = data.keywords || [];

  async function saveToKnowledge() {
    const finalTitle = title.trim() || data.title;
    if (!finalTitle) {
      setError('请填写总结标题');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const result = await api.saveSummary({
        title: finalTitle,
        content: withTitle(data.content, finalTitle),
        session_id: data.session_id,
      });
      setSaved(result);
      onSaved?.(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div
        className="summary-backdrop"
        onClick={() => (!saving ? onClose() : null)}
      />
      <div className="summary-popover" role="dialog" aria-label="对话总结">
        <header className="summary-head">
          <div>
            <h3>总结这段对话</h3>
            <p>
              共 {data.message_count} 条消息 · {points.length} 个知识点
              {data.truncated ? ' · 仅取最近 60 条' : ''}
            </p>
          </div>
          <button className="icon-btn" onClick={onClose} disabled={saving} aria-label="关闭">
            ×
          </button>
        </header>

        <div className="summary-body">
          <label className="field-label" htmlFor="summary-title">
            总结标题
          </label>
          <input
            id="summary-title"
            className="text-input"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="给这段对话起个名字"
            disabled={saving || Boolean(saved)}
          />

          {data.summary && <p className="summary-lead">{data.summary}</p>}

          {points.length > 0 && (
            <ol className="summary-points">
              {points.map((item, index) => (
                <li key={`${index}-${item.point.slice(0, 12)}`}>
                  <strong>{item.point}</strong>
                  {item.detail && <span>{item.detail}</span>}
                </li>
              ))}
            </ol>
          )}

          {keywords.length > 0 && (
            <div className="summary-keywords">
              {keywords.map((word) => (
                <span className="keyword-chip" key={word}>
                  {word}
                </span>
              ))}
            </div>
          )}

          <p className="summary-hint">
            加入知识库后会生成一条「对话总结」文档，后续答疑可直接检索到这些知识点。
          </p>

          {error && <p className="form-error">{error}</p>}
          {saved && (
            <p className="summary-saved">
              已加入知识库：{saved.filename}（{saved.chunk_count} 个知识块）
            </p>
          )}
        </div>

        <footer className="summary-actions">
          <button className="ghost-btn" onClick={onClose} disabled={saving}>
            {saved ? '关闭' : '取消'}
          </button>
          <button
            className="primary-btn"
            onClick={saveToKnowledge}
            disabled={saving || Boolean(saved)}
          >
            {saving ? '写入中…' : saved ? '已加入知识库' : '加入知识库'}
          </button>
        </footer>
      </div>
    </>
  );
}
