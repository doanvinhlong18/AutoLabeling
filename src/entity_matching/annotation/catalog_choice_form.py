"""Offline form for reviewing catalog-choice tasks."""

import html
import json

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.review_form import CSS, _integrity

SCRIPT = r"""
'use strict';
const byId = id => document.getElementById(id);
const {batch, batch_sha256, reviewer_id, proposals} = JSON.parse(byId('payload').textContent);
const machine = new Map(proposals.map(proposal => [proposal.task_id, proposal]));
const catalog = new Map(batch.catalog.map(entry => [entry.canonical_id, entry]));
const searchIndex = batch.catalog.map(entry => ({
  id: entry.canonical_id,
  text: [entry.canonical_id, ...Object.values(entry.fields)].join(' ').toLowerCase()
}));
const storageKey = JSON.stringify(proposals.length
  ? ['emlab.catalog_choice.assisted.v1', batch_sha256, reviewer_id, proposals.map(p => p.proposal_sha256)]
  : ['emlab.catalog_choice.v1', batch_sha256, reviewer_id]);
const saved = new Map();
let index = 0;
let dirty = false;
try {
  const prior = JSON.parse(localStorage.getItem(storageKey) || '[]');
  const taskIds = new Set(batch.tasks.map(task => task.task_id));
  for (const item of prior) {
    if (item && taskIds.has(item.task_id)) saved.set(item.task_id, item);
  }
} catch (_) {
  byId('status').textContent = 'Không đọc được bản đã lưu. Kiểm tra file JSON đã tải.';
}
function add(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
function option(select, value, text) {
  add(select, 'option', text).value = value;
}
function displayFields(container, record) {
  for (const [key, value] of Object.entries(record.fields)) {
    add(container, 'div', key + ' · ' + value);
  }
}
function showProposal(task) {
  const panel = byId('machine');
  const proposal = machine.get(task.task_id);
  panel.hidden = !proposal;
  panel.replaceChildren();
  if (!proposal) return;
  add(panel, 'h2', 'Đề xuất của máy');
  add(panel, 'p', proposal.answer ? 'Gợi ý: ' + proposal.answer : 'Máy chưa đủ bằng chứng để chọn.');
  if (proposal.proposed_canonical_id && proposal.answer === 'NONE') {
    add(panel, 'p', 'Mã máy đề xuất ngoài top-5: ' + proposal.proposed_canonical_id);
  }
  if (proposal.catalog_duplicates_suspected) {
    add(panel, 'p', 'Cần rà các mã máy cùng đánh supported: ' + proposal.supported_ids.join(', '));
  }
  for (const item of proposal.assessments) {
    const state = {supported: 'Có dấu hiệu cùng SKU', excluded: 'Đề nghị loại', open: 'Còn mở'}[item.state];
    const line = add(panel, 'div', item.canonical_id + ' · ' + state);
    if (item.quantity_conflicts) {
      add(line, 'p', 'Xung đột định lượng theo quy tắc: ' + item.quantity_conflicts.join(', '));
    }
    if (item.query_evidence && item.candidate_evidence) {
      for (const [prefix, ref, record] of [
        ['Query', item.query_evidence, task.query],
        ['Mã chuẩn', item.candidate_evidence, catalog.get(item.canonical_id)]
      ]) {
        const quote = [...record.fields[ref.field]].slice(ref.start, ref.end).join('');
        add(line, 'div', prefix + ' · ' + ref.field + ' · ' + quote);
      }
    }
  }
}
function fieldSelect(parent, title, record, previous) {
  const label = add(parent, 'label', title + ' ');
  const select = add(label, 'select', '');
  for (const [key, value] of Object.entries(record.fields)) option(select, key, key + ' · ' + value);
  if (previous) select.value = previous;
  return select;
}
let controls = [];
let exclusionControls = [];
function drawEvidence(prior) {
  const task = batch.tasks[index];
  const value = byId('decision').value;
  byId('gap-panel').hidden = value !== 'none';
  const codes = value === 'none' ? task.candidate_ids.slice(0, 5) : value.startsWith('sku:') ? [value.slice(4)] : [];
  const container = byId('evidence');
  container.replaceChildren();
  controls = codes.map(code => {
    const entry = catalog.get(code);
    const old = prior?.evidence?.find(ref => ref.canonical_id === code);
    const block = add(container, 'fieldset', '');
    add(block, 'legend', code + ' · ' + entry.fields.name);
    const queryField = fieldSelect(block, 'Trường query', task.query, old?.query_field);
    const catalogField = fieldSelect(block, 'Trường mã chuẩn', entry, old?.catalog_field);
    let reason = null;
    if (value === 'none') {
      const label = add(block, 'label', 'Lý do loại mã ');
      reason = add(label, 'input', '');
      reason.required = true;
      reason.value = old?.reason || '';
    }
    return {code, queryField, catalogField, reason};
  });
  exclusionControls = [];
  if ((task.candidate_ids.length > 5 || batch.catalog_identity_verified === false) && value.startsWith('sku:')) {
    for (const code of task.candidate_ids.slice(0, 5).filter(code => code !== value.slice(4))) {
      const entry = catalog.get(code);
      const old = prior?.reviewed_exclusions?.find(ref => ref.canonical_id === code);
      const block = add(container, 'fieldset', '');
      const label = add(block, 'label', 'Đã xác minh loại ' + code + ' · ' + entry.fields.name + ' ');
      const checked = add(label, 'input', '');
      checked.type = 'checkbox';
      checked.checked = !!old;
      const queryField = fieldSelect(block, 'Trường query', task.query, old?.query_field);
      const catalogField = fieldSelect(block, 'Trường mã chuẩn', entry, old?.catalog_field);
      const reasonLabel = add(block, 'label', 'Lý do loại ');
      const reason = add(reasonLabel, 'input', '');
      reason.value = old?.reason || '';
      exclusionControls.push({code, checked, queryField, catalogField, reason});
    }
  }
}
function addSku(code, title) {
  const select = byId('decision');
  const value = 'sku:' + code;
  if (![...select.options].some(item => item.value === value)) {
    option(select, value, title + code + ' · ' + catalog.get(code).fields.name);
  }
  return value;
}
function render() {
  const task = batch.tasks[index];
  const prior = saved.get(task.task_id);
  const select = byId('decision');
  byId('position').textContent = (index + 1) + ' / ' + batch.tasks.length;
  byId('progress').textContent = saved.size + ' đã lưu';
  byId('previous').disabled = index === 0;
  byId('next').disabled = index === batch.tasks.length - 1;
  byId('download').disabled = saved.size === 0;
  byId('search').value = '';
  byId('results').replaceChildren();
  byId('query').replaceChildren();
  displayFields(byId('query'), task.query);
  showProposal(task);
  byId('candidates').replaceChildren();
  byId('extra-candidates').replaceChildren();
  select.replaceChildren();
  option(select, '', 'Chọn quyết định');
  task.candidate_ids.forEach((code, rank) => {
    const row = add(byId(rank < 5 ? 'candidates' : 'extra-candidates'), 'li', code);
    displayFields(row, catalog.get(code));
    addSku(code, rank >= 5 ? 'Ngoài top-5 · ' : batch.purpose === 'held_out' ? '' : (rank + 1) + ' · ');
  });
  byId('extra-panel').hidden = task.candidate_ids.length <= 5;
  option(select, 'none', 'NONE · Đã loại cả năm mã');
  option(select, 'unresolved', 'Chưa đủ bằng chứng');
  if (prior?.decision === 'match' && catalog.has(prior.canonical_id)) {
    select.value = addSku(prior.canonical_id, 'Ngoài top-5 · ');
  } else if (prior) {
    select.value = prior.decision;
  }
  byId('reason').value = prior?.reason || '';
  byId('gap').value = prior?.catalog_gap_evidence || '';
  drawEvidence(prior);
  dirty = false;
}
byId('search').addEventListener('input', () => {
  const needle = byId('search').value.trim().toLowerCase();
  const results = byId('results');
  results.replaceChildren();
  if (!needle) return;
  const matches = searchIndex.filter(entry => entry.text.includes(needle));
  if (!matches.length) add(results, 'p', 'Không tìm thấy mã theo từ khóa.');
  if (matches.length > 20) add(results, 'p', 'Hiển thị 20 kết quả đầu. Thêm từ khóa để thu hẹp.');
  for (const {id} of matches.slice(0, 20)) {
    const button = add(results, 'button', id + ' · ' + catalog.get(id).fields.name);
    button.type = 'button';
    button.addEventListener('click', () => {
      byId('decision').value = addSku(id, 'Ngoài top-5 · ');
      drawEvidence();
      dirty = true;
    });
  }
});
byId('decision').addEventListener('change', () => drawEvidence());
byId('review').addEventListener('input', () => { dirty = true; });
byId('review').addEventListener('submit', event => {
  event.preventDefault();
  const value = byId('decision').value;
  const reason = byId('reason').value.trim();
  if (!reason || controls.some(ref => ref.reason && !ref.reason.value.trim())
      || exclusionControls.some(ref => ref.checked.checked && !ref.reason.value.trim())) {
    byId('status').textContent = 'Ghi lý do cho quyết định và từng mã cần loại.';
    return;
  }
  const task_id = batch.tasks[index].task_id;
  const catalogGap = value === 'none' ? byId('gap').value.trim() : '';
  const code = value.startsWith('sku:') ? value.slice(4) : null;
  const evidence = controls.map(ref => ({
    canonical_id: ref.code, query_field: ref.queryField.value,
    catalog_field: ref.catalogField.value, reason: ref.reason ? ref.reason.value.trim() : reason
  }));
  const reviewed_exclusions = exclusionControls.filter(ref => ref.checked.checked).map(ref => ({
    canonical_id: ref.code, query_field: ref.queryField.value,
    catalog_field: ref.catalogField.value, reason: ref.reason.value.trim()
  }));
  saved.set(task_id, {task_id, decision: code ? 'match' : value, canonical_id: code, reason, evidence,
    reviewed_exclusions,
    machine_proposal_sha256: machine.get(task_id)?.proposal_sha256 ?? null,
    catalog_gap_evidence: catalogGap || null});
  let status = 'Đã lưu ca hiện tại.';
  try {
    localStorage.setItem(storageKey, JSON.stringify([...saved.values()]));
  } catch (_) {
    status = 'Trình duyệt không lưu được bản nháp. Tải JSON trước khi đóng trang.';
  }
  render();
  byId('status').textContent = status;
});
function move(step) {
  if (dirty && !window.confirm('Ca đang sửa chưa được lưu. Bỏ phần đang sửa?')) return;
  index += step;
  render();
  byId('status').textContent = '';
}
byId('previous').addEventListener('click', () => move(-1));
byId('next').addEventListener('click', () => move(1));
byId('download').addEventListener('click', () => {
  if (dirty) {
    byId('status').textContent = 'Lưu ca đang sửa trước khi tải JSON.';
    return;
  }
  const submission = {schema_version: 'catalog_choice_submission.v1', batch_sha256, reviewer_id,
    judgments: [...saved.values()]};
  const url = URL.createObjectURL(new Blob([JSON.stringify(submission, null, 2)], {type: 'application/json'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'catalog-choice-submission.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
byId('reviewer').textContent = reviewer_id;
render();
"""


