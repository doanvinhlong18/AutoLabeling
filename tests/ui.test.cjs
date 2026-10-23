"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const core = require("../ui/core.js");
const createDemo = require("../ui/demo.js");
const pairView = require("../ui/pair-view.js");
const dataGuide = require("../ui/data-guide.js");
const flow = require("../ui/flow.js");

test("flow separates implemented baseline from target architecture without executing pipeline", () => {
  assert.equal(flow.modeInfo("baseline").stages.length, 9);
  assert.equal(flow.modeInfo("target").stages.length, 10);
  for (const mode of ["baseline", "target"]) {
    const info = flow.modeInfo(mode);
    const board = flow.renderBoard(mode);
    assert.equal(new Set(info.stages.map((stage) => stage.id)).size, info.stages.length);
    assert.equal((board.match(/data-stage=/g) || []).length, info.stages.length);
    assert.equal((board.match(/aria-haspopup="dialog"/g) || []).length, info.stages.length);
    assert.doesNotMatch(board, /<details|<table|<pre|<script/);
    for (const stage of info.stages) {
      assert.ok(stage.tech.length && stage.inputs.length && stage.outputs.length && stage.work.length && stage.gates.length && stage.caution);
      const detail = flow.renderDetail(mode, stage.id);
      for (const heading of ["Input · nhận gì?", "Output · bàn giao gì?", "Gate · điều kiện chuyển bước", "Ranh giới & lưu ý"]) assert.ok(detail.body.includes(heading));
      for (const value of [...stage.tech, ...stage.inputs.flat(), ...stage.outputs.flat()]) assert.ok(detail.body.includes(core.escapeHtml(value)));
      assert.ok(detail.subtitle.includes(info.name));
    }
  }
  assert.match(flow.getStage("baseline", "B5").caution, /chưa hybrid\/embedding\/reranker/);
  assert.match(flow.getStage("baseline", "B6").outputs.flat().join(" "), /label_status=unlabeled, label=null/);
  assert.match(flow.getStage("target", "L2").caution, /không phải Elasticsearch\/vector/);
  assert.match(flow.getStage("target", "L5").caution, /chưa có gold\/labels\/splits/);
  assert.match(flow.getStage("target", "L8").caution, /không phải FastAPI inference/);
  assert.match(flow.renderBoard("target"), /L9 → L4/);
  assert.match(flow.renderStack(), /Baseline · đã có/);
  assert.match(flow.renderStack(), /Đích · đã chọn thiết kế/);
});

test("LLM role is visible in the page, L3 card and dedicated technology row", () => {
  const html = require("node:fs").readFileSync(require.resolve("../ui/flow.html"), "utf8");
  assert.match(html, /href="#llm-role"/);
  assert.match(html, /id="llm-role"/);
  assert.match(html, /LLM nằm ở đâu trong flow/);
  assert.match(html, /BASELINE: CHƯA DÙNG LLM/);
  assert.match(html, /TÙY CHỌN · CHƯA TRIỂN KHAI/);
  assert.match(html, /L2 encoder/);
  assert.match(html, /L3 LLM generator/);
  assert.match(html, /L6\/L8 pair matcher/);
  assert.match(html, /quyền chia sẻ Explorer qua tunnel không phải quyền gửi raw VTHH sang LLM/);
  assert.match(flow.renderBoard("target"), /One-shot, Agent &amp; LLM augmentation/);
  assert.match(flow.renderStack(), /LLM tạo dữ liệu · L3/);
  assert.match(flow.renderStack(), /Chưa chốt provider\/model\/local hay API/);
  assert.doesNotMatch(flow.renderBoard("baseline"), /data-llm-step=/);
});

test("LLM subflow opens three planned contracts without inline detail or automatic labels", () => {
  const html = flow.renderLlmFlow();
  assert.equal((html.match(/data-llm-step=/g) || []).length, 3);
  assert.equal((html.match(/aria-haspopup="dialog"/g) || []).length, 3);
  assert.doesNotMatch(html, /<details|<dl|<script/);
  for (const key of ["generate", "validate", "review"]) {
    const detail = flow.renderLlmDetail(key);
    assert.ok(detail);
    assert.match(detail.subtitle, /Vai trò LLM · kiến trúc đích/);
    assert.match(detail.body, /Tùy chọn · chưa triển khai/);
    for (const heading of ["Input · nhận gì?", "Output · bàn giao gì?", "Gate · điều kiện chuyển bước", "Ranh giới & lưu ý"]) assert.ok(detail.body.includes(heading));
  }
  const generator = flow.renderLlmDetail("generate").body;
  assert.match(generator, /không lấy candidate BM25 chưa nhãn làm positive/);
  assert.match(generator, /Không dùng held-out gold\/test/);
  assert.match(generator, /prompt\/model\/provider version/);
  assert.match(generator, /contract dự kiến/);
  assert.match(generator, /quyền dùng dữ liệu/);
  assert.match(generator, /chưa có provider\/checkpoint\/SDK/);
  assert.match(generator, /Retry|retries/);
  const validator = flow.renderLlmDetail("validate").body;
  assert.match(validator, /Prompt yêu cầu giữ identity không được coi là validator/);
  assert.match(validator, /không tuyên bố độc lập thống kê/);
  assert.match(validator, /unknown\/review/);
  assert.match(validator, /không sinh nhãn mặc định/);
  const review = flow.renderLlmDetail("review").body;
  assert.match(review, /Không tự train lại hoặc tạo gold/);
  assert.match(review, /không có quyền review\/label tự động/);
});

test("LLM detail keys are allowlisted and do not echo unknown input", () => {
  for (const key of ["__proto__", "constructor", "toString", "L3", "", null, 0, '<img src=x onerror="test">']) assert.equal(flow.renderLlmDetail(key), null);
});

