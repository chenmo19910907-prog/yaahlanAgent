/**
 * Markdown 渲染：marked 解析、问答概述整理、链接新窗口打开。
 */
(function webAgentMarkdownModule(global) {
  const markdownRenderCache = new Map();
  const MARKDOWN_CACHE_LIMIT = 256;

  function withLinksOpenInNewTab(html) {
    return (html || '').replace(/<a\b([^>]*?)>/gi, (match, attrs) => {
      if (/\btarget\s*=/.test(attrs)) return match;
      return `<a${attrs} target="_blank" rel="noopener noreferrer">`;
    });
  }

  function normalizeQaSummaryMarkdown(text) {
    const raw = String(text || '');
    if (!/问答概述/.test(raw)) return raw;
    const combinedRe = /^(\d+)\.\s*(?:\*\*)?\s*问(?:\*\*)?[：:]\s*(.+?)\s+(?:\*\*)?答(?:\*\*)?[：:]\s*(.+?)\s*$/;
    const splitQuestionRe = /^(\d+)\.\s*\*\*问\*\*[：:]\s*(.+?)\s*$/;
    const splitAnswerRe = /^\s*\*\*答\*\*[：:]\s*(.+?)\s*$/;
    const lines = raw.replace(/\r\n/g, '\n').split('\n');
    const out = [];
    let pendingQ = null;
    const flushPending = () => {
      if (!pendingQ) return;
      out.push(`**${pendingQ.num}. 问**：${pendingQ.q}`, '', `**答**：（无回答）`);
      pendingQ = null;
    };
    const emitPair = (num, q, a) => {
      out.push(`**${num}. 问**：${q}`, '', `**答**：${a}`);
    };
    for (const line of lines) {
      if (!line.trim()) {
        if (!pendingQ) out.push(line);
        continue;
      }
      const combined = line.match(combinedRe);
      if (combined) {
        flushPending();
        emitPair(combined[1], combined[2].trim(), combined[3].trim());
        continue;
      }
      const splitQ = line.match(splitQuestionRe);
      if (splitQ) {
        flushPending();
        pendingQ = { num: splitQ[1], q: splitQ[2].trim() };
        continue;
      }
      const splitA = line.match(splitAnswerRe);
      if (splitA && pendingQ) {
        emitPair(pendingQ.num, pendingQ.q, splitA[1].trim());
        pendingQ = null;
        continue;
      }
      flushPending();
      out.push(line);
    }
    flushPending();
    return out.join('\n');
  }

  function renderMarkdown(text, options = {}) {
    const { streaming = false } = options;
    const raw = normalizeQaSummaryMarkdown(String(text || ''));
    if (!streaming && raw) {
      const cached = markdownRenderCache.get(raw);
      if (cached) return cached;
    }
    let html;
    try {
      if (typeof marked === 'undefined') {
        html = `<div class="markdown-body">${raw.replace(/</g, '&lt;').replace(/\n/g, '<br>')}</div>`;
      } else {
        const parseOpts = { gfm: true, breaks: !!streaming };
        if (typeof marked?.use === 'function') {
          marked.use(parseOpts);
        } else if (marked?.setOptions) {
          marked.setOptions(parseOpts);
        }
        html = `<div class="markdown-body">${withLinksOpenInNewTab(marked.parse(raw))}</div>`;
      }
    } catch (_err) {
      html = `<div class="markdown-body">${raw.replace(/</g, '&lt;').replace(/\n/g, '<br>')}</div>`;
    }
    if (!streaming && raw) {
      markdownRenderCache.set(raw, html);
      while (markdownRenderCache.size > MARKDOWN_CACHE_LIMIT) {
        const oldest = markdownRenderCache.keys().next().value;
        markdownRenderCache.delete(oldest);
      }
    }
    return html;
  }

  global.WebAgentMarkdown = {
    withLinksOpenInNewTab,
    normalizeQaSummaryMarkdown,
    renderMarkdown,
  };
})(window);
