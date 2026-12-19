#!/usr/bin/env node
/**
 * AI Tutor MCP 服务（零依赖，stdio 传输）。
 *
 * 将本机运行的 AI Tutor 后端（默认自动探测 http://127.0.0.1:8865-8884 与 8000）
 * 封装为标准 MCP 工具，供任意支持 MCP 的客户端调用：
 * Claude Desktop / Claude Code / Cursor / Codex / Trae / 其他 MCP 客户端。
 *
 * 可用环境变量（任选其一）：
 *   AI_TUTOR_API      指定后端地址，例如 http://127.0.0.1:8865
 *   TRAE_TUTOR_API    兼容旧配置的后端地址变量
 */

import { readFileSync } from 'node:fs';
import { basename, resolve as resolvePath } from 'node:path';
import { createInterface } from 'node:readline';

const SERVER_NAME = 'ai-tutor';
const SERVER_VERSION = '1.1.0';
const REQUEST_TIMEOUT = 180_000;
const STREAM_TIMEOUT = 300_000;

const apiOverride = process.env.AI_TUTOR_API || process.env.TRAE_TUTOR_API;
const bases = [];
if (apiOverride) bases.push(apiOverride.replace(/\/+$/, ''));
for (let port = 8865; port <= 8884; port += 1) bases.push(`http://127.0.0.1:${port}`);
bases.push('http://127.0.0.1:8000');

let activeBase = null;

class TutorError extends Error {}

function log(...args) {
  process.stderr.write(`[ai-tutor] ${args.join(' ')}\n`);
}

function offlineHint() {
  return (
    '无法连接本地 AI Tutor 服务。请先启动 AI Tutor 本地服务（桌面版 exe、启动脚本或源码方式），' +
    `确认已监听本机端口（默认 ${bases[0]}），再重试。`
  );
}

async function resolveBase() {
  if (activeBase) return activeBase;
  for (const base of bases) {
    try {
      const res = await fetch(`${base}/api/health`, { signal: AbortSignal.timeout(1200) });
      if (!res.ok) continue;
      const data = await res.json();
      if (data && typeof data === 'object' && 'vector_backend' in data) {
        activeBase = base;
        log(`已连接后端 ${base}`);
        return base;
      }
    } catch {
      /* 尝试下一个候选端口 */
    }
  }
  throw new TutorError(offlineHint());
}

function buildUrl(path, query) {
  const url = new URL(path, 'http://placeholder');
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== '') {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return `${url.pathname}${url.search}`;
}

async function request(path, { method = 'GET', body, query, timeout = REQUEST_TIMEOUT, rawBody } = {}) {
  const base = await resolveBase();
  const headers = {};
  let payload;
  if (rawBody !== undefined) {
    payload = rawBody;
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(base + buildUrl(path, query), {
      method,
      headers,
      body: payload,
      signal: AbortSignal.timeout(timeout),
    });
  } catch (err) {
    activeBase = null;
    throw new TutorError(`${offlineHint()}（原始错误：${err.message}）`);
  }
  const text = await res.text();
  let data = text;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    /* 保留纯文本响应 */
  }
  if (!res.ok) {
    const detail = data && typeof data === 'object' && data.detail ? data.detail : text || res.statusText;
    throw new TutorError(`接口 ${path} 返回 ${res.status}：${detail}`);
  }
  return data;
}