def render_choice_form(batch, reviewer_id, task_ids=(), proposals=None):
    if batch.purpose == "held_out" and proposals:
        raise ValueError("Held-out forms require blind review")
    visible_batch = batch.model_dump(mode="json")
    if task_ids:
        visible_batch["tasks"] = [
            task for task in visible_batch["tasks"] if task["task_id"] in task_ids
        ]
    if batch.purpose == "held_out":
        for task in visible_batch["tasks"]:
            task["candidate_ids"] = sorted(task["candidate_ids"][:5]) + sorted(
                task["candidate_ids"][5:]
            )
    data = json.dumps(
        {
            "batch": visible_batch,
            "batch_sha256": contract_sha256(batch),
            "reviewer_id": reviewer_id,
            "proposals": [
                proposals[task["task_id"]]
                for task in visible_batch["tasks"]
                if proposals and task["task_id"] in proposals
            ],
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    csp = (
        f"default-src 'none'; script-src 'sha256-{_integrity(SCRIPT)}';"
        f" style-src 'sha256-{_integrity(CSS)}'; base-uri 'none'; form-action 'none'"
    )
    return f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{html.escape(csp, quote=True)}">
<title>Gán nhãn mã hàng</title><style>{CSS}</style></head><body>
<header><h1>Gán nhãn mã hàng</h1><p>Người duyệt <strong id="reviewer"></strong></p>
<p>Chọn mã đã xác minh. Chọn NONE khi có lý do loại từng mã trong top-5.</p>
<div class="toolbar"><button id="previous">← Ca trước</button><strong id="position"></strong>
<button id="next">Ca tiếp →</button><span id="progress"></span></div></header>
<section class="panel"><h2>Query</h2><div id="query"></div></section>
<section class="panel"><h2>Năm mã ứng viên</h2><ol id="candidates"></ol>
<div id="extra-panel" hidden><h3>Ứng viên bổ sung để kiểm tra</h3><ol id="extra-candidates"></ol></div>
<label for="search">Tìm thêm trong danh mục</label> <input id="search" type="search">
<div id="results" class="choices"></div></section>
<section id="machine" class="panel" hidden></section>
<form id="review" class="panel"><h2>Quyết định</h2>
<label for="decision">Nhãn</label> <select id="decision" required></select>
<p><label for="reason">Lý do</label><br><textarea id="reason" rows="3" cols="46" required></textarea></p>
<p id="gap-panel" hidden><label for="gap">Bằng chứng vắng trong catalog sau khi tra rộng (nếu đã xác minh)</label><br>
<textarea id="gap" rows="2" cols="46"></textarea></p>
<div id="evidence"></div><p><button class="primary">Lưu ca</button></p></form>
<footer class="panel"><button id="download">Tải JSON đã lưu</button><p id="status" role="status"></p></footer>
<script type="application/json" id="payload">{data}</script><script>{SCRIPT}</script></body></html>"""
