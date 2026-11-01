"""Shared offline timing/checkpoint UI; judgments retain their existing schemas."""

from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from entity_matching.annotation.contracts import AnnotationContract
from entity_matching.lexical.contracts import Sha256
from entity_matching.schemas import Nonblank


class TaskTiming(AnnotationContract):
    task_id: Nonblank = Field(repr=False)
    wall_ms: float = Field(ge=0, allow_inf_nan=False)
    active_ms: float = Field(ge=0, allow_inf_nan=False)
    visits: int = Field(ge=0)
    actions: dict[Literal["select", "reason", "navigate", "edit", "accept", "save", "cancel"], int]

    @model_validator(mode="after")
    def durations(self):
        if self.active_ms > self.wall_ms or any(v < 0 for v in self.actions.values()):
            raise ValueError("Timing values are inconsistent")
        return self


class ReviewTiming(AnnotationContract):
    schema_version: Literal["review_timing.v1"]
    packet_sha256: Sha256
    reviewer_id: Nonblank = Field(repr=False)
    review_mode: Literal["blind_reference", "assisted"]
    captured_at: AwareDatetime
    clock_source: Literal["performance", "date_fallback"]
    idle_threshold_ms: Literal[30000]
    clock_anomalies: int = Field(ge=0)
    observations_only: Literal[True]
    tasks: tuple[TaskTiming, ...] = Field(repr=False)

    @model_validator(mode="after")
    def unique_tasks(self):
        if len({t.task_id for t in self.tasks}) != len(self.tasks):
            raise ValueError("Timing cannot repeat tasks")
        return self


def validate_timing_binding(report, *, packet_sha256, reviewer_id, review_mode, task_ids):
    """Check sidecar identity only; local timings are not authenticated reading proof."""
    try:
        report = ReviewTiming.model_validate_json(report.model_dump_json())
        if (
            report.packet_sha256 != packet_sha256
            or report.reviewer_id != reviewer_id
            or report.review_mode != review_mode
            or not {t.task_id for t in report.tasks} <= set(task_ids)
        ):
            raise ValueError("Timing binding mismatch")
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Review timing verification failed") from None
    return report


SESSION_HTML = """
<section class="panel" aria-label="Lưu phiên duyệt và thời gian">
<h2>Bản nháp và thời gian duyệt</h2>
<p class="muted">Tự lưu nháp trong browser mỗi 5 giây. Bản sao ngoài browser cần tải checkpoint
hoặc chọn file backup nếu trình duyệt hỗ trợ. Không tự gửi dữ liệu.</p>
<div class="toolbar row">
<button id="session-backup" type="button">Tải checkpoint</button>
<button id="session-restore" type="button">Khôi phục checkpoint</button>
<input id="session-file" type="file" accept="application/json,.json" hidden>
<button id="session-bind" type="button">Chọn file backup định kỳ</button>
<button id="session-timing" type="button">Xuất timing</button>
</div><p id="session-status" role="status" aria-live="polite"></p>
<p class="muted">Active time dừng khi mất focus, ẩn tab hoặc không thao tác quá 30 giây.
Timing là quan sát hỗ trợ, không chứng minh người đã đọc hoặc nhãn đúng.</p>
</section>
"""

