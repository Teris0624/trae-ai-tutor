import { useCallback, useEffect, useRef, useState } from 'react';

const HOLD_MS = 1500;
const FADE_MS = 380;

/**
 * 启动进入动画：品牌标记汇聚 + 名称浮出 + 进度线扫过。
 * 每次打开都会播放，点击任意处或按 Esc / Enter / 空格 可跳过。
 */
export default function IntroSplash({ onDone }) {
  const [leaving, setLeaving] = useState(false);
  const doneRef = useRef(false);
  const fadeTimer = useRef(null);

  const finish = useCallback(() => {
    if (doneRef.current) return;
    doneRef.current = true;
    setLeaving(true);
    fadeTimer.current = window.setTimeout(onDone, FADE_MS);
  }, [onDone]);

  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
    const hold = window.setTimeout(finish, reduce ? 400 : HOLD_MS);
    const onKey = (event) => {
      if (event.key === 'Escape' || event.key === 'Enter' || event.key === ' ') finish();
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.clearTimeout(hold);
      window.removeEventListener('keydown', onKey);
      if (fadeTimer.current) window.clearTimeout(fadeTimer.current);
    };
  }, [finish]);

  return (
    <div
      className={`intro ${leaving ? 'leaving' : ''}`}
      onPointerDown={finish}
      role="presentation"
    >
      <div className="intro-glow" aria-hidden="true" />
      <div className="intro-grid" aria-hidden="true" />
      <div className="intro-core">
        <div className="intro-mark">
          <span>T</span>
        </div>
        <h1 className="intro-name">Trae 学习助手</h1>
        <p className="intro-sub">资料驱动 · 引用可溯源 · 本地优先</p>
        <div className="intro-bar">
          <span />
        </div>
      </div>
      <div className="intro-skip">点击任意处跳过</div>
    </div>
  );
}
