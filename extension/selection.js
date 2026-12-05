(() => {
  "use strict";

  const articleBody = [
    ".AnswerItem .RichContent-inner", ".AnswerItem .RichText.ztext",
    ".QuestionHeader-title", ".QuestionRichText", ".QuestionHeader-detail .RichText",
    ".Post-RichText", ".Post-RichTextContainer .RichText"
  ].join(",");
  const excluded = "input,textarea,select,[contenteditable]:not([contenteditable=false]),[role=textbox],.CommentItem,.Comments-container";
  const host = document.createElement("div");
  host.id = "chazheju-reader";
  const shadow = host.attachShadow({ mode: "open" });
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(`
    :host { all: initial !important; position: fixed !important; display: block !important;
      z-index: 2147483647 !important; left: var(--czj-left, 0px) !important;
      top: var(--czj-top, 0px) !important; color-scheme: light;
      font: 14px/1.6 "PingFang SC","Microsoft YaHei",sans-serif !important; }
    * { box-sizing: border-box; }
    button, summary { font: inherit; cursor: pointer; }
    :focus-visible { outline: 3px solid #588caf; outline-offset: 2px; }
    .launch, .handoff { border: 0; border-radius: 5px; background: #235d43; color: white;
      padding: 6px 16px; font-weight: 650; box-shadow: 0 2px 8px #172e2640; }
    .handoff { margin-left: 6px; background: #e7f0e8; color: #235d43; border: 1px solid #b4cbb8; }
    section { position: relative; width: min(376px, calc(100vw - 16px));
      max-height: min(460px,calc(100vh - 16px)); overflow: auto; overscroll-behavior: contain;
      padding: 17px 19px; border: 1px solid #cbd7cc; border-top: 3px solid #235d43;
      border-radius: 6px; background: #fffffc; box-shadow: 0 6px 28px #142b2538;
      color: #142b25; text-align: left; overflow-wrap: anywhere; }
    h2 { margin: 0 22px 6px 0; font: 700 19px/1.45 "Songti SC","Microsoft YaHei",serif; }
    p { margin: 0; white-space: pre-line; }
    .close { position: absolute; right: 7px; top: 7px; width: 28px; height: 28px;
      border: 0; background: transparent; color: #52635a; font-size: 20px; line-height: 1; }
    details { border-top: 1px solid #d8dfd7; margin-top: 12px; padding-top: 8px; }
    summary,a { color: #235d43; }
    summary { font-weight: 600; }
    ol { padding-left: 20px; margin: 9px 0 0; }
    li+li { margin-top: 9px; }
    small { display: block; color: #54675c; }
  `);
  shadow.adoptedStyleSheets = [sheet];

  const launch = cardElement("button", "查这句");
  launch.className = "launch";
  launch.type = "button";
  launch.addEventListener("mousedown", event => event.preventDefault());
  const handoff = cardElement("button", "到榜单核查");
  handoff.className = "handoff";
  handoff.type = "button";
  handoff.title = "在体验页登录后确认是否记入榜单";
  handoff.addEventListener("mousedown", event => event.preventDefault());
  const panel = cardElement("section");
  panel.setAttribute("role", "region");
  panel.setAttribute("aria-label", "查这句核查结果");
  const content = cardElement("div");
  content.setAttribute("aria-live", "polite");
  const close = cardElement("button", "×");
  close.className = "close";
  close.setAttribute("aria-label", "关闭核查卡片");
  close.type = "button";
  panel.append(content, close);

  let active = null;
  let dismissed = null;
  let pendingFrame = 0;
  const asElement = node => node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;

  function sameRange(a, b) {
    return a && b && a.startContainer === b.startContainer && a.startOffset === b.startOffset &&
      a.endContainer === b.endContainer && a.endOffset === b.endOffset;
  }

  function clear() {
    active = null;
    host.remove();
  }
  function dismiss() {
    dismissed = active?.range;
    clear();
  }

  function position() {
    if (!active) return;
    if (location.href !== active.url || !active.body.isConnected ||
        !active.body.contains(active.range.commonAncestorContainer)) return clear();
    const bounds = active.range.getBoundingClientRect();
    if (!bounds.height || bounds.bottom <= 0 || bounds.top >= innerHeight ||
        bounds.right <= 0 || bounds.left >= innerWidth) return clear();
    const box = host.getBoundingClientRect();
    const clamp = (value, maximum) => Math.max(8, Math.min(value, maximum - 8));
    const top = bounds.bottom + 8 + box.height <= innerHeight - 8
      ? bounds.bottom + 8 : bounds.top - box.height - 8;
    host.style.setProperty("--czj-left", clamp(bounds.left, innerWidth - box.width) + "px");
    host.style.setProperty("--czj-top", clamp(top, innerHeight - box.height) + "px");
  }
  function schedulePosition() {
    if (!active || pendingFrame) return;
    pendingFrame = requestAnimationFrame(() => { pendingFrame = 0; position(); });
  }
  new ResizeObserver(schedulePosition).observe(host);

  function readSelection() {
    if (!supportsArticle(location.href) || document.designMode === "on" ||
        document.activeElement?.closest(excluded)) return clear();
    if (document.activeElement === host && active) return;
    const selection = window.getSelection();
    if (!selection || selection.rangeCount !== 1 || selection.isCollapsed) {
      if (!active?.opened) clear();
      return;
    }
    const range = selection.getRangeAt(0);
    const start = asElement(range.startContainer);
    const end = asElement(range.endContainer);
    const body = start?.closest(articleBody);
    if (!body || !body.contains(end) || start.closest(excluded) || end.closest(excluded)) return clear();
    const text = range.toString().trim();
    if (!validSentence(text) || range.cloneContents().querySelector(excluded)) return clear();
    if (sameRange(range, dismissed)) return;
    if (active?.text === text && active.url === location.href && sameRange(range, active.range)) return;
    dismissed = null;
    active = { url: location.href, range: range.cloneRange(), body, text, opened: false };
    shadow.replaceChildren(launch, handoff);
    if (!host.isConnected) document.documentElement.append(host);
    position();
  }

  launch.addEventListener("click", async event => {
    const request = active;
    if (!event.isTrusted || !request || request.opened || location.href !== request.url) return;
    request.opened = true;
    content.replaceChildren(cardElement("h2", "正在核查…"));
    shadow.replaceChildren(panel);
    panel.scrollTop = 0;
    if (event.detail === 0) close.focus({ preventScroll: true });
    position();
    if (active !== request) return;
    let reply;
    try {
      reply = await chrome.runtime.sendMessage({ type: "checkSentence", sentence: request.text });
    } catch { reply = { message: "扩展连接中断，请刷新页面后重试。" }; }
    if (request !== active || location.href !== request.url) return;
    renderCheckResult(content, reply);
    position();
  });
  handoff.addEventListener("click", event => {
    const request = active;
    if (!event.isTrusted || !request || location.href !== request.url) return;
    const target = new URL("https://43.138.157.241/chazheju/");
    const draft = new URLSearchParams({sentence: request.text});
    const source = selectionSource(request.body, request.url);
    if (source) draft.set("source_url", source);
    target.hash = draft.toString();
    window.open(target.href, "_blank", "noopener,noreferrer");
  });
  close.addEventListener("click", dismiss);
  document.addEventListener("selectionchange", readSelection);
  document.addEventListener("pointerdown", event => {
    if (!event.composedPath().includes(host)) {
      dismissed = null;
      clear();
    }
  }, true);
  document.addEventListener("focusin", event => {
    if (event.target instanceof Element && event.target.closest(excluded)) dismiss();
  });
  document.addEventListener("keydown", event => {
    if (!active || event.defaultPrevented || event.isComposing) return;
    if (event.key === "Escape") dismiss();
    if (event.key === "Tab" && !event.shiftKey && !active?.opened && document.activeElement !== host) {
      event.preventDefault();
      launch.focus({ preventScroll: true });
    }
  });
  document.addEventListener("scroll", schedulePosition, { capture: true, passive: true });
  window.addEventListener("resize", schedulePosition);
  const resetPage = () => { dismissed = null; clear(); };
  window.addEventListener("pagehide", resetPage);
  window.addEventListener("popstate", resetPage);
  window.navigation?.addEventListener("currententrychange", resetPage);
})();
