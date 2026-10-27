"""Offline assisted review; explicit human labels and per-result exposure binding."""

import html
import json

from entity_matching.annotation.assisted_contracts import checked
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.review_form import CSS, _integrity

SCRIPT = r"""
'use strict';
const data=JSON.parse(document.getElementById('payload').textContent),tasks=data.tasks;
const labels=['match','non_match','unknown'],key='emlab.assisted.v1:'+data.packet_sha256;
let state={index:0,answers:{},exportAt:null,fingerprint:null};
function text(id,value){document.getElementById(id).textContent=value;}
try{const saved=JSON.parse(localStorage.getItem(key)||'null');if(saved&&typeof saved==='object'){
 state.index=Number.isInteger(saved.index)?Math.max(0,Math.min(tasks.length-1,saved.index)):0;
 for(const task of tasks){const a=saved.answers&&saved.answers[task.task_id];
  if(a&&labels.includes(a.label))state.answers[task.task_id]={label:a.label,reason:['insufficient_evidence','evidence_conflict'].includes(a.reason)?a.reason:''};}
 if(typeof saved.exportAt==='string'&&Number.isFinite(Date.parse(saved.exportAt))){state.exportAt=saved.exportAt;state.fingerprint=saved.fingerprint;}
}}catch(_){text('message','Không đọc được draft; hãy tải JSON trước khi đóng.');}
function persist(){try{localStorage.setItem(key,JSON.stringify(state));}catch(_){text('message','Không lưu được draft. Hãy tải JSON trước khi đóng trang.');}}
function ready(a){return a&&labels.includes(a.label)&&(a.label!=='unknown'||['insufficient_evidence','evidence_conflict'].includes(a.reason));}
function reviews(){return tasks.filter(t=>ready(state.answers[t.task_id])).map(t=>{
 const a=state.answers[t.task_id];return {result_sha256:t.result_sha256,judgment:{task_id:t.task_id,label:a.label,
 reason_codes:[a.label==='match'?'identity_supported':a.label==='non_match'?'identity_conflict':a.reason],
 evidence_ids:t.evidence.filter(e=>a.label==='unknown'||e.status==='observed').map(e=>e.evidence_id)}};
});}
function render(){const task=tasks[state.index],answer=state.answers[task.task_id];
 text('position','Cặp '+(state.index+1)+' / '+tasks.length);text('progress',reviews().length+' / '+tasks.length+' đã duyệt');
 text('left-name',task.left_name);text('right-name',task.right_name);
 text('evidence',JSON.stringify(task.alias_evidence,null,2));text('guideline',task.guideline);
 text('llm',task.initial.label+' · '+task.initial.explanation);
 text('agent',task.agent.label+' · '+task.agent.explanation);
 text('change',task.initial.label===task.agent.label?'Agent giữ nhãn LLM':'Agent đề xuất đổi nhãn LLM');
 for(const label of labels)document.getElementById('label-'+label).setAttribute('aria-pressed',String(Boolean(answer&&answer.label===label)));
 const reason=document.getElementById('reason');reason.disabled=!(answer&&answer.label==='unknown');reason.value=answer&&answer.label==='unknown'?answer.reason:'';
 document.getElementById('previous').disabled=state.index===0;document.getElementById('next').disabled=state.index===tasks.length-1;
 document.getElementById('download').disabled=reviews().length===0;document.getElementById('finish').disabled=reviews().length!==tasks.length;persist();}
function choose(label){const id=tasks[state.index].task_id,old=state.answers[id];state.answers[id]={label,reason:label==='unknown'&&old?old.reason:''};state.exportAt=null;state.fingerprint=null;render();}
for(const label of labels)document.getElementById('label-'+label).addEventListener('click',()=>choose(label));
document.getElementById('reason').addEventListener('change',e=>{state.answers[tasks[state.index].task_id].reason=e.target.value;state.exportAt=null;state.fingerprint=null;render();});
document.getElementById('previous').addEventListener('click',()=>{if(state.index>0){state.index--;render();}});
document.getElementById('next').addEventListener('click',()=>{if(state.index<tasks.length-1){state.index++;render();}});
function download(complete){const items=reviews();if(!items.length||(complete&&items.length!==tasks.length))return;
 const fingerprint=JSON.stringify(items);if(!state.exportAt||state.fingerprint!==fingerprint){state.exportAt=new Date().toISOString();state.fingerprint=fingerprint;}
 if(Date.parse(state.exportAt)<Date.parse(data.created_at)){text('message','Cần chỉnh đồng hồ trước khi tải kết quả.');return;}
 const submission={schema_version:'assisted_review_submission.v1',packet_sha256:data.packet_sha256,
 reviewer_id:data.reviewer_id,submitted_at:state.exportAt,reviews:items};
 const blob=new Blob([JSON.stringify(submission,null,2)+'\n'],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');
 a.href=url;a.download='assisted-'+data.reviewer_id+'-'+data.packet_sha256.slice(0,12)+'.json';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);persist();text('message','Đã tải JSON. Trang không tự gửi dữ liệu; đây chưa là gold.');}
document.getElementById('download').addEventListener('click',()=>download(false));document.getElementById('finish').addEventListener('click',()=>download(true));
text('reviewer',data.reviewer_id);render();
"""


