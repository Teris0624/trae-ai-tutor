import { useEffect, useState } from 'react';
import { api } from '../api.js';

const PROVIDER_LABEL = {
  deepseek: 'DeepSeek',
  doubao: '豆包',
};

const MODEL_SUGGESTIONS = {
  deepseek: ['deepseek-chat', 'deepseek-reasoner'],
  doubao: ['doubao-seed-1-6-flash-250828'],
};

export default function ModelPanel({ settings, health, onClose, onSaved }) {
  const [provider, setProvider] = useState(settings?.chat_provider || 'deepseek');
  const [model, setModel] = useState(settings?.chat_model || '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const available = settings?.providers || {};
  const keyMissing = available[provider] === false;

  async function save() {
    const nextModel = model.trim();
    if (!nextModel) {
      setError('请填写模型名称');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const next = await api.updateSettings({ provider, model: nextModel });
      onSaved(next);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="popover-backdrop" onClick={onClose} />
      <div className="model-popover" role="dialog" aria-label="模型设置">
        <header className="model-popover-head">
          <div>
            <h3>模型与向量</h3>
            <p>手动选择低倍率模型，控制积分消耗</p>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="关闭">
            ×
          </button>
        </header>

        <label className="field-label">提供方</label>
        <div className="provider-switch">
          {Object.keys(PROVIDER_LABEL).map((key) => (
            <button
              key={key}
              className={provider === key ? 'provider active' : 'provider'}
              onClick={() => {
                setProvider(key);
                setError('');
              }}
            >
              {PROVIDER_LABEL[key]}
              <span className={available[key] ? 'key-dot ok' : 'key-dot'} />
            </button>
          ))}
        </div>

        <label className="field-label" htmlFor="model-name">
          模型名称
        </label>
        <input
          id="model-name"
          className="text-input"
          list="model-suggestions"
          value={model}
          onChange={(event) => setModel(event.target.value)}
          placeholder="例如 deepseek-chat"
          onKeyDown={(event) => {
            if (event.key === 'Enter') save();
          }}
        />
        <datalist id="model-suggestions">
          {(MODEL_SUGGESTIONS[provider] || []).map((item) => (
            <option key={item} value={item} />
          ))}
        </datalist>

        {keyMissing && (
          <p className="warn-note">
            未配置 {PROVIDER_LABEL[provider]} 的 API Key，请先在 backend/.env 中填写后重启后端。
          </p>
        )}

        <div className="model-meta">
          <span>向量：{settings?.embedding_provider === 'local' ? '本地哈希（0 积分）' : settings?.embedding_model}</span>
          <span>检索后端：{health?.vector_backend || '未知'}</span>
        </div>

        {error && <p className="form-error">{error}</p>}

        <div className="model-actions">
          <button className="ghost-btn" onClick={onClose}>
            取消
          </button>
          <button className="primary-btn" onClick={save} disabled={saving}>
            {saving ? '保存中…' : '保存设置'}
          </button>
        </div>
      </div>
    </>
  );
}
