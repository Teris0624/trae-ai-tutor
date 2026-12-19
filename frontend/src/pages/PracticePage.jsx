import { useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import QuizCard from '../components/QuizCard.jsx';

const COUNTS = [3, 5, 10];
const DIFFICULTIES = [
  { value: 1, label: '基础' },
  { value: 2, label: '中等' },
  { value: 3, label: '进阶' },
];

export default function PracticePage({ active, onNavigate }) {
  const [docs, setDocs] = useState([]);
  const [selectedDocs, setSelectedDocs] = useState([]);
  const [count, setCount] = useState(5);
  const [difficulty, setDifficulty] = useState(2);
  const [generating, setGenerating] = useState(false);
  const [questions, setQuestions] = useState([]);
  const [index, setIndex] = useState(0);
  const [results, setResults] = useState({});
  const [finished, setFinished] = useState(false);
  const [error, setError] = useState('');
  const initializedRef = useRef(false);

  useEffect(() => {
    if (!active) return;
    let alive = true;
    api
      .listDocuments()
      .then((data) => {
        if (!alive) return;
        const ready = data.filter((doc) => doc.status === 'ready');
        setDocs(ready);
        setSelectedDocs((prev) => {
          const kept = prev.filter((id) => ready.some((doc) => doc.id === id));
          if (!initializedRef.current) {
            initializedRef.current = true;
            return ready.map((doc) => doc.id);
          }
          return kept;
        });
      })
      .catch((err) => {
        if (alive) setError(err.message);
      });
    return () => {
      alive = false;
    };
  }, [active]);

  function toggleDoc(docId) {
    setSelectedDocs((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  }

  async function generate() {
    if (selectedDocs.length === 0) {
      setError('请至少选择一份资料');
      return;
    }
    setGenerating(true);
    setError('');
    try {
      const data = await api.generateQuiz({
        doc_ids: selectedDocs,
        count,
        difficulty,
      });
      setQuestions(data.questions || []);
      setIndex(0);
      setResults({});
      setFinished(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setGenerating(false);
    }
  }

  function handleResult(result) {
    setResults((prev) => ({ ...prev, [result.question_id]: result }));
  }

  function next() {
    if (index + 1 >= questions.length) {
      setFinished(true);
    } else {
      setIndex(index + 1);
    }
  }

  function reset() {
    setQuestions([]);
    setIndex(0);
    setResults({});
    setFinished(false);
    setError('');
  }

  const answered = Object.values(results);
  const correctCount = answered.filter((item) => item.correct).length;
  const averageScore = answered.length
    ? Math.round(
        (answered.reduce((sum, item) => sum + (item.score || 0), 0) / answered.length) * 100
      )
    : 0;

  return (
    <div className="practice-page">
      <div className="page-heading">
        <div>
          <h1>练习</h1>
          <p>基于知识库出题，提交后自动判分，并用 SM-2 安排下一次复习。</p>
        </div>
        {questions.length > 0 && (
          <div className="heading-stats">
            <span>{questions.length} 题</span>
            <span>已答 {answered.length} 题</span>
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

      {questions.length === 0 ? (
        <section className="panel generator">
          <header className="panel-head">
            <h2>生成练习</h2>
            <span className="muted small-text">单次最多 10 题</span>
          </header>

          <div className="generator-body">
            <label className="field-label">选择资料</label>
            {docs.length === 0 ? (
              <div className="generator-empty">
                <p>知识库还没有已解析的资料。</p>
                <button className="ghost-btn" onClick={() => onNavigate?.('knowledge')}>
                  去上传资料
                </button>
              </div>
            ) : (
              <div className="doc-select-list">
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
              </div>
            )}

            <div className="generator-row">
              <div>
                <label className="field-label">题量</label>
                <div className="count-switch">
                  {COUNTS.map((value) => (
                    <button
                      key={value}
                      className={count === value ? 'count active' : 'count'}
                      onClick={() => setCount(value)}
                    >
                      {value} 题
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <label className="field-label">难度</label>
                <div className="count-switch">
                  {DIFFICULTIES.map((item) => (
                    <button
                      key={item.value}
                      className={difficulty === item.value ? 'count active' : 'count'}
                      onClick={() => setDifficulty(item.value)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div className="generator-actions">
              <button
                className="primary-btn"
                onClick={generate}
                disabled={generating || docs.length === 0}
              >
                {generating ? '正在出题…' : '开始出题'}
              </button>
              <span className="muted small-text">
                出题会调用一次低倍率模型；单选判分不消耗积分。
              </span>
            </div>
          </div>
        </section>
      ) : finished ? (
        <section className="panel quiz-summary">
          <header className="panel-head">
            <h2>本组练习完成</h2>
            <button className="ghost-btn small" onClick={reset}>
              再练一组
            </button>
          </header>
          <div className="summary-body">
            <div className="summary-score">
              <strong>{averageScore}</strong>
              <span>平均分</span>
            </div>
            <div className="summary-metrics">
              <div>
                <strong>
                  {correctCount} / {questions.length}
                </strong>
                <span>答对题数</span>
              </div>
              <div>
                <strong>{questions.length - correctCount}</strong>
                <span>进入错题本</span>
              </div>
            </div>
            <div className="summary-list">
              {questions.map((question, itemIndex) => {
                const result = results[question.id];
                return (
                  <div className="summary-row" key={question.id}>
                    <span className="summary-index">{itemIndex + 1}</span>
                    <span className="summary-stem">{question.stem}</span>
                    <span className={`summary-result ${result?.correct ? 'ok' : 'bad'}`}>
                      {result ? `${Math.round((result.score || 0) * 100)} 分` : '未作答'}
                    </span>
                  </div>
                );
              })}
            </div>
            <div className="generator-actions">
              <button className="primary-btn" onClick={reset}>
                再练一组
              </button>
              <button className="ghost-btn" onClick={() => onNavigate?.('wrongbook')}>
                查看错题本
              </button>
            </div>
          </div>
        </section>
      ) : (
        <div className="runner">
          <div className="runner-head">
            <div className="progress-track">
              <span style={{ width: `${((index + 1) / questions.length) * 100}%` }} />
            </div>
            <span className="runner-count">
              第 {index + 1} / {questions.length} 题
            </span>
            <button className="ghost-btn small" onClick={reset}>
              退出练习
            </button>
          </div>
          <QuizCard
            key={questions[index].id}
            question={questions[index]}
            onResult={handleResult}
            onNext={next}
            nextLabel={index + 1 >= questions.length ? '查看结果' : '下一题'}
          />
        </div>
      )}
    </div>
  );
}