def render_assisted_form(packet):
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
        "created_at": packet.created_at.isoformat(),
        "tasks": tasks,
    }
    data = json.dumps(payload, ensure_ascii=False)
    for old, new in (
        ("&", "\\u0026"),
        ("<", "\\u003c"),
        (">", "\\u003e"),
        ("\u2028", "\\u2028"),
        ("\u2029", "\\u2029"),
    ):
        data = data.replace(old, new)
    csp = f"default-src 'none'; script-src 'sha256-{_integrity(SCRIPT)}'; style-src 'sha256-{_integrity(CSS)}'; base-uri 'none'; form-action 'none'"
    return f'''<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="{html.escape(csp, quote=True)}"><title>Duyệt cuối · LLM và Agent</title><style>{CSS}</style></head><body>
<header><div class="badge">DEVELOPMENT · ASSISTED REVIEW</div><h1>Duyệt nhãn sau LLM và Agent</h1><p>Reviewer <span id="reviewer"></span>. Tự quyết định từ evidence, không xem đáp án người còn lại. Nhãn máy có thể sai; quyền duyệt cuối thuộc con người.</p><strong id="progress"></strong></header>
<main><div class="toolbar"><strong id="position"></strong><span class="spacer"></span><button id="previous">← Cặp trước</button><button id="next">Cặp tiếp →</button></div>
<section class="panel pair"><div><h2>Hàng hóa A</h2><div class="name" id="left-name"></div></div><div><h2>Hàng hóa B</h2><div class="name" id="right-name"></div></div></section>
<section class="panel"><h2>Nhãn máy để kiểm tra</h2><p><b>LLM ban đầu:</b> <span id="llm"></span></p><p><b>Agent review:</b> <span id="agent"></span></p><p id="change" class="muted"></p><details><summary>Evidence nguồn (E1, E2…)</summary><pre id="evidence"></pre></details><details><summary>Guideline</summary><pre id="guideline"></pre></details></section>
<section class="panel"><h2>Quyết định cuối của bạn</h2><p class="muted">Bắt đầu để trống. Chỉ chọn sau khi tự kiểm evidence; có thể sửa cả LLM và Agent.</p><div class="choices"><button id="label-match" aria-pressed="false">Match — cùng SKU</button><button id="label-non_match" aria-pressed="false">Non-match — khác SKU</button><button id="label-unknown" aria-pressed="false">Unknown — chưa đủ rõ</button></div><p><label for="reason">Lý do unknown</label><br><select id="reason" disabled><option value="">— Chọn lý do —</option><option value="insufficient_evidence">Thiếu evidence</option><option value="evidence_conflict">Evidence mâu thuẫn</option></select></p></section></main>
<footer class="panel"><div class="toolbar"><button id="download" disabled>Lưu JSON đã duyệt</button><button id="finish" class="primary" disabled>Hoàn tất và tải JSON</button></div><p id="message" role="status"></p><p class="muted">Draft lưu riêng theo packet trên browser. Không gọi mạng, không tự gửi kết quả, chưa là gold. Ghi thời gian review riêng để báo cáo.</p></footer>
<script type="application/json" id="payload">{data}</script><script>{SCRIPT}</script></body></html>'''
