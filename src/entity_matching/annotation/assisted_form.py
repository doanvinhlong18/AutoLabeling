"""Accept or correct machine labels offline, with explicit human and exposure bindings."""

import html
import json

from entity_matching.annotation.assisted_contracts import checked
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.review_form import _integrity
from entity_matching.annotation.review_session import SESSION_HTML, SESSION_SCRIPT

CSS = r"""
:root{font-family:Arial,sans-serif;color:#173c43;background:#f4f6f6;font-size:16px;line-height:1.5;color-scheme:light}*{box-sizing:border-box}body{margin:0}button,select{font:inherit}button{cursor:pointer;border:1px solid #cedbdc;border-radius:9px;background:#fff;padding:10px 15px;color:#173c43;font-weight:600;min-height:44px}button:hover:not(:disabled){background:#eef5f4;border-color:#7da8a3}button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #358a82;outline-offset:3px}button:disabled{opacity:.45;cursor:default}[hidden]{display:none!important}
.shell{max-width:1480px;margin:auto;padding:24px 30px}.top{background:#fff;border-bottom:1px solid #dce5e5}.top .shell{padding-top:20px;padding-bottom:20px}.eyebrow{font-size:.75rem;letter-spacing:.12em;font-weight:bold;color:#547477}h1{font-size:1.7rem;margin:5px 0 8px;line-height:1.25}h2{font-size:1.05rem;margin:0 0 14px}p{margin:8px 0}.muted{color:#60787b;font-size:.9rem}.topline,.row{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.topline{justify-content:space-between}.reviewer{background:#edf3f3;border-radius:20px;padding:6px 12px;font-size:.85rem}.notice{padding:9px 14px;background:#fff6df;color:#735819;border:1px solid #ecdcac;border-radius:8px;font-size:.85rem;margin-top:14px}
.layout{display:grid;grid-template-columns:200px minmax(0,1fr);gap:26px;align-items:start}.queue{position:sticky;top:20px}.queue h2{margin-bottom:5px}.queue progress{width:100%;height:8px;accent-color:#287b70;margin:12px 0}.queue-filter{width:100%;padding:9px;border:1px solid #cedbdc;border-radius:8px;background:#fff;color:#173c43;margin:10px 0}.task-list{display:grid;gap:6px;max-height:60vh;overflow:auto;padding:3px}.task-button{display:flex;justify-content:space-between;align-items:center;text-align:left;padding:9px 10px;font-size:.85rem;gap:8px}.task-button[aria-current="true"]{border-color:#287b70;box-shadow:inset 3px 0 #287b70;background:#e9f3f1}.task-state{font-size:.75rem;color:#60787b;font-weight:normal}.task-button.done .task-state{color:#287b70}.queue-stats{font-size:.83rem;color:#60787b;margin-top:12px}
.work{min-width:0}.work-heading{display:flex;align-items:center;justify-content:space-between;gap:15px;margin-bottom:16px}.work-heading strong{font-size:1.2rem}.navigation{display:flex;gap:8px}.navigation button{font-size:.85rem;padding:8px 12px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:20px}.goods{background:#fff;border:1px solid #dce5e5;border-radius:13px;padding:22px;min-width:0}.goods-heading{display:flex;align-items:center;gap:10px;font-size:.8rem;color:#60787b;margin-bottom:15px}.side{display:inline-flex;align-items:center;justify-content:center;background:#ecf3f2;color:#287b70;width:29px;height:29px;border-radius:7px;font-weight:bold}.name{font-size:1.18rem;font-weight:600;overflow-wrap:anywhere;line-height:1.5;min-height:72px}.unit{margin-top:18px;border-top:1px solid #edf1f1;padding-top:12px;font-size:.88rem}.unit span{font-weight:bold}
.results{display:grid;grid-template-columns:minmax(0,1fr) 310px;gap:18px;align-items:start}.panel{background:#fff;border:1px solid #dce5e5;border-radius:13px;padding:22px;min-width:0}.machine{border-top:3px solid #769c97}.human{border-top:3px solid #287b70}.label{display:inline-block;background:#eef2f3;color:#36575d;border-radius:7px;padding:6px 11px;font-weight:bold;font-size:1rem}.label.match{background:#e4f3ec;color:#20694d}.label.non_match{background:#f6eae7;color:#8c493b}.label.unknown{background:#fff2d7;color:#89621c}.explanation{white-space:pre-wrap;overflow-wrap:anywhere;margin:16px 0;font-size:.95rem}.llm-line{border-top:1px solid #e7eded;padding-top:12px;margin-top:16px;font-size:.85rem;color:#60787b}.llm-line b{color:#173c43}.small-label{font-size:.75rem;font-weight:bold;letter-spacing:.04em;color:#60787b;margin-bottom:10px}.actions{display:grid;gap:10px;margin:16px 0 12px}.primary{background:#287b70;color:#fff;border-color:#287b70}.primary:hover:not(:disabled){background:#20675e;color:#fff}.secondary{background:#f8faf9}.review-status{margin:12px 0;font-size:.9rem;font-weight:600}.review-status.saved{color:#20694d}.choices{display:grid;gap:8px;margin:14px 0}.choices button{text-align:left;font-size:.9rem}.choices button[aria-pressed="true"]{background:#e9f3f1;border:2px solid #287b70;padding:9px 14px}.editor{border-top:1px solid #e7eded;padding-top:15px;margin-top:15px}.editor select{width:100%;padding:9px;border:1px solid #cedbdc;border-radius:8px;background:#fff;margin:7px 0 14px}.editor .row button{flex:1}.help{font-size:.82rem;color:#60787b;margin-top:12px}
.evidence-box{margin-top:18px}.evidence-box details+details{border-top:1px solid #edf1f1;margin-top:14px;padding-top:14px}summary{cursor:pointer;font-weight:600;font-size:.9rem}.proof{margin-top:10px;padding:10px 0;border-bottom:1px solid #edf1f1;font-size:.86rem;overflow-wrap:anywhere}.proof b{display:block}.proof small{color:#60787b}.guideline{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.85rem;background:#f6f8f8;border-radius:8px;padding:12px}.bottom{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:14px;margin-top:20px}.export-buttons{display:flex;gap:8px;flex-wrap:wrap}.export-buttons button{font-size:.85rem}.message{font-size:.9rem;margin-top:12px;color:#20695a;min-height:24px}
@media(min-width:1200px){.human{position:sticky;top:20px}}@media(max-width:1050px){.results{grid-template-columns:1fr}.human{order:-1}.actions{grid-template-columns:1fr 1fr}.name{min-height:0}}@media(max-width:740px){.shell{padding:18px 16px}.layout{display:block}.queue{position:static;margin-bottom:20px}.task-list{grid-template-columns:repeat(3,1fr);max-height:145px}.queue-stats{display:none}.pair{grid-template-columns:1fr}.work-heading{align-items:flex-start}.navigation{flex-direction:column}.goods,.panel{padding:18px}.actions{grid-template-columns:1fr}h1{font-size:1.4rem}.name{font-size:1.08rem}}
.shell{padding-top:18px;padding-bottom:18px}.top .shell{padding-top:15px;padding-bottom:15px}.top h1{font-size:1.5rem}.notice{margin-top:10px;padding:7px 12px}.goods{padding:18px}.goods-heading{margin-bottom:12px}.name{min-height:54px}.unit{margin-top:12px;padding-top:10px}.pair{margin-bottom:16px}.panel{padding:19px}
@media(max-width:1050px){.human{order:0}}
"""

