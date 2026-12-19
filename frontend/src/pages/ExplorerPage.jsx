import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import Markdown from '../components/Markdown.jsx';

const SUGGESTIONS = [
  '这个项目的整体架构是怎样的？入口文件在哪？',
  '核心业务逻辑分布在哪些文件里？',
  '这个项目有哪些明显的技术风险或待改进点？',
];

export default function ExplorerPage({ active }) {
  const [projects, setProjects] = useState([]);
  const [project, setProject] = useState(null);
  const [steps, setSteps] = useState([]);
  const [question, setQuestion] = useState('');
  const [uploading, setUploading] = useState(false);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const fileRef = useRef(null);
  const scrollRef = useRef(null);

  const loadProjects = useCallback(async () => {
    try {
      setProjects(await api.explorerProjects());
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    if (active) loadProjects();
  }, [active, loadProjects]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [steps, asking]);

  async function openProject(id) {
    setError('');
    try {
      const data = await api.explorerProject(id);
      setProject(data);
      setSteps(data.steps || []);
    } catch (err) {
      setError(err.message);
    }
  }

  async function upload(file) {
    if (!file) return;
    if (!/\.zip$/i.test(file.name)) {
      setError('只支持 .zip 格式的项目压缩包');
      return;
    }
    setUploading(true);
    setError('');
    setNotice('');
    try {
      const created = await api.uploadExplorerProject(file);
      setNotice(`已解析 ${created.name}：${created.file_count} 个文件`);
      setProject(created);
      setSteps(created.steps || []);
      await loadProjects();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  }

  async function ask() {
    const text = question.trim();
    if (!text || !project || asking) return;
    setAsking(true);
    setError('');
    setQuestion('');
    const pending = { id: `pending-${Date.now()}`, question: text, answer: '', files: [] };
    setSteps((prev) => [...prev, pending]);
    try {
      const step = await api.explorerAsk(project.id, { question: text });
      setSteps((prev) => prev.map((item) => (item.id === pending.id ? step : item)));
    } catch (err) {
      setError(err.message);
      setSteps((prev) => prev.filter((item) => item.id !== pending.id));
      setQuestion(text);
    } finally {
      setAsking(false);
    }
  }

  async function exportReport() {
    if (!project) return;
    try {
      const report = await api.explorerReport(project.id);
      const blob = new Blob([report.content], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = report.filename;
      link.click();
      URL.revokeObjectURL(url);
      setNotice(`已导出 ${report.filename}`);
    } catch (err) {
      setError(err.message);
    }
  }

  async function removeProject(id) {
    if (!window.confirm('删除该探索项目及其全部记录？')) return;
    try {
      await api.deleteExplorerProject(id);
      if (project?.id === id) {
        setProject(null);
        setSteps([]);
      }
      await loadProjects();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="explorer-page">
      <div className="page-heading">
        <div>
          <h1>探索者模式</h1>
          <p>上传一个项目压缩包，AI 陪你把代码和文档一层层拆开，并自动记录探索过程。</p>
        </div>
        <div className="heading-actions">
          <button
            className="ghost-btn small"
            onClick={() => fileRef.current?.click()}
            disabled={uploading}
          >
            {uploading ? '解析中…' : '上传项目 zip'}
          </button>
          <input
            ref={fileRef}
            type="file"
            accept=".zip"
            hidden
            onChange={(event) => upload(event.target.files?.[0])}
          />
          {project && (
            <button className="primary-btn small" onClick={exportReport}>
              导出探索报告
            </button>
          )}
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

      {projects.length > 0 && (
        <div className="explorer-projects">
          {projects.map((item) => (
            <div
              key={item.id}
              className={`explorer-project ${project?.id === item.id ? 'active' : ''}`}
              role="button"
              tabIndex={0}
              onClick={() => openProject(item.id)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') openProject(item.id);
              }}
            >
              <strong>{item.name}</strong>
              <span>
                {item.file_count} 文件 · {Math.round((item.total_bytes || 0) / 1024)} KB
              </span>
              <button
                className="session-delete"
                title="删除项目"
                onClick={(event) => {
                  event.stopPropagation();
                  removeProject(item.id);
                }}
              >
                ×
              </button>
            </div>
          ))}
        </div>
      )}

      {!project ? (
        <div
          className="explorer-drop"
          role="button"
          tabIndex={0}
          onClick={() => !uploading && fileRef.current?.click()}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !uploading) fileRef.current?.click();
          }}
        >
          <div className="drop-icon">⇪</div>
          <strong>{uploading ? '正在解压与解析…' : '拖入或点击上传项目 zip'}</strong>
          <span>会读取代码、Markdown、配置等文本文件；自动跳过 node_modules、.git 与二进制文件</span>
        </div>
      ) : (
        <div className="explorer-grid">
          <aside className="explorer-tree panel">
            <header className="panel-head">
              <h2>{project.name}</h2>
              <span className="muted">{project.file_count} 个文件</span>
            </header>
            <ul className="tree-list">
              {project.tree.map((path) => (
                <li key={path} title={path}>
                  {path}
                </li>
              ))}
            </ul>
          </aside>

          <section className="explorer-chat">
            <div className="explorer-steps" ref={scrollRef}>
              {steps.length === 0 && (
                <div className="chat-empty">
                  <div className="empty-mark">◎</div>
                  <h2>开始探索这个项目</h2>
                  <p>AI 会带上相关文件内容作答，并把每一步过程记录下来。</p>
                  <div className="suggestion-grid">
                    {SUGGESTIONS.map((text) => (
                      <button
                        key={text}
                        className="suggestion"
                        onClick={() => setQuestion(text)}
                      >
                        {text}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              {steps.map((step) => (
                <div className="explore-step" key={step.id}>
                  <div className="message user">
                    <div className="avatar user-avatar">我</div>
                    <div className="bubble user-bubble">{step.question}</div>
                  </div>
                  <div className="message assistant">
                    <div className="avatar ai-avatar">AI</div>
                    <div className="message-body">
                      {step.answer ? (
                        <Markdown text={step.answer} />
                      ) : (
                        <div className="typing">
                          <span />
                          <span />
                          <span />
                        </div>
                      )}
                      {step.files?.length > 0 && (
                        <div className="explore-files">
                          {step.files.map((file) => (
                            <span className="file-chip" key={file} title={file}>
                              {file}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>

            <div className="composer">
              <div className="composer-box">
                <textarea
                  rows={1}
                  value={question}
                  placeholder="问点什么，例如：入口文件在哪？这个模块负责什么？"
                  onChange={(event) => setQuestion(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' && !event.shiftKey) {
                      event.preventDefault();
                      ask();
                    }
                  }}
                />
                <button className="send" onClick={ask} disabled={!question.trim() || asking}>
                  {asking ? '探索中…' : '发送 ↑'}
                </button>
              </div>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
