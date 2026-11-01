const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const fixture = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const program = fs.readFileSync(process.argv[3], 'utf8');
const storage = new Map();
let now = Date.parse('2026-10-27T10:00:00+07:00');
const downloads = [];

class Element {
  constructor(id) {
    this.id = id; this.textContent = ''; this.value = ''; this.disabled = false;
    this.tagName = id === 'reason' ? 'SELECT' : 'BUTTON';
    this.listeners = {}; this.attributes = {};
  }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  setAttribute(name, value) { this.attributes[name] = value; }
  click() { if (!this.disabled && this.listeners.click) this.listeners.click({target: this}); }
  remove() {}
}

function launch() {
  const elements = Object.fromEntries(fixture.ids.map(id => [id, new Element(id)]));
  elements.payload.textContent = JSON.stringify(fixture.payload);
  const sandbox = {
    document: {
      getElementById: id => elements[id] || null,
      createElement: () => new Element('download-anchor'),
      body: {appendChild() {}}, addEventListener() {},
    },
    localStorage: {getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value)},
    Blob,
    URL: {createObjectURL: blob => {downloads.push(blob); return 'blob:fabricated';}, revokeObjectURL() {}},
    Date: class extends Date {constructor(...args) {super(...(args.length ? args : [now]));} static now() {return now;}},
    setTimeout: callback => callback(),
    fetch() {throw new Error('Unexpected network call');},
    XMLHttpRequest() {throw new Error('Unexpected network call');},
  };
  vm.runInNewContext(program, sandbox, {timeout: 2000});
  return elements;
}

(async () => {
  let elements = launch();
  assert.match(elements.progress.textContent, /^0 \//);
  assert.equal(elements.download.disabled, true);
  assert.equal(elements.finish.disabled, true);
  assert.equal(elements['label-match'].attributes['aria-pressed'], 'false');
  elements['label-match'].click();
  assert.match(elements.progress.textContent, /^1 \//);
  elements.download.click();
  const first = await downloads.at(-1).text();
  assert.equal(JSON.parse(first).judgments.length, 1);
  now += 60_000;
  elements.download.click();
  assert.equal(await downloads.at(-1).text(), first, 'Unchanged export must replay exact bytes');
  elements.next.click();
  elements['label-unknown'].click();
  assert.match(elements.progress.textContent, /^1 \//, 'Unknown needs an explicit reason');
  assert.equal(elements.reason.disabled, false);
  elements.reason.value = 'insufficient_evidence';
  elements.reason.listeners.change({target: elements.reason});
  assert.match(elements.progress.textContent, /^2 \//);
  assert.equal(elements.finish.disabled, true, 'Partial selection is not a complete packet');
  elements.download.click();
  const selected = await downloads.at(-1).text();
  const submission = JSON.parse(selected);
  assert.deepEqual(submission.judgments.map(row => row.label), ['match', 'unknown']);
  assert.equal(submission.packet_sha256, fixture.payload.packet_sha256);
  assert.equal(submission.reviewer_id, fixture.payload.packet.reviewer_id);
  now += 60_000;
  elements = launch();
  assert.match(elements.progress.textContent, /^2 \//, 'Draft should survive reload');
  elements.download.click();
  assert.equal(await downloads.at(-1).text(), selected, 'Reload must preserve replay timestamp');
  process.stdout.write(selected);
})().catch(error => {process.stderr.write(error.stack); process.exitCode = 1;});
