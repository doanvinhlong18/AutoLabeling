const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const script = fs.readFileSync(process.argv[3], 'utf8');
const storage = new Map(), downloads = [];
let now = Date.parse(input.created_at) + 60_000;
const ids = ['payload','message','position','progress','left-name','right-name','evidence','guideline',
 'llm','agent','change','previous','next','download','finish','reason','reviewer',
 'label-match','label-non_match','label-unknown','agree','edit','editor','save-edit','cancel-edit',
 'agent-label','agent-reason','llm-explanation','left-unit','right-unit','review-status',
 'task-list','filter','kept','corrected','remaining','progress-bar','reason-field','demo-notice'];
class Element {
 constructor(){this.textContent='';this.value='';this.disabled=false;this.hidden=false;this.attributes={};this.listeners={};this.children=[];}
 setAttribute(k,v){this.attributes[k]=v;}
 addEventListener(k,fn){this.listeners[k]=fn;}
 click(){if(!this.disabled&&this.listeners.click)this.listeners.click({target:this});}
 appendChild(child){this.children.push(child);}
 replaceChildren(...children){this.children=children;}
 remove(){}
}
function launch(payload=input, saved=storage){
 const elements=Object.fromEntries(ids.map(k=>[k,new Element()]));
 elements.payload.textContent=JSON.stringify(payload);
 const sandbox={document:{getElementById:id=>elements[id],createElement:()=>new Element(),body:{appendChild(){}}},
 localStorage:{getItem:k=>saved.get(k)||null,setItem:(k,v)=>saved.set(k,v)},Blob,
 URL:{createObjectURL:b=>{downloads.push(b);return 'blob:fabricated';},revokeObjectURL(){}},
 Date:class extends Date{constructor(...args){super(...(args.length?args:[now]));}static now(){return now;}},
 setTimeout:fn=>fn(),fetch(){throw Error('Unexpected network');}};
 vm.runInNewContext(script,sandbox,{timeout:2000});return elements;
}
(async()=>{
 let e=launch();assert.match(e.progress.textContent,/^0 \//);
 assert.equal(e['label-match'].attributes['aria-pressed'],'false');
 assert.equal(e.download.disabled,true);assert.equal(e.finish.disabled,true);
 assert.equal(e.editor.hidden,true);
 assert.ok(e.llm.textContent);assert.ok(e.agent.textContent);
 // Browsing a pair never accepts its machine label.
 e.next.click();assert.match(e.progress.textContent,/^0 \//);e.previous.click();
 // Explicit acceptance uses the post-Agent label, then moves to the next pending pair.
 e.agree.click();assert.match(e.progress.textContent,/^1 \//);assert.match(e.position.textContent,/Cặp 2 /);
 e.download.click();const initial=await downloads.at(-1).text();
 assert.equal(JSON.parse(initial).reviews[0].judgment.label,input.tasks[0].agent.label);
 now+=60_000;e.download.click();assert.equal(await downloads.at(-1).text(),initial);
 // An unsaved edit and cancelling do not replace an accepted decision.
 e['task-list'].children[0].click();e.edit.click();
 const corrected=input.tasks[0].agent.label==='non_match'?'match':'non_match';
 e['label-'+corrected].click();e.download.click();assert.equal(await downloads.at(-1).text(),initial);
 e['cancel-edit'].click();assert.equal(e.editor.hidden,true);
 e.edit.click();e['label-'+corrected].click();e['save-edit'].click();
 assert.match(e.position.textContent,/Cặp 2 /);assert.equal(e.corrected.textContent,1);
 // Unknown edits require a reason and an explicit save; reload preserves drafts only.
 e.edit.click();e['label-match'].click();e['label-unknown'].click();assert.match(e.progress.textContent,/^1 \//);
 assert.equal(e['save-edit'].disabled,true);e=launch();assert.equal(e.editor.hidden,false);
 assert.match(e.progress.textContent,/^1 \//);assert.equal(e['save-edit'].disabled,true);
 e.reason.value='insufficient_evidence';e.reason.listeners.change({target:e.reason});
 assert.match(e.progress.textContent,/^1 \//);e['save-edit'].click();
 assert.match(e.progress.textContent,/^2 \//);e.download.click();const selected=await downloads.at(-1).text();
 const payload=JSON.parse(selected);assert.equal(payload.schema_version,'assisted_review_submission.v1');
 assert.deepEqual(payload.reviews.map(r=>r.judgment.label),[corrected,'unknown']);
 assert.equal(payload.reviews[0].result_sha256,input.tasks[0].result_sha256);
 now+=60_000;e=launch();e.download.click();assert.equal(await downloads.at(-1).text(),selected);
 assert.equal(e.finish.disabled,true);
 e.filter.value='reviewed';e.filter.listeners.change({target:e.filter});assert.equal(e['task-list'].children.length,2);
 e.filter.value='pending';e.filter.listeners.change({target:e.filter});assert.equal(e['task-list'].children.length,input.tasks.length-2);
 // Agreeing to unknown copies the displayed semantic reason; no fabricated negative.
 const unknown=structuredClone(input);unknown.tasks[0].agent.label='unknown';unknown.tasks[0].agent.reason_codes=['evidence_conflict'];
 let separate=launch(unknown,new Map());separate.agree.click();separate.download.click();
 let exported=JSON.parse(await downloads.at(-1).text());assert.equal(exported.reviews[0].judgment.label,'unknown');
 assert.deepEqual(exported.reviews[0].judgment.reason_codes,['evidence_conflict']);
 unknown.tasks[0].agent.reason_codes=[];separate=launch(unknown,new Map());separate.agree.click();
 assert.match(separate.progress.textContent,/^0 \//);assert.equal(separate['save-edit'].disabled,true);
 // Older drafts migrate, but a different packet does not inherit decisions.
 const legacy=new Map([['emlab.assisted.v1:'+input.packet_sha256,JSON.stringify({index:0,answers:{[input.tasks[0].task_id]:{label:'match',reason:''}}})]]);
 separate=launch(input,legacy);assert.match(separate.progress.textContent,/^1 \//);
 const other=structuredClone(input);other.packet_sha256='different-packet';separate=launch(other,legacy);assert.match(separate.progress.textContent,/^0 \//);
 // Opaque task IDs must not become inherited object keys.
 const opaque=structuredClone(input);opaque.tasks[0].task_id='__proto__';separate=launch(opaque,new Map());separate.agree.click();
 assert.match(separate.progress.textContent,/^1 \//);separate.download.click();
 assert.equal(JSON.parse(await downloads.at(-1).text()).reviews[0].judgment.task_id,'__proto__');
 // Untrusted unit values never appear as trusted evidence in the visible fields.
 const untrusted=structuredClone(input),proof=Object.values(untrusted.tasks[0].alias_evidence).find(p=>p.side==='A'&&p.field==='trusted_unit_name');
 proof.status='untrusted';proof.value='UNTRUSTED_VALUE';separate=launch(untrusted,new Map());
 assert.doesNotMatch(String(separate['left-unit'].textContent),/UNTRUSTED_VALUE/);
 assert.ok(separate.evidence.children.every(row=>row.children.every(child=>child.textContent!=='UNTRUSTED_VALUE')));
 // Completing all assignments requires one explicit acceptance per pair.
 separate=launch(input,new Map());for(let i=0;i<input.tasks.length;i++)separate.agree.click();
 assert.equal(separate.finish.disabled,false);separate.finish.click();exported=JSON.parse(await downloads.at(-1).text());
 assert.equal(exported.reviews.length,input.tasks.length);
 process.stdout.write(selected);
})().catch(err=>{process.stderr.write(err.stack);process.exitCode=1;});