test("Agent plan and UI separate real-pair proposals from synthetic augmentation", () => {
  const fs = require("node:fs");
  const html = fs.readFileSync(require.resolve("../ui/flow.html"), "utf8");
  const plan = fs.readFileSync(require.resolve("../docs/agent-assisted-labeling-plan.md"), "utf8");
  assert.match(html, /href="#agent-role"/);
  assert.match(html, /id="agent-role"/);
  assert.ok(html.indexOf('id="agent-role"') < html.indexOf('id="llm-role"'));
  assert.match(html, /BASELINE: CHƯA CÓ AGENT/);
  assert.match(html, /ĐÃ THÊM VÀO PLAN · CHƯA TRIỂN KHAI/);
  assert.match(html, /candidate pairs thật → tools\/one-shot → routing → Agent chỉ ca khó/);
  assert.match(html, /proposal không sửa <code>label=null/);
  for (const method of ["A · Human-only", "B · LLM one-shot", "C · Bounded Agent"]) assert.ok(html.includes(method));
  assert.match(html, /cùng model\/revision, policy, snapshot và quyền evidence/);
  assert.match(html, /Chưa có kết quả pilot/);
  assert.match(flow.renderStack(), /Agent nhãn cặp thật · L3/);
  assert.match(flow.renderBoard("target"), /Bounded Agent · thiết kế/);
  assert.doesNotMatch(flow.renderBoard("baseline"), /data-agent-step|bounded Agent/i);
  for (const name of ["lookup_record", "get_source_evidence", "compare_attributes", "validate_proposal", "max_steps", "max_tool_calls", "timeout_s", "max_retries", "max_tokens", "max_cost"]) assert.ok(plan.includes(name), name);
  for (const text of ["chưa triển khai", "held-out gold", "consent", "A — Human-only", "B — LLM one-shot", "C — Bounded Agent"]) assert.ok(plan.toLowerCase().includes(text.toLowerCase()), text);
});

test("Agent modals document scoped tools, budgets and fail-closed review rather than auto-gold", () => {
  const html = flow.renderAgentFlow();
  assert.equal((html.match(/data-agent-step=/g) || []).length, 3);
  assert.equal((html.match(/aria-haspopup="dialog"/g) || []).length, 3);
  assert.doesNotMatch(html, /<details|<dl|<script/);
  for (const key of ["investigate", "validate", "review"]) {
    const detail = flow.renderAgentDetail(key);
    assert.ok(detail);
    assert.match(detail.subtitle, /Agent nhãn cặp thật · kiến trúc đích/);
    assert.match(detail.body, /Đã thêm vào plan · chưa triển khai/);
    assert.match(detail.body, /docs\/agent-assisted-labeling-plan.md/);
    for (const heading of ["Input · nhận gì?", "Output · bàn giao gì?", "Gate · điều kiện chuyển bước", "Ranh giới & lưu ý"]) assert.ok(detail.body.includes(heading));
  }
  const agent = flow.renderAgentDetail("investigate").body;
  assert.match(agent, /không cần positive anchor/i);
  assert.match(agent, /lookup_record/);
  assert.match(agent, /get_source_evidence/);
  assert.match(agent, /compare_attributes/);
  assert.match(agent, /max_tool_calls/);
  assert.match(agent, /max_cost/);
  assert.match(agent, /untrusted data/);
  assert.match(agent, /unknown\/review/);
  assert.match(agent, /không fallback match\/non_match/);
  assert.match(agent, /Consent Explorer không cho phép/);
  assert.match(agent, /Không lưu private chain-of-thought/);
  const validator = flow.renderAgentDetail("validate").body;
  assert.match(validator, /proposal_label khỏi run_status/);
  assert.match(validator, /Schema valid|schema valid/);
  assert.match(validator, /prompt injection/);
  const review = flow.renderAgentDetail("review").body;
  assert.match(review, /B\/C cùng model\/revision\/policy\/snapshot và quyền evidence/);
  assert.match(review, /held-out gold cô lập khỏi Agent/);
  assert.match(review, /latency\/token\/cost/);
  assert.match(review, /Pilot chưa chạy/);
  assert.match(review, /Không tự retrain/);
  assert.match(flow.renderLlmDetail("generate").body, /không lấy candidate BM25 chưa nhãn làm positive/);
});

test("Agent modal keys fail closed without exposing unknown data", () => {
  for (const key of ["__proto__", "constructor", "toString", "L3", "generate", "", null, 0, '<img src=x onerror="test">']) assert.equal(flow.renderAgentDetail(key), null);
});

test("approved candidate-to-gold flow is visible before Agent and retains explicit design status", () => {
  const fs = require("node:fs");
  const html = fs.readFileSync(require.resolve("../ui/flow.html"), "utf8");
  const plan = fs.readFileSync(require.resolve("../docs/candidate-to-gold-flow.md"), "utf8");
  assert.match(html, /href="#candidate-to-gold"/);
  assert.match(html, /id="candidate-to-gold"/);
  assert.ok(html.indexOf('id="candidate-to-gold"') < html.indexOf('id="agent-role"'));
  for (const text of ["One-shot dùng LLM một lần/pair", "CHƯA TRIỂN KHAI LABELING / GOLD RUNTIME", "không bỏ qua validator, human review hoặc QA", "candidate_pair.v1", "pair_bundle.v1", "label=null", "CASCADE_AGENT"]) assert.ok(html.includes(text), text);
  for (const text of ["One-shot LLM", "Ca đơn giản", "Bounded Agent", "Validator độc lập", "Human review", "QA + gold release", "không ghi đè", "DevelopmentGold", "ONE_SHOT", "CASCADE_AGENT", "ECJ_WORKFLOW"]) assert.ok(plan.includes(text), text);
  assert.match(flow.modeInfo("target").caption, /one-shot LLM → routing → Agent chỉ ca khó/);
  assert.match(flow.renderStack(), /One-shot \+ routing/);
});

