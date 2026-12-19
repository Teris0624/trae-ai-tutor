import { useEffect, useState } from 'react';
import { api } from '../api.js';

const DEFAULT_CODE = `import sys

def solve():
    data = sys.stdin.read().split()
    # TODO: 在这里实现你的解法
    print("")

if __name__ == "__main__":
    solve()
`;

export default function PluginPage({ active }) {
  const [plugins, setPlugins] = useState([]);
  const [pluginName, setPluginName] = useState('');
  const [docs, setDocs] = useState([]);
  const [docId, setDocId] = useState('');
  const [topic, setTopic] = useState('');
  const [generating, setGenerating] = useState(false);
  const [exercise, setExercise] = useState(null);
  const [code, setCode] = useState('');
  const [grading, setGrading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!active) return;
    let alive = true;
    Promise.all([api.listPlugins(), api.listDocuments()])
      .then(([pluginData, docData]) => {
        if (!alive) return;
        setPlugins(pluginData);
        setPluginName((prev) => prev || pluginData[0]?.name || '');
        setDocs(docData.filter((doc) => doc.status === 'ready'));
      })
      .catch((err) => {
        if (alive) setError(err.message);
      });
    return () => {
      alive = false;
    };
  }, [active]);

  const selectedPlugin = plugins.find((plugin) => plugin.name === pluginName) || null;

  function choosePlugin(name) {
    if (name === pluginName) return;
    setPluginName(name);
    setExercise(null);
    setCode('');
    setResult(null);
    setError('');
  }

  async function generate() {
    if (!selectedPlugin) return;
    const value = topic.trim();
    if (!value) {
      setError('请先输入练习主题');
      return;
    }
    setGenerating(true);
    setError('');
    setResult(null);
    try {
      const data = await api.generatePluginExercise(selectedPlugin.name, {
        topic: value,
        doc_id: docId || undefined,
      });
      setExercise(data);
      setCode(data.starter_code || DEFAULT_CODE);
    } catch (err) {
      setError(err.message);
    } finally {
      setGenerating(false);
    }
  }

  async function grade() {
    if (!exercise || !code.trim()) return;
    setGrading(true);
    setError('');
    setResult(null);
    try {
      const data = await api.gradePluginExercise(
        selectedPlugin?.name || exercise.plugin,
        { exercise, code }
      );
      setResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setGrading(false);
    }
  }

  function resetExercise() {
    setExercise(null);
    setCode('');
    setResult(null);
    setError('');
  }

  return (
    <div className="plugin-page">
      <div className="page-heading">
        <div>
          <h1>插件</h1>
          <p>用内置代码习题插件验证扩展能力：结构化出题 + 本地测试用例判分。</p>
        </div>
        <div className="heading-stats">
          <span>{plugins.length} 个插件</span>
          <span>内置 code_quiz</span>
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

      <div className="plugin-layout">
        <aside className="plugin-side">
          <section className="panel plugin-list-panel">
            <header className="panel-head">
              <h2>插件列表</h2>
              <span className="muted small-text">{plugins.length} 个</span>
            </header>
            {plugins.length === 0 ? (
              <div className="panel-empty">暂无插件</div>
            ) : (
              <div className="plugin-list">
                {plugins.map((plugin) => (
                  <button
                    key={plugin.name}
                    className={`plugin-item ${pluginName === plugin.name ? 'active' : ''}`}
                    onClick={() => choosePlugin(plugin.name)}
                  >
                    <span className="plugin-icon">{'</>'}</span>
                    <span className="plugin-item-main">
                      <span className="plugin-name">
                        {plugin.name}
                        <span className="plugin-version">v{plugin.version}</span>
                      </span>
                      <span className="plugin-desc">{plugin.description}</span>
                    </span>
                  </button>
                ))}
              </div>
            )}
          </section>

          <section className="panel plugin-config">
            <header className="panel-head">
              <h2>出题设置</h2>
            </header>
            <div className="plugin-config-body">
              <label className="field-label" htmlFor="plugin-topic">
                练习主题
              </label>
              <input
                id="plugin-topic"
                className="text-input"
                value={topic}
                placeholder="例如：列表求和、字符串反转"
                onChange={(event) => setTopic(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') generate();
                }}
              />

              <label className="field-label" htmlFor="plugin-doc">
                参考资料（可选）
              </label>
              <select
                id="plugin-doc"
                className="text-input"
                value={docId}
                onChange={(event) => setDocId(event.target.value)}
              >
                <option value="">不使用资料，通用出题</option>
                {docs.map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.filename}
                  </option>
                ))}
              </select>

              <button
                className="primary-btn plugin-generate"
                onClick={generate}
                disabled={generating || !selectedPlugin}
              >
                {generating ? '正在生成…' : '生成代码习题'}
              </button>
              <p className="muted small-text">
                出题调用一次出题批改 Agent；判分在本地执行，不消耗积分。
              </p>
            </div>
          </section>

          <section className="panel plugin-about">
            <header className="panel-head">
              <h2>插件协议</h2>
            </header>
            <div className="plugin-about-body">
              <pre>{`class Plugin:
    name = "..."
    def generate(...): ...
    def grade(...): ...`}</pre>
              <p>新增插件只需实现 generate / grade 并注册，无需改核心路由与数据库。</p>
            </div>
          </section>
        </aside>

        <div className="plugin-main">
          {!exercise ? (
            <section className="panel plugin-empty">
              <div className="empty-mark">⌘</div>
              <h2>选择一个插件并生成习题</h2>
              <p>
                当前内置 <strong>code_quiz</strong>：生成 Python 编程题，在本地受限子进程中运行测试用例判分。
              </p>
              <ul>
                <li>出题批改 Agent 生成题干与 3 个测试用例</li>
                <li>本地执行，5 秒超时，拦截危险调用</li>
                <li>逐用例展示期望输出与实际输出</li>
              </ul>
              <button className="ghost-btn" onClick={() => setTopic('列表求和')}>
                填入示例主题
              </button>
            </section>
          ) : (
            <>
              <section className="panel exercise-panel">
                <header className="panel-head">
                  <div className="exercise-title">
                    <h2>代码习题</h2>
                    <span className="plugin-badge">{exercise.plugin}</span>
                    <span className="difficulty-tag">{exercise.language || 'python'}</span>
                  </div>
                  <button className="ghost-btn small" onClick={resetExercise}>
                    换一题
                  </button>
                </header>
                <div className="exercise-body">
                  <p className="exercise-stem">{exercise.stem}</p>
                  {exercise.hint && <p className="exercise-hint">提示：{exercise.hint}</p>}
                  <div className="testcase-grid">
                    {(exercise.test_cases || []).map((item, index) => (
                      <div className="testcase" key={`${item.stdin}-${index}`}>
                        <header>
                          用例 {index + 1}
                          {item.note ? ` · ${item.note}` : ''}
                        </header>
                        <div>
                          <span>输入</span>
                          <code>{item.stdin || '（空）'}</code>
                        </div>
                        <div>
                          <span>期望输出</span>
                          <code>{item.expected || '（空）'}</code>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </section>

              <section className="panel editor-panel">
                <header className="editor-head">
                  <div className="editor-file">
                    <span className="editor-dot" />
                    <strong>main.py</strong>
                    <span className="muted small-text">Python 3 · 本地受限执行</span>
                  </div>
                  <div className="editor-actions">
                    <button
                      className="ghost-btn small"
                      onClick={() => setCode(exercise.starter_code || DEFAULT_CODE)}
                    >
                      插入模板
                    </button>
                    <button className="ghost-btn small" onClick={() => setCode('')}>
                      清空
                    </button>
                  </div>
                </header>
                <textarea
                  className="code-editor"
                  value={code}
                  spellCheck={false}
                  onChange={(event) => setCode(event.target.value)}
                />
                <footer className="editor-foot">
                  <span className="muted small-text">
                    禁止 subprocess / os.system / socket 等调用；单用例 5 秒超时
                  </span>
                  <button
                    className="primary-btn"
                    onClick={grade}
                    disabled={grading || !code.trim()}
                  >
                    {grading ? '运行中…' : '运行测试并判分'}
                  </button>
                </footer>
              </section>

              {result && (
                <section
                  className={`panel grade-panel ${result.score === 1 ? 'perfect' : ''}`}
                >
                  <header className="grade-head">
                    <div>
                      <h2>判分结果</h2>
                      <p>
                        通过 {result.passed} / {result.total} 个测试用例
                      </p>
                    </div>
                    <span className="grade-score">
                      {Math.round((result.score || 0) * 100)}
                      <small>分</small>
                    </span>
                  </header>
                  <div className="case-results">
                    {(result.results || []).map((item) => (
                      <div
                        className={`case-row ${item.passed ? 'pass' : 'fail'}`}
                        key={item.case}
                      >
                        <span className="case-badge">{item.passed ? '✓' : '✕'}</span>
                        <div className="case-main">
                          <div className="case-head">
                            用例 {item.case}
                            <span>{item.passed ? '通过' : '未通过'}</span>
                          </div>
                          <div className="case-io">
                            <div>
                              <label>期望输出</label>
                              <pre>{item.expected || '（空）'}</pre>
                            </div>
                            <div>
                              <label>实际输出</label>
                              <pre>{item.actual || '（无输出）'}</pre>
                            </div>
                          </div>
                          {item.stderr && <pre className="case-stderr">{item.stderr}</pre>}
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
