import { useMemo } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

/**
 * 把 [S1]（资料）与 [W1]（联网来源）预处理成链接，再用自定义 a 渲染为引用徽标。
 * 这样在 Markdown 正文中也能保持可读的引用样式。
 */
export default function Markdown({ text }) {
  const prepared = useMemo(() => {
    const parts = (text || '').split(/(```[\s\S]*?```)/g);
    return parts
      .map((part, index) =>
        index % 2 === 0
          ? part.replace(/\[([SW])(\d+)\]/g, '[[$1$2]](#cite-$1$2)')
          : part
      )
      .join('');
  }, [text]);

  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a({ href, children }) {
            if (href && href.startsWith('#cite-')) {
              const key = href.slice('#cite-'.length);
              const isWeb = key.startsWith('W');
              return (
                <span
                  className={isWeb ? 'cite-chip web' : 'cite-chip'}
                  title={isWeb ? '联网来源' : '资料引用'}
                >
                  {children}
                </span>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            );
          },
        }}
      >
        {prepared}
      </ReactMarkdown>
    </div>
  );
}
