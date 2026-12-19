import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api.js';
import KnowledgePage from './pages/KnowledgePage.jsx';
import ChatPage from './pages/ChatPage.jsx';
import PracticePage from './pages/PracticePage.jsx';
import WrongBookPage from './pages/WrongBookPage.jsx';
import TreePage from './pages/TreePage.jsx';
import LogPage from './pages/LogPage.jsx';
import WebSearchPage from './pages/WebSearchPage.jsx';
import PluginPage from './pages/PluginPage.jsx';
import ModelPanel from './components/ModelPanel.jsx';
import IntroSplash from './components/IntroSplash.jsx';

const PROVIDER_LABEL = {
  deepseek: 'DeepSeek',
  doubao: '豆包',
};

// 探索者模式暂不在导航中展示，其余功能可自定义显示与顺序
const FEATURES = [
  { id: 'knowledge', label: '知识库', locked: true },
  { id: 'chat', label: '智能答疑' },
  { id: 'web', label: '联网搜索' },
  { id: 'practice', label: '练习' },
  { id: 'wrongbook', label: '错题本' },
  { id: 'tree', label: '问题树' },
  { id: 'logs', label: '学习日志' },
  { id: 'plugin', label: '插件' },
];

const NAV_STORAGE_KEY = 'trae-tutor-nav-v1';
const DEFAULT_NAV = { order: FEATURES.map((item) => item.id), hidden: [] };

function loadNavPref() {
  try {
    const raw = JSON.parse(window.localStorage.getItem(NAV_STORAGE_KEY) || 'null');
    if (!raw || typeof raw !== 'object') return DEFAULT_NAV;
    const validIds = FEATURES.map((item) => item.id);
    const storedOrder = Array.isArray(raw.order)
      ? raw.order.filter((id) => validIds.includes(id))
      : [];
    const order = [...new Set([...storedOrder, ...validIds])];
    const hidden = Array.isArray(raw.hidden)
      ? raw.hidden.filter((id) => validIds.includes(id) && id !== 'knowledge')
      : [];
    return { order, hidden };
  } catch {
    return DEFAULT_NAV;
  }
}

