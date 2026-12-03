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

function validSentence(text) {
  return typeof text === "string" && text.length <= 1000 &&
    text.trim().length > 0 && Array.from(text).length <= 500;
}
