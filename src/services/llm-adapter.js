'use strict';

/**
 * 大模型供应商适配层（占位版）
 *
 * 主协议：OpenAI Chat Completions（W1）
 * 兼容供应商：DeepSeek / GLM / 豆包 / Kimi / 百炼 / SiliconFlow / OpenRouter 等
 *
 * ⚠️ 当前仅定义数据结构与方法签名，不发起真实 HTTP 请求。
 *    具体调用、流式聚合、重试与错误提示由 P1（编排内核）/ P2（分解 Agent）后续实现。
 */

class ProviderError extends Error {
  constructor(message, statusCode = null) {
    super(message);
    this.name = 'ProviderError';
    this.statusCode = statusCode;
  }
}

/**
 * Message: { role: 'system'|'user'|'assistant'|'tool', content: string,
 *            toolCalls?: ToolCall[], toolCallId?: string }
 * ToolCall: { id: string, name: string, args: object }
 * GenParams: { model: string, temperature?: number, maxTokens?: number, stop?: string|string[] }
 * StreamEvent: { kind: 'text_delta'|'tool_call_delta'|'usage'|'done',
 *                text?: string, toolName?: string, usage?: Usage, message?: Message }
 * Usage: { inputTokens: number, outputTokens: number }
 */

class ProtocolAdapter {
  constructor({ baseUrl = '', apiKey = null, headers = {}, timeoutS = 30 } = {}) {
    this.baseUrl = baseUrl;
    this.apiKey = apiKey;
    this.extraHeaders = headers;
    this.timeoutS = timeoutS;
  }

  get protocol() {
    return 'base';
  }

  /** 非流式对话，返回完整 Message。 */
  async chat(messages, tools, params) {
    throw new ProviderError('ProtocolAdapter.chat 尚未实现');
  }

  /** 流式对话，逐块 yield StreamEvent，最后 yield done 事件。 */
  async *stream(messages, tools, params) {
    throw new ProviderError('ProtocolAdapter.stream 尚未实现');
  }

  /** 把流式拼接出的 arguments 字符串安全解析为对象。 */
  static parseJsonArgs(raw) {
    if (!raw) return {};
    try {
      return JSON.parse(raw);
    } catch {
      return {};
    }
  }
}

/** OpenAI Chat Completions 兼容适配器（W1 主协议）。 */
class OpenAIChatAdapter extends ProtocolAdapter {
  constructor(options) {
    super(options);
  }

  get protocol() {
    return 'openai_chat';
  }

  // 后续实现（对齐 Python 版）：
  //   _url(path) / _headers() / _payload(messages, tools, params, stream)
  //   chat() 带一次重试；stream() 逐块聚合 tool_calls 并发出 usage / done 事件
}

/** 拉取模型列表，返回 [{ id, owned_by, created }]，供应商不支持时抛 ProviderError。 */
async function listModels(baseUrl, apiKey, headers, timeoutS = 30) {
  throw new ProviderError('listModels 尚未实现');
}

/** 连接自检：有 modelName 时真发一次短对话，否则拉取模型列表。 */
async function testConnection(baseUrl, apiKey, headers, timeoutS = 30, modelName = null) {
  throw new ProviderError('testConnection 尚未实现');
}

module.exports = {
  ProviderError,
  ProtocolAdapter,
  OpenAIChatAdapter,
  listModels,
  testConnection,
};
