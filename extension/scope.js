"use strict";

function supportsArticle(address) {
  try {
    const url = new URL(address);
    return (url.origin === "https://www.zhihu.com" &&
      /^\/question\/\d+(?:\/answer\/\d+)?\/?$/.test(url.pathname)) ||
      (url.origin === "https://zhuanlan.zhihu.com" && /^\/p\/\d+\/?$/.test(url.pathname));
  } catch {
    return false;
  }
}

function canonicalArticleUrl(address, base) {
  try {
    const url = new URL(address, base);
    const isAnswer = url.origin === "https://www.zhihu.com" &&
      /^\/question\/\d+\/answer\/\d+\/?$/.test(url.pathname);
    const isColumn = url.origin === "https://zhuanlan.zhihu.com" &&
      /^\/p\/\d+\/?$/.test(url.pathname);
    if ((!isAnswer && !isColumn) || url.username || url.password) return "";
    return url.origin + url.pathname.replace(/\/$/, "");
  } catch {
    return "";
  }
}

function selectionSource(body, address) {
  const answer = body.closest(".AnswerItem");
  if (!answer) return body.closest(".Post-RichText, .Post-RichTextContainer") ? canonicalArticleUrl(address) : "";
  const candidates = answer.querySelectorAll('meta[itemprop="url"],link[itemprop="url"],a.ContentItem-time[href],.ContentItem-time a[href]');
  for (const node of candidates) {
    if (node.closest(".AnswerItem") !== answer) continue;
    const canonical = canonicalArticleUrl(node.getAttribute("content") || node.getAttribute("href"), address);
    if (canonical.includes("/answer/")) return canonical;
  }
  const question = new URL(address).pathname.match(/^\/question\/(\d+)(?:\/|$)/);
  const answerId = answer.getAttribute("name") || answer.getAttribute("data-answer-id");
  if (question && /^\d+$/.test(answerId || "")) return "https://www.zhihu.com/question/" + question[1] + "/answer/" + answerId;
  return "";
}

function validSentence(text) {
  return typeof text === "string" && text.length <= 1000 &&
    text.trim().length > 0 && Array.from(text).length <= 500;
}
