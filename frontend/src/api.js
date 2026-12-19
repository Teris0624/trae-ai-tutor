const BASE = import.meta.env.VITE_API_BASE || '';

async function errorMessage(res) {
  try {
    const data = await res.json();
    if (typeof data.detail === 'string') return data.detail;
    return JSON.stringify(data);
  } catch {
    return `请求失败（HTTP ${res.status}）`;
  }
}

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, options);
  if (!res.ok) throw new Error(await errorMessage(res));
  if (res.status === 204) return null;
  return res.json();
}

function jsonInit(method, body) {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  };
}

export const api = {
  health: () => request('/api/health'),
  getSettings: () => request('/api/settings'),
  updateSettings: (payload) => request('/api/settings', jsonInit('PUT', payload)),

  listDocuments: () => request('/api/documents'),
  uploadDocument(file) {
    const form = new FormData();
    form.append('file', file);
    return request('/api/documents', { method: 'POST', body: form });
  },
  listChunks: (docId, limit = 30) =>
    request(`/api/documents/${docId}/chunks?limit=${limit}`),
  deleteDocument: (docId) =>
    request(`/api/documents/${docId}`, { method: 'DELETE' }),

  listSessions: () => request('/api/sessions'),
  listMessages: (sessionId) => request(`/api/sessions/${sessionId}/messages`),
  deleteSession: (sessionId) =>
    request(`/api/sessions/${sessionId}`, { method: 'DELETE' }),

  summarizeSession: (sessionId) =>
    request(`/api/sessions/${sessionId}/summary`, { method: 'POST' }),
  saveSummary: (payload) => request('/api/summary/save', jsonInit('POST', payload)),

  generateQuiz: (payload) => request('/api/quiz/generate', jsonInit('POST', payload)),
  submitAnswer: (questionId, answer) =>
    request(`/api/quiz/${questionId}/submit`, jsonInit('POST', { answer })),
  reviewDue: (limit = 20) => request(`/api/review/due?limit=${limit}`),
  wrongbook: (limit = 50) => request(`/api/wrongbook?limit=${limit}`),

  listTrees: () => request('/api/trees'),
  createTree: (payload) => request('/api/trees', jsonInit('POST', payload)),
  getTree: (treeId) => request(`/api/trees/${treeId}`),

  listLogs: (limit = 100, offset = 0) =>
    request(`/api/logs?limit=${limit}&offset=${offset}`),
  logsSummary: (days = 7) => request(`/api/logs/summary?days=${days}`),

  webSearch: (q, limit = 8) =>
    request(`/api/web/search?q=${encodeURIComponent(q)}&limit=${limit}`),
  webSummary: (payload) => request('/api/web/summary', jsonInit('POST', payload)),
  webDeep: (payload) => request('/api/web/deep', jsonInit('POST', payload)),

  explorerProjects: () => request('/api/explorer/projects'),
  explorerProject: (id) => request(`/api/explorer/projects/${id}`),
  explorerAsk: (id, payload) =>
    request(`/api/explorer/projects/${id}/ask`, jsonInit('POST', payload)),
  explorerReport: (id) => request(`/api/explorer/projects/${id}/report`),
  deleteExplorerProject: (id) =>
    request(`/api/explorer/projects/${id}`, { method: 'DELETE' }),
  uploadExplorerProject(file) {
    const form = new FormData();
    form.append('file', file);
    return request('/api/explorer/projects', { method: 'POST', body: form });
  },

  listPlugins: () => request('/api/plugins'),  generatePluginExercise: (name, payload) =>
    request(`/api/plugins/${name}/generate`, jsonInit('POST', payload)),
  gradePluginExercise: (name, payload) =>
    request(`/api/plugins/${name}/grade`, jsonInit('POST', payload)),
};

/**
 * 读取后端 SSE 流。事件格式：data: {"type":"token","content":"..."}\n\n
 */
async function streamSSE(path, payload, { signal, onEvent } = {}) {
  const res = await fetch(`${BASE}${path}`, {
    ...jsonInit('POST', payload),
    signal,
  });
  if (!res.ok || !res.body) throw new Error(await errorMessage(res));

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  const handleBlock = (block) => {
    for (const line of block.split(/\r?\n/)) {
      if (!line.startsWith('data:')) continue;
      const raw = line.slice(5).trim();
      if (!raw) continue;
      try {
        onEvent?.(JSON.parse(raw));
      } catch {
        // 忽略无法解析的事件，避免中断整个流
      }
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() ?? '';
    blocks.forEach(handleBlock);
  }
  if (buffer.trim()) handleBlock(buffer);
}

export function streamChat(payload, options) {
  return streamSSE('/api/chat/stream', payload, options);
}

export function streamNodeAsk(nodeId, payload, options) {
  return streamSSE(`/api/trees/nodes/${nodeId}/ask`, payload, options);
}