SCRIPT = r"""
'use strict';
const data=JSON.parse(document.getElementById('payload').textContent),tasks=data.tasks;
const labels=['match','non_match','unknown'],reasons=['insufficient_evidence','evidence_conflict'];
const titles={match:'Cùng SKU',non_match:'Khác SKU',unknown:'Chưa đủ thông tin'};
const reasonTitles={insufficient_evidence:'Thiếu bằng chứng',evidence_conflict:'Bằng chứng mâu thuẫn'};
const key='emlab.assisted.v1:'+data.packet_sha256;
let state={index:0,answers:Object.create(null),drafts:Object.create(null),exportAt:null,fingerprint:null},filter='all';
function el(id){return document.getElementById(id);}function text(id,value){el(id).textContent=value;}
function clean(a){return a&&labels.includes(a.label)?{label:a.label,reason:reasons.includes(a.reason)?a.reason:''}:null;}
try{const saved=JSON.parse(localStorage.getItem(key)||'null');if(saved&&typeof saved==='object'){
 state.index=Number.isInteger(saved.index)?Math.max(0,Math.min(tasks.length-1,saved.index)):0;
 for(const task of tasks){const a=clean(saved.answers&&saved.answers[task.task_id]),d=clean(saved.drafts&&saved.drafts[task.task_id]);
  if(a)state.answers[task.task_id]=a;if(d)state.drafts[task.task_id]=d;}
 if(typeof saved.exportAt==='string'&&Number.isFinite(Date.parse(saved.exportAt))){state.exportAt=saved.exportAt;state.fingerprint=saved.fingerprint;}
}}catch(_){text('message','Không đọc được draft; hãy tải JSON trước khi đóng.');}
function persist(){try{localStorage.setItem(key,JSON.stringify(state));}catch(_){text('message','Không lưu được draft. Hãy tải JSON trước khi đóng trang.');}}
function ready(a){return a&&labels.includes(a.label)&&(a.label!=='unknown'||reasons.includes(a.reason));}
function reviews(){return tasks.filter(t=>ready(state.answers[t.task_id])).map(t=>{
 const a=state.answers[t.task_id];return {result_sha256:t.result_sha256,judgment:{task_id:t.task_id,label:a.label,
 reason_codes:[a.label==='match'?'identity_supported':a.label==='non_match'?'identity_conflict':a.reason],
 evidence_ids:t.evidence.filter(e=>a.label==='unknown'||e.status==='observed').map(e=>e.evidence_id)}};
});}
function nextPending(){for(let offset=1;offset<tasks.length;offset++){const index=(state.index+offset)%tasks.length;
 if(!ready(state.answers[tasks[index].task_id])){state.index=index;return;}}
 if(state.index<tasks.length-1)state.index++;}
function commit(answer){if(!ready(answer))return false;const id=tasks[state.index].task_id;
 if(JSON.stringify(state.answers[id])!==JSON.stringify(answer)){state.answers[id]=answer;state.exportAt=null;state.fingerprint=null;}
 delete state.drafts[id];nextPending();text('message','Đã lưu quyết định của bạn.');render();return true;}
function machineAnswer(task){return {label:task.agent.label,reason:task.agent.label==='unknown'?(task.agent.reason_codes.find(x=>reasons.includes(x))||''):''};}
function unit(side,task){const proof=Object.values(task.alias_evidence).find(p=>p.side===side&&p.field==='trusted_unit_name');
 return proof&&proof.status==='observed'?proof.value:proof&&proof.status==='untrusted'?'Chưa xác nhận độ tin cậy':'Chưa có bằng chứng tin cậy';}
function renderQueue(){const list=el('task-list');list.replaceChildren();let kept=0,corrected=0;
 tasks.forEach((task,index)=>{const answer=state.answers[task.task_id],done=ready(answer);
 if(done){if(answer.label===task.agent.label)kept++;else corrected++;}
 if((filter==='pending'&&done)||(filter==='reviewed'&&!done))return;
 const button=document.createElement('button');button.type='button';button.className='task-button'+(done?' done':'');
 button.setAttribute('aria-current',String(index===state.index));button.setAttribute('aria-label','Cặp '+(index+1)+(done?' đã duyệt':' chưa duyệt'));
 const name=document.createElement('span');name.textContent='Cặp '+String(index+1).padStart(2,'0');
 const status=document.createElement('span');status.className='task-state';status.textContent=done?(answer.label===task.agent.label?'Đã đồng ý':'Đã sửa'):'Chưa duyệt';
 button.appendChild(name);button.appendChild(status);button.addEventListener('click',()=>{state.index=index;render();});list.appendChild(button);});
 text('kept',kept);text('corrected',corrected);text('remaining',tasks.length-kept-corrected);}
function renderEvidence(task){const box=el('evidence');box.replaceChildren();
 for(const [alias,proof] of Object.entries(task.alias_evidence)){
  const row=document.createElement('div');row.className='proof';const title=document.createElement('b');
  title.textContent=alias+' · Hàng hóa '+proof.side+' · '+(proof.field==='raw.name'?'Tên hàng':'Đơn vị');
  const value=document.createElement('div');value.textContent=proof.status==='observed'?proof.value:'Không có giá trị được xác nhận';
  const status=document.createElement('small');status.textContent=proof.status==='observed'?'Đã quan sát':proof.status==='untrusted'?'Chưa tin cậy':'Thiếu bằng chứng';
  row.appendChild(title);row.appendChild(value);row.appendChild(status);box.appendChild(row);}}
function render(){const task=tasks[state.index],answer=state.answers[task.task_id],draft=state.drafts[task.task_id],count=reviews().length;
 text('position','Cặp '+(state.index+1)+' / '+tasks.length);text('progress',count+' / '+tasks.length+' đã duyệt');el('progress-bar').max=tasks.length;el('progress-bar').value=count;
 text('left-name',task.left_name);text('right-name',task.right_name);text('left-unit',unit('A',task));text('right-unit',unit('B',task));
 text('agent-label',titles[task.agent.label]);el('agent-label').className='label '+task.agent.label;
 text('agent',task.agent.explanation);text('llm',titles[task.initial.label]);text('llm-explanation',task.initial.explanation);
 text('change',task.initial.label===task.agent.label?'Agent giữ nhãn LLM':'Agent đề xuất đổi nhãn LLM');
 text('agent-reason',task.agent.reason_codes.filter(x=>reasonTitles[x]).map(x=>reasonTitles[x]).join(' · '));
 text('guideline',task.guideline);renderEvidence(task);renderQueue();
 text('review-status',ready(answer)?'Đã duyệt: '+titles[answer.label]+(answer.label===task.agent.label?' · Đồng ý':' · Đã sửa'):'Chưa duyệt cặp này');
 el('review-status').className='review-status'+(ready(answer)?' saved':'');
 el('editor').hidden=!draft;
 for(const label of labels)el('label-'+label).setAttribute('aria-pressed',String(Boolean(draft&&draft.label===label)));
 const unknown=Boolean(draft&&draft.label==='unknown');el('reason-field').hidden=!unknown;el('reason').disabled=!unknown;el('reason').value=unknown?draft.reason:'';
 el('save-edit').disabled=!ready(draft);el('previous').disabled=state.index===0;el('next').disabled=state.index===tasks.length-1;
 el('download').disabled=count===0;el('finish').disabled=count!==tasks.length;persist();}
function edit(){const task=tasks[state.index];state.drafts[task.task_id]=clean(state.answers[task.task_id])||machineAnswer(task);render();}
el('agree').addEventListener('click',()=>{const task=tasks[state.index],answer=machineAnswer(task);
 if(!ready(answer)){state.drafts[task.task_id]=answer;text('message','Chọn lý do chưa đủ thông tin rồi lưu quyết định.');render();return;}commit(answer);});
el('edit').addEventListener('click',edit);
for(const label of labels)el('label-'+label).addEventListener('click',()=>{const id=tasks[state.index].task_id,old=state.drafts[id];
 state.drafts[id]={label,reason:label==='unknown'&&old?old.reason:''};render();});
el('reason').addEventListener('change',event=>{const draft=state.drafts[tasks[state.index].task_id];if(draft){draft.reason=event.target.value;render();}});
el('save-edit').addEventListener('click',()=>{const draft=clean(state.drafts[tasks[state.index].task_id]);if(draft)commit(draft);});
el('cancel-edit').addEventListener('click',()=>{delete state.drafts[tasks[state.index].task_id];render();});
el('previous').addEventListener('click',()=>{if(state.index>0){state.index--;render();}});
el('next').addEventListener('click',()=>{if(state.index<tasks.length-1){state.index++;render();}});
el('filter').addEventListener('change',event=>{filter=event.target.value;renderQueue();});
function download(complete){const items=reviews();if(!items.length||(complete&&items.length!==tasks.length))return;
 const fingerprint=JSON.stringify(items);if(!state.exportAt||state.fingerprint!==fingerprint){state.exportAt=new Date().toISOString();state.fingerprint=fingerprint;}
 if(Date.parse(state.exportAt)<Date.parse(data.created_at)){text('message','Cần chỉnh đồng hồ trước khi tải kết quả.');return;}
 const submission={schema_version:'assisted_review_submission.v1',packet_sha256:data.packet_sha256,
 reviewer_id:data.reviewer_id,submitted_at:state.exportAt,reviews:items};
 const blob=new Blob([JSON.stringify(submission,null,2)+'\n'],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');
 a.href=url;a.download='assisted-'+data.reviewer_id+'-'+data.packet_sha256.slice(0,12)+'.json';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);persist();text('message','Đã tải JSON. Trang không tự gửi dữ liệu; đây chưa là gold.');}
document.getElementById('download').addEventListener('click',()=>download(false));document.getElementById('finish').addEventListener('click',()=>download(true));
text('reviewer',data.reviewer_id);el('demo-notice').hidden=data.data_kind!=='fabricated';render();
"""


