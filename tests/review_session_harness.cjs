const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const fixture = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const program = fs.readFileSync(process.argv[3], 'utf8');
const downloads=[], storage=new Map();
let now=Date.parse((fixture.payload.packet||fixture.payload).created_at)+60000, mono=0;
class Element {
 constructor(id=''){this.id=id;this.textContent='';this.value='';this.disabled=false;this.hidden=false;this.listeners={};this.attributes={};this.children=[];this.files=[];}
 setAttribute(k,v){this.attributes[k]=v;}
 addEventListener(k,f){this.listeners[k]=f;}
 click(){if(!this.disabled&&this.listeners.click)return this.listeners.click({target:this});}
 appendChild(c){this.children.push(c);}
 replaceChildren(...c){this.children=c;}
 remove(){}
}
function launch(payload=fixture.payload,options={}){
 const e=Object.fromEntries(fixture.ids.map(id=>[id,new Element(id)]));
 e.payload.textContent=JSON.stringify(payload);
 const events={},docEvents={},intervals=[],writes=[];
 const sandbox={document:{visibilityState:'visible',hasFocus:()=>true,getElementById:id=>e[id]||null,
  createElement:()=>new Element(),body:{appendChild(){}},addEventListener:(k,f)=>{docEvents[k]=f;}},
 localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>{if(options.storageFail)throw Error('quota');storage.set(k,v);}},
 Blob,URL:{createObjectURL:b=>{downloads.push(b);return 'blob:fabricated';},revokeObjectURL(){}},
 Date:class extends Date{constructor(...a){super(...(a.length?a:[now]));}static now(){return now;}},
 performance:options.fallback?undefined:{now:()=>mono},setTimeout:f=>f(),setInterval:f=>intervals.push(f),
 addEventListener:(k,f)=>{events[k]=f;},fetch(){throw Error('No network');},
 showSaveFilePicker:options.picker?async()=>({createWritable:async()=>({write:async x=>{if(options.writeFail)throw Error('denied');writes.push(x);},close:async()=>{}})}):undefined};
 vm.runInNewContext(program,sandbox,{timeout:2000});
 return {e,sandbox,events,docEvents,intervals,writes,tick(){intervals.forEach(f=>f());},async restore(value){e['session-file'].files=[{size:JSON.stringify(value).length,text:async()=>JSON.stringify(value)}];await e['session-file'].listeners.change({target:e['session-file']});}};
}
function advance(ms){mono+=ms;now+=ms;}
async function last(){return JSON.parse(await downloads.at(-1).text());}
function firstTask(payload){return (payload.packet||payload).tasks[0].task_id;}
(async()=>{
 let app=launch();assert.match(app.e.progress.textContent,/^0 \//);
 advance(10000);app.tick();
 // Label selection/acceptance uses each form's existing semantics; backup cannot accept for us.
 if(fixture.mode==='assisted'){app.docEvents.pointerdown({target:app.e.agree});app.docEvents.click({target:app.e.agree,type:'click'});app.e.agree.click();}else{app.docEvents.pointerdown({target:app.e['label-match']});app.docEvents.click({target:app.e['label-match'],type:'click'});app.e['label-match'].click();}
 if(fixture.mode==='assisted'){app.e.edit.click();app.e['label-unknown'].click();assert.match(app.e.progress.textContent,/^1 \//);}
 advance(5000);app.tick();app.e['session-backup'].click();
 const backup=await last();assert.equal(backup.schema_version,'review_checkpoint.v1');
 assert.equal(backup.review_mode,fixture.mode);
 const firstExpected=fixture.mode==='assisted'?10000:15000;
 assert.equal(backup.timing.tasks[0].active_ms,firstExpected);assert.equal(backup.timing.tasks[0].wall_ms,firstExpected);
 assert.equal(backup.timing.tasks.reduce((n,t)=>n+t.wall_ms,0),15000);
 assert.equal(backup.timing.tasks[0].actions[fixture.mode==='assisted'?'accept':'select'],1);
 // Backup includes human draft/timing only, never model explanations or source names.
 const serialized=JSON.stringify(backup);assert.ok(!serialized.includes('initial_proposal'));
 if(fixture.mode==='assisted')assert.ok(!serialized.includes(fixture.payload.tasks[0].agent.explanation));
 app=launch();assert.match(app.e.progress.textContent,/^1 \//);
 advance(90000);app.tick();app.e['session-timing'].click();
 let timing=await last();let task=timing.tasks.find(t=>t.task_id===firstTask(fixture.payload));
 assert.ok(task.active_ms<=task.wall_ms);assert.ok(task.active_ms<=45000);
 // Hidden/blurred time adds wall time but never active time.
 app.sandbox.document.visibilityState='hidden';app.docEvents.visibilitychange();
 app.events.blur();app.e['session-timing'].click();const before=await last();
 advance(45000);app.tick();app.e['session-timing'].click();const hidden=await last();
 assert.deepEqual(hidden.tasks.map(t=>t.active_ms),before.tasks.map(t=>t.active_ms));
 app.sandbox.document.visibilityState='visible';app.docEvents.visibilitychange();app.events.focus();
 // Bad restore is atomic and rejects reviewer, packet, mode, task and duration tampering.
 for(const mutate of [b=>b.reviewer_id='fabricated-other',b=>b.packet_sha256='0'.repeat(64),b=>b.review_mode='wrong',b=>b.task_ids.reverse(),b=>b.timing.tasks[0].active_ms=-1]){
  const bad=structuredClone(backup);mutate(bad);const progress=app.e.progress.textContent;await app.restore(bad);
  assert.match(app.e['session-status'].textContent,/không hợp lệ/);assert.equal(app.e.progress.textContent,progress);
 }
 await app.restore(backup);assert.match(app.e['session-status'].textContent,/Đã khôi phục/);
 app.e.download.click();const submission=await last();
 assert.equal(submission.schema_version,fixture.submission_schema || (fixture.mode==='assisted'?'assisted_review_submission.v1':'annotation_submission.v1'));
 assert.equal('timing' in submission,false);
 // File writing is opt-in; periodic writes only occur after the explicit picker action.
 let bound=launch(fixture.payload,{picker:true});assert.equal(bound.writes.length,0);
 await bound.e['session-bind'].click();assert.equal(bound.writes.length,1);
 advance(61000);bound.tick();await new Promise(resolve=>setImmediate(resolve));assert.equal(bound.writes.length,2);
 assert.equal(JSON.parse(bound.writes[1]).packet_sha256,fixture.payload.packet_sha256);
 const unsupported=launch();await unsupported.e['session-bind'].click();assert.match(unsupported.e['session-status'].textContent,/không hỗ trợ/);
 const denied=launch(fixture.payload,{picker:true,writeFail:true});await denied.e['session-bind'].click();assert.match(denied.e['session-status'].textContent,/Không ghi được/);assert.equal(denied.writes.length,0);
 const broken=launch(fixture.payload,{storageFail:true});broken.tick();assert.match(broken.e['session-status'].textContent,/Không lưu được/);
 // Clock rollback fallback is explicitly flagged and never makes negative durations.
 const fallback=launch(fixture.payload,{fallback:true});now-=1000;fallback.tick();fallback.e['session-timing'].click();timing=await last();
 assert.ok(timing.clock_anomalies>=1);assert.ok(timing.tasks.every(t=>t.active_ms>=0&&t.wall_ms>=t.active_ms));
 process.stdout.write(JSON.stringify({submission,timing}));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
