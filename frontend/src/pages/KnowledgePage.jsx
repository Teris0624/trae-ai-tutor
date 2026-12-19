import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api.js';

const STATUS_META = {
  pending: { label: '排队中', tone: 'pending' },
  processing: { label: '解析中', tone: 'busy' },
  ready: { label: '已就绪', tone: 'ok' },
  failed: { label: '解析失败', tone: 'fail' },
};

function formatSize(bytes) {
  if (!bytes) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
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

function StatusBadge({ status, error }) {
  const meta = STATUS_META[status] || { label: status, tone: 'pending' };
  return (
    <span className={`status-badge ${meta.tone}`} title={error || ''}>
      {(meta.tone === 'busy' || meta.tone === 'pending') && <span className="mini-spinner" />}
      {meta.label}
    </span>
  );
}

export default function KnowledgePage({ refreshKey = 0, onNavigate }) {
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [selectedId, setSelectedId] = useState(null);
  const [chunks, setChunks] = useState([]);
  const [chunksLoading, setChunksLoading] = useState(false);
  const [todayStat, setTodayStat] = useState(null);
  const fileInputRef = useRef(null);

  const loadDocuments = useCallback(async () => {
    try {
      const data = await api.listDocuments();
      setDocuments(data);
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDocuments();
  }, [loadDocuments, refreshKey]);

  useEffect(() => {
    let alive = true;
    api
      .logsSummary()
      .then((data) => {
        if (alive) setTodayStat(data);
      })
      .catch(() => {
        // 概览失败不影响知识库主流程
      });
    return () => {
      alive = false;
    };
  }, [refreshKey]);

  const busy = documents.some(
    (doc) => doc.status === 'pending' || doc.status === 'processing'
  );

  useEffect(() => {
    if (!busy) return undefined;
    const timer = setInterval(loadDocuments, 2000);
    return () => clearInterval(timer);
  }, [busy, loadDocuments]);

  const selected = documents.find((doc) => doc.id === selectedId) || null;

  useEffect(() => {
    if (!selectedId) {
      setChunks([]);
      return undefined;
    }
    let alive = true;
    setChunksLoading(true);
    api
      .listChunks(selectedId, 50)
      .then((data) => {
        if (alive) setChunks(data);
      })
      .catch((err) => {
        if (alive) setError(err.message);
      })
      .finally(() => {
        if (alive) setChunksLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedId]);

  async function uploadFiles(fileList) {
    const files = Array.from(fileList || []);
    if (files.length === 0) return;
    const valid = files.filter((file) => /\.(pdf|docx)$/i.test(file.name));
    const invalid = files.filter((file) => !/\.(pdf|docx)$/i.test(file.name));
    if (invalid.length > 0) {
      setError(`仅支持 PDF / DOCX：${invalid.map((file) => file.name).join('、')}`);
    }
    if (valid.length === 0) return;

    setUploading(true);
    setNotice('');
    try {
      for (const file of valid) {
        await api.uploadDocument(file);
      }
      setNotice(`已上传 ${valid.length} 个文件，正在后台解析`);
      await loadDocuments();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  }

  async function removeDocument(event, doc) {
    event.stopPropagation();
    if (!window.confirm(`删除《${doc.filename}》？分块与向量会一并删除。`)) return;
    try {
      await api.deleteDocument(doc.id);
      if (selectedId === doc.id) setSelectedId(null);
      setNotice('资料已删除');
      await loadDocuments();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="knowledge-page">
      <div className="page-heading">
        <div>
          <h1>知识库</h1>
          <p>上传 PDF / Word，系统会解析、分块并建立可溯源的向量索引。</p>
        </div>
        <div className="heading-stats">
          <span>{documents.length} 份资料</span>
          <span>{documents.reduce((sum, doc) => sum + (doc.chunk_count || 0), 0)} 个分块</span>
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
      {notice && (
        <div className="banner success">
          <span>{notice}</span>
          <button className="link-btn" onClick={() => setNotice('')}>
            关闭
          </button>
        </div>
      )}

      {todayStat && (
        <div className="today-card">
          <div className="today-main">
            <span className="today-label">今日学习</span>
            <strong>{todayStat.today.total}</strong>
            <span className="today-unit">条记录</span>
          </div>
          <div className="today-metrics">
            <span>答疑 {todayStat.today.chat_count}</span>
            <span>答题 {todayStat.today.quiz_count}</span>
            {todayStat.today.avg_score !== null && (
              <span>平均分 {todayStat.today.avg_score.toFixed(2)}</span>
            )}
          </div>
          <div className={`today-due ${todayStat.due.count > 0 ? 'active' : ''}`}>
            {todayStat.due.count > 0
              ? `按遗忘曲线有 ${todayStat.due.count} 道题待复习`
              : '暂无到期复习'}
          </div>
          <div className="today-actions">
            {todayStat.due.count > 0 && (
              <button
                className="primary-btn small"
                onClick={() => onNavigate?.('practice')}
              >
                去复习
              </button>
            )}
            <button className="ghost-btn small" onClick={() => onNavigate?.('logs')}>
              查看日志
            </button>
          </div>
        </div>
      )}

      <div className="knowledge-grid">
        <div className="knowledge-left">
          <div
            className={`dropzone ${dragging ? 'dragging' : ''} ${uploading ? 'uploading' : ''}`}
            role="button"
            tabIndex={0}
            onClick={() => !uploading && fileInputRef.current?.click()}
            onKeyDown={(event) => {
              if ((event.key === 'Enter' || event.key === ' ') && !uploading) {
                event.preventDefault();
                fileInputRef.current?.click();
              }
            }}
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              if (!uploading) uploadFiles(event.dataTransfer.files);
            }}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx"
              multiple
              hidden
              onChange={(event) => uploadFiles(event.target.files)}
            />
            <div className="drop-icon">{uploading ? '⏳' : '⇪'}</div>
            <strong>{uploading ? '正在上传…' : '拖拽文件到这里，或点击选择'}</strong>
            <span>支持 PDF / DOCX，单文件不超过 50MB</span>
            <span className="drop-hint">扫描版 PDF 暂不支持，请使用文本型文件</span>
          </div>

          <section className="panel doc-panel">
            <header className="panel-head">
              <h2>资料列表</h2>
              <button className="ghost-btn small" onClick={loadDocuments}>
                刷新
              </button>
            </header>

            {loading ? (
              <div className="panel-empty">
                <span className="spinner" /> 正在加载资料…
              </div>
            ) : documents.length === 0 ? (
              <div className="panel-empty">
                <p>还没有资料。</p>
                <p className="muted">上传第一份 PDF 或 Word，开始建立你的知识库。</p>
              </div>
            ) : (
              <div className="doc-list">
                {documents.map((doc) => (
                  <div
                    key={doc.id}
                    className={`doc-row ${selectedId === doc.id ? 'selected' : ''}`}
                    role="button"
                    tabIndex={0}
                    onClick={() => setSelectedId(doc.id === selectedId ? null : doc.id)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') {
                        setSelectedId(doc.id === selectedId ? null : doc.id);
                      }
                    }}
                  >
                    <div className={`file-icon ${doc.file_type || 'file'}`}>
                      {doc.file_type === 'pdf'
                        ? 'PDF'
                        : doc.file_type === 'docx'
                          ? 'DOC'
                          : doc.file_type === 'note'
                            ? 'NOTE'
                            : 'FILE'}
                    </div>
                    <div className="doc-main">
                      <div className="doc-title" title={doc.filename}>
                        {doc.filename}
                      </div>
                      <div className="doc-meta">
                        <span>{formatSize(doc.size)}</span>
                        <span>{doc.chunk_count || 0} 块</span>
                        <span>{formatTime(doc.created_at)}</span>
                      </div>
                    </div>
                    <div className="doc-actions">
                      <StatusBadge status={doc.status} error={doc.error} />
                      <button
                        className="icon-btn danger"
                        title="删除资料"
                        disabled={doc.status === 'pending' || doc.status === 'processing'}
                        onClick={(event) => removeDocument(event, doc)}
                      >
                        删除
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>

        <aside className="panel preview-panel">
          <header className="panel-head">
            <h2>分块预览</h2>
            {selected && <span className="muted small-text">{selected.filename}</span>}
          </header>

          {!selected ? (
            <div className="panel-empty">
              <p>选择左侧资料查看分块。</p>
              <p className="muted">答疑时的 [S1] 引用会对应到这里的分块。</p>
            </div>
          ) : chunksLoading ? (
            <div className="panel-empty">
              <span className="spinner" /> 正在读取分块…
            </div>
          ) : chunks.length === 0 ? (
            <div className="panel-empty">
              <p>暂无分块。</p>
              {selected.status === 'failed' && (
                <p className="form-error">{selected.error || '解析失败'}</p>
              )}
            </div>
          ) : (
            <div className="chunk-list">
              {chunks.map((chunk) => (
                <article className="chunk-card" key={chunk.id}>
                  <header>
                    {selected.file_type === 'pdf'
                      ? `第 ${chunk.page} 页`
                      : `第 ${chunk.page} 段组`}
                    <span> · 块 {chunk.seq}</span>
                  </header>
                  <p>{chunk.text}</p>
                </article>
              ))}
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