LEGACY_SCRIPT = SCRIPT
SCRIPT += SESSION_SCRIPT


def render_assisted_form(packet, *, session=True):
    packet = checked(packet)
    tasks = []
    for item, result in zip(packet.inputs, packet.results, strict=True):
        names = {
            p.reference.entity_id: p.value for p in item.evidence if p.reference.field == "raw.name"
        }
        tasks.append(
            {
                "task_id": item.task.task_id,
                "result_sha256": contract_sha256(result),
                "left_name": names[item.task.pair.left.entity_id],
                "right_name": names[item.task.pair.right.entity_id],
                "evidence": [p.model_dump(mode="json") for p in item.task.evidence],
                "alias_evidence": {
                    k: {
                        "side": "A"
                        if p.reference.entity_id == item.task.pair.left.entity_id
                        else "B",
                        "field": p.reference.field,
                        "status": p.reference.status,
                        "value": p.value,
                    }
                    for k, p in item.aliases().items()
                },
                "guideline": item.guideline,
                "initial": result.initial.model_dump(mode="json"),
                "agent": result.agent.model_dump(mode="json"),
            }
        )
    payload = {
        "packet_sha256": contract_sha256(packet),
        "reviewer_id": packet.reviewer_id,
        "review_mode": "assisted",
        "created_at": packet.created_at.isoformat(),
        "data_kind": "fabricated"
        if all(item.data_kind == "fabricated" for item in packet.inputs)
        else "business",
        "tasks": tasks,
    }
    if not session:
        payload.pop("review_mode")
    return render_assisted_payload(payload, session=session)