SESSION_SCRIPT = r"""
;(() => {
'use strict';
const d=JSON.parse(document.getElementById('payload').textContent), p=d.packet||d;
const mode=d.packet?p.review_mode:d.review_mode, reviewer=p.reviewer_id, hash=d.packet_sha256;
const ts=p.tasks, ids=ts.map(t=>t.task_id), key='emlab.review.session.v1:'+mode+':'+reviewer+':'+hash;
const draftKey=(mode==='assisted'?'emlab.assisted.v1:':'emlab.calibration.v1:')+hash;
const el=id=>document.getElementById(id), status=message=>{if(el('session-status'))el('session-status').textContent=message;};
if(!['blind_reference','assisted'].includes(mode)||!ids.length)return;
const hasPerf=typeof performance!=='undefined'&&typeof performance.now==='function';
const clock=()=>hasPerf?performance.now():Date.now();
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
let metrics=Object.create(null), anomalies=0, last=clock(), activity=last, current=ids[state.index];
let focused=typeof document.hasFocus==='function'?document.hasFocus():true;
let visible=document.visibilityState!=='hidden', handle=null, writing=false, backupAt=last;
const row=id=>metrics[id]||(metrics[id]={task_id:id,wall_ms:0,active_ms:0,visits:0,actions:Object.create(null)});
function validMetrics(value){
 if(!value||typeof value!=='object'||Array.isArray(value))throw Error('invalid');
 const out=Object.create(null);
 for(const [id,t] of Object.entries(value)){
  if(!ids.includes(id)||!t||t.task_id!==id||!Number.isFinite(t.wall_ms)||!Number.isFinite(t.active_ms)||t.active_ms<0||t.wall_ms<t.active_ms||!Number.isInteger(t.visits)||t.visits<0||!t.actions||typeof t.actions!=='object'||Array.isArray(t.actions))throw Error('invalid');
  const actions=Object.create(null);
  for(const [a,n] of Object.entries(t.actions)){if(!['select','reason','navigate','edit','accept','save','cancel'].includes(a)||!Number.isInteger(n)||n<0)throw Error('invalid');actions[a]=n;}
  out[id]={task_id:id,wall_ms:t.wall_ms,active_ms:t.active_ms,visits:t.visits,actions};
 }return out;
}
try{const old=JSON.parse(localStorage.getItem(key)||'null');if(old){if(old.packet_sha256!==hash||old.review_mode!==mode||old.reviewer_id!==reviewer)throw Error('invalid');metrics=validMetrics(old.metrics);anomalies=Number.isInteger(old.clock_anomalies)&&old.clock_anomalies>=0?old.clock_anomalies:0;}}
catch(_){status('Không đọc được timing cũ; nhãn nháp vẫn giữ riêng. Hãy tải checkpoint.');}
row(current).visits++;
function flush(){
 const now=clock(), delta=now-last;
 if(!Number.isFinite(delta)||delta<0){anomalies++;last=now;activity=now;return;}
 const r=row(current);r.wall_ms+=delta;
 if(focused&&visible)r.active_ms+=Math.min(delta,Math.max(0,activity+30000-last));
 last=now;
}
function save(){
 try{persist();if(localStorage.getItem(draftKey)!==JSON.stringify(state))throw Error('draft');localStorage.setItem(key,JSON.stringify({packet_sha256:hash,review_mode:mode,reviewer_id:reviewer,metrics,clock_anomalies:anomalies}));return true;}
 catch(_){status('Không lưu được timing/nháp trong browser. Tải checkpoint trước khi đóng trang.');return false;}
}
function visit(){const id=ids[state.index];if(id!==current){current=id;row(current).visits++;activity=clock();}}
const previousRender=render;
render=function(...args){flush();const value=previousRender(...args);visit();save();return value;};
function action(event){
 flush();activity=clock();
 const id=event&&event.target&&event.target.id;
 const kind=id==='reason'?(event.type==='change'?'reason':null):id&&id.startsWith('label-')?'select':({'previous':'navigate','next':'navigate','edit':'edit','agree':'accept','save-edit':'save','cancel-edit':'cancel'})[id];
 if(kind){const actions=row(current).actions;actions[kind]=(actions[kind]||0)+1;}save();
}
if(typeof document.addEventListener==='function'){
 for(const event of ['pointerdown','keydown'])document.addEventListener(event,()=>{flush();activity=clock();save();},true);
 for(const event of ['click','change'])document.addEventListener(event,action,true);
 document.addEventListener('visibilitychange',()=>{flush();visible=document.visibilityState!=='hidden';if(visible&&focused)activity=clock();save();});
}
if(typeof globalThis.addEventListener==='function'){
 globalThis.addEventListener('blur',()=>{flush();focused=false;save();});
 globalThis.addEventListener('focus',()=>{flush();focused=true;activity=clock();save();});
 globalThis.addEventListener('pagehide',()=>{flush();save();});
}
function timing(){flush();return {schema_version:'review_timing.v1',packet_sha256:hash,reviewer_id:reviewer,review_mode:mode,captured_at:new Date().toISOString(),clock_source:hasPerf?'performance':'date_fallback',idle_threshold_ms:30000,clock_anomalies:anomalies,observations_only:true,tasks:ids.filter(id=>own(metrics,id)).map(id=>metrics[id])};}
function checkpoint(){return {schema_version:'review_checkpoint.v1',packet_sha256:hash,reviewer_id:reviewer,review_mode:mode,task_ids:ids,timing:timing(),draft_state:JSON.parse(JSON.stringify(state))};}
function download(value,prefix){
 const blob=new Blob([JSON.stringify(value,null,2)+'\n'],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');
 a.href=url;a.download=prefix+'-'+reviewer+'-'+hash.slice(0,12)+'.json';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function cleanAnswers(value){
 if(!value||typeof value!=='object'||Array.isArray(value))throw Error('invalid');
 const out=Object.create(null);
 for(const [id,a] of Object.entries(value)){
  if(!ids.includes(id)||!a||!['match','non_match','unknown'].includes(a.label)||!['','insufficient_evidence','evidence_conflict'].includes(a.reason)||Object.keys(a).some(k=>!['label','reason'].includes(k)))throw Error('invalid');
  out[id]={label:a.label,reason:a.reason};
 }return out;
}
function restore(value){
 if(!value||value.schema_version!=='review_checkpoint.v1'||value.packet_sha256!==hash||value.reviewer_id!==reviewer||value.review_mode!==mode||JSON.stringify(value.task_ids)!==JSON.stringify(ids))throw Error('binding');
 const t=value.timing,s=value.draft_state;
 if(!t||t.schema_version!=='review_timing.v1'||t.packet_sha256!==hash||t.reviewer_id!==reviewer||t.review_mode!==mode||t.idle_threshold_ms!==30000||t.observations_only!==true||!Array.isArray(t.tasks)||!Number.isInteger(t.clock_anomalies)||t.clock_anomalies<0||!['performance','date_fallback'].includes(t.clock_source)||typeof t.captured_at!=='string'||!Number.isFinite(Date.parse(t.captured_at)))throw Error('timing');
 const map=Object.create(null);for(const r of t.tasks){if(!r||own(map,r.task_id))throw Error('timing');map[r.task_id]=r;}
 const nextMetrics=validMetrics(map);
 const allowed=mode==='assisted'?['index','answers','drafts','exportAt','fingerprint']:['index','answers','exportAt','exportFingerprint'];
 if(!s||!Number.isInteger(s.index)||s.index<0||s.index>=ids.length||Object.keys(s).some(k=>!allowed.includes(k)))throw Error('state');
 const next={index:s.index,answers:cleanAnswers(s.answers),exportAt:null};
 if(mode==='assisted'){next.drafts=cleanAnswers(s.drafts||{});next.fingerprint=null;}else next.exportFingerprint=null;
 if(s.exportAt!==null&&s.exportAt!==undefined){if(typeof s.exportAt!=='string'||!Number.isFinite(Date.parse(s.exportAt)))throw Error('timestamp');next.exportAt=s.exportAt;}
 const fingerprint=mode==='assisted'?s.fingerprint:s.exportFingerprint;
 if(fingerprint!==null&&fingerprint!==undefined&&typeof fingerprint!=='string')throw Error('fingerprint');
 if(mode==='assisted')next.fingerprint=fingerprint||null;else next.exportFingerprint=fingerprint||null;
 // Validate everything before mutation; restore replaces this local draft explicitly.
 state=next;metrics=nextMetrics;anomalies=t.clock_anomalies;current=ids[state.index];last=clock();activity=last;row(current).visits++;
 render();if(save())status('Đã khôi phục checkpoint đúng người/packet/mode. Kiểm tra nhãn trước khi xuất.');
}
async function writeBackup(){
 if(!handle||writing)return;writing=true;
 try{const payload=JSON.stringify(checkpoint(),null,2)+'\n',w=await handle.createWritable();await w.write(payload);await w.close();backupAt=clock();status('Đã ghi backup vào file bạn chọn.');}
 catch(_){handle=null;status('Không ghi được file backup. Draft browser vẫn giữ; hãy tải checkpoint.');}
 finally{writing=false;}
}
function bind(id,fn){if(el(id))el(id).addEventListener('click',fn);}
bind('session-backup',()=>{download(checkpoint(),'checkpoint');backupAt=clock();save();status('Đã yêu cầu tải checkpoint. Kiểm tra file trong Downloads; browser có thể chặn tải.');});
bind('session-timing',()=>{download(timing(),'timing');save();});
bind('session-restore',()=>{if(el('session-file'))el('session-file').click();});
if(el('session-file'))el('session-file').addEventListener('change',async event=>{
 try{const file=event.target.files&&event.target.files[0];if(!file)return;if(file.size>2*1024*1024)throw Error('size');restore(JSON.parse(await file.text()));}
 catch(_){status('Checkpoint không hợp lệ hoặc khác người/packet/mode. Bản nháp hiện tại không bị thay.');}
 finally{event.target.value='';}
});
bind('session-bind',async()=>{
 if(typeof globalThis.showSaveFilePicker!=='function'){status('Browser không hỗ trợ ghi file định kỳ. Dùng Tải checkpoint; draft browser vẫn tự lưu.');return;}
 handle=null;
 try{handle=await globalThis.showSaveFilePicker({suggestedName:'checkpoint-'+reviewer+'-'+hash.slice(0,12)+'.json',types:[{description:'Review checkpoint',accept:{'application/json':['.json']}}]});await writeBackup();}
 catch(_){status('Chưa chọn file backup; draft browser vẫn giữ.');}
});
if(typeof setInterval==='function')setInterval(()=>{
 flush();const ok=save();
 if(handle&&clock()-backupAt>=60000)void writeBackup();
 else if(ok&&!handle)status(clock()-backupAt>=60000?'Nháp đã lưu trong browser. Đến lúc tải checkpoint ngoài browser.':'Nháp đã lưu trong browser; chưa có file backup định kỳ.');
},5000);
if(save())status('Đã bật lưu nháp/timing riêng theo người, packet và mode. Chọn cách backup ngoài browser.');
})();
"""
