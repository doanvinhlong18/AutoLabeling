"use strict";

(function (root) {
  function createDemo() {
    const summary = { queries: 500, directed_hits: 4820, unique_pairs: 4760, no_hit_queries: 18, same_company_pairs: 0, duplicate_pair_keys: 0, label_status: "unlabeled", dataset_purpose: "exploratory_not_gold" };
    const profile = {
      schema_version: "catalog_profile.v1", eligible_records: 244800, eligible_companies: 500,
      raw_catalog: { rows: 248000, companies: 520 },
      source_dispositions: { input_rows: 248000, accepted_rows: 244800, quarantined_rows: 3200, missing_unit_references: 3190 },
      scope_size_strata: { 0: 40, 1: 220, 2: 180, 3: 55, 4: 5 },
      query_selection: { queries: 500 },
      record_flag_counts: { UNIT_NOT_PROVIDED: 860, UNIT_LOOKUP_CROSS_SCOPE: 74, CONVERT_UNIT_LOOKUP_NOT_FOUND: 28, CATEGORY_LOOKUP_CROSS_SCOPE: 12 },
    };
    const qa = { ...summary, status: "pass", source_integrity: "pass", validated_records: 244800, raw_mutations: 0, broken_evidence_references: 0 };
    const manifest = { schema_version: "baseline_snapshot.v1", status: "complete", snapshot_id: "fabricated-demo-snapshot", summary: { ...summary }, artifacts: {} };
    const names = [
      ["Bút gel xanh 0.5 mm · DEMO", "Bút mực gel 0.5mm xanh · DEMO", "cây"],
      ["Giấy in A4 80 gsm · DEMO", "Giấy A4 định lượng 80g · DEMO", "ream"],
      ["Ốc lục giác M8 × 30 · DEMO", "Bu lông M8x30 · DEMO", "cái"],
      ["Cáp USB-C dài 1 m · DEMO", "Dây USB Type C 1m · DEMO", "sợi"],
      ["Ly giấy 250 ml · DEMO", "Cốc giấy 250ml · DEMO", "cái"],
      ["Băng keo trong 48 mm · DEMO", "Băng dính trong 48mm · DEMO", "cuộn"],
      ["Găng tay vải size M · DEMO", "Bao tay vải M · DEMO", "đôi"],
      ["Túi zip 12 × 18 cm · DEMO", "Túi zipper 12x18 · DEMO", "gói"],
      ["Bút gel đen 0.7 mm · DEMO", "Bút gel xanh 0.7 mm · DEMO", "cây"],
      ["Giấy in A5 70 gsm · DEMO", "Giấy A4 70 gsm · DEMO", "ream"],
      ["Khăn cotton 30 × 50 · DEMO", "Khăn bông 30x50cm · DEMO", "cái"],
      ["Pin AA 1.5 V · DEMO", "Pin AAA 1.5V · DEMO", "viên"],
      ["Hộp nhựa 500 ml · DEMO", "Hộp đựng 0.5 lít · DEMO", "hộp"],
      ["Dây rút 200 mm · DEMO", "Lạt nhựa 20cm · DEMO", "gói"],
    ];
    const bundles = names.map(([leftName, rightName, unit], index) => {
      const serial = String(index + 1).padStart(4, "0");
      const leftId = `fabricated-a-${serial}`, rightId = `fabricated-b-${serial}`;
      function record(entityId, name, side) {
        const recordHash = (side === "left" ? "a" : "b").repeat(64);
        const missing = side === "right" && index % 3 === 1;
        return { entity_id: entityId, record_sha256: recordHash, name, trusted_unit_name: missing ? null : unit,
          quality_flags: missing ? ["UNIT_NOT_PROVIDED"] : [],
          evidence: [
            { evidence_id: `${entityId}:name:observed.v1`, record_sha256: recordHash, field: "raw.name", value: name, status: "observed", source_table: "MaterialGoods", source_column: "MaterialGoodsName", source_row_id: `fabricated-row-${side}-${serial}`, start: 0, end: Array.from(name).length, extractor_version: "observed.v1" },
            { evidence_id: `${entityId}:unit:observed.v1`, record_sha256: recordHash, field: "trusted_unit_name", value: missing ? null : unit, status: missing ? "missing" : "observed", source_table: "Unit", source_column: "UnitName", source_row_id: missing ? null : `fabricated-unit-${side}`, start: null, end: null, extractor_version: "observed.v1" },
          ],
        };
      }
      const left = record(leftId, leftName, "left"), right = record(rightId, rightName, "right");
      return { schema_version: "pair_bundle.v1", pair: {
        schema_version: "candidate_pair.v1", pair_id: `fabricated-pair-${serial}`, snapshot_id: manifest.snapshot_id,
        task: "identity_matching", policy_version: "fabricated-provisional.v1",
        left_entity_id: leftId, right_entity_id: rightId, left_scope_id: `fabricated-tenant-a-${index % 3}`, right_scope_id: `fabricated-tenant-b-${index % 4}`,
        left_record_sha256: left.record_sha256, right_record_sha256: right.record_sha256,
        retrieval: [{ query_entity_id: leftId, target_entity_id: rightId, rank: index % 5 + 1, score: -18.742 + index * 0.837, score_direction: "lower_is_better", method: "bm25_name_only", k: 10 }],
        label: null, label_status: "unlabeled",
      }, left, right };
    });
    return { manifest, profile, summary, qa, bundles };
  }
  if (typeof module !== "undefined" && module.exports) module.exports = createDemo;
  else root.EntityLabDemo = createDemo;
})(typeof globalThis !== "undefined" ? globalThis : this);
