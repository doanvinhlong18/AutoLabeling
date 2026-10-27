const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const script = fs.readFileSync(process.argv[3], 'utf8');
const storage = new Map(), downloads = [];
let now = Date.parse(input.created_at) + 60_000;
const ids = ['payload','message','position','progress','left-name','right-name','evidence','guideline',
 'llm','agent','change','previous','next','download','finish','reason','reviewer',
 'label-match','label-non_match','label-unknown'];
class Element {
 constructor(){this.textContent='';this.value='';this.disabled=false;this.attributes={};this.listeners={};}
 setAttribute(k,v){this.attributes[k]=v;}
 addEventListener(k,fn){this.listeners[k]=fn;}
 click(){if(!this.disabled&&this.listeners.click)this.listeners.click({target:this});}
 remove(){}
}
function launch(){
 const elements=Object.fromEntries(ids.map(k=>[k,new Element()]));
 elements.payload.textContent=JSON.stringify(input);
 const sandbox={document:{getElementById:id=>elements[id],createElement:()=>new Element(),body:{appendChild(){}}},
 localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v)},Blob,
 URL:{createObjectURL:b=>{downloads.push(b);return 'blob:fabricated';},revokeObjectURL(){}},
 Date:class extends Date{constructor(...args){super(...(args.length?args:[now]));}static now(){return now;}},
 setTimeout:fn=>fn(),fetch(){throw Error('Unexpected network');}};
 vm.runInNewContext(script,sandbox,{timeout:2000});return elements;
}
(async()=>{
 let e=launch();assert.match(e.progress.textContent,/^0 \//);
 assert.equal(e['label-match'].attributes['aria-pressed'],'false');
 assert.equal(e.download.disabled,true);assert.equal(e.finish.disabled,true);
 assert.ok(e.llm.textContent);assert.ok(e.agent.textContent);
 e['label-non_match'].click();e.download.click();const initial=await downloads.at(-1).text();
 now+=60_000;e.download.click();assert.equal(await downloads.at(-1).text(),initial);
 e.next.click();e['label-unknown'].click();assert.match(e.progress.textContent,/^1 \//);
 e.reason.value='insufficient_evidence';e.reason.listeners.change({target:e.reason});
 assert.match(e.progress.textContent,/^2 \//);e.download.click();const selected=await downloads.at(-1).text();
 const payload=JSON.parse(selected);assert.equal(payload.schema_version,'assisted_review_submission.v1');
 assert.deepEqual(payload.reviews.map(r=>r.judgment.label),['non_match','unknown']);
 assert.equal(payload.reviews[0].result_sha256,input.tasks[0].result_sha256);
 now+=60_000;e=launch();e.download.click();assert.equal(await downloads.at(-1).text(),selected);
 assert.equal(e.finish.disabled,true);process.stdout.write(selected);
})().catch(err=>{process.stderr.write(err.stack);process.exitCode=1;});
