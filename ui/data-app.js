"use strict";

(() => {
  const core = window.EntityLab;
  const pairs = window.EntityLabPairs;
  const guide = window.EntityLabGuide;
  const escape = core.escapeHtml;
  const byId = (id) => document.getElementById(id);
  const token = document.querySelector('meta[name="entitylab-server-token"]').content;
  const shared = document.querySelector('meta[name="entitylab-access-mode"]')?.content === "password";
  const state = { directory: "", listing: null, entry: null, page: null, overview: null, directoryOffset: 0, table: "", column: "", value: "", offset: 0, cursor: 0, revision: "", history: [], reveal: false, epoch: 0 };
  const messages = {
    PATH_FORBIDDEN: "Đường dẫn nằm ngoài data root hoặc không được phép.",
    PATH_NOT_FOUND: "File hoặc thư mục không còn tồn tại trong data root.",
    CONTENT_INVALID: "Nội dung không phải JSON/UTF-8 hợp lệ. Không hiển thị raw values trong lỗi.",
    JSON_TOO_LARGE: "JSON vượt 2 MiB. Hãy dùng artifact JSONL đã có nếu cần đọc dữ liệu lớn; web không chuyển đổi input.",
    LINE_TOO_LARGE: "Một dòng vượt 512 KiB. Reader dừng để giữ giới hạn bộ nhớ.",
    PAGE_TOO_LARGE: "Trang dữ liệu quá lớn. Giảm số dòng mỗi trang rồi thử lại.",
    FILE_CHANGED: "File đã thay đổi giữa các lần đọc. Nhấn Đọc lại dữ liệu để reset cursor/revision.",
    SQLITE_LIVE_UNSUPPORTED: "Database có WAL/journal. Chỉ mở bản SQLite standalone ổn định; không bỏ qua WAL để đọc sai dữ liệu.",
    SQLITE_READ_FAILED: "Không đọc được SQLite hoặc truy vấn vượt budget 2 giây. Thử bảng/điều kiện chính xác khác.",
    TABLE_UNSUPPORTED: "Bảng không có trong schema hoặc là virtual/shadow table không hỗ trợ đọc trực tiếp.",
    COLUMN_UNSUPPORTED: "Cột lọc không có trong schema bảng đang mở.",
    TOKEN_REQUIRED: "Phiên server đã đổi. Tải lại trang để lấy token local mới.",
    HOST_FORBIDDEN: "Chỉ truy cập bằng localhost hoặc 127.0.0.1 với đúng port.",
    REVEAL_REQUIRED: "Bật hiển thị dữ liệu trước khi tìm kiếm theo giá trị nhạy cảm.",
    INVALID_PAGE: "Giới hạn trang không hợp lệ hoặc offset vượt miền 32-bit được hỗ trợ.",
    SERVER_BUSY: "Server đang xử lý các request khác. Thử lại sau.",
    NETWORK_ERROR: "Không kết nối được server. Kiểm tra emlab serve-data còn đang chạy.",
    DIRECTORY_TOO_LARGE: "Thư mục có quá 5.000 mục; hãy cấu hình data root hẹp hơn.",
    SCHEMA_TOO_LARGE: "Schema vượt giới hạn 500 bảng hoặc 128 cột; chọn database khác.",
    PAIR_INVALID: "Hợp đồng cặp hoặc evidence không hợp lệ. Dừng trang, không đoán dữ liệu hay suy nhãn.",
    PAIR_REFERENCE_MISMATCH: "Không đối soát được ID/scope/hash giữa cặp và catalog. Không ghép theo tên hoặc dùng record thay thế.",
  };
  function status(message, error = false) {
    byId("status").textContent = message;
    byId("status").classList.toggle("error", error);
    byId("status").hidden = !message;
  }
  function showError(error) {
    status(messages[error.message] || "Không thể đọc dữ liệu. Input không bị thay đổi; không có raw values trong thông báo lỗi.", true);
  }
  async function api(route, parameters = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch(`/api/${route}?${new URLSearchParams(parameters)}`, { headers: { "X-Explorer-Token": token, Accept: "application/json" }, cache: "no-store", credentials: "same-origin", signal: controller.signal });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "READ_FAILED");
      return result;
    } catch (error) {
      if (error instanceof TypeError || error.name === "AbortError") throw new Error("NETWORK_ERROR");
      throw error;
    } finally { clearTimeout(timer); }
  }
  function empty(message, detail = "") {
    return `<div class="empty-state"><strong>${escape(message)}</strong>${escape(detail)}</div>`;
  }
  function setView(view) {
    if (view === "help") { byId("help-dialog").showModal(); return; }
    byId("files-view").hidden = view !== "files" && view !== "pairs";
    byId("overview-view").hidden = view !== "overview";
    byId("guide-view").hidden = view !== "guide";
    document.querySelectorAll("[data-nav]").forEach((button) => {
      button.classList.toggle("active", button.dataset.nav === view);
      if (button.dataset.nav === view) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
  }
  function renderMetrics() {
    const report = state.overview;
    const metrics = [
      ["Bản ghi hợp lệ", report?.records, "Corpus trong profile.json"],
      ["Doanh nghiệp", report?.companies, "Giữ nguyên tenant scope"],
      ["Retrieval queries", report?.queries, "Counts trong run_summary.json"],
      ["Candidate pairs", report?.pairs, "Chưa nhãn · Không phải gold"],
    ];
    byId("live-metrics").innerHTML = metrics.map(([label, value, note], index) => `<article class="metric${index === 0 ? " featured" : ""}"><div class="metric-top">${label}<span class="metric-icon">${["▤", "♧", "↗", "◇"][index]}</span></div><div class="metric-value">${core.number(value)}</div><div class="metric-bottom">${report ? note : "Không có report hợp lệ ở thư mục này"}</div></article>`).join("");
    if (!report) {
      byId("overview-description").textContent = "Không có report published được hỗ trợ ở thư mục hiện tại. Vẫn có thể mở từng file thật.";
      byId("overview-content").innerHTML = empty("Không tự dựng số liệu thay thế", "Chọn snapshot có manifest, profile, run_summary và dataset_qa. .partial không được coi là snapshot published.");
      return;
    }
    byId("overview-description").textContent = "Aggregate reports đọc từ thư mục hiện tại. Không rehash hoặc chạy lại QA toàn dataset.";
    const labels = ["1 record", "2–100", "101–1k", "1k–10k", "> 10k"], maximum = Math.max(1, ...report.strata);
    const coverage = report.queries ? (report.queries - report.no_hit) / report.queries : null;
    byId("overview-content").innerHTML = `<div class="overview-layout"><div><div class="chart-legend"><span>Doanh nghiệp theo quy mô bản ghi</span><span>${core.number(report.companies)} tổng</span></div><div class="bar-chart" role="img" aria-label="Phân bố doanh nghiệp">${report.strata.map((value, index) => `<div class="bar-column"><div class="bar" style="height:${value / maximum * 87}%"><span class="bar-number">${core.number(value)}</span></div><span class="bar-label">${labels[index]}</span></div>`).join("")}</div></div><div class="overview-facts">${[["Query coverage ≠ recall", core.percent(coverage)], ["Directed hits", core.number(report.hits)], ["No-hit queries", core.number(report.no_hit)], ["Quarantined rows", core.number(report.quarantined)], ["QA status · report khai báo", report.qa_status.toUpperCase()], ["SHA-256 verification trong UI", "CHƯA CHẠY"]].map(([label, value]) => `<div class="stat-row"><span>${label}</span><strong>${value}</strong></div>`).join("")}</div></div><div class="subtle-note">Không có precision/recall hoặc nhãn identity trong các counts này. Không dùng held-out gold để chọn rules, prompts hay thresholds.</div>`;
  }
  function renderFiles() {
    const listing = state.listing;
    if (!listing) return;
    const query = byId("file-search").value.toLocaleLowerCase("vi-VN");
    const symbols = { directory: "▱", sqlite: "DB", json: "{}", jsonl: "JL", text: "TXT", other: "…" };
    byId("file-list").innerHTML = listing.entries.map((entry, index) => ({ entry, index })).filter(({ entry }) => entry.name.toLocaleLowerCase("vi-VN").includes(query)).map(({ entry, index }) => `<button class="file-entry${state.entry?.path === entry.path ? " selected" : ""}" data-entry="${index}"><span class="file-symbol ${entry.kind}">${symbols[entry.kind]}</span><span><strong>${escape(entry.name)}</strong><small>${entry.kind === "directory" ? "THƯ MỤC" : `${entry.kind.toUpperCase()} · ${core.bytes(entry.size)}`}${entry.partial ? " · ARCHIVED ATTEMPT" : ""}</small>${entry.kind !== "directory" ? `<small class="file-purpose">${escape(guide.describe(entry.name).role)}</small>` : ""}</span></button>`).join("") || empty("Không có mục phù hợp");
    byId("directory-count").textContent = `${listing.total} mục · Đang nạp ${listing.entries.length} mục`;
    byId("directory-page").textContent = `${Math.floor(state.directoryOffset / 200) + 1} / ${Math.max(1, Math.ceil(listing.total / 200))}`;
    byId("directory-prev").disabled = state.directoryOffset === 0;
    byId("directory-next").disabled = listing.next_offset === null;
    byId("up-button").disabled = listing.parent === null;
    byId("path-bar").textContent = `Data root${state.entry ? ` / ${state.entry.path}` : state.directory ? ` / ${state.directory}` : ""}`;
  }
  function resetFile() {
    byId("record-dialog").close();
    byId("record-content").textContent = "";
    byId("record-comparison").replaceChildren();
    state.entry = null;
    state.page = null;
    state.reveal = false;
    state.table = "";
    state.column = "";
    state.value = "";
    state.revision = "";
    state.offset = 0;
    state.cursor = 0;
    state.history = [];
    byId("filter-value").value = "";
    byId("file-title").textContent = "Chọn một file để bắt đầu";
    byId("file-type").textContent = "SOURCE VIEWER";
    byId("file-description").textContent = "Đọc trực tiếp trong data root được cấu hình.";
    byId("sqlite-controls").hidden = true;
    byId("schema-summary").hidden = true;
    byId("file-guide").hidden = true;
    byId("file-guide-content").replaceChildren();
    byId("viewer-content").innerHTML = empty("Dữ liệu ở lại trong local workspace", "Chọn file để đọc schema hoặc từng trang dữ liệu thật.");
    renderPagination();
  }

  function resetPosition() {
    state.offset = 0;
    state.cursor = 0;
    state.history = [];
  }
  function renderSchema(page) {
    if (page.kind !== "sqlite") return;
    byId("file-guide-content").innerHTML = guide.renderFile(state.entry.name, state.table);
    byId("schema-summary").hidden = !page.columns.length;
    byId("schema-summary").innerHTML = page.columns.map((column) => `<span class="schema-column">${escape(column.name)}<small>${escape(column.type || "untyped")}${column.primary_key ? " · PK" : ""}</small></span>`).join("");
    byId("column-select").innerHTML = '<option value="">Không lọc</option>' + page.columns.map((column) => `<option value="${escape(column.name)}">${escape(column.name)}</option>`).join("");
    byId("column-select").value = state.column;
  }
  async function loadPage() {
    if (!state.entry || state.entry.kind === "other") return;
    const epoch = ++state.epoch;
    state.page = null;
    byId("record-dialog").close();
    byId("record-content").textContent = "";
    byId("record-comparison").replaceChildren();
    byId("viewer-content").innerHTML = '<div class="loading-state">Đang đọc một trang từ file thật…</div>';
    renderPagination();
    const parameters = { path: state.entry.path, reveal: state.reveal ? "1" : "0", limit: byId("page-size").value, revision: state.revision };
    if (["jsonl", "text", "pairs"].includes(state.entry.kind)) parameters.cursor = state.cursor;
    else parameters.offset = state.offset;
    if (state.entry.kind === "sqlite") Object.assign(parameters, { table: state.table, column: state.column, value: state.value });
    try {
      const page = await api(state.entry.kind, parameters);
      if (epoch !== state.epoch) return;
      state.page = page;
      state.revision = page.revision;
      renderSchema(page);
      renderPage();
      status(page.invalid ? `${page.invalid} dòng không hợp lệ trong trang đã đọc. Không echo nội dung lỗi; không tự sửa input.` : "", Boolean(page.invalid));
    } catch (error) {
      if (epoch !== state.epoch) return;
      showError(error);
      byId("viewer-content").innerHTML = empty("Không thể nạp trang này", "Input không bị chỉnh sửa. Giảm page size, mở lại file hoặc đọc thông báo phía trên.");
      renderPagination();
    }
  }
  async function openFile(entry) {
    if (entry.name === "candidate_pairs.jsonl" && entry.kind === "jsonl") {
      return openPairs(entry.path.split("/").slice(0, -1).join("/"));
    }
    const epoch = ++state.epoch;
    resetFile();
    state.entry = entry;
    setView(entry.kind === "pairs" ? "pairs" : "files");
    byId("file-title").textContent = entry.name;
    byId("file-type").textContent = `${entry.kind.toUpperCase()} · READ ONLY`;
    byId("file-description").textContent = `${core.bytes(entry.size)} trên đĩa · Không sao chép dữ liệu vào repo hoặc mock`;
    if (entry.kind === "pairs") byId("file-description").textContent = "candidate_pairs.jsonl ⋈ catalog.sqlite3.records × 2 · Theo entity_id, đối soát scope/hash · Không ghép theo tên";
    byId("file-guide").hidden = false;
    byId("file-guide-content").innerHTML = guide.renderFile(entry.kind === "pairs" ? "candidate_pairs.jsonl" : entry.name);
    byId("sqlite-controls").hidden = entry.kind !== "sqlite";
    byId("partial-warning").hidden = !entry.partial;
    renderFiles();
    renderPagination();
    status("");
    if (entry.kind === "other") {
      byId("viewer-content").innerHTML = empty("Chỉ hiển thị metadata cho định dạng này", "Không có endpoint tải binary tùy ý. Có thể xem SQLite, JSON, JSONL, Markdown, CSV và các file text được hỗ trợ.");
      return;
    }
    if (entry.kind === "sqlite") {
      byId("viewer-content").innerHTML = '<div class="loading-state">Đang đọc schema SQLite, không COUNT toàn bảng…</div>';
      byId("table-select").replaceChildren();
      byId("column-select").innerHTML = '<option value="">Không lọc</option>';
      try {
        const schema = await api("sqlite", { path: entry.path });
        if (epoch !== state.epoch) return;
        byId("table-select").innerHTML = schema.tables.map((table) => `<option value="${escape(table.name)}"${table.readable ? "" : " disabled"}>${escape(table.name)}${table.readable ? "" : ` · ${escape(table.type)} (metadata only)`}</option>`).join("");
        state.table = schema.tables.find((table) => table.name === "records" && table.readable)?.name || schema.tables.find((table) => table.readable)?.name || "";
        byId("table-select").value = state.table;
        state.revision = schema.revision;
      } catch (error) {
        if (epoch === state.epoch) {
          showError(error);
          byId("viewer-content").innerHTML = empty("Không đọc được schema SQLite", "Database vẫn giữ nguyên. Không bỏ qua WAL/journal hoặc tự sửa file.");
        }
        return;
      }
    }
    await loadPage();
  }
  function openPairs(directory = state.directory) {
    return openFile({ name: "So sánh cặp · tên hàng & evidence", kind: "pairs", path: directory, partial: directory.split("/").some((part) => part.toLowerCase().endsWith(".partial")) });
  }
  function showRecord(index) {
    if (!state.page || !state.reveal || index < 0 || index >= state.page.rows.length) return;
    const row = state.page.rows[index];
    const record = state.page.kind === "sqlite" ? Object.fromEntries(state.page.columns.map((column, columnIndex) => [column.name, row[columnIndex]])) : row;
    byId("record-title").textContent = `${state.entry.name} · hàng ${index + 1} trong trang`;
    byId("record-comparison").innerHTML = pairs.isBundle(record) ? pairs.detail(record) : "";
    byId("record-content").textContent = JSON.stringify(record, null, 2);
    byId("record-dialog").showModal();
  }

  const guideDialog = byId("guide-dialog");
  let guideTrigger = null;
  let guideBackdropPressed = false;
  byId("main").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-guide-kind]");
    if (!button || guideDialog.open) return;
    const detail = guide.renderDetail(button.dataset.guideKind, button.dataset.guideKey || "");
    if (!detail) return;
    guideTrigger = button;
    byId("guide-title").textContent = detail.title;
    byId("guide-subtitle").textContent = detail.subtitle;
    byId("guide-dialog-content").innerHTML = detail.body;
    document.documentElement.classList.add("guide-modal-open");
    guideDialog.showModal();
    byId("guide-dialog-content").scrollTop = 0;
  });
  byId("close-guide").addEventListener("click", () => guideDialog.close());
  guideDialog.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    const targets = [...guideDialog.querySelectorAll("button, [href], input, select, textarea, [tabindex]")].filter((element) => element.tabIndex >= 0 && !element.matches(":disabled") && element.getClientRects().length);
    const first = targets[0];
    const last = targets.at(-1);
    if (first && ((event.shiftKey && document.activeElement === first) || (!event.shiftKey && document.activeElement === last))) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    }
  });
  guideDialog.addEventListener("close", () => {
    byId("guide-dialog-content").replaceChildren();
    byId("guide-title").textContent = "";
    byId("guide-subtitle").textContent = "";
    document.documentElement.classList.remove("guide-modal-open");
    guideBackdropPressed = false;
    if (guideTrigger?.isConnected) guideTrigger.focus({ preventScroll: true });
    guideTrigger = null;
  });
  function outsideGuide(event) {
    const bounds = guideDialog.getBoundingClientRect();
    return event.target === guideDialog && (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom);
  }
  guideDialog.addEventListener("pointerdown", (event) => { guideBackdropPressed = outsideGuide(event); });
  guideDialog.addEventListener("click", (event) => {
    if (guideBackdropPressed && outsideGuide(event)) guideDialog.close();
    guideBackdropPressed = false;
  });
  byId("guide-content").innerHTML = guide.renderGuide();
  byId("share-warning").hidden = !shared;
  document.querySelectorAll("[data-nav]").forEach((button) => button.addEventListener("click", () => button.dataset.nav === "pairs" ? openPairs() : setView(button.dataset.nav)));
  byId("help-button").addEventListener("click", () => byId("help-dialog").showModal());
  byId("close-help").addEventListener("click", () => byId("help-dialog").close());
  byId("close-record").addEventListener("click", () => byId("record-dialog").close());
  byId("record-dialog").addEventListener("close", () => { byId("record-content").textContent = ""; byId("record-comparison").replaceChildren(); });
  byId("root-button").addEventListener("click", () => { setView("files"); openDirectory(""); });
  byId("refresh-button").addEventListener("click", () => state.entry ? openFile(state.entry) : openDirectory(state.directory, state.directoryOffset));
  byId("up-button").addEventListener("click", () => { if (state.listing && state.listing.parent !== null) openDirectory(state.listing.parent); });
  byId("directory-prev").addEventListener("click", () => openDirectory(state.directory, Math.max(0, state.directoryOffset - 200)));
  byId("directory-next").addEventListener("click", () => { if (state.listing && state.listing.next_offset !== null) openDirectory(state.directory, state.listing.next_offset); });
  byId("file-search").addEventListener("input", renderFiles);
  byId("file-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-entry]");
    if (!button) return;
    const entry = state.listing.entries[Number(button.dataset.entry)];
    if (entry.kind === "directory") openDirectory(entry.path);
    else openFile(entry);
  });
  byId("viewer-content").addEventListener("click", (event) => {
    const button = event.target.closest("[data-record]");
    if (button) showRecord(Number(button.dataset.record));
  });
  byId("privacy-button").addEventListener("click", () => {
    if (!state.reveal && !confirm("Cho phép API trả và hiển thị giá trị gốc của file đang mở (tên hàng, tenant/record IDs, giá hoặc contact nếu có)? Không chia sẻ màn hình có dữ liệu nhạy cảm.")) return;
    state.reveal = !state.reveal;
    state.column = "";
    state.value = "";
    byId("filter-value").value = "";
    resetPosition();
    loadPage();
  });
  byId("table-select").addEventListener("change", () => {
    state.table = byId("table-select").value;
    state.column = "";
    state.value = "";
    byId("filter-value").value = "";
    resetPosition();
    loadPage();
  });
  byId("filter-button").addEventListener("click", () => {
    state.column = byId("column-select").value;
    state.value = byId("filter-value").value;
    resetPosition();
    loadPage();
  });
  byId("filter-value").addEventListener("keydown", (event) => { if (event.key === "Enter") byId("filter-button").click(); });
  byId("page-size").addEventListener("change", () => { resetPosition(); loadPage(); });
  byId("next-button").addEventListener("click", () => {
    if (!state.page) return;
    const next = state.page.next_cursor ?? state.page.next_offset ?? null;
    if (next === null) return;
    state.history.push({ offset: state.offset, cursor: state.cursor });
    if (["jsonl", "text", "pairs"].includes(state.entry.kind)) state.cursor = next;
    else state.offset = next;
    loadPage();
  });
  byId("prev-button").addEventListener("click", () => {
    const previous = state.history.pop();
    if (!previous) return;
    Object.assign(state, previous);
    loadPage();
  });

  async function start() {
    renderMetrics();
    renderPagination();
    if (location.protocol === "file:" || !/^[a-f0-9]{64}$/.test(token)) {
      status("Trang này cần backend thật: chạy uv run --locked emlab serve-data --data-dir data --port 8787 rồi mở http://127.0.0.1:8787. Không dùng file:// cho Data Explorer.", true);
      byId("connection-label").textContent = "Chưa có server";
      return;
    }
    try {
      const configuration = await api("status");
      byId("connection-label").textContent = shared ? "Shared · password protected" : "Local API connected";
      await openDirectory(configuration.default_path);
    } catch (error) { showError(error); byId("connection-label").textContent = "Mất kết nối"; }
  }
  start();
  async function openDirectory(path, offset = 0) {
    const epoch = ++state.epoch;
    resetFile();
    setView("files");
    state.overview = null;
    renderMetrics();
    status("Đang đọc thư mục và metadata report từ server local…");
    try {
      const [listing, report] = await Promise.all([api("list", { path, offset }), api("overview", { path }).catch(() => null)]);
      if (epoch !== state.epoch) return;
      state.listing = listing;
      state.directory = listing.path;
      state.directoryOffset = offset;
      state.overview = report;
      byId("file-search").value = "";
      byId("partial-warning").hidden = !listing.partial;
      renderMetrics();
      renderFiles();
      status("");
    } catch (error) { if (epoch === state.epoch) showError(error); }
  }
  function renderPagination() {
    const page = state.page;
    const next = page?.next_cursor ?? page?.next_offset ?? null;
    byId("prev-button").disabled = !state.history.length || !page;
    byId("next-button").disabled = next === null || !page;
    byId("privacy-button").disabled = !state.entry || state.entry.kind === "other";
    byId("privacy-button").textContent = state.reveal ? "Ẩn nội dung nhạy cảm" : "Hiện nội dung nhạy cảm";
    byId("privacy-button").setAttribute("aria-pressed", String(state.reveal));
    byId("column-select").disabled = !state.reveal;
    byId("filter-value").disabled = !state.reveal;
    byId("filter-button").disabled = !state.reveal;
    byId("page-summary").textContent = page ? `${page.rows.length} ${page.kind === "pairs" ? "cặp" : "hàng"} · ${["jsonl", "text", "pairs"].includes(page.kind) ? `byte ${page.cursor} · ${page.invalid} dòng lỗi/bỏ qua` : `offset ${page.offset}${page.total !== null ? ` / ${core.number(page.total)}` : " · không COUNT toàn bảng"}`} · ${next === null ? "cuối dữ liệu" : "còn trang sau"}` : "Chưa nạp trang dữ liệu";
  }
  function cell(value, rowIndex) {
    if (value !== null && typeof value === "object") return `<button class="nested-cell" data-record="${rowIndex}">${Array.isArray(value) ? `Array · ${value.length}` : `Object · ${Object.keys(value).length}`} ↗</button>`;
    return `<span class="data-cell${value === null ? " null-value" : ""}">${escape(value === null ? "null" : String(value))}</span>`;
  }
  function rowsTable(columns, values) {
    return `<div class="table-wrap"><table><thead><tr><th scope="col">Xem</th>${columns.map((name) => `<th scope="col">${escape(name)}</th>`).join("")}</tr></thead><tbody>${values.map((row, rowIndex) => `<tr><td><button class="record-link" data-record="${rowIndex}" aria-label="Xem hàng ${rowIndex + 1}">↗ ${rowIndex + 1}</button></td>${row.map((value) => `<td>${cell(value, rowIndex)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  function renderPage() {
    const page = state.page;
    let content = "";
    if (page.masked) content += '<div class="masked-banner">API chưa trả giá trị nghiệp vụ. Bật “Hiện nội dung nhạy cảm” để xem record thực.</div>';
    if (!page.rows.length) content += empty(page.kind === "sqlite" && !state.table ? "Chọn bảng SQLite để đọc" : "Không có hàng ở trang này", page.invalid ? "Có dòng JSONL không parse được; xem count phía dưới và tiếp tục bằng cursor." : "Không suy ra nhãn hoặc giá trị thay thế cho dữ liệu thiếu.");
    else if (page.kind === "sqlite") content += rowsTable(page.columns.map((column) => column.name), page.rows);
    else if (page.kind === "text") content += `<pre class="json-content">${escape(page.rows.join("\n"))}</pre>`;
    else if (page.masked) content += rowsTable(["Nội dung"], page.rows.map((value) => [value]));
    else if (page.rows.every(pairs.isBundle)) content += '<div class="pair-notice">Cặp ứng viên chưa nhãn · BM25 thấp hơn là tốt hơn, không phải xác suất match. Trang theo thứ tự file, không phải random sample hoặc gold.</div><div class="joined-pairs">' + page.rows.map(pairs.card).join("") + "</div>";
    else if (page.kind === "json" && page.shape !== "array") content += `<pre class="json-content">${escape(JSON.stringify(page.rows[0], null, 2))}</pre>`;
    else if (page.rows.every((row) => row !== null && typeof row === "object" && !Array.isArray(row))) {
      const columns = [...new Set(page.rows.flatMap((row) => Object.keys(row)))].slice(0, 12);
      content += rowsTable(columns, page.rows.map((row) => columns.map((name) => Object.hasOwn(row, name) ? row[name] : "[không có field]")));
      if (page.rows.some((row) => Object.keys(row).length > 12)) content += '<div class="masked-banner">Bảng hiển thị tối đa 12 field. Nhấn ↗ để xem nguyên record.</div>';
    } else content += rowsTable(["Giá trị gốc"], page.rows.map((row) => [row]));
    byId("viewer-content").innerHTML = content;
    renderPagination();
  }
})();
