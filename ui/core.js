"use strict";

(function (root) {
  const META_LIMIT = 2 * 1024 * 1024;
  const PREVIEW_BYTES = 24 * 1024 * 1024;
  const PREVIEW_LINES = 1000;
  const ARTIFACTS = {
    "manifest.json": "Publication manifest",
    "profile.json": "Aggregate catalog profile",
    "run_summary.json": "Retrieval summary & runtime",
    "dataset_qa.json": "Dataset QA report",
    "pair_bundles.jsonl": "Pairs + records + source evidence",
    "candidate_pairs.jsonl": "Compact candidate pairs",
    "retrieval_hits.jsonl": "Directed BM25 retrieval hits",
    "catalog.sqlite3": "Full corpus & FTS5 index",
    "catalog_context.jsonl": "Source context",
    "catalog_disposition.jsonl": "Record dispositions",
    "record_evidence.jsonl": "Source-grounded evidence",
    "record_quality.jsonl": "Record quality flags",
    "normalized_views.jsonl": "Versioned normalized views",
    "query_selection.jsonl": "Selected query records",
    "query_manifest.json": "Query selection metadata",
    "baseline_config.json": "Versioned retrieval config",
    "policy_status.json": "Identity policy status",
    "source_lock.json": "Source fingerprint",
    "prepared.json": "Prepared checkpoint",
    "progress.json": "Retrieval progress",
    "benchmarks.jsonl": "Runtime measurements",
    "ingest_manifest.json": "Ingest reconciliation",
    "lookup_report.json": "Lookup quality report",
    "failure.json": "Historical failure report",
    "profile.md": "Human-readable profile",
    "retrieval.sqlite3": "Retrieval checkpoint database",
  };
  const FLAGS = [
    "UNIT_NOT_PROVIDED", "UNIT_NAME_MISSING", "UNIT_LOOKUP_CROSS_SCOPE",
    "UNIT_LOOKUP_NOT_FOUND", "CATEGORY_LOOKUP_CROSS_SCOPE", "CATEGORY_LOOKUP_NOT_FOUND",
    "CATEGORY_CYCLE", "CONVERT_UNIT_LOOKUP_CROSS_SCOPE", "CONVERT_UNIT_LOOKUP_NOT_FOUND",
    "UNIT_LOOKUP_OWNER_UNVERIFIED", "CATEGORY_LOOKUP_OWNER_UNVERIFIED",
    "CONVERT_UNIT_LOOKUP_OWNER_UNVERIFIED", "CATEGORY_DEPTH_EXCEEDED",
  ];
  const COUNTS = ["queries", "directed_hits", "unique_pairs", "no_hit_queries", "same_company_pairs", "duplicate_pair_keys"];
  const fail = (code) => { throw new Error(code); };
  const object = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
  const count = (value) => Number.isSafeInteger(value) && value >= 0;
  const text = (value) => typeof value === "string" && value.trim().length > 0 && value.length <= 4096;
  const hash = (value) => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
  const number = (value) => count(value) ? new Intl.NumberFormat("vi-VN").format(value) : "—";
  const percent = (value) => Number.isFinite(value) ? new Intl.NumberFormat("vi-VN", { style: "percent", maximumFractionDigits: 1 }).format(value) : "—";
  const bytes = (value) => {
    if (!count(value)) return "—";
    if (value < 1024) return `${number(value)} B`;
    const exponent = Math.min(3, Math.floor(Math.log(value) / Math.log(1024)));
    return `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 }).format(value / 1024 ** exponent)} ${["B", "KiB", "MiB", "GiB"][exponent]}`;
  };

  function validateOverview(manifest, profile, summary, qa) {
    if (![manifest, profile, summary, qa].every(object)) fail("METADATA_INVALID");
    if (manifest.schema_version !== "baseline_snapshot.v1" || manifest.status !== "complete" || !text(manifest.snapshot_id)) fail("NOT_PUBLISHED");
    if (profile.schema_version !== "catalog_profile.v1" || !object(profile.raw_catalog) || !object(profile.source_dispositions) || !object(profile.scope_size_strata) || !object(profile.query_selection)) fail("METADATA_INVALID");
    if (![profile.eligible_records, profile.eligible_companies, profile.raw_catalog.rows, profile.raw_catalog.companies, ...Object.values(profile.source_dispositions)].every(count)) fail("METADATA_INVALID");
    for (const key of COUNTS) {
      if (!count(summary[key]) || qa[key] !== summary[key] || manifest.summary?.[key] !== summary[key]) fail("COUNTS_MISMATCH");
    }
    for (const report of [summary, qa, manifest.summary]) {
      if (report.label_status !== "unlabeled" || report.dataset_purpose !== "exploratory_not_gold") fail("LABELS_UNSUPPORTED");
    }
    const dispositions = profile.source_dispositions;
    if (dispositions.input_rows !== profile.raw_catalog.rows || dispositions.accepted_rows !== profile.eligible_records || dispositions.input_rows !== dispositions.accepted_rows + dispositions.quarantined_rows || qa.validated_records !== profile.eligible_records || summary.no_hit_queries > summary.queries || summary.unique_pairs > summary.directed_hits || profile.eligible_companies > profile.raw_catalog.companies || profile.query_selection.queries !== summary.queries) fail("COUNTS_MISMATCH");
    const strata = Array.from({ length: 5 }, (_, index) => profile.scope_size_strata[index] ?? 0);
    if (!strata.every(count) || strata.reduce((total, value) => total + value, 0) !== profile.eligible_companies) fail("COUNTS_MISMATCH");
    if (![qa.raw_mutations, qa.broken_evidence_references].every(count) || !["pass", "fail"].includes(qa.status) || !["pass", "fail"].includes(qa.source_integrity)) fail("METADATA_INVALID");
    if (qa.status === "pass" && (qa.raw_mutations || qa.broken_evidence_references || qa.same_company_pairs || qa.duplicate_pair_keys || qa.source_integrity !== "pass")) fail("COUNTS_MISMATCH");
    if (!object(manifest.artifacts)) fail("METADATA_INVALID");
    const artifacts = Object.keys(ARTIFACTS).filter((name) => object(manifest.artifacts[name])).map((name) => {
      const digest = manifest.artifacts[name];
      if (!count(digest.bytes) || !hash(digest.sha256)) fail("METADATA_INVALID");
      return { name, size: digest.bytes };
    });
    const flags = FLAGS.filter((flag) => Object.hasOwn(profile.record_flag_counts ?? {}, flag)).map((flag) => {
      const value = profile.record_flag_counts[flag];
      if (!count(value) || value > profile.eligible_records) fail("METADATA_INVALID");
      return [flag, value];
    });
    return { snapshotId: manifest.snapshot_id, records: profile.eligible_records, companies: profile.eligible_companies,
      rawRows: profile.raw_catalog.rows, rawCompanies: profile.raw_catalog.companies,
      quarantined: dispositions.quarantined_rows, strata, flags, artifacts,
      summary: Object.fromEntries(COUNTS.map((key) => [key, summary[key]])),
      qa: { status: qa.status, source_integrity: qa.source_integrity, raw_mutations: qa.raw_mutations, broken_evidence_references: qa.broken_evidence_references },
    };
  }

  function selectSnapshotFiles(files) {
    const selected = new Map();
    let rootName = null;
    for (const file of files) {
      const parts = (file.webkitRelativePath || "").split("/");
      if (parts.length !== 2) continue;
      if (rootName !== null && rootName !== parts[0]) fail("FOLDER_INVALID");
      rootName = parts[0];
      if (rootName.toLowerCase().endsWith(".partial")) fail("NOT_PUBLISHED");
      if (!Object.hasOwn(ARTIFACTS, parts[1])) continue;
      if (selected.has(parts[1])) fail("FOLDER_INVALID");
      selected.set(parts[1], file);
    }
    for (const name of ["manifest.json", "profile.json", "run_summary.json", "dataset_qa.json"]) {
      if (!selected.has(name)) fail("FILES_MISSING");
    }
    return selected;
  }

  async function readMetadata(file) {
    if (!file || file.size > META_LIMIT) fail("METADATA_TOO_LARGE");
    try { return JSON.parse(await file.text()); } catch { fail("METADATA_INVALID"); }
  }

  function validateBundle(bundle, snapshotId) {
    if (!object(bundle) || bundle.schema_version !== "pair_bundle.v1") fail("BUNDLE_INVALID");
    const pair = bundle.pair;
    if (!object(pair) || pair.schema_version !== "candidate_pair.v1" || pair.task !== "identity_matching" || pair.label !== null || pair.label_status !== "unlabeled") fail("BUNDLE_INVALID");
    if (![pair.pair_id, pair.snapshot_id, pair.policy_version, pair.left_scope_id, pair.right_scope_id, pair.left_entity_id, pair.right_entity_id].every(text)) fail("BUNDLE_INVALID");
    if (pair.snapshot_id !== snapshotId || pair.left_scope_id === pair.right_scope_id || pair.left_entity_id >= pair.right_entity_id) fail("BUNDLE_INVALID");
    for (const side of ["left", "right"]) {
      const record = bundle[side];
      if (!object(record) || !text(record.name) || !hash(record.record_sha256) || record.entity_id !== pair[`${side}_entity_id`] || record.record_sha256 !== pair[`${side}_record_sha256`]) fail("BUNDLE_INVALID");
      if (!(record.trusted_unit_name === null || text(record.trusted_unit_name)) || !Array.isArray(record.quality_flags) || record.quality_flags.length > 50 || !record.quality_flags.every(text) || !Array.isArray(record.evidence) || record.evidence.length > 50) fail("BUNDLE_INVALID");
      for (const evidence of record.evidence) {
        if (!object(evidence) || !text(evidence.evidence_id) || evidence.record_sha256 !== record.record_sha256 || !["raw.name", "trusted_unit_name"].includes(evidence.field) || !["observed", "missing", "untrusted"].includes(evidence.status) || !text(evidence.source_table) || !text(evidence.source_column) || !(evidence.source_row_id === null || text(evidence.source_row_id)) || evidence.extractor_version !== "observed.v1") fail("BUNDLE_INVALID");
        if (evidence.status === "observed" ? typeof evidence.value !== "string" || evidence.value.length > 4096 : evidence.value !== null) fail("BUNDLE_INVALID");
        if (!(evidence.start === null && evidence.end === null) && !(count(evidence.start) && count(evidence.end) && evidence.end >= evidence.start)) fail("BUNDLE_INVALID");
      }
    }
    if (!Array.isArray(pair.retrieval) || pair.retrieval.length < 1 || pair.retrieval.length > 20) fail("BUNDLE_INVALID");
    for (const hit of pair.retrieval) {
      if (!object(hit) || !count(hit.rank) || hit.rank < 1 || !count(hit.k) || hit.k < hit.rank || hit.k > 10 || !Number.isFinite(hit.score) || hit.method !== "bm25_name_only" || hit.score_direction !== "lower_is_better") fail("BUNDLE_INVALID");
      if (!((hit.query_entity_id === pair.left_entity_id && hit.target_entity_id === pair.right_entity_id) || (hit.query_entity_id === pair.right_entity_id && hit.target_entity_id === pair.left_entity_id))) fail("BUNDLE_INVALID");
    }
    return bundle;
  }

  async function readPreview(file, snapshotId, options = {}) {
    const maxBytes = Math.min(options.maxBytes ?? PREVIEW_BYTES, PREVIEW_BYTES);
    const maxLines = Math.min(options.maxLines ?? PREVIEW_LINES, PREVIEW_LINES);
    if (!count(maxBytes) || !count(maxLines) || !maxBytes || !maxLines) fail("PREVIEW_INVALID");
    const end = Math.min(file.size, maxBytes);
    const decoder = new TextDecoder("utf-8", { fatal: true });
    const bundles = [], seenIds = new Set(), seenKeys = new Set();
    let pending = "", offset = 0, scanned = 0, invalid = 0;
    function consume(line) {
      scanned += 1;
      if (!line.trim()) return;
      try {
        const bundle = validateBundle(JSON.parse(line), snapshotId);
        const key = JSON.stringify([bundle.pair.left_entity_id, bundle.pair.right_entity_id]);
        if (seenIds.has(bundle.pair.pair_id) || seenKeys.has(key)) fail("BUNDLE_INVALID");
        seenIds.add(bundle.pair.pair_id);
        seenKeys.add(key);
        bundles.push(bundle);
      } catch { invalid += 1; }
    }
    try {
      while (offset < end && scanned < maxLines) {
        const chunkEnd = Math.min(end, offset + 65536);
        pending += decoder.decode(await file.slice(offset, chunkEnd).arrayBuffer(), { stream: true });
        offset = chunkEnd;
        let newline;
        while (scanned < maxLines && (newline = pending.indexOf("\n")) !== -1) {
          if (newline > 262144) fail("LINE_TOO_LARGE");
          consume(pending.slice(0, newline));
          pending = pending.slice(newline + 1);
        }
        if (scanned < maxLines && pending.length > 262144) fail("LINE_TOO_LARGE");
      }
      if (offset === file.size && scanned < maxLines) {
        pending += decoder.decode();
        if (pending.trim()) consume(pending);
      }
    } catch { fail("PREVIEW_INVALID"); }
    return { bundles, scanned, invalid, bytesRead: offset, truncated: offset < file.size || (scanned >= maxLines && pending.trim().length > 0) };
  }

  function filterBundles(bundles, { search = "", evidence = "all", sort = "source", reveal = false } = {}) {
    const query = search.toLocaleLowerCase("vi-VN").trim();
    const selected = bundles.map((bundle, index) => ({ bundle, index, code: `P-${String(index + 1).padStart(4, "0")}` })).filter(({ bundle, code }) => {
      const complete = bundle.left.trusted_unit_name !== null && bundle.right.trusted_unit_name !== null;
      if (evidence === "complete" && !complete || evidence === "missing" && complete || evidence === "flagged" && !bundle.left.quality_flags.length && !bundle.right.quality_flags.length) return false;
      const searchable = reveal ? [code, bundle.pair.pair_id, bundle.left.name, bundle.right.name, bundle.pair.left_scope_id, bundle.pair.right_scope_id].join(" ") : code;
      return searchable.toLocaleLowerCase("vi-VN").includes(query);
    });
    if (sort !== "source") selected.sort((first, second) => Math.min(...first.bundle.pair.retrieval.map((hit) => hit[sort])) - Math.min(...second.bundle.pair.retrieval.map((hit) => hit[sort])) || first.index - second.index);
    return selected;
  }
  const api = { ARTIFACTS, FLAGS, META_LIMIT, PREVIEW_BYTES, PREVIEW_LINES, escapeHtml, number, percent, bytes, validateOverview, selectSnapshotFiles, readMetadata, validateBundle, readPreview, filterBundles };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.EntityLab = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