export default function App() {
  const [intro, setIntro] = useState(true);
  const [page, setPage] = useState('knowledge');
  const [navPref, setNavPref] = useState(loadNavPref);
  const [navOpen, setNavOpen] = useState(false);
  const [settings, setSettings] = useState(null);
  const [health, setHealth] = useState(null);
  const [offline, setOffline] = useState(false);
  const [modelOpen, setModelOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadNotice, setUploadNotice] = useState('');
  const [uploadError, setUploadError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);
  const [reminder, setReminder] = useState(null);
  const uploadInputRef = useRef(null);

  const connect = useCallback(async () => {
    try {
      const [healthData, settingsData] = await Promise.all([
        api.health(),
        api.getSettings(),
      ]);
      setHealth(healthData);
      setSettings(settingsData);
      setOffline(false);
    } catch {
      setOffline(true);
    }
  }, []);

  useEffect(() => {
    connect();
  }, [connect]);

  useEffect(() => {
    let alive = true;
    api
      .logsSummary(1)
      .then((data) => {
        if (alive && data?.due?.count > 0) setReminder(data.due.count);
      })
      .catch(() => {
        // 复习提醒失败不阻塞主流程
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!uploadNotice && !uploadError) return undefined;
    const timer = setTimeout(() => {
      setUploadNotice('');
      setUploadError('');
    }, 5000);
    return () => clearTimeout(timer);
  }, [uploadNotice, uploadError]);

  useEffect(() => {
    try {
      window.localStorage.setItem(NAV_STORAGE_KEY, JSON.stringify(navPref));
    } catch {
      // 本地存储不可用时仅本次生效
    }
  }, [navPref]);

  const orderedFeatures = navPref.order
    .map((id) => FEATURES.find((item) => item.id === id))
    .filter(Boolean);
  const visibleFeatures = orderedFeatures.filter(
    (item) => !navPref.hidden.includes(item.id)
  );

  useEffect(() => {
    if (!visibleFeatures.some((item) => item.id === page)) {
      setPage(visibleFeatures[0]?.id || 'knowledge');
    }
  }, [navPref, page, visibleFeatures]);

  function toggleFeature(id) {
    const feature = FEATURES.find((item) => item.id === id);
    if (!feature || feature.locked) return;
    setNavPref((prev) => ({
      ...prev,
      hidden: prev.hidden.includes(id)
        ? prev.hidden.filter((item) => item !== id)
        : [...prev.hidden, id],
    }));
  }

  function moveFeature(id, delta) {
    setNavPref((prev) => {
      const order = [...prev.order];
      const index = order.indexOf(id);
      const target = index + delta;
      if (index < 0 || target < 0 || target >= order.length) return prev;
      [order[index], order[target]] = [order[target], order[index]];
      return { ...prev, order };
    });
  }

  function resetNav() {
    setNavPref({ order: FEATURES.map((item) => item.id), hidden: [] });
  }

  async function handleFiles(fileList) {
    const files = Array.from(fileList || []);
    if (files.length === 0) return;
    const valid = files.filter((file) => /\.(pdf|docx)$/i.test(file.name));
    const invalid = files.filter((file) => !/\.(pdf|docx)$/i.test(file.name));
    if (invalid.length > 0) {
      setUploadError(`仅支持 PDF / DOCX：${invalid.map((file) => file.name).join('、')}`);
    }
    if (valid.length === 0) return;
    setUploading(true);
    setUploadError('');
    setUploadNotice('');
    try {
      for (const file of valid) {
        await api.uploadDocument(file);
      }
      setUploadNotice(`已上传 ${valid.length} 个文件，正在后台解析`);
      setPage('knowledge');
      setRefreshKey((key) => key + 1);
    } catch (err) {
      setUploadError(err.message);
    } finally {
      setUploading(false);
      if (uploadInputRef.current) uploadInputRef.current.value = '';
    }
  }

  const providerLabel = settings
    ? PROVIDER_LABEL[settings.chat_provider] || settings.chat_provider
    : '未连接';

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">T</div>
          <div className="brand-text">
            <strong>Trae 学习助手</strong>
            <span>资料驱动 · 引用可溯源</span>
          </div>
        </div>

        <nav className="tabs" aria-label="主导航">
          {visibleFeatures.map((feature) => (
            <button
              key={feature.id}
              className={page === feature.id ? 'tab active' : 'tab'}
              onClick={() => setPage(feature.id)}
            >
              {feature.label}
            </button>
          ))}
        </nav>

        <div className="topbar-right">
          <button
            className="nav-config-btn"
            onClick={() => setNavOpen(true)}
            title="自定义导航功能与顺序"
          >
            布局
          </button>
          <button
            className="upload-btn"
            onClick={() => uploadInputRef.current?.click()}
            disabled={uploading}
            title="上传 PDF / DOCX 到知识库"
          >
            <span className="upload-icon">{uploading ? '⏳' : '⇪'}</span>
            <span>{uploading ? '上传中…' : '上传资料'}</span>
          </button>
          <input
            ref={uploadInputRef}
            type="file"
            accept=".pdf,.docx"
            multiple
            hidden
            onChange={(event) => handleFiles(event.target.files)}
          />
          {health && (
            <span className="vector-chip" title="向量检索后端">
              向量 {health.vector_backend === 'chroma' ? 'Chroma' : 'SQLite'}
            </span>
          )}
          <button
            className="status-pill"
            onClick={() => (settings ? setModelOpen(true) : connect())}
            title="模型设置"
          >
            <span className={`health-dot ${offline ? 'bad' : 'good'}`} />
            <span className="status-main">{offline ? '后端未连接' : providerLabel}</span>
            <span className="status-sub">
              {offline ? '点击重试' : settings?.chat_model}
            </span>
            <span className="chevron">▾</span>
          </button>
        </div>
      </header>

      {offline && (
        <div className="offline-bar">
          <span>无法连接后端服务，请确认 Trae 学习助手已启动后重试</span>
          <button className="link-btn" onClick={connect}>
            重试
          </button>
        </div>
      )}

      {(uploadNotice || uploadError) && (
        <div className={`upload-toast ${uploadError ? 'error' : ''}`}>
          <span>{uploadError || uploadNotice}</span>
          <button
            className="link-btn"
            onClick={() => {
              setUploadNotice('');
              setUploadError('');
            }}
          >
            关闭
          </button>
        </div>
      )}

      <main className="app-main">
        <section className={`page ${page === 'knowledge' ? 'active' : ''}`}>
          <KnowledgePage refreshKey={refreshKey} onNavigate={setPage} />
        </section>
        <section className={`page ${page === 'chat' ? 'active' : ''}`}>
          <ChatPage active={page === 'chat'} />
        </section>
        <section className={`page ${page === 'web' ? 'active' : ''}`}>
          <WebSearchPage active={page === 'web'} />
        </section>
        <section className={`page ${page === 'practice' ? 'active' : ''}`}>
          <PracticePage active={page === 'practice'} onNavigate={setPage} />
        </section>
        <section className={`page ${page === 'wrongbook' ? 'active' : ''}`}>
          <WrongBookPage active={page === 'wrongbook'} onNavigate={setPage} />
        </section>
        <section className={`page ${page === 'tree' ? 'active' : ''}`}>
          <TreePage active={page === 'tree'} />
        </section>
        <section className={`page ${page === 'logs' ? 'active' : ''}`}>
          <LogPage active={page === 'logs'} onNavigate={setPage} />
        </section>
        <section className={`page ${page === 'plugin' ? 'active' : ''}`}>
          <PluginPage active={page === 'plugin'} />
        </section>
      </main>

      {modelOpen && settings && (
        <ModelPanel
          settings={settings}
          health={health}
          onClose={() => setModelOpen(false)}
          onSaved={(next) => {
            setSettings(next);
            connect();
          }}
        />
      )}

      {navOpen && (
        <>
          <div className="summary-backdrop" onClick={() => setNavOpen(false)} />
          <div className="nav-config-card" role="dialog" aria-label="自定义导航">
            <header className="nav-config-head">
              <div>
                <h3>自定义导航</h3>
                <p className="muted small-text">勾选要显示的功能，用上下按钮调整顺序；设置保存在本机浏览器。</p>
              </div>
              <button className="icon-btn" onClick={() => setNavOpen(false)}>
                关闭
              </button>
            </header>
            <div className="nav-config-list">
              {orderedFeatures.map((feature, index) => {
                const hidden = navPref.hidden.includes(feature.id);
                return (
                  <div
                    className={`nav-config-row ${hidden ? 'is-hidden' : ''}`}
                    key={feature.id}
                  >
                    <label className="nav-config-check">
                      <input
                        type="checkbox"
                        checked={!hidden}
                        disabled={feature.locked}
                        onChange={() => toggleFeature(feature.id)}
                      />
                      <span>{feature.label}</span>
                      {feature.locked && <span className="muted small-text">（首页）</span>}
                    </label>
                    <div className="nav-config-actions">
                      <button
                        className="ghost-btn small"
                        disabled={index === 0}
                        onClick={() => moveFeature(feature.id, -1)}
                        title="上移"
                      >
                        ↑
                      </button>
                      <button
                        className="ghost-btn small"
                        disabled={index === orderedFeatures.length - 1}
                        onClick={() => moveFeature(feature.id, 1)}
                        title="下移"
                      >
                        ↓
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
            <footer className="nav-config-foot">
              <button className="ghost-btn small" onClick={resetNav}>
                恢复默认
              </button>
              <button className="primary-btn small" onClick={() => setNavOpen(false)}>
                完成
              </button>
            </footer>
          </div>
        </>
      )}

      {intro && <IntroSplash onDone={() => setIntro(false)} />}

      {reminder && !intro && (
        <>
          <div className="summary-backdrop" onClick={() => setReminder(null)} />
          <div className="reminder-card" role="dialog" aria-label="复习提醒">
            <div className="reminder-mark">复</div>
            <h3>今日有 {reminder} 道题到期</h3>
            <p>按遗忘曲线安排，现在复习记忆效果最好。</p>
            <div className="reminder-actions">
              <button className="ghost-btn" onClick={() => setReminder(null)}>
                稍后
              </button>
              <button
                className="primary-btn"
                onClick={() => {
                  setPage('practice');
                  setReminder(null);
                }}
              >
                去复习
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
