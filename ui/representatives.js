const token = document.querySelector('meta[name="entitylab-server-token"]').content;
const byId = id => document.getElementById(id);
const fmt = value => Number(value || 0).toLocaleString('vi-VN');
const percent = value => value == null ? '—' : (value * 100).toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + '%';
const gib = value => value == null ? '—' : (value / 1073741824).toLocaleString('vi-VN', { maximumFractionDigits: 2 }) + ' GiB';
const stageNames = { preflight: 'Kiểm tra', ingestion: 'Nạp dữ liệu', embedding: 'Tạo vector', clustering: 'Gán cụm', selection: 'Chọn đại diện', coverage: 'Đo độ phủ', retrieval: 'Truy xuất' };
const signalNames = { tokens: 'Token', ngrams: 'Cụm từ', numbers: 'Chuỗi số', number_units: 'Số + đơn vị', codes: 'Mã', unit: 'Unit tin cậy' };
let current;
let pageOffset = 0;
let rowTotal = 0;
let requestSerial = 0;
async function fetchData(run = '') {
  const response = await fetch('/api/representatives' + (run ? '?run=' + encodeURIComponent(run) : ''), { headers: { 'X-Explorer-Token': token } });
  if (!response.ok) throw new Error('Không đọc được run đã chọn. Kiểm tra server và artifact.');
  return response.json();
}
function setText(id, value) { byId(id).textContent = value; }
function metricRow(label, value, width, kind = '') {
  const row = document.createElement('div'); row.className = 'metric-row';
  const heading = document.createElement('div'); heading.className = 'metric-label';
  const name = document.createElement('span'); name.textContent = label;
  const number = document.createElement('b'); number.textContent = value;
  heading.append(name, number);
  const track = document.createElement('div'); track.className = 'track';
  const fill = document.createElement('div'); fill.className = 'fill'; fill.style.width = Math.max(0, Math.min(100, width)) + '%';
  track.append(fill); row.append(heading, track); return row;
}
function renderClusters() {
  const sort = byId('sort').value;
  const clusters = [...current.clusters].sort((a, b) => sort === 'id' ? a.cluster - b.cluster : b[sort] - a[sort]);
  const max = Math.max(1, ...clusters.map(row => row.size));
  const chart = byId('cluster-chart'); chart.replaceChildren();
  for (const row of clusters) {
    const bar = document.createElement('button'); bar.type = 'button'; bar.className = 'cluster-bar';
    bar.style.height = Math.max(3, row.size / max * 100) + '%';
    bar.style.setProperty('--selected-height', Math.max(2, row.selected / row.size * 100) + '%');
    bar.setAttribute('aria-label', 'Cụm ' + row.cluster + ': ' + fmt(row.size) + ' đầu vào, ' + fmt(row.selected) + ' đại diện');
    bar.title = bar.getAttribute('aria-label');
    bar.addEventListener('click', () => {
      setText('cluster-detail', 'CỤM ' + row.cluster + '   ·   ' + fmt(row.size) + ' đầu vào   ·   ' + fmt(row.selected) + ' đại diện   ·   khoảng cách TB ' + row.dispersion.toFixed(3));
      byId('cluster-filter').value = String(row.cluster); pageOffset = 0; loadRows();
    });
    chart.append(bar);
  }
}
function render(data) {
  current = data; const summary = data.summary;
  setText('representatives', fmt(summary.representatives));
  setText('detail-title', fmt(summary.representatives) + ' dòng đại diện');
  setText('selection-ratio', percent(summary.representatives / summary.unique_inputs) + ' đầu vào duy nhất được chọn');
  setText('unique', fmt(summary.unique_inputs)); setText('duplicates', fmt(summary.duplicate_rows) + ' dòng trùng · ' + fmt(summary.rejected_rows) + ' loại bỏ');
  setText('scopes', fmt(summary.scopes_with_representatives)); setText('cluster-count', fmt(summary.clusters_nonempty) + ' cụm · ' + fmt(summary.clusters_unrepresented) + ' cụm bỏ trống');
  setText('duration', (data.total_seconds / 3600).toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + ' giờ');
  setText('sample-caption', fmt(data.summary.input_rows) + ' dòng đầu vào'); setText('run-status', 'Đã hoàn tất · Chỉ đọc');
  const filter = byId('cluster-filter'); filter.replaceChildren();
  const all = document.createElement('option'); all.value = ''; all.textContent = 'Tất cả cụm'; filter.append(all);
  for (const row of [...data.clusters].sort((a, b) => a.cluster - b.cluster)) {
    const option = document.createElement('option'); option.value = String(row.cluster);
    option.textContent = 'Cụm ' + row.cluster + ' · ' + fmt(row.selected); filter.append(option);
  }
  pageOffset = 0; byId('name-search').value = ''; byId('reveal').checked = false;
  byId('name-search').disabled = true; renderClusters(); loadRows();
  const signals = byId('signals'); signals.replaceChildren();
  for (const [key, label] of Object.entries(signalNames)) {
    const value = data.coverage.signals[key]; signals.append(metricRow(label, percent(value), (value || 0) * 100));
  }
  const stages = byId('stages'); stages.replaceChildren();
  const maximum = Math.max(1, ...Object.values(data.stages).filter(Number.isFinite));
  for (const [key, value] of Object.entries(data.stages)) {
    if (value == null) continue;
    stages.append(metricRow(stageNames[key] || key, (value / 60).toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + ' phút', value / maximum * 100));
  }
  const resources = byId('resources'); resources.replaceChildren();
  for (const [label, key] of [['RAM cao nhất', 'peak_ram_bytes'], ['Run lớn nhất', 'peak_run_disk_bytes'], ['Đĩa trống thấp nhất', 'minimum_free_disk_bytes']]) {
    const card = document.createElement('div'); card.className = 'resource';
    const number = document.createElement('strong'); number.textContent = gib(data.resources[key]);
    const title = document.createElement('span'); title.textContent = label; card.append(number, title); resources.append(card);
  }
  const distance = data.coverage.distance;
  byId('distance').replaceChildren();
  const title = document.createElement('strong'); title.textContent = 'Khoảng cách cosine tới đại diện gần nhất';
  const body = document.createElement('span'); body.textContent = distance ? 'p50 ' + Number(distance['50']).toFixed(3) + '  ·  p90 ' + Number(distance['90']).toFixed(3) + '  ·  p99 ' + Number(distance['99']).toFixed(3) + '  / mẫu ' + fmt(data.coverage.sample_size) : 'Chưa đo';
  byId('distance').append(title, body);
  byId('dashboard').hidden = false;
}
async function loadRows() {
  if (!current) return;
  const serial = ++requestSerial;
  const reveal = byId('reveal').checked;
  const params = new URLSearchParams({ run: current.selected, offset: String(pageOffset),
                                      limit: '25', reveal: reveal ? '1' : '0' });
  const cluster = byId('cluster-filter').value;
  if (cluster !== '') params.set('cluster', cluster);
  if (reveal && byId('name-search').value.trim()) params.set('q', byId('name-search').value.trim());
  setText('page-status', 'Đang đọc trang…');
  try {
    const response = await fetch('/api/representatives/rows?' + params, { headers: { 'X-Explorer-Token': token } });
    if (response.status === 404) throw new Error('Server đang chạy bản cũ. Dừng và chạy lại serve-representatives rồi tải lại trang.');
    if (!response.ok) throw new Error('Không đọc được danh sách đại diện.');
    const result = await response.json(); if (serial !== requestSerial) return;
    rowTotal = result.total;
    const body = byId('rows'); body.replaceChildren();
    for (const entry of result.rows) {
      const tr = document.createElement('tr');
      const cells = [entry.cluster + ' / ' + entry.rank,
                     reveal ? entry.raw_name : 'Đã che',
                     reveal ? entry.normalized_name : 'Đã che',
                     reveal ? entry.trusted_unit_name || '—' : 'Đã che',
                     reveal ? entry.scope_id + ' / ' + entry.source_id : 'Đã che',
                     Number(entry.distance).toFixed(3), String(entry.duplicate_count)];
      for (const value of cells) { const td = document.createElement('td'); td.textContent = value;
        if (value === 'Đã che') td.className = 'muted-cell'; tr.append(td); }
      body.append(tr);
    }
    setText('page-status', rowTotal ? fmt(pageOffset + 1) + '–' + fmt(pageOffset + result.rows.length) + ' / ' + fmt(rowTotal) : 'Không có dòng phù hợp');
    byId('prev').disabled = pageOffset === 0;
    byId('next').disabled = pageOffset + result.rows.length >= rowTotal;
  } catch (error) { if (serial === requestSerial) setText('page-status', error.message); }
}
async function load(run) {
  try { byId('error').hidden = true; render(await fetchData(run)); }
  catch (error) { byId('dashboard').hidden = true; byId('error').hidden = false; byId('error').textContent = error.message; }
}
async function start() {
  try {
    const listing = await fetchData(); const select = byId('run');
    if (!listing.runs.length) throw new Error('Chưa có run đại diện v2 hoàn tất trong data/representatives/runs.');
    for (const name of listing.runs) { const option = document.createElement('option'); option.value = name; option.textContent = name; select.append(option); }
    const preferred = listing.runs.includes('pilot-v2-500k-50k-fixed') ? 'pilot-v2-500k-50k-fixed' : listing.runs[0];
    select.value = preferred; await load(preferred);
    select.addEventListener('change', () => load(select.value)); byId('sort').addEventListener('change', renderClusters);
    byId('cluster-filter').addEventListener('change', () => { pageOffset = 0; loadRows(); });
    byId('search-button').addEventListener('click', () => { pageOffset = 0; loadRows(); });
    byId('name-search').addEventListener('keydown', event => { if (event.key === 'Enter') { pageOffset = 0; loadRows(); } });
    byId('reveal').addEventListener('change', () => { byId('rows').replaceChildren(); byId('name-search').disabled = !byId('reveal').checked; byId('name-search').value = ''; pageOffset = 0; loadRows(); });
    byId('prev').addEventListener('click', () => { pageOffset = Math.max(0, pageOffset - 25); loadRows(); });
    byId('next').addEventListener('click', () => { if (pageOffset + 25 < rowTotal) { pageOffset += 25; loadRows(); } });
  } catch (error) { byId('error').hidden = false; byId('error').textContent = error.message; }
}
start();
