"use strict";

(() => {
  const flow = window.EntityLabFlow;
  const byId = (id) => document.getElementById(id);
  const dialog = byId("flow-dialog");
  let mode = "baseline";
  let trigger = null;
  let backdropPressed = false;
  function render(nextMode) {
    const info = flow.modeInfo(nextMode);
    if (!info) return;
    if (dialog.open) dialog.close();
    mode = nextMode;
    byId("flow-caption").textContent = info.caption;
    byId("flow-board").innerHTML = flow.renderBoard(mode);
    document.querySelectorAll("[data-mode]").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.mode === mode)));
  }
  function openHashSection(hash) {
    const sectionId = flow.modeInfo(hash) ? "pipeline-map" : hash;
    if (!["agent-role", "llm-role", "pipeline-map", "stack", "handoff", "sources", "output-rules"].includes(sectionId)) return;
    byId(sectionId).open = true;
  }
  document.addEventListener("click", (event) => {
    const anchor = event.target.closest('a[href^="#"]');
    if (anchor) openHashSection(anchor.getAttribute("href").slice(1));
  });
  byId("flow-switch").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-mode]");
    if (!button || !flow.modeInfo(button.dataset.mode)) return;
    history.replaceState(null, "", `#${button.dataset.mode}`);
    render(button.dataset.mode);
  });
  window.addEventListener("hashchange", () => {
    const nextMode = location.hash.slice(1);
    if (flow.modeInfo(nextMode)) render(nextMode);
    openHashSection(nextMode);
  });
  byId("main").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-stage], button[data-llm-step], button[data-agent-step], button[data-cascade-step]");
    if (!button || dialog.open) return;
    let detail;
    if (button.hasAttribute("data-cascade-step")) detail = flow.renderCascadeDetail(button.dataset.cascadeStep);
    else if (button.hasAttribute("data-agent-step")) detail = flow.renderAgentDetail(button.dataset.agentStep);
    else if (button.hasAttribute("data-llm-step")) detail = flow.renderLlmDetail(button.dataset.llmStep);
    else detail = flow.renderDetail(mode, button.dataset.stage);
    if (!detail) return;
    trigger = button;
    byId("flow-detail-title").textContent = detail.title;
    byId("flow-detail-subtitle").textContent = detail.subtitle;
    byId("flow-detail-content").innerHTML = detail.body;
    document.documentElement.classList.add("guide-modal-open");
    dialog.showModal();
    byId("flow-detail-content").scrollTop = 0;
  });
  byId("close-flow").addEventListener("click", () => dialog.close());
  dialog.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    const targets = [...dialog.querySelectorAll("button, [href], input, select, textarea, [tabindex]")].filter((element) => element.tabIndex >= 0 && !element.matches(":disabled") && element.getClientRects().length);
    const first = targets[0];
    const last = targets.at(-1);
    if (first && ((event.shiftKey && document.activeElement === first) || (!event.shiftKey && document.activeElement === last))) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    }
  });
  dialog.addEventListener("close", () => {
    byId("flow-detail-content").replaceChildren();
    byId("flow-detail-title").textContent = "";
    byId("flow-detail-subtitle").textContent = "";
    document.documentElement.classList.remove("guide-modal-open");
    backdropPressed = false;
    if (trigger?.isConnected) trigger.focus({ preventScroll: true });
    trigger = null;
  });
  function outside(event) {
    const bounds = dialog.getBoundingClientRect();
    return event.target === dialog && (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom);
  }
  dialog.addEventListener("pointerdown", (event) => { backdropPressed = outside(event); });
  dialog.addEventListener("click", (event) => {
    if (backdropPressed && outside(event)) dialog.close();
    backdropPressed = false;
  });
  byId("stack-content").innerHTML = flow.renderStack();
  byId("llm-flow-content").innerHTML = flow.renderLlmFlow();
  byId("agent-flow-content").innerHTML = flow.renderAgentFlow();
  byId("cascade-flow-content").innerHTML = flow.renderCascadeFlow();
  byId("flow-share-warning").hidden = document.querySelector('meta[name="entitylab-access-mode"]')?.content !== "password";
  render(flow.modeInfo(location.hash.slice(1)) ? location.hash.slice(1) : "baseline");
  openHashSection(location.hash.slice(1));
})();
