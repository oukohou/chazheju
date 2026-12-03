"use strict";

function cardElement(tag, text) {
  const element = document.createElement(tag);
  if (typeof text === "string") element.textContent = text;
  return element;
}

function renderCheckResult(container, response) {
  const data = response?.data;
  const verdict = data?.verdict;
  container.replaceChildren();
  if (!response?.ok || typeof verdict?.title !== "string" || !verdict.title.trim() ||
      typeof verdict?.reason !== "string" || !verdict.reason.trim()) {
    container.append(cardElement("h2", "这次核查未完成"),
      cardElement("p", response?.message || data?.summary || "核查服务未返回结论，请稍后再试。"));
    return;
  }
  container.append(cardElement("h2", verdict.title), cardElement("p", verdict.reason));

  const sources = new Map();
  const addSources = list => {
    for (const source of Array.isArray(list) ? list : []) {
      let url;
      try { url = new URL(source?.url); } catch { continue; }
      if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) continue;
      if (!sources.has(url.href)) sources.set(url.href, { source, url });
    }
  };
  addSources(data.sources);
  for (const claim of Array.isArray(data.claims) ? data.claims : []) addSources(claim?.sources);
  addSources(data.assessment?.sources);
  if (!sources.size) return;
  const details = cardElement("details");
  details.append(cardElement("summary", "查看出处（" + sources.size + "）"));
  const list = cardElement("ol");
  for (const { source, url } of sources.values()) {
    const item = cardElement("li");
    const link = cardElement("a", source.title || url.hostname);
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    item.append(link, cardElement("small", url.hostname));
    if (source.snippet) item.append(cardElement("p", source.snippet));
    list.append(item);
  }
  details.append(list);
  container.append(details);
}
