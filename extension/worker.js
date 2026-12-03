"use strict";
importScripts("scope.js");

const CHECK_ENDPOINT = "https://43.138.157.241/chazheju/api/check";

async function checkSentence(sentence) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 45000);
  try {
    const response = await fetch(CHECK_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      credentials: "omit",
      redirect: "error",
      referrerPolicy: "no-referrer",
      cache: "no-store",
      body: JSON.stringify({ sentence }),
      signal: controller.signal
    });
    const data = await response.json().catch(() => null);
    return { ok: response.ok, status: response.status, data };
  } catch {
    return { ok: false, message: controller.signal.aborted
      ? "后台未及时返回结果，请稍后重试。" : "无法连接核查服务，请检查网络后重试。" };
  } finally {
    clearTimeout(timer);
  }
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (sender.id !== chrome.runtime.id || !sender.tab || sender.frameId !== 0 ||
      !supportsArticle(sender.url) || message?.type !== "checkSentence" ||
      !validSentence(message.sentence)) return false;

  checkSentence(message.sentence.trim()).then(reply);
  return true;
});
