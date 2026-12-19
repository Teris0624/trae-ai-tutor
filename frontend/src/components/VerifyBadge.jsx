const META = {
  pass: { className: 'verify pass', label: '引用已校验' },
  warn: { className: 'verify warn', label: '引用需核对' },
  no_context: { className: 'verify no_context', label: '未使用资料' },
};

export default function VerifyBadge({ verification }) {
  if (!verification) return null;
  const current = META[verification.status] || {
    className: 'verify',
    label: verification.status,
  };
  return (
    <div className={current.className}>
      <span>{current.label}</span>
      {verification.invalid?.length > 0 && (
        <span>越界引用：{verification.invalid.join('、')}</span>
      )}
      {verification.unsupported?.length > 0 && (
        <span>待核对结论：{verification.unsupported.length} 条</span>
      )}
    </div>
  );
}