test("cascade renders ordered stages with alternative simple/hard branches and a common validator", () => {
  const html = flow.renderCascadeFlow();
  const stageIds = [...html.matchAll(/data-cascade-step="([^"]+)"/g)].map((match) => match[1]);
  assert.deepEqual(stageIds, ["lock", "retrieval", "pairs", "compare", "one-shot", "route", "simple", "agent", "validator", "human", "gold", "publish"]);
  assert.equal((html.match(/aria-haspopup="dialog"/g) || []).length, 12);
  assert.equal(new Set(stageIds).size, 12);
  const branchStart = html.indexOf('class="cascade-branches"');
  const branchEnd = html.indexOf('class="cascade-rejoin"');
  assert.ok(branchStart > html.indexOf('data-cascade-step="route"'));
  const branches = html.slice(branchStart, branchEnd);
  assert.match(branches, /Hai nhánh thay thế sau routing/);
  assert.match(branches, /data-cascade-step="simple"/);
  assert.match(branches, /data-cascade-step="agent"/);
  assert.doesNotMatch(branches, /data-cascade-step="validator"/);
  assert.ok(html.indexOf('data-cascade-step="validator"') > branchEnd);
  assert.match(html, /BLOCK \/ REJECT/);
  assert.match(html, /Cùng qua validator → người duyệt → QA/);
  assert.doesNotMatch(html, /<details|<table|<pre|<script|<form/);
});

test("flow prioritizes the cascade and progressively discloses supporting content", () => {
  const fs = require("node:fs");
  const html = fs.readFileSync(require.resolve("../ui/flow.html"), "utf8");
  const sections = [...html.matchAll(/<details id="([^"]+)"([^>]*)><summary>/g)];
  assert.deepEqual(sections.map((section) => section[1]), ["output-rules", "agent-role", "llm-role", "pipeline-map", "stack", "handoff", "sources"]);
  for (const section of sections) assert.doesNotMatch(section[2], /\bopen(?:\s|=|$)/);
  const explorer = fs.readFileSync(require.resolve("../ui/data.html"), "utf8");
  assert.match(explorer, /<details id="file-guide" class="file-guide" hidden>/);
  assert.match(explorer, /Candidate chưa phải nhãn training/);
  assert.match(html, /Tìm hiểu thêm/);
  assert.match(html, /Candidate chưa phải nhãn training/);
  assert.match(html, /Schema output giữ nguyên/);
  const cascade = flow.renderCascadeFlow();
  assert.doesNotMatch(cascade, /flow-badge|flow-chips|Xem input, output/);
  for (const stage of cascade.matchAll(/class="flow-node-brief">([^<]+)</g)) assert.ok(stage[1].length <= 60);
  assert.equal((cascade.match(/class="flow-node-brief"/g) || []).length, 12);
  const app = fs.readFileSync(require.resolve("../ui/flow-app.js"), "utf8");
  assert.match(app, /function openHashSection/);
  assert.match(app, /byId\(sectionId\)\.open = true/);
  assert.match(app, /openHashSection\(location\.hash\.slice\(1\)\)/);
});

