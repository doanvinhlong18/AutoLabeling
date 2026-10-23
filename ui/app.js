"use strict";

(() => {
  const core = window.EntityLab;
  const escape = core.escapeHtml;
  const byId = (id) => document.getElementById(id);
  const paths = {
    overview: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    pairs: '<rect x="3" y="5" width="7" height="14" rx="2"/><rect x="14" y="5" width="7" height="14" rx="2"/><path d="M8 12h8"/>',
    shield: '<path d="M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6z"/><path d="m8 12 3 3 5-6"/>',
    folder: '<path d="M3 7V5a1 1 0 0 1 1-1h5l2 3h9a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z"/><path d="M3 8h18"/>',
    lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/>',
    refresh: '<path d="M20 7V3l-3 3a8 8 0 1 0 3 9M20 7h-5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7v1"/>',
    activity: '<path d="M2 12h5l3-8 4 16 3-8h5"/>',
    arrow: '<path d="M4 12h15m-5-5 5 5-5 5"/>',
    search: '<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/>',
    records: '<path d="m12 3 9 5-9 5-9-5zM3 12l9 5 9-5M3 16l9 5 9-5"/>',
    companies: '<path d="M4 21V7l8-4v18M12 9h8v12M2 21h20M7 9v1M7 13v1M7 17v1M16 12v1M16 16v1"/>',
    query: '<path d="m5 4 14 8-7 2-3 7z"/>',
    check: '<path d="m5 12 4 4L19 6"/>',
  };
  const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || paths.records}</svg>`;
  const state = { demo: true, overview: null, bundles: [], files: new Map(), reveal: false, page: 1, busy: false };
  const PAGE_SIZE = 10;

  function status(message, error = false) {
    byId("status").textContent = message;
    byId("status").classList.toggle("error", error);
    byId("status").hidden = !message;
  }
  function busy(value) {
    state.busy = value;
    for (const id of ["open-button", "demo-button", "load-pairs-button"]) byId(id).disabled = value;
    byId("main").setAttribute("aria-busy", String(value));
  }
  function resetFilters() {
    state.page = 1;
    byId("search-input").value = "";
    byId("evidence-filter").value = "all";
    byId("sort-select").value = "source";
  }
  function setView(view) {
    const titles = { overview: "Tổng quan dữ liệu", pairs: "Khám phá cặp", quality: "Chất lượng dữ liệu", artifacts: "Snapshot artifacts" };
    document.querySelectorAll(".view").forEach((element) => { element.hidden = element.id !== `view-${view}`; });
    document.querySelectorAll("[data-view]").forEach((button) => {
      button.classList.toggle("active", button.dataset.view === view);
      if (button.dataset.view === view) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    byId("breadcrumb").textContent = titles[view];
  }
  function renderOverview() {
    const data = state.overview, summary = data.summary;
    const metrics = [
      ["Bản ghi hợp lệ", data.records, "records", `${core.number(data.rawRows)} dòng đầu vào`],
      ["Doanh nghiệp", data.companies, "companies", "Tenant scope được giữ nguyên"],
      ["Retrieval queries", summary.queries, "query", `${core.number(summary.directed_hits)} directed hits`],
      ["Candidate pairs", summary.unique_pairs, "pairs", "Chưa gán nhãn · Không phải gold"],
    ];
    byId("metrics").innerHTML = metrics.map(([label, value, symbol, note], index) => `<article class="metric${index === 0 ? " featured" : ""}"><div class="metric-top"><span>${label}</span><span class="metric-icon">${icon(symbol)}</span></div><div class="metric-value">${core.number(value)}</div><div class="metric-bottom">${icon(index === 0 ? "check" : "info")}<span>${note}</span></div></article>`).join("");
    const labels = ["1 record", "2–100", "101–1k", "1k–10k", "> 10k"], maximum = Math.max(1, ...data.strata);
    byId("strata-chart").innerHTML = data.strata.map((value, index) => `<div class="bar-column"><div class="bar" style="height:${value / maximum * 87}%"><span class="bar-number">${core.number(value)}</span></div><span class="bar-label">${labels[index]}</span></div>`).join("");
    byId("strata-chart").setAttribute("aria-label", data.strata.map((value, index) => `${labels[index]}: ${core.number(value)} doanh nghiệp`).join("; "));
    byId("company-total").textContent = `${core.number(data.companies)} doanh nghiệp`;
    const coverage = summary.queries ? (summary.queries - summary.no_hit_queries) / summary.queries : null;
    const angle = (coverage ?? 0) * 360;
    byId("coverage-donut").style.background = `conic-gradient(#66865b 0deg ${angle}deg, #edf1e5 ${angle}deg 360deg)`;
    byId("coverage-value").textContent = core.percent(coverage);
    byId("coverage-legend").innerHTML = `<span class="legend-item"><i></i>Có kết quả <strong>${core.number(summary.queries - summary.no_hit_queries)}</strong></span><span class="legend-item"><i></i>No-hit <strong>${core.number(summary.no_hit_queries)}</strong></span>`;
  }

  function recordCell(record, index, side) {
    const name = state.reveal ? record.name : `Bản ghi ${String(index + 1).padStart(4, "0")} · ${side}`;
    const sub = state.reveal ? (record.trusted_unit_name || "Không có đơn vị tin cậy") : "Nội dung được bảo vệ";
    return `<div class="record-cell${state.reveal ? "" : " masked"}"><span class="record-icon">${icon("records")}</span><span><span class="record-name">${escape(name)}</span><span class="record-sub">${escape(sub)}</span></span></div>`;
  }
  function table(rows) {
    if (!rows.length) return `<div class="empty-state"><strong>${state.bundles.length ? "Không có cặp phù hợp" : "Sẵn sàng khám phá evidence"}</strong>${state.bundles.length ? "Thử thay đổi tìm kiếm hoặc bộ lọc trong preview." : "Vào Khám phá cặp → Nạp preview cặp để đọc file local. Không tự động đọc dữ liệu nghiệp vụ."}</div>`;
    return `<div class="table-wrap"><table><thead><tr><th scope="col">Cặp</th><th scope="col">Record A</th><th scope="col">Record B</th><th scope="col">BM25 tốt nhất</th><th scope="col">Nhãn</th><th scope="col">Xem</th></tr></thead><tbody>${rows.map(({ bundle, index, code }) => {
      const score = Math.min(...bundle.pair.retrieval.map((hit) => hit.score));
      return `<tr><td class="pair-code">${code}</td><td>${recordCell(bundle.left, index, "A")}</td><td>${recordCell(bundle.right, index, "B")}</td><td class="score">${escape(score.toFixed(4))}</td><td><span class="pill pill-amber">UNLABELED</span></td><td><button class="row-open" data-pair="${index}" aria-label="Xem chi tiết ${code}">↗</button></td></tr>`;
    }).join("")}</tbody></table></div>`;
  }
  function renderPairs() {
    const filtered = core.filterBundles(state.bundles, { search: byId("search-input").value, evidence: byId("evidence-filter").value, sort: byId("sort-select").value, reveal: state.reveal });
    const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
    state.page = Math.min(state.page, totalPages);
    const start = (state.page - 1) * PAGE_SIZE;
    byId("pairs-table").innerHTML = table(filtered.slice(start, start + PAGE_SIZE));
    byId("preview-table").innerHTML = table(core.filterBundles(state.bundles).slice(0, 4));
    byId("preview-count").textContent = `${core.number(state.bundles.length)} cặp trong preview`;
    byId("pagination-label").textContent = `${filtered.length ? start + 1 : 0}–${Math.min(start + PAGE_SIZE, filtered.length)} / ${core.number(filtered.length)} cặp trong preview`;
    byId("page-number").textContent = `${state.page} / ${totalPages}`;
    byId("prev-page").disabled = state.page <= 1;
    byId("next-page").disabled = state.page >= totalPages;
    byId("privacy-button").textContent = state.reveal ? "Ẩn nội dung nhạy cảm" : "Hiện nội dung nhạy cảm";
    byId("privacy-button").setAttribute("aria-pressed", String(state.reveal));
    byId("search-input").placeholder = state.reveal ? "Tìm tên hàng, ID hoặc tenant trong preview…" : "Tìm mã cặp hiển thị…";
    byId("load-pairs-button").hidden = state.demo;
  }

  function renderQuality() {
    const data = state.overview;
    const checks = [
      ["QA tổng thể", data.qa.status === "pass"],
      ["Source integrity", data.qa.source_integrity === "pass"],
      ["Raw input bất biến", data.qa.raw_mutations === 0],
      ["Không có cặp cùng tenant", data.summary.same_company_pairs === 0],
      ["Không trùng pair keys", data.summary.duplicate_pair_keys === 0],
      ["Evidence references hợp lệ", data.qa.broken_evidence_references === 0],
    ];
    byId("qa-checks").innerHTML = checks.map(([name, pass]) => `<div class="qa-row"><span>${name}</span><span class="pill ${pass ? "pill-green" : "pill-amber"}">${pass ? "PASS · report" : "FAIL · report"}</span></div>`).join("");
    const flags = [...data.flags].sort((first, second) => second[1] - first[1]);
    const maximum = Math.max(1, ...flags.map((entry) => entry[1]));
    byId("quality-flags").innerHTML = flags.length ? flags.map(([name, value]) => `<div class="flag-item"><div class="flag-label"><span>${escape(name)}</span><strong>${core.number(value)}</strong></div><div class="flag-track"><div class="flag-fill" style="width:${value / maximum * 100}%"></div></div></div>`).join("") : '<div class="empty-state">Không có quality flags được UI hỗ trợ trong report.</div>';
    byId("dispositions").innerHTML = [["Dòng đầu vào", data.rawRows], ["Accepted & indexed", data.records], ["Quarantined · không reintroduce", data.quarantined]].map(([label, value]) => `<div class="stat-row"><span>${label}</span><strong>${core.number(value)}</strong></div>`).join("");
  }
  function renderArtifacts() {
    if (state.demo) {
      byId("artifacts-table").innerHTML = '<div class="empty-state"><strong>Demo không gắn với snapshot thật</strong>Mở snapshot local để xem inventory và dung lượng được khai báo trong manifest.</div>';
      return;
    }
    const artifacts = [{ name: "manifest.json", size: state.files.get("manifest.json").size }, ...state.overview.artifacts.filter((entry) => entry.name !== "manifest.json")];
    byId("artifacts-table").innerHTML = `<div class="table-wrap"><table><thead><tr><th scope="col">Artifact</th><th scope="col">Vai trò</th><th scope="col">Dung lượng khai báo</th><th scope="col">File local</th></tr></thead><tbody>${artifacts.map(({ name, size }) => `<tr><td class="pair-code">${escape(name)}</td><td>${escape(core.ARTIFACTS[name])}</td><td>${core.bytes(size)}</td><td><span class="pill ${state.files.has(name) ? "pill-green" : "pill-amber"}">${state.files.has(name) ? "ĐÃ CHỌN" : "THIẾU FILE"}</span></td></tr>`).join("")}</tbody></table></div><div class="table-caption">Chỉ các artifact đã biết được hiển thị. Chưa rehash; kích thước không xác nhận toàn vẹn nội dung.</div>`;
  }
  function renderAll() {
    renderOverview();
    renderPairs();
    renderQuality();
    renderArtifacts();
    byId("source-name").textContent = state.demo ? "Demo workspace" : "Snapshot local";
    byId("source-badge").textContent = state.demo ? "DỮ LIỆU GIẢ" : "LOCAL · READ ONLY";
    byId("source-badge").className = `pill ${state.demo ? "pill-amber" : "pill-green"}`;
    byId("source-detail").textContent = state.demo ? "Fabricated fixtures · Không phải kết quả thực tế" : "Manifest khai báo complete · UI chưa kiểm tra SHA-256";
  }
  function showDemo() {
    const demo = window.EntityLabDemo();
    state.overview = core.validateOverview(demo.manifest, demo.profile, demo.summary, demo.qa);
    state.bundles = demo.bundles.map((bundle) => core.validateBundle(bundle, state.overview.snapshotId));
    state.demo = true;
    state.reveal = false;
    state.files = new Map();
    resetFilters();
    byId("pair-sample-note").textContent = "14 fabricated fixtures · Chỉ minh họa UI, không đại diện chất lượng.";
    byId("pair-detail").replaceChildren();
    byId("pair-dialog").close();
    byId("folder-input").value = "";
    status("");
    renderAll();
  }
  function showPair(index) {
    const bundle = state.bundles[index];
    if (!bundle) return;
    const field = (label, value) => `<div class="detail-field"><span>${label}</span><code>${escape(value ?? "Không có")}</code></div>`;
    const sensitive = (value) => state.reveal ? value : "Đã ẩn · Bật hiển thị để xem";
    byId("pair-dialog-title").textContent = `Candidate P-${String(index + 1).padStart(4, "0")}`;
    byId("pair-detail").innerHTML = `<div class="detail-banner">${icon("shield")}<span>Khác tenant · Chưa nhãn · BM25 không phải xác suất</span><span class="pill pill-gray">${state.demo ? "FABRICATED" : "LOCAL PREVIEW"}</span></div><div class="compare-grid">${["left", "right"].map((side, sideIndex) => {
      const record = bundle[side];
      return `<article class="compare-record"><span class="small-tag">RECORD ${sideIndex === 0 ? "A" : "B"}</span><h3>${escape(sensitive(record.name))}</h3>${field("Entity ID", sensitive(record.entity_id))}${field("Tenant scope · giữ nguyên nguồn", sensitive(bundle.pair[`${side}_scope_id`]))}${field("Record SHA-256", sensitive(record.record_sha256))}${field("Đơn vị tin cậy", sensitive(record.trusted_unit_name))}${field("Quality flags", record.quality_flags.length ? (state.reveal ? record.quality_flags.join(", ") : `${record.quality_flags.length} flags · nội dung đã ẩn`) : "Không có flags")}<div class="evidence-list"><h2>Source evidence</h2>${record.evidence.length ? record.evidence.map((evidence) => `<div class="evidence-item"><b>${escape(evidence.field)}</b> <span class="pill ${evidence.status === "observed" ? "pill-green" : "pill-amber"}">${escape(evidence.status.toUpperCase())}</span><p>${escape(sensitive(evidence.value))}</p><small>${state.reveal ? `${escape(evidence.source_table)}.${escape(evidence.source_column)} · row: ${escape(evidence.source_row_id ?? "Không có")}<br>Evidence: ${escape(evidence.evidence_id)}<br>Span: ${escape(evidence.start ?? "—")} → ${escape(evidence.end ?? "—")} · ${escape(evidence.extractor_version)}` : "Provenance và source IDs đã được ẩn"}</small></div>`).join("") : '<p class="evidence-item">Không có evidence trong bundle.</p>'}</div></article>`;
    }).join("")}</div><div class="detail-retrieval"><h3>Retrieval provenance</h3>${field("Pair ID", sensitive(bundle.pair.pair_id))}${field("Snapshot / policy version", sensitive(`${bundle.pair.snapshot_id} / ${bundle.pair.policy_version}`))}<div class="table-wrap"><table><thead><tr><th>Hướng</th><th>Method</th><th>Rank / k</th><th>BM25</th></tr></thead><tbody>${bundle.pair.retrieval.map((hit) => `<tr><td>${hit.query_entity_id === bundle.left.entity_id ? "A → B" : "B → A"}</td><td>bm25_name_only</td><td>${hit.rank} / ${hit.k}</td><td class="score">${escape(hit.score)}</td></tr>`).join("")}</tbody></table></div></div>`;
    byId("pair-dialog").showModal();
  }

  const errorMessages = {
    NOT_PUBLISHED: "Không mở .partial hoặc snapshot chưa khai báo complete. Hãy chọn thư mục đã publish.",
    FILES_MISSING: "Thiếu manifest.json, profile.json, run_summary.json hoặc dataset_qa.json ở gốc thư mục.",
    FOLDER_INVALID: "Cấu trúc thư mục không hợp lệ. Chọn trực tiếp một thư mục snapshot.",
    COUNTS_MISMATCH: "Số liệu giữa các report không đối soát hoặc QA tự mâu thuẫn. Không thay đổi workspace hiện tại.",
    LABELS_UNSUPPORTED: "UI chỉ nhận exploratory_not_gold / unlabeled; không nhận gold hoặc dataset đã gán nhãn.",
    METADATA_TOO_LARGE: "Metadata vượt giới hạn 2 MiB/file; không mở file dữ liệu lớn như metadata.",
    METADATA_INVALID: "Metadata sai định dạng hoặc không thuộc hợp đồng baseline được hỗ trợ.",
    PREVIEW_INVALID: "Không đọc được preview: kiểm tra UTF-8, JSONL và giới hạn độ dài dòng. Không có raw values trong thông báo lỗi.",
  };
  async function openSnapshot(fileList) {
    if (state.busy || !fileList.length) return;
    busy(true);
    status("Đang đọc metadata local; không upload dữ liệu…");
    try {
      const files = core.selectSnapshotFiles(fileList);
      const values = await Promise.all(["manifest.json", "profile.json", "run_summary.json", "dataset_qa.json"].map((name) => core.readMetadata(files.get(name))));
      const overview = core.validateOverview(...values);
      for (const artifact of overview.artifacts) {
        if (files.has(artifact.name) && files.get(artifact.name).size !== artifact.size) throw new Error("COUNTS_MISMATCH");
      }
      state.overview = overview;
      state.files = files;
      state.demo = false;
      state.reveal = false;
      state.bundles = [];
      resetFilters();
      byId("pair-detail").replaceChildren();
      byId("pair-dialog").close();
      byId("pair-sample-note").textContent = "Chưa đọc pair_bundles.jsonl. Nhấn Nạp preview cặp khi cần.";
      renderAll();
      status("Đã đọc metadata và đối soát counts/kích thước file. Chưa kiểm tra SHA-256; chưa đọc nội dung cặp.");
    } catch (error) {
      status(errorMessages[error.message] || "Không thể mở snapshot local. Workspace trước đó được giữ nguyên.", true);
    } finally {
      busy(false);
      byId("folder-input").value = "";
    }
  }
  async function loadPairs() {
    if (state.busy || state.demo) return;
    const file = state.files.get("pair_bundles.jsonl");
    if (!file) { status("Snapshot không có pair_bundles.jsonl để đọc preview.", true); return; }
    busy(true);
    status("Đang đọc có giới hạn tối đa 1.000 dòng / 24 MiB, không tải toàn bộ file vào bộ nhớ…");
    try {
      const preview = await core.readPreview(file, state.overview.snapshotId);
      state.bundles = preview.bundles;
      state.reveal = false;
      resetFilters();
      const note = `${core.number(preview.bundles.length)} cặp hợp lệ / ${core.number(preview.scanned)} dòng đã xét · ${core.number(preview.invalid)} dòng lỗi hoặc trùng · ${core.bytes(preview.bytesRead)} đã đọc${preview.truncated ? " · Preview bị giới hạn" : " · Đã đến cuối file"}.`;
      byId("pair-sample-note").textContent = note;
      renderPairs();
      status(`${note} Không phải mẫu ngẫu nhiên; không dùng preview để kết luận chất lượng.`, preview.invalid > 0);
    } catch (error) {
      status(errorMessages[error.message] || errorMessages.PREVIEW_INVALID, true);
    } finally { busy(false); }
  }

  document.querySelectorAll("[data-icon]").forEach((element) => { element.innerHTML = icon(element.dataset.icon); });
  document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.view)));
  byId("explore-button").addEventListener("click", () => { setView("pairs"); byId("privacy-button").focus(); });
  byId("open-button").addEventListener("click", () => byId("folder-input").click());
  byId("folder-input").addEventListener("change", (event) => openSnapshot(Array.from(event.target.files)));
  byId("demo-button").addEventListener("click", showDemo);
  byId("load-pairs-button").addEventListener("click", loadPairs);
  byId("help-button").addEventListener("click", () => byId("help-dialog").showModal());
  byId("close-help").addEventListener("click", () => byId("help-dialog").close());
  byId("close-pair").addEventListener("click", () => byId("pair-dialog").close());
  byId("pair-dialog").addEventListener("close", () => byId("pair-detail").replaceChildren());
  byId("privacy-button").addEventListener("click", () => {
    if (!state.reveal && !window.confirm("Hiển thị tên hàng, đơn vị, IDs, tenant và evidence trên màn hình này? Tránh chia sẻ màn hình hoặc chụp ảnh có dữ liệu nhạy cảm.")) return;
    state.reveal = !state.reveal;
    resetFilters();
    renderPairs();
  });
  for (const id of ["search-input", "evidence-filter", "sort-select"]) byId(id).addEventListener(id === "search-input" ? "input" : "change", () => { state.page = 1; renderPairs(); });
  byId("prev-page").addEventListener("click", () => { state.page -= 1; renderPairs(); });
  byId("next-page").addEventListener("click", () => { state.page += 1; renderPairs(); });
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-pair]");
    if (button) showPair(Number(button.dataset.pair));
  });
  for (const id of ["pair-dialog", "help-dialog"]) byId(id).addEventListener("click", (event) => {
    const rect = event.currentTarget.getBoundingClientRect();
    if (event.target === event.currentTarget && (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom)) event.currentTarget.close();
  });
  showDemo();
})();
