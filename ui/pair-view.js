"use strict";

(function (root) {
  const core = typeof module !== "undefined" && module.exports ? require("./core.js") : root.EntityLab;
  const escape = core.escapeHtml;
  const present = (value) => value === null || value === undefined ? "Không có trong nguồn" : String(value);
  function isBundle(row) {
    if (!row || !["joined_pair.v1", "pair_bundle.v1"].includes(row.schema_version)) return false;
    try {
      core.validateBundle({ ...row, schema_version: "pair_bundle.v1" }, row.pair?.snapshot_id);
      return true;
    } catch { return false; }
  }
  function field(label, value) {
    return `<div class="pair-field"><span>${escape(label)}</span><strong>${escape(present(value))}</strong></div>`;
  }
  function side(record, label) {
    return `<section class="pair-side"><div class="eyebrow">${label} · SOURCE RECORD</div><h3>${escape(record.name)}</h3>${field("Đơn vị tin cậy", record.trusted_unit_name)}<div class="pair-flags">${record.quality_flags.length ? record.quality_flags.map((flag) => `<span class="small-tag">${escape(flag)}</span>`).join("") : '<span class="pair-muted">Không có quality flag trong record</span>'}</div></section>`;
  }
  function retrieval(bundle) {
    return bundle.pair.retrieval.map((hit) => {
      const query = hit.query_entity_id === bundle.left.entity_id ? "A" : hit.query_entity_id === bundle.right.entity_id ? "B" : "?";
      const target = hit.target_entity_id === bundle.left.entity_id ? "A" : hit.target_entity_id === bundle.right.entity_id ? "B" : "?";
      return `<span class="retrieval-hit">${query} → ${target} · rank ${escape(present(hit.rank))} · BM25 ${escape(present(hit.score))}</span>`;
    }).join("") || '<span class="pair-muted">Không có retrieval evidence trong nguồn</span>';
  }
  function card(bundle, index) {
    return `<article class="joined-pair"><header><span class="small-tag">CHƯA NHÃN · KHÁC TENANT</span>${index === undefined ? "" : `<button class="record-link" data-record="${index}">Evidence & chi tiết ↗</button>`}</header><div class="pair-sides">${side(bundle.left, "A")}${side(bundle.right, "B")}</div><footer>${retrieval(bundle)}</footer></article>`;
  }
  function evidence(record, label, scope) {
    return `<section class="pair-provenance"><h3>${label} · Identity & evidence</h3>${field("Entity ID", record.entity_id)}${field("Tenant scope", record.scope_id ?? scope)}${field("Source row ID", record.source_row_id)}${field("Record SHA-256", record.record_sha256)}${field("Đơn vị raw · chưa xác nhận độ tin cậy", record.raw_unit_name)}${record.evidence.map((item) => `<div class="evidence-item">${field(item.field, item.value)}${field("Trạng thái", item.status)}${field("Nguồn", `${item.source_table}.${item.source_column}`)}${field("Source row ID", item.source_row_id)}${field("Evidence ID", item.evidence_id)}${field("Span [start, end)", item.start === null || item.start === undefined ? null : `${item.start}, ${item.end}`)}</div>`).join("")}</section>`;
  }
  function detail(bundle) {
    return `<p class="pair-detail-warning">BASELINE BM25 THEO TÊN · PAIR CHƯA NHÃN. Chất lượng matching chưa được kiểm chứng bằng gold độc lập; không dùng cặp này làm nhãn training hoặc tự động gộp VTHH.</p>${card(bundle)}<div class="pair-sides">${evidence(bundle.left, "A", bundle.pair.left_scope_id)}${evidence(bundle.right, "B", bundle.pair.right_scope_id)}</div>${field("Pair ID", bundle.pair.pair_id)}${field("Snapshot", bundle.pair.snapshot_id)}${field("Policy version", bundle.pair.policy_version)}<p class="pair-muted">Tên giống nhau hoặc BM25 thấp không xác nhận cùng identity. Không suy nhãn, không dùng để tuning held-out gold.</p>`;
  }
  const api = { isBundle, card, detail };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.EntityLabPairs = api;
})(typeof window !== "undefined" ? window : globalThis);