/** 聚合 /api/chat/stream 与 /api/trees/nodes/{id}/ask 的 SSE 输出。 */
async function streamAnswer(path, body) {
  const base = await resolveBase();
  let res;
  try {
    res = await fetch(base + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body ?? {}),
      signal: AbortSignal.timeout(STREAM_TIMEOUT),
    });
  } catch (err) {
    activeBase = null;
    throw new TutorError(`${offlineHint()}（原始错误：${err.message}）`);
  }
  if (!res.ok) {
    const text = await res.text();
    let detail = text;
    try {
      const parsed = JSON.parse(text);
      if (parsed && parsed.detail) detail = parsed.detail;
    } catch {
      /* 忽略非 JSON 错误体 */
    }
    throw new TutorError(`接口 ${path} 返回 ${res.status}：${detail}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let answer = '';
  let sources = [];
  let sessionId = null;
  let verification = null;
  let failure = null;

  const handleEvent = (payloadText) => {
    let event;
    try {
      event = JSON.parse(payloadText);
    } catch {
      return;
    }
    switch (event.type) {
      case 'meta':
        sessionId = event.session_id ?? sessionId;
        break;
      case 'sources':
        sources = Array.isArray(event.items) ? event.items : [];
        break;
      case 'token':
        answer += event.content ?? '';
        break;
      case 'verify':
        verification = event.data ?? null;
        break;
      case 'error':
        failure = event.message || '模型调用失败';
        break;
      default:
        break;
    }
  };

  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf('\n\n');
    while (boundary !== -1) {
      const chunk = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      for (const line of chunk.split('\n')) {
        if (!line.startsWith('data:')) continue;
        const payloadText = line.slice(5).trim();
        if (payloadText) handleEvent(payloadText);
      }
      boundary = buffer.indexOf('\n\n');
    }
  }

  if (failure) throw new TutorError(`答疑失败：${failure}`);
  if (!answer.trim()) throw new TutorError('模型没有返回内容，请重试');
  return {
    session_id: sessionId,
    answer: answer.trim(),
    sources,
    verification,
  };
}

const TOOLS = [
  {
    name: 'health',
    description: '检查本地 AI Tutor 服务是否可用，返回向量库后端、可用模型提供方与联网搜索状态。调用其他工具前可先自查。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'list_documents',
    description: '列出资料库中已上传的资料及其解析状态（pending/processing/ready/failed），用于选择 doc_ids。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'upload_document',
    description: '把本地 PDF 或 DOCX 文件上传到学习助手的资料库，上传后会自动解析入库。',
    inputSchema: {
      type: 'object',
      properties: {
        path: { type: 'string', description: '本地文件的绝对路径，仅支持 .pdf / .docx' },
      },
      required: ['path'],
      additionalProperties: false,
    },
  },
  {
    name: 'ask',
    description:
      '基于资料库回答学习问题，自动检索资料片段并给出引用来源。mode：explain（讲解，默认）、socratic（苏格拉底式反问）、selftest（自测式提问）。web_search=true 时先联网搜索实时资料，再结合资料回答。',
    inputSchema: {
      type: 'object',
      properties: {
        question: { type: 'string', description: '要问的问题' },
        mode: { type: 'string', enum: ['explain', 'socratic', 'selftest'], description: '答疑模式，默认 explain' },
        session_id: { type: 'string', description: '可选，继续已有会话以保留上下文' },
        doc_ids: {
          type: 'array',
          items: { type: 'string' },
          description: '可选，仅在这些资料中检索',
        },
        web_search: {
          type: 'boolean',
          description: '可选，true 时先联网搜索实时资料再回答（使用 [W#] 引用）',
        },
      },
      required: ['question'],
      additionalProperties: false,
    },
  },
  {
    name: 'generate_quiz',
    description: '基于所选资料生成练习题（单选/简答），返回题目与 question id，供 submit_answer 使用。',
    inputSchema: {
      type: 'object',
      properties: {
        doc_ids: { type: 'array', items: { type: 'string' }, description: '出题资料 id 列表，至少一个' },
        count: { type: 'integer', minimum: 1, maximum: 10, description: '题目数量，默认 5' },
        difficulty: { type: 'integer', minimum: 1, maximum: 3, description: '难度 1-3，默认 2' },
      },
      required: ['doc_ids'],
      additionalProperties: false,
    },
  },
  {
    name: 'submit_answer',
    description: '提交学生对某道题的回答，返回得分、反馈、关键点与下一次复习时间（SM-2 调度）。',
    inputSchema: {
      type: 'object',
      properties: {
        question_id: { type: 'string', description: '题目 id（来自 generate_quiz 或 due_reviews）' },
        answer: { type: 'string', description: '学生作答内容；单选题填选项字母，如 A' },
      },
      required: ['question_id', 'answer'],
      additionalProperties: false,
    },
  },
  {
    name: 'due_reviews',
    description: '列出今天到期需要复习的题目，用于制定复习计划。',
    inputSchema: {
      type: 'object',
      properties: {
        limit: { type: 'integer', minimum: 1, maximum: 100, description: '最多返回多少条，默认 20' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'wrongbook',
    description: '查看错题本：返回反复答错（lapses>0）的题目，便于针对性巩固。',
    inputSchema: {
      type: 'object',
      properties: {
        limit: { type: 'integer', minimum: 1, maximum: 200, description: '最多返回多少条，默认 50' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'create_tree',
    description: '按主题生成问题树（6-12 个节点、可到 3 层），返回树 id 与节点 id，便于逐个追问。',
    inputSchema: {
      type: 'object',
      properties: {
        topic: { type: 'string', description: '学习主题' },
        depth: { type: 'integer', minimum: 1, maximum: 3, description: '树的层数，默认 2' },
      },
      required: ['topic'],
      additionalProperties: false,
    },
  },
  {
    name: 'ask_tree_node',
    description: '针对问题树中的某个节点提问，返回讲解与引用来源，并把节点标记为已探索。',
    inputSchema: {
      type: 'object',
      properties: {
        node_id: { type: 'string', description: '问题树节点 id（来自 create_tree）' },
        mode: { type: 'string', enum: ['explain', 'socratic', 'selftest'], description: '答疑模式，默认 explain' },
        session_id: { type: 'string', description: '可选，继续已有会话' },
      },
      required: ['node_id'],
      additionalProperties: false,
    },
  },
  {
    name: 'generate_code_exercise',
    description: '生成一道 Python 代码习题（含题干、初始代码、测试用例），用于上机练习。',
    inputSchema: {
      type: 'object',
      properties: {
        topic: { type: 'string', description: '代码练习主题，例如「列表推导式」「二分查找」' },
        doc_id: { type: 'string', description: '可选，用某份资料作为出题上下文' },
      },
      required: ['topic'],
      additionalProperties: false,
    },
  },
  {
    name: 'grade_code',
    description: '在本地受限子进程中运行学生代码并逐条对比测试用例，返回通过情况与反馈。',
    inputSchema: {
      type: 'object',
      properties: {
        exercise: {
          type: 'object',
          description: 'generate_code_exercise 返回的习题对象（需要包含 language 与 test_cases）',
        },
        code: { type: 'string', description: '学生提交的 Python 代码' },
      },
      required: ['exercise', 'code'],
      additionalProperties: false,
    },
  },
  {
    name: 'summarize_session',
    description:
      '把一段答疑会话总结成结构化知识点（标题、概括、知识点列表、关键词），并返回可直接入库的 Markdown 正文。',
    inputSchema: {
      type: 'object',
      properties: {
        session_id: { type: 'string', description: '会话 id（ask 返回的 session_id）' },
      },
      required: ['session_id'],
      additionalProperties: false,
    },
  },
  {
    name: 'save_summary',
    description:
      '把 summarize_session 的结果写入知识库，生成一篇「对话总结」文档，之后答疑可以检索到这些知识点。',
    inputSchema: {
      type: 'object',
      properties: {
        title: { type: 'string', description: '总结标题' },
        content: { type: 'string', description: 'summarize_session 返回的 content 原文' },
        session_id: { type: 'string', description: '可选，来源会话 id' },
      },
      required: ['title', 'content'],
      additionalProperties: false,
    },
  },
  {
    name: 'study_logs',
    description:
      '查看最近的学习日志：答疑、出题、判分、总结入库、项目探索等都会自动记录。',
    inputSchema: {
      type: 'object',
      properties: {
        limit: { type: 'integer', minimum: 1, maximum: 200, description: '最多返回多少条，默认 30' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'study_summary',
    description:
      '今日学习概览与遗忘曲线提醒：今天的学习记录数、答题数、平均分，以及到期需要复习的题目数量。',
    inputSchema: {
      type: 'object',
      properties: {
        days: { type: 'integer', minimum: 1, maximum: 30, description: '统计最近多少天的活动量，默认 7' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'explorer_projects',
    description: '列出探索者模式里已上传的项目及其文件数量，用于选择 project_id。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'explore_project',
    description:
      '在指定项目内提问，AI 会带上相关文件内容作答（结论 / 依据 / 下一步），并自动记录一步探索过程。',
    inputSchema: {
      type: 'object',
      properties: {
        project_id: { type: 'string', description: '项目 id（来自 explorer_projects）' },
        question: { type: 'string', description: '关于这个项目的问题' },
      },
      required: ['project_id', 'question'],
      additionalProperties: false,
    },
  },
  {
    name: 'explorer_report',
    description: '导出某个项目的探索报告 Markdown 全文（项目结构、全部探索记录、涉及文件统计）。',
    inputSchema: {
      type: 'object',
      properties: {
        project_id: { type: 'string', description: '项目 id' },
      },
      required: ['project_id'],
      additionalProperties: false,
    },
  },
  {
    name: 'explorer_upload',
    description: '把本地的 zip 项目包上传到探索者模式，自动解压并建立文件树。',
    inputSchema: {
      type: 'object',
      properties: {
        path: { type: 'string', description: '本地 .zip 文件的绝对路径' },
      },
      required: ['path'],
      additionalProperties: false,
    },
  },
  {
    name: 'web_search',
    description:
      '联网搜索实时网页资料（Bing / 360，免 Key），返回标题、链接、摘要与正文节选；summarize=true 时由 AI 基于搜索结果总结回答（带 [W#] 引用）；deep=true 时执行深度搜索：自动改写问题、多轮补搜、合并去重并汇总回答（耗时更长）。',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string', description: '搜索关键词或问题' },
        summarize: {
          type: 'boolean',
          description: '可选，true 时让 AI 基于搜索结果总结回答，默认 false 只返回搜索结果',
        },
        deep: {
          type: 'boolean',
          description: '可选，true 时执行深度搜索（改写 + 多轮补搜 + 汇总），默认 false',
        },
        rounds: {
          type: 'integer',
          minimum: 1,
          maximum: 3,
          description: '可选，深度搜索的检索轮数（deep=true 时生效），默认 2',
        },
        limit: {
          type: 'integer',
          minimum: 1,
          maximum: 15,
          description: '可选，返回结果条数，默认 8（summarize=false 或 deep=true 时生效）',
        },
      },
      required: ['query'],
      additionalProperties: false,
    },
  },
];

function asJsonText(data) {
  return typeof data === 'string' ? data : JSON.stringify(data, null, 2);
}

function ok(data) {
  return { content: [{ type: 'text', text: asJsonText(data) }] };
}

function fail(message) {
  return { content: [{ type: 'text', text: message }], isError: true };
}

function requireString(args, key) {
  const value = args?.[key];
  if (typeof value !== 'string' || !value.trim()) {
    throw new TutorError(`参数 ${key} 必须是非空字符串`);
  }
  return value;
}

async function dispatch(name, args = {}) {
  switch (name) {
    case 'health':
      return request('/api/health');
    case 'list_documents':
      return request('/api/documents');
    case 'upload_document': {
      const filePath = resolvePath(requireString(args, 'path'));
      const lower = filePath.toLowerCase();
      if (!lower.endsWith('.pdf') && !lower.endsWith('.docx')) {
        throw new TutorError('仅支持上传 .pdf 或 .docx 文件');
      }
      let buffer;
      try {
        buffer = readFileSync(filePath);
      } catch (err) {
        throw new TutorError(`读取文件失败：${err.message}`);
      }
      const form = new FormData();
      form.append('file', new Blob([buffer]), basename(filePath));
      return request('/api/documents', { method: 'POST', rawBody: form });
    }
    case 'ask': {
      const question = requireString(args, 'question');
      const payload = { question };
      if (args.mode) payload.mode = args.mode;
      if (args.session_id) payload.session_id = args.session_id;
      if (Array.isArray(args.doc_ids) && args.doc_ids.length) payload.doc_ids = args.doc_ids;
      if (args.web_search === true) payload.web_search = true;
      return streamAnswer('/api/chat/stream', payload);
    }
    case 'generate_quiz': {
      const docIds = Array.isArray(args.doc_ids) ? args.doc_ids.filter(Boolean) : [];
      if (!docIds.length) throw new TutorError('请先通过 list_documents 选择出题资料 doc_ids');
      const payload = { doc_ids: docIds };
      if (args.count !== undefined) payload.count = args.count;
      if (args.difficulty !== undefined) payload.difficulty = args.difficulty;
      return request('/api/quiz/generate', { method: 'POST', body: payload });
    }
    case 'submit_answer': {
      const questionId = requireString(args, 'question_id');
      const answer = requireString(args, 'answer');
      return request(`/api/quiz/${encodeURIComponent(questionId)}/submit`, {
        method: 'POST',
        body: { answer },
      });
    }
    case 'due_reviews':
      return request('/api/review/due', { query: { limit: args.limit } });
    case 'wrongbook':
      return request('/api/wrongbook', { query: { limit: args.limit } });
    case 'create_tree': {
      const topic = requireString(args, 'topic');
      const payload = { topic };
      if (args.depth !== undefined) payload.depth = args.depth;
      return request('/api/trees', { method: 'POST', body: payload });
    }
    case 'ask_tree_node': {
      const nodeId = requireString(args, 'node_id');
      const payload = {};
      if (args.mode) payload.mode = args.mode;
      if (args.session_id) payload.session_id = args.session_id;
      return streamAnswer(`/api/trees/nodes/${encodeURIComponent(nodeId)}/ask`, payload);
    }
    case 'generate_code_exercise': {
      const topic = requireString(args, 'topic');
      const payload = { topic };
      if (args.doc_id) payload.doc_id = args.doc_id;
      return request('/api/plugins/code_quiz/generate', { method: 'POST', body: payload });
    }
    case 'grade_code': {
      const exercise = args.exercise;
      if (!exercise || typeof exercise !== 'object') {
        throw new TutorError('参数 exercise 必须是 generate_code_exercise 返回的习题对象');
      }
      return request('/api/plugins/code_quiz/grade', {
        method: 'POST',
        body: { exercise, code: typeof args.code === 'string' ? args.code : '' },
      });
    }
    case 'summarize_session':
      return request(
        `/api/sessions/${encodeURIComponent(requireString(args, 'session_id'))}/summary`,
        { method: 'POST' }
      );
    case 'save_summary': {
      const title = requireString(args, 'title');
      const content = requireString(args, 'content');
      const payload = { title, content };
      if (args.session_id) payload.session_id = args.session_id;
      return request('/api/summary/save', { method: 'POST', body: payload });
    }
    case 'study_logs':
      return request('/api/logs', { query: { limit: args.limit ?? 30 } });
    case 'study_summary':
      return request('/api/logs/summary', { query: { days: args.days } });
    case 'explorer_projects':
      return request('/api/explorer/projects');
    case 'explore_project': {
      const projectId = requireString(args, 'project_id');
      const question = requireString(args, 'question');
      return request(`/api/explorer/projects/${encodeURIComponent(projectId)}/ask`, {
        method: 'POST',
        body: { question },
      });
    }
    case 'explorer_report': {
      const projectId = requireString(args, 'project_id');
      return request(`/api/explorer/projects/${encodeURIComponent(projectId)}/report`);
    }
    case 'explorer_upload': {
      const filePath = resolvePath(requireString(args, 'path'));
      if (!filePath.toLowerCase().endsWith('.zip')) {
        throw new TutorError('仅支持 .zip 项目压缩包');
      }
      let buffer;
      try {
        buffer = readFileSync(filePath);
      } catch (err) {
        throw new TutorError(`读取文件失败：${err.message}`);
      }
      const form = new FormData();
      form.append('file', new Blob([buffer]), basename(filePath));
      return request('/api/explorer/projects', { method: 'POST', rawBody: form });
    }
    case 'web_search': {
      const query = requireString(args, 'query');
      if (args.deep === true) {
        const payload = { query };
        if (args.limit !== undefined) payload.limit = args.limit;
        if (args.rounds !== undefined) payload.rounds = args.rounds;
        return request('/api/web/deep', { method: 'POST', body: payload, timeout: STREAM_TIMEOUT });
      }
      if (args.summarize === true) {
        return request('/api/web/summary', { method: 'POST', body: { query } });
      }
      return request('/api/web/search', { query: { q: query, limit: args.limit ?? 8 } });
    }
    default:
      throw new TutorError(`未知工具：${name}`);
  }
}

function send(message) {
  process.stdout.write(`${JSON.stringify(message)}\n`);
}

function sendResult(id, result) {
  send({ jsonrpc: '2.0', id, result });
}

function sendError(id, code, message) {
  send({ jsonrpc: '2.0', id, error: { code, message } });
}

async function handleMessage(message) {
  if (!message || typeof message !== 'object' || message.jsonrpc !== '2.0') return;
  const { id, method, params } = message;
  const isNotification = id === undefined || id === null;

  if (isNotification) {
    if (method === 'notifications/initialized' || method === 'notifications/cancelled') {
      log(`收到通知 ${method}`);
    }
    return;
  }

  switch (method) {
    case 'initialize': {
      const requested = params?.protocolVersion;
      sendResult(id, {
        protocolVersion: typeof requested === 'string' ? requested : '2025-06-18',
        capabilities: { tools: { listChanged: false } },
        serverInfo: { name: SERVER_NAME, version: SERVER_VERSION },
        instructions:
          '本地 AI Tutor 的学习工具（资料答疑、出题复习、问题树、代码题、学习日志、项目探索、联网/深度搜索）。需要先启动本地 AI Tutor 服务（默认 127.0.0.1:8865，自动探测 8865-8884）。',
      });
      return;
    }
    case 'ping':
      sendResult(id, {});
      return;
    case 'tools/list':
      sendResult(id, { tools: TOOLS });
      return;
    case 'tools/call': {
      const name = params?.name;
      try {
        if (!TOOLS.some((tool) => tool.name === name)) {
          sendResult(id, fail(`未知工具：${name}`));
          return;
        }
        const data = await dispatch(name, params?.arguments || {});
        sendResult(id, ok(data));
      } catch (err) {
        const messageText = err instanceof TutorError ? err.message : `工具执行失败：${err.message}`;
        log(`${name} 失败：${messageText}`);
        sendResult(id, fail(messageText));
      }
      return;
    }
    case 'resources/list':
      sendResult(id, { resources: [] });
      return;
    case 'resources/templates/list':
      sendResult(id, { resourceTemplates: [] });
      return;
    case 'prompts/list':
      sendResult(id, { prompts: [] });
      return;
    default:
      sendError(id, -32601, `不支持的方法：${method}`);
  }
}

let queue = Promise.resolve();

const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });

rl.on('line', (line) => {
  const text = line.trim();
  if (!text) return;
  let message;
  try {
    message = JSON.parse(text);
  } catch {
    log('收到无法解析的消息，已忽略');
    return;
  }
  queue = queue
    .then(() => handleMessage(message))
    .catch((err) => log(`处理消息出错：${err.message}`));
});

rl.on('close', async () => {
  // 等待已排队的请求处理完（最多 20 秒），避免丢弃响应
  await Promise.race([
    queue.catch(() => {}),
    new Promise((resolve) => setTimeout(resolve, 20_000)),
  ]);
  log('stdin 已关闭，退出');
  process.exit(0);
});

process.on('uncaughtException', (err) => {
  log(`未捕获异常：${err.stack || err.message}`);
});
process.on('unhandledRejection', (err) => {
  log(`未处理的 Promise 拒绝：${err?.message || err}`);
});

log(`MCP 服务已启动（v${SERVER_VERSION}），候选后端：${bases.length} 个`);
