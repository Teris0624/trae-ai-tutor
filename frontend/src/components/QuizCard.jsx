import { useEffect, useState } from 'react';
import { api } from '../api.js';

const LETTERS = ['A', 'B', 'C', 'D', 'E'];
const DIFFICULTY = { 1: '基础', 2: '中等', 3: '进阶' };
const KIND_LABEL = { single_choice: '单选题', short_answer: '简答题' };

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

export default function QuizCard({ question, onResult, onNext, nextLabel = '下一题' }) {
  const [choice, setChoice] = useState('');
  const [text, setText] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    setChoice('');
    setText('');
    setResult(null);
    setError('');
  }, [question?.id]);

  if (!question) return null;

  const isChoice = question.kind === 'single_choice';
  const correctLetter = String(result?.reference_answer || question.answer || '')
    .trim()
    .toUpperCase()
    .charAt(0);

  async function submit() {
    const answer = isChoice ? choice : text.trim();
    if (!answer) {
      setError(isChoice ? '请选择一个选项' : '请填写你的答案');
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      const data = await api.submitAnswer(question.id, answer);
      setResult(data);
      onResult?.(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <article className="quiz-card">
      <header className="quiz-head">
        <span className={`kind-tag ${isChoice ? 'choice' : 'text'}`}>
          {KIND_LABEL[question.kind] || '练习题'}
        </span>
        <span className="difficulty-tag">难度 {DIFFICULTY[question.difficulty] || '中等'}</span>
        {(question.tags || []).map((tag) => (
          <span className="tag" key={tag}>
            {tag}
          </span>
        ))}
      </header>

      <h3 className="quiz-stem">{question.stem}</h3>

      {isChoice ? (
        <div className="option-list">
          {(question.options || []).map((option, index) => {
            const letter = LETTERS[index];
            const selected = choice === letter;
            let state = selected ? 'selected' : '';
            if (result) {
              if (letter === correctLetter) state = 'correct';
              else if (selected) state = 'wrong';
              else state = '';
            }
            return (
              <button
                key={letter}
                className={`option ${state}`}
                disabled={Boolean(result)}
                onClick={() => setChoice(letter)}
              >
                <span className="option-letter">{letter}</span>
                <span className="option-text">{option}</span>
                {result && letter === correctLetter && <span className="option-mark">✓</span>}
                {result && selected && letter !== correctLetter && (
                  <span className="option-mark">✕</span>
                )}
              </button>
            );
          })}
        </div>
      ) : (
        <textarea
          className="answer-input"
          rows={5}
          value={text}
          disabled={Boolean(result)}
          placeholder="用自己的话作答，提交后由 AI 按参考答案评分"
          onChange={(event) => setText(event.target.value)}
        />
      )}

      {error && <p className="form-error">{error}</p>}

      {!result ? (
        <div className="quiz-actions">
          <button className="primary-btn" onClick={submit} disabled={submitting}>
            {submitting ? '判分中…' : '提交作答'}
          </button>
          <span className="muted small-text">提交后自动更新 SM-2 复习计划</span>
        </div>
      ) : (
        <div className={`quiz-result ${result.correct ? 'ok' : 'bad'}`}>
          <div className="result-head">
            <strong>{result.correct ? '回答正确' : '需要复习'}</strong>
            <span className="result-score">{Math.round((result.score || 0) * 100)} 分</span>
          </div>
          {result.feedback && <p className="result-feedback">{result.feedback}</p>}
          {result.key_points?.length > 0 && (
            <ul className="key-points">
              {result.key_points.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ul>
          )}
          {!isChoice && result.reference_answer && (
            <p className="reference-answer">
              <span>参考答案</span>
              {result.reference_answer}
            </p>
          )}
          {result.schedule && (
            <p className="schedule-line">
              下次复习：{result.schedule.interval} 天后（{formatDate(result.schedule.due_at)}）
              <span> · ease {result.schedule.ease}</span>
            </p>
          )}
          {onNext && (
            <div className="quiz-actions">
              <button className="primary-btn" onClick={onNext}>
                {nextLabel}
              </button>
            </div>
          )}
        </div>
      )}
    </article>
  );
}
