import { useState } from 'react';

export default function SourceList({ sources }) {
  const [open, setOpen] = useState(true);

  if (!sources || sources.length === 0) return null;

  const docCount = sources.filter((item) => item.source !== 'web' && !item.url).length;
  const webCount = sources.length - docCount;

  return (
    <details
      className="sources"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>
        引用来源
        <span className="source-count">{sources.length}</span>
        {docCount > 0 && webCount > 0 && (
          <span className="source-breakdown">
            资料 {docCount} · 联网 {webCount}
          </span>
        )}
      </summary>
      <div className="source-grid">
        {sources.map((source, index) => {
          const isWeb = source.source === 'web' || Boolean(source.url);
          return (
            <article
              className={isWeb ? 'source-card web' : 'source-card'}
              key={source.chunk_id || `${source.key}-${index}`}
            >
              <header>
                <span className={isWeb ? 'cite-chip web' : 'cite-chip'}>
                  {source.key}
                </span>
                {isWeb ? (
                  <a
                    className="source-link"
                    href={source.url}
                    target="_blank"
                    rel="noreferrer"
                    title={source.doc_name}
                  >
                    {source.doc_name}
                  </a>
                ) : (
                  <strong title={source.doc_name}>{source.doc_name}</strong>
                )}
              </header>
              <p className="source-loc">
                {source.location}
                {!isWeb && typeof source.score === 'number'
                  ? ` · 相关度 ${source.score.toFixed(2)}`
                  : ''}
                {isWeb && source.url ? ' · 点击标题打开原网页' : ''}
              </p>
              <p className="source-preview">{source.preview}</p>
            </article>
          );
        })}
      </div>
    </details>
  );
}