def render_assisted_payload(payload, *, session=True, script=None):
    """Shared presentation only; each caller owns its versioned packet validation."""
    script = script if script is not None else SCRIPT if session else LEGACY_SCRIPT
    data = json.dumps(payload, ensure_ascii=False)
    for old, new in (
        ("&", "\\u0026"),
        ("<", "\\u003c"),
        (">", "\\u003e"),
        ("\u2028", "\\u2028"),
        ("\u2029", "\\u2029"),
    ):
        data = data.replace(old, new)
    csp = f"default-src 'none'; script-src 'sha256-{_integrity(script)}'; style-src 'sha256-{_integrity(CSS)}'; base-uri 'none'; form-action 'none'"
    return f'''<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="{html.escape(csp, quote=True)}"><title>Duyệt kết quả ghép cặp</title><style>{CSS}</style></head><body>
<header class="top"><div class="shell"><div class="topline"><div><div class="eyebrow">ENTITY MATCHING · HUMAN REVIEW</div><h1>Duyệt kết quả ghép cặp</h1><p class="muted">LLM đã gán nhãn, Agent đã review. Bạn kiểm tra và đồng ý hoặc sửa lại.</p></div><span class="reviewer">Người duyệt: <b id="reviewer"></b></span></div><div id="demo-notice" class="notice" hidden>DEMO · Dữ liệu và phản hồi máy đã được tạo sẵn để minh họa. Chưa gọi LLM thật.</div></div></header>
<div class="shell layout"><aside class="queue" aria-label="Danh sách cặp"><h2>Tiến độ của bạn</h2><strong id="progress"></strong><progress id="progress-bar" value="0" max="1" aria-label="Tiến độ duyệt"></progress><label for="filter" class="muted">Hiển thị</label><select id="filter" class="queue-filter"><option value="all">Tất cả các cặp</option><option value="pending">Chưa duyệt</option><option value="reviewed">Đã duyệt</option></select><nav id="task-list" class="task-list" aria-label="Chọn cặp để duyệt"></nav><div class="queue-stats"><p>Đồng ý <b id="kept">0</b> · Sửa nhãn <b id="corrected">0</b></p><p>Còn lại <b id="remaining">0</b> cặp</p></div></aside>
<main class="work"><div class="work-heading"><strong id="position"></strong><div class="navigation"><button id="previous">← Cặp trước</button><button id="next">Cặp sau →</button></div></div>
<section class="pair" aria-label="Hai hàng hóa cần đối chiếu"><article class="goods"><div class="goods-heading"><span class="side">A</span> HÀNG HÓA THỨ NHẤT</div><div class="name" id="left-name"></div><div class="unit">Đơn vị tin cậy: <span id="left-unit"></span></div></article><article class="goods"><div class="goods-heading"><span class="side">B</span> HÀNG HÓA THỨ HAI</div><div class="name" id="right-name"></div><div class="unit">Đơn vị tin cậy: <span id="right-unit"></span></div></article></section>
<div class="results"><section class="panel machine"><div class="small-label">KẾT QUẢ MÁY ĐÃ HOÀN THÀNH</div><h2>Nhãn máy sau Agent</h2><span id="agent-label" class="label"></span><p id="agent" class="explanation"></p><p id="agent-reason" class="muted"></p><p id="change" class="muted"></p><div class="llm-line">LLM ban đầu: <b id="llm"></b><details><summary>Xem giải thích của LLM</summary><p id="llm-explanation" class="explanation"></p></details></div></section>
<section class="panel human" aria-label="Quyết định của người duyệt"><h2>Bạn có đồng ý kết quả này?</h2><p class="muted">Kiểm hai hàng hóa và nhãn sau Agent rồi chọn thao tác.</p><div id="review-status" class="review-status"></div><div class="actions"><button id="agree" class="primary">Đồng ý và tiếp →</button><button id="edit" class="secondary">Sửa nhãn</button></div><div id="editor" class="editor" hidden><b>Chọn nhãn bạn cho là đúng</b><div class="choices"><button id="label-match" aria-pressed="false">Match · Cùng SKU</button><button id="label-non_match" aria-pressed="false">Non-match · Khác SKU</button><button id="label-unknown" aria-pressed="false">Unknown · Chưa đủ thông tin</button></div><div id="reason-field" hidden><label for="reason">Lý do chưa quyết định được</label><select id="reason" disabled><option value="">— Chọn lý do —</option><option value="insufficient_evidence">Thiếu bằng chứng</option><option value="evidence_conflict">Bằng chứng mâu thuẫn</option></select></div><div class="row"><button id="save-edit" class="primary" disabled>Lưu nhãn và tiếp</button><button id="cancel-edit">Hủy</button></div></div><p class="help">Chỉ được tính đã duyệt sau khi bạn đồng ý hoặc lưu nhãn. Nhãn máy ban đầu được giữ nguyên.</p></section></div>
<section class="panel evidence-box"><details><summary>Đối chiếu bằng chứng nguồn</summary><div id="evidence"></div></details><details><summary>Quy tắc xác định cùng SKU</summary><p id="guideline" class="guideline"></p></details></section>
<footer><div class="bottom"><p class="muted">Bản lưu riêng cho người duyệt trên browser.</p><div class="export-buttons"><button id="download" disabled>Tải phần đã duyệt</button><button id="finish" class="primary" disabled>Hoàn tất và tải JSON</button></div></div><p id="message" class="message" role="status" aria-live="polite"></p><p class="help">Hai người duyệt riêng. JSON chỉ chứa quyết định đã lưu; trang không tự gửi kết quả và chưa phê duyệt gold.</p></footer></main></div>
{SESSION_HTML if session else ""}<script type="application/json" id="payload">{data}</script><script>{script}</script></body></html>'''