test("typography scales with browser preferences and keeps native disclosures keyboard accessible", () => {
  const fs = require("node:fs");
  const styles = fs.readFileSync(require.resolve("../ui/styles.css"), "utf8");
  const flowStyles = fs.readFileSync(require.resolve("../ui/flow.css"), "utf8");
  const dataStyles = fs.readFileSync(require.resolve("../ui/data-styles.css"), "utf8");
  assert.match(styles, /body \{[^}]*font-size:1rem;[^}]*line-height:1\.65/);
  assert.match(styles, /summary:focus-visible/);
  assert.match(dataStyles, /\.guide-dialog-content p,[^{]+\{ font-size:1rem/);
  assert.match(flowStyles, /\.cascade-flow \.flow-node-brief \{[^}]*font-size:1rem/);
  assert.match(flowStyles, /\.flow-disclosure > summary/);
  for (const css of [styles, flowStyles, dataStyles]) assert.doesNotMatch(css, /font-size:(?:8|9|10|11|12|13)px/);
});

test("all cascade nodes expose planned contracts through the shared modal without runtime calls", () => {
  for (const stageId of ["lock", "retrieval", "pairs", "compare", "one-shot", "route", "simple", "agent", "validator", "human", "gold", "publish"]) {
    const detail = flow.renderCascadeDetail(stageId);
    assert.ok(detail, stageId);
    assert.match(detail.subtitle, /Candidate → gold · cascade đã chốt/);
    for (const text of ["Đã chốt flow · chưa triển khai runtime", "docs/candidate-to-gold-flow.md", "Input · nhận gì?", "Output · bàn giao gì?", "Gate · điều kiện chuyển bước", "Ranh giới & lưu ý"]) assert.ok(detail.body.includes(text), `${stageId}: ${text}`);
    assert.doesNotMatch(detail.body, /<script|<iframe|<form/);
  }
  for (const mode of ["baseline", "target"]) assert.doesNotMatch(flow.renderBoard(mode), /data-cascade-step/);
});

test("one-shot, routing and bounded Agent keep distinct authority and failure behavior", () => {
  const oneShot = flow.renderCascadeDetail("one-shot").body;
  assert.match(oneShot, /Một lần gọi LLM\/pair/);
  assert.match(oneShot, /one-shot không tự lookup hay chọn công cụ/);
  assert.match(oneShot, /Chưa chọn provider\/model, chưa gọi LLM/);
  assert.match(oneShot, /không truy cập nhãn đúng/);
  const route = flow.renderCascadeDetail("route").body;
  assert.match(route, /Sai|sai quyền\/hash/);
  assert.match(route, /BLOCK\/REJECT/);
  assert.match(route, /không chỉ dựa vào self-reported confidence/);
  assert.match(route, /Invalid output không được route như proposal hợp lệ/);
  assert.match(flow.renderCascadeDetail("simple").body, /Không bỏ qua validator, human review hoặc QA/);
  const agent = flow.renderCascadeDetail("agent").body;
  for (const text of ["lookup_record", "get_source_evidence", "compare_attributes", "max_steps", "max_cost", "unknown/review", "không tự approve output"]) assert.ok(agent.includes(text), text);
  assert.match(flow.renderCascadeDetail("validator").body, /Schema valid không chứng minh label đúng/);
});

test("gold release is human-reviewed, separate from candidates and immutable per version/run", () => {
  const human = flow.renderCascadeDetail("human").body;
  assert.match(human, /hai reviewer quyết định ban đầu blind/);
  assert.match(human, /Held-out gold độc lập/);
  const gold = flow.renderCascadeDetail("gold").body;
  for (const text of ["Unknown/failure không bị đổi thành negative", "HOLD release", "DevelopmentGold hiện chỉ nhận development", "không đổi label=null"]) assert.ok(gold.includes(text), text);
  const publish = flow.renderCascadeDetail("publish").body;
  for (const text of ["candidate_pair.v1/pair_bundle.v1", "data/experiments/&lt;retrieval_version&gt;/&lt;run_id&gt;/", "data/gold/&lt;gold_version&gt;/&lt;run_id&gt;/", "Từ chối overwrite", "manifest hash", "không tạo folder/dataset"]) assert.ok(publish.includes(text), text);
});

test("cascade controller mounts local explanations and allowlists modal keys", () => {
  const fs = require("node:fs");
  const app = fs.readFileSync(require.resolve("../ui/flow-app.js"), "utf8");
  const css = fs.readFileSync(require.resolve("../ui/flow.css"), "utf8");
  assert.match(app, /button\[data-cascade-step\]/);
  assert.match(app, /flow\.renderCascadeDetail\(button\.dataset\.cascadeStep\)/);
  assert.match(app, /byId\("cascade-flow-content"\)\.innerHTML = flow\.renderCascadeFlow\(\)/);
  assert.doesNotMatch(app, /fetch\s*\(|XMLHttpRequest|\/api\//);
  assert.match(css, /\.cascade-branches/);
  for (const key of ["__proto__", "constructor", "toString", "L3", "investigate", "", null, 0, '<img src=x onerror="test">']) assert.equal(flow.renderCascadeDetail(key), null);
});

test("flow documents actual baseline artifact names rather than invented output files", () => {
  const known = new Set([...Object.keys(core.ARTIFACTS), "clone.sqlite3", "entities.jsonl", "quarantine.jsonl"]);
  for (const stage of flow.modeInfo("baseline").stages) {
    for (const [name] of [...stage.inputs, ...stage.outputs]) {
      for (const artifact of name.match(/[a-z_]+\.(?:jsonl|json|sqlite3)/g) || []) assert.ok(known.has(artifact), artifact);
    }
  }
  assert.match(flow.getStage("baseline", "B5").outputs.flat().join(" "), /retrieval.sqlite3 \/ progress.json/);
});

test("unknown flow modes and stage keys fail closed, including prototype keys and markup", () => {
  for (const mode of ["__proto__", "constructor", "toString", "", null, '<img src=x onerror="test">']) {
    assert.equal(flow.modeInfo(mode), null);
    assert.equal(flow.renderBoard(mode), "");
    assert.equal(flow.renderDetail(mode, "B0"), null);
  }
  for (const id of ["__proto__", "constructor", "L0", "B99", '<img src=x onerror="test">']) assert.equal(flow.renderDetail("baseline", id), null);
});

test("flow page has local assets, modal details and no business API or external dependencies", () => {
  const fs = require("node:fs");
  const html = fs.readFileSync(require.resolve("../ui/flow.html"), "utf8");
  const app = fs.readFileSync(require.resolve("../ui/flow-app.js"), "utf8");
  const explorer = fs.readFileSync(require.resolve("../ui/data.html"), "utf8");
  assert.match(explorer, /href="flow.html"/);
  assert.match(html, /<dialog id="flow-dialog"/);
  assert.match(html, /aria-pressed="true"/);
  assert.match(html, /HIỆN TRẠNG · BM25/);
  assert.match(html, /Không dùng held-out gold/);
  assert.doesNotMatch(html, /https?:\/\/|onclick=|<script(?! src=)/);
  assert.doesNotMatch(app, /fetch\(|XMLHttpRequest|\/api\/|localStorage|indexedDB/);
  assert.match(app, /dialog.showModal\(\)/);
  assert.match(app, /preventScroll: true/);
  assert.match(app, /replaceChildren\(\)/);
});

test("every documented artifact opens its structure in a modal without inline expansion", () => {
  const names = [...new Set([...Object.keys(core.ARTIFACTS), "clone.sqlite3", "entities.jsonl", "quarantine.jsonl"])];
  const html = dataGuide.renderGuide();
  for (const name of names) {
    const contract = dataGuide.describeStructure(name);
    assert.ok(contract, `structure exists for ${name}`);
    assert.ok(contract.schema && contract.completeness && contract.training);
    assert.ok(contract.fields.length && contract.joins.length && contract.example);
    for (const row of contract.fields) assert.ok(row.length === 4 && row.every((value) => typeof value === "string" && value.length));
    assert.ok(html.includes(`data-guide-kind="file" data-guide-key="${name}" aria-haspopup="dialog" aria-controls="guide-dialog"`));
    assert.ok(dataGuide.renderFile(name).includes('class="guide-inline-structure"'));
    const detail = dataGuide.renderDetail("file", name);
    assert.equal(detail.title, name);
    assert.equal(detail.subtitle, dataGuide.describe(name).role);
    for (const phrase of ["Từ điển trường", "Kiểu & ràng buộc", "DỮ LIỆU GIẢ", "Nối file & đối soát", "Người training cần lưu ý"]) assert.ok(detail.body.includes(phrase), `modal includes ${phrase}`);
    assert.ok(!dataGuide.renderFile(name).includes('<div class="guide-structure">'));
  }
  assert.equal((html.match(/class="guide-flow-block"/g) || []).length, 3);
  assert.equal((html.match(/data-guide-kind="file"/g) || []).length, names.length);
  const training = dataGuide.renderDetail("training");
  for (const phrase of ["CHƯA CÓ NHÃN", "Random theo dòng pair", "selection bias", "Recall@k", "held-out gold"]) assert.ok(training.body.includes(phrase), `handoff modal includes ${phrase}`);
  assert.ok(!/<(?:details|summary|table|pre)\b/.test(html));
  assert.ok(html.length < 1024 * 1024);
  assert.ok(!html.includes("<script") && !html.includes("<form"));
});

test("modal detail routing allows only known file, flow and training keys", () => {
  for (const key of ["0", "1", "2"]) {
    const detail = dataGuide.renderDetail("flow", key);
    assert.ok(detail.title && detail.subtitle && detail.body.includes("Cấu trúc luồng dữ liệu"));
    assert.ok(detail.body.includes("Đơn vị dữ liệu & lưu ý training"));
  }
  for (const [kind, key] of [["file", "__proto__"], ["file", "constructor"], ["file", '<img src=x onerror="fabricated-secret">'], ["flow", "3"], ["flow", "01"], ["flow", 0], ["flow", "constructor"], ["training", "unexpected"], ["unknown", "entities.jsonl"]]) assert.equal(dataGuide.renderDetail(kind, key), null);
});

test("core structure dictionaries cover every leaf in fabricated examples", () => {
  function leaves(value, prefix = "") {
    if (Array.isArray(value)) return value.length && typeof value[0] === "object" ? leaves(value[0], `${prefix}[]`) : [prefix];
    if (value && typeof value === "object" && Object.keys(value).length) return Object.entries(value).flatMap(([key, child]) => leaves(child, prefix ? `${prefix}.${key}` : key));
    return [prefix];
  }
  for (const name of ["entities.jsonl", "candidate_pairs.jsonl", "pair_bundles.jsonl", "retrieval_hits.jsonl", "record_evidence.jsonl", "record_quality.jsonl", "normalized_views.jsonl", "catalog.sqlite3", "catalog_context.jsonl", "query_selection.jsonl"]) {
    const contract = dataGuide.describeStructure(name);
    const paths = new Set(contract.fields.flatMap(([path]) => path.split(" / ").map((field) => field.replaceAll("[]", ""))));
    for (const path of leaves(contract.example)) assert.ok(paths.has(path.replaceAll("[]", "")), `${name} documents ${path}`);
  }
});

test("fabricated structures retain null labels, version references and evidence invariants", () => {
  const entity = dataGuide.describeStructure("entities.jsonl").example;
  const pair = dataGuide.describeStructure("candidate_pairs.jsonl").example;
  const bundle = dataGuide.describeStructure("pair_bundles.jsonl").example;
  assert.equal(entity.schema_version, "entity.v1");
  assert.match(entity.source_id, /^fabricated-/);
  assert.equal(entity.identity_id, null);
  assert.equal(entity.normalized, null);
  assert.deepEqual(entity.attributes, {});
  assert.equal(pair.label, null);
  assert.equal(pair.label_status, "unlabeled");
  assert.notEqual(pair.left_scope_id, pair.right_scope_id);
  assert.ok(pair.left_entity_id < pair.right_entity_id);
  assert.deepEqual(bundle.pair, pair);
  for (const side of ["left", "right"]) {
    assert.equal(bundle[side].entity_id, pair[`${side}_entity_id`]);
    assert.equal(bundle[side].record_sha256, pair[`${side}_record_sha256`]);
    assert.ok(!Object.hasOwn(bundle[side], "scope_id") && !Object.hasOwn(bundle[side], "source_row_id"));
    for (const evidence of bundle[side].evidence) {
      assert.equal(evidence.record_sha256, bundle[side].record_sha256);
      if (evidence.status !== "observed") assert.equal(evidence.value, null);
      if (evidence.start !== null) assert.equal(evidence.value, [...bundle[side].name].slice(evidence.start, evidence.end).join(""));
    }
  }
  assert.equal(pair.retrieval[0].score_direction, "lower_is_better");
  assert.equal(pair.retrieval[0].method, "bm25_name_only");
});

test("dictionary reflects on-disk contracts rather than enriched API fields or guessed metadata", () => {
  const evidence = dataGuide.describeStructure("record_evidence.jsonl").example;
  assert.ok(!Object.hasOwn(evidence, "record_sha256"));
  const record = dataGuide.describeStructure("catalog.sqlite3").example.records[0];
  assert.deepEqual(JSON.parse(record.evidence), evidence.evidence);
  assert.deepEqual(JSON.parse(record.flags), ["UNIT_NOT_PROVIDED"]);
  assert.ok(dataGuide.renderStructure("pair_bundles.jsonl").includes("joined_pair.v1"));
  assert.ok(dataGuide.renderStructure("lookup_report.json").includes("không có field denominator"));
  const policy = dataGuide.describeStructure("policy_status.json").example;
  assert.equal(policy.provisional, true);
  assert.equal(policy.mode, "retrieval_only");
  assert.ok(!Object.hasOwn(policy, "status"));
  assert.ok(dataGuide.renderStructure("manifest.json").includes("clone.v1"));
  assert.ok(dataGuide.renderStructure("manifest.json").includes("baseline_snapshot.v1"));
  assert.ok(dataGuide.renderStructure("clone.sqlite3").includes("KHÔNG phải DDL toàn bộ"));
});

test("unknown structure keys fail closed without echoing names or prototype properties", () => {
  for (const name of ['<img src=x onerror="fabricated-secret">', "__proto__", "constructor", "prototype"]) {
    assert.equal(dataGuide.describeStructure(name), null);
    const html = dataGuide.renderStructure(name);
    assert.ok(html.includes("Không tự đoán schema"));
    assert.ok(!html.includes("fabricated-secret") && !html.includes("<img"));
  }
});

test("structure rendering escapes examples and all dictionary text", () => {
  const contract = dataGuide.describeStructure("entities.jsonl");
  const original = { example: contract.example, fields: contract.fields, joins: contract.joins, training: contract.training };
  const malicious = '<img src=x onerror="fabricated-private-value">';
  try {
    contract.example = { fabricated: malicious };
    contract.fields = [[malicious, malicious, malicious, malicious]];
    contract.joins = [malicious];
    contract.training = malicious;
    const html = dataGuide.renderStructure("entities.jsonl");
    assert.ok(!html.includes("<img"));
    assert.ok(html.includes("&lt;img"));
  } finally { Object.assign(contract, original); }
});

test("data guide distinguishes main input, pair outputs and supporting artifacts", () => {
  for (const name of ["clone.sqlite3", "entities.jsonl"]) assert.equal(dataGuide.describe(name).role, "INPUT CHÍNH");
  for (const name of ["pair_bundles.jsonl", "candidate_pairs.jsonl", "retrieval_hits.jsonl"]) assert.equal(dataGuide.describe(name).role, "OUTPUT CHÍNH");
  assert.equal(dataGuide.describe("catalog.sqlite3").role, "CORPUS / INDEX");
  assert.equal(dataGuide.describe("dataset_qa.json").role, "QA KỸ THUẬT");
  for (const name of [...Object.keys(core.ARTIFACTS), "clone.sqlite3", "entities.jsonl", "quarantine.jsonl"]) {
    const info = dataGuide.describe(name);
    assert.notEqual(info.role, "CHƯA CÓ MÔ TẢ BASELINE", `description exists for ${name}`);
    assert.ok(info.data && info.row && info.fields && info.caution);
  }
});

test("manifest description requires schema and does not silently assume publication", () => {
  const html = dataGuide.renderFile("manifest.json");
  assert.match(html, /clone\.v1/);
  assert.match(html, /baseline_snapshot\.v1/);
  assert.match(html, /schema_version/);
  assert.match(html, /complete không có nghĩa pairs match đúng/);
});

test("file and SQLite table explanations keep identity, scope and retrieval meanings distinct", () => {
  assert.match(dataGuide.renderFile("candidate_pairs.jsonl"), /không phải ánh xạ 1–1/);
  assert.match(dataGuide.renderFile("pair_bundles.jsonl"), /label_status=unlabeled/);
  assert.match(dataGuide.renderFile("retrieval_hits.jsonl"), /không phải xác suất match/);
  assert.match(dataGuide.renderFile("catalog.sqlite3", "records"), /không phải nhóm canonical identity/);
  assert.match(dataGuide.renderFile("catalog.sqlite3", "queries"), /không phải mọi record đều làm query/i);
  assert.match(dataGuide.tableDescription("retrieval.sqlite3", "query_results"), /không phải nhãn match\/non-match/);
  assert.match(dataGuide.tableDescription("clone.sqlite3", "Unit"), /owner hợp lệ với scope/);
  assert.match(dataGuide.tableDescription("catalog.sqlite3", "names_data"), /cấu trúc index nội bộ/);
});

test("guide explains baseline limits without claiming measured accuracy or implemented upgrades", () => {
  const html = dataGuide.renderGuide();
  for (const phrase of ["Input chính", "Output chính", "top-10", "chưa tham gia điểm BM25", "hơn 10 cặp", "không phải recall", "QA PASS / complete", "precision/recall", "chưa có gold độc lập", "lexical + semantic", "reranker/verifier", "Không dùng held-out gold", "không có nghĩa hệ thống hiện đã chạy chúng"]) {
    assert.ok(html.toLocaleLowerCase("vi-VN").includes(phrase.toLocaleLowerCase("vi-VN")), `guide includes ${phrase}`);
  }
  assert.ok(!html.includes("http://") && !html.includes("https://"));
  assert.ok(!html.includes("<script"));
});

test("unknown file/table descriptions do not infer schema or echo untrusted content", () => {
  const malicious = '<img src=x onerror="fabricated-private-value">';
  for (const name of [malicious, "__proto__", "constructor"]) {
    const html = dataGuide.renderFile(name, malicious);
    assert.match(html, /CHƯA CÓ MÔ TẢ BASELINE/);
    assert.ok(!html.includes("fabricated-private-value"));
    assert.ok(!html.includes("<img"));
    assert.equal(dataGuide.tableDescription(name, malicious), "");
  }
});

test("pair detail retains baseline warning when the global page is behind a modal", () => {
  const html = pairView.detail(createDemo().bundles[0]);
  assert.match(html, /BASELINE BM25 THEO TÊN/);
  assert.match(html, /PAIR CHƯA NHÃN/);
  assert.match(html, /không dùng cặp này làm nhãn training hoặc tự động gộp VTHH/);
});

test("joined comparison shows names, units, retrieval directions and provenance without guessing", () => {
  const bundle = createDemo().bundles[0];
  bundle.schema_version = "joined_pair.v1";
  bundle.left.scope_id = bundle.pair.left_scope_id;
  bundle.left.source_row_id = "fabricated-source-row";
  bundle.right.trusted_unit_name = null;
  bundle.right.raw_unit_name = "fabricated-untrusted-raw-unit";
  assert.ok(pairView.isBundle(bundle));
  const card = pairView.card(bundle, 4);
  assert.ok(card.includes(core.escapeHtml(bundle.left.name)));
  assert.ok(card.includes(core.escapeHtml(bundle.right.name)));
  assert.match(card, /data-record="4"/);
  assert.match(card, /BM25/);
  assert.match(card, /Không có trong nguồn/);
  assert.ok(!card.includes("fabricated-untrusted-raw-unit"));
  const detail = pairView.detail(bundle);
  assert.ok(detail.includes("fabricated-source-row"));
  assert.ok(detail.includes(core.escapeHtml(bundle.pair.left_scope_id)));
  assert.ok(detail.includes(core.escapeHtml(bundle.left.evidence[0].source_table)));
  assert.ok(detail.includes("fabricated-untrusted-raw-unit"));
  assert.equal(bundle.pair.label, null);
});

test("comparison escapes business content and rejects labeled or broken bundles", () => {
  const bundle = createDemo().bundles[0];
  bundle.left.name = '<img src=x onerror="alert(1)">';
  bundle.left.quality_flags = ['<svg onload="alert(1)">'];
  bundle.left.evidence[0].value = '<script>alert(1)</script>';
  const html = pairView.detail(bundle);
  assert.ok(!html.includes("<img"));
  assert.ok(!html.includes("<svg"));
  assert.ok(!html.includes("<script>"));
  assert.match(html, /&lt;img/);
  bundle.pair.label = "positive";
  assert.equal(pairView.isBundle(bundle), false);
  assert.equal(pairView.isBundle(null), false);
  assert.equal(pairView.isBundle({ schema_version: "pair_bundle.v1" }), false);
});
const snapshotId = "fabricated-demo-snapshot";
const overview = (demo) => core.validateOverview(demo.manifest, demo.profile, demo.summary, demo.qa);
const jsonl = (bundles) => new Blob([bundles.map((bundle) => JSON.stringify(bundle)).join("\n")]);

test("fabricated demo follows overview and bundle contracts", () => {
  const demo = createDemo();
  const data = overview(demo);
  assert.equal(data.records, demo.profile.eligible_records);
  assert.equal(data.strata.reduce((total, value) => total + value), data.companies);
  demo.bundles.forEach((bundle) => assert.equal(core.validateBundle(bundle, snapshotId), bundle));
});

test("overview rejects unpublished, labeled and irreconcilable reports without values", () => {
  const mutations = [
    (demo) => { demo.manifest.status = "partial"; },
    (demo) => { demo.summary.label_status = "fabricated-private-value"; },
    (demo) => { demo.qa.queries += 1; },
    (demo) => { demo.profile.source_dispositions.input_rows += 1; },
    (demo) => { demo.profile.scope_size_strata[0] += 1; },
    (demo) => { demo.profile.eligible_records = -1; },
    (demo) => { demo.qa.raw_mutations = 1; },
  ];
  for (const mutate of mutations) {
    const demo = createDemo();
    mutate(demo);
    assert.throws(() => overview(demo), (error) => /^[A-Z_]+$/.test(error.message) && !error.message.includes("fabricated-private-value"));
  }
});

test("overview allows failed QA but never turns it into a pass", () => {
  const demo = createDemo();
  demo.qa.status = "fail";
  demo.qa.raw_mutations = 1;
  assert.equal(overview(demo).qa.status, "fail");
});

test("overview only exposes allowlisted aggregate metadata", () => {
  const demo = createDemo();
  demo.profile.record_flag_counts["fabricated-private-value"] = 12;
  demo.profile.company_ids = ["fabricated-private-value"];
  demo.manifest.artifacts["fabricated-private-value.json"] = { bytes: 20, sha256: "a".repeat(64) };
  assert.ok(!JSON.stringify(overview(demo)).includes("fabricated-private-value"));
});

test("file picker accepts one flat snapshot and rejects .partial or missing reports", () => {
  const files = ["manifest.json", "profile.json", "run_summary.json", "dataset_qa.json"].map((name) => ({ webkitRelativePath: `fabricated-published/${name}` }));
  assert.equal(core.selectSnapshotFiles(files).size, 4);
  assert.throws(() => core.selectSnapshotFiles(files.map((file) => ({ webkitRelativePath: file.webkitRelativePath.replace("fabricated-published", "fabricated.partial") }))), /NOT_PUBLISHED/);
  assert.throws(() => core.selectSnapshotFiles(files.slice(1)), /FILES_MISSING/);
  assert.throws(() => core.selectSnapshotFiles([...files, files[0]]), /FOLDER_INVALID/);
});

test("nested files cannot replace a missing root manifest", () => {
  const files = ["manifest.json", "profile.json", "run_summary.json", "dataset_qa.json"].map((name) => ({ webkitRelativePath: `fabricated-published/nested/${name}` }));
  assert.throws(() => core.selectSnapshotFiles(files), /FILES_MISSING/);
});

test("metadata has a hard size limit and parse failures are sanitized", async () => {
  assert.deepEqual(await core.readMetadata(new Blob(['{"count":12}'])), { count: 12 });
  await assert.rejects(core.readMetadata(new Blob(["fabricated-private-value"])), /^Error: METADATA_INVALID$/);
  await assert.rejects(core.readMetadata({ size: core.META_LIMIT + 1, text: () => assert.fail("must not read oversized metadata") }), /METADATA_TOO_LARGE/);
});

test("bundle requires explicit distinct tenants, immutable references and unlabeled status", () => {
  const mutations = [
    (bundle) => { delete bundle.pair.left_scope_id; },
    (bundle) => { bundle.pair.right_scope_id = bundle.pair.left_scope_id; },
    (bundle) => { bundle.pair.label = "match"; },
    (bundle) => { bundle.pair.snapshot_id = "fabricated-other-snapshot"; },
    (bundle) => { bundle.left.record_sha256 = "c".repeat(64); },
    (bundle) => { bundle.left.evidence[0].record_sha256 = "c".repeat(64); },
    (bundle) => { bundle.left.evidence[0].status = "missing"; },
    (bundle) => { bundle.left.evidence[0].end = -1; },
    (bundle) => { bundle.pair.retrieval[0].target_entity_id = "fabricated-other-id"; },
    (bundle) => { bundle.pair.retrieval[0].score = Infinity; },
  ];
  for (const mutate of mutations) {
    const bundle = createDemo().bundles[0];
    mutate(bundle);
    assert.throws(() => core.validateBundle(bundle, snapshotId), /^Error: BUNDLE_INVALID$/);
  }
});

test("preview reads UTF-8 JSONL with CRLF and final line without newline", async () => {
  const bundles = createDemo().bundles;
  const file = new Blob(["\ufeff" + bundles.map((bundle) => JSON.stringify(bundle)).join("\r\n")]);
  const result = await core.readPreview(file, snapshotId);
  assert.equal(result.bundles.length, 14);
  assert.equal(result.invalid, 0);
  assert.equal(result.truncated, false);
  assert.equal(result.bundles[0].left.name, bundles[0].left.name);
});

test("preview skips malformed rows and duplicate identity keys, not last-write-wins", async () => {
  const bundle = createDemo().bundles[0];
  const duplicate = structuredClone(bundle);
  duplicate.pair.pair_id = "fabricated-different-pair-id";
  const result = await core.readPreview(new Blob([`${JSON.stringify(bundle)}\n${JSON.stringify(bundle)}\nfabricated-private-value\n${JSON.stringify(duplicate)}\n`]), snapshotId);
  assert.equal(result.bundles.length, 1);
  assert.equal(result.invalid, 3);
  assert.ok(!JSON.stringify(result).includes("fabricated-private-value"));
});

test("preview enforces line limit and does not use full-file text()", async () => {
  const file = jsonl(createDemo().bundles);
  file.text = () => assert.fail("must not materialize entire JSONL");
  const result = await core.readPreview(file, snapshotId, { maxLines: 3 });
  assert.equal(result.scanned, 3);
  assert.equal(result.bundles.length, 3);
  assert.equal(result.truncated, true);
});

test("preview enforces byte limit and ignores an incomplete trailing row", async () => {
  const bundles = createDemo().bundles;
  const line = JSON.stringify(bundles[0]) + "\n";
  const limit = Buffer.byteLength(line) + 50;
  const result = await core.readPreview(new Blob([line, JSON.stringify(bundles[1])]), snapshotId, { maxBytes: limit });
  assert.equal(result.bundles.length, 1);
  assert.equal(result.bytesRead, limit);
  assert.equal(result.invalid, 0);
  assert.equal(result.truncated, true);
});

test("UTF-8 chunk boundaries do not corrupt names", async () => {
  const bundle = createDemo().bundles[0];
  const line = JSON.stringify(bundle);
  const padding = " ".repeat(65536 - Buffer.byteLength(line.slice(0, line.indexOf("Bút"))) - 2);
  const result = await core.readPreview(new Blob([padding + line]), snapshotId);
  assert.equal(result.bundles[0].left.name, bundle.left.name);
});

test("oversized lines and invalid UTF-8 fail without leaking input", async () => {
  await assert.rejects(core.readPreview(new Blob(["x".repeat(262145)]), snapshotId), /^Error: PREVIEW_INVALID$/);
  await assert.rejects(core.readPreview(new Blob([new Uint8Array([255, 254])]), snapshotId), /^Error: PREVIEW_INVALID$/);
});

test("read-only preview leaves original bytes and labels unchanged", async () => {
  const file = jsonl(createDemo().bundles);
  const digest = async () => createHash("sha256").update(Buffer.from(await file.arrayBuffer())).digest("hex");
  const before = await digest();
  const result = await core.readPreview(file, snapshotId);
  assert.equal(await digest(), before);
  assert.ok(result.bundles.every((bundle) => bundle.pair.label === null));
});

test("masked search cannot infer names or tenant IDs", () => {
  const bundles = createDemo().bundles;
  assert.equal(core.filterBundles(bundles, { search: "Bút", reveal: false }).length, 0);
  assert.equal(core.filterBundles(bundles, { search: "fabricated-tenant", reveal: false }).length, 0);
  assert.equal(core.filterBundles(bundles, { search: "P-0001", reveal: false }).length, 1);
  assert.ok(core.filterBundles(bundles, { search: "Bút", reveal: true }).length > 0);
});

test("evidence filters and numeric sorting use observed fields only", () => {
  const bundles = createDemo().bundles;
  const complete = core.filterBundles(bundles, { evidence: "complete" });
  const missing = core.filterBundles(bundles, { evidence: "missing" });
  assert.equal(complete.length + missing.length, bundles.length);
  assert.equal(core.filterBundles(bundles, { evidence: "flagged" }).length, missing.length);
  const sorted = core.filterBundles(bundles, { sort: "rank" });
  assert.ok(sorted[0].bundle.pair.retrieval[0].rank <= sorted.at(-1).bundle.pair.retrieval[0].rank);
});

test("HTML escaping renders source text, never markup", () => {
  assert.equal(core.escapeHtml('<img src=x onerror="alert(1)">&'), "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;&amp;");
});

test("formatters distinguish unknown from zero", () => {
  assert.equal(core.number(undefined), "—");
  assert.equal(core.number(0), "0");
  assert.equal(core.percent(null), "—");
  assert.equal(core.bytes(1024), "1 KiB");
});
