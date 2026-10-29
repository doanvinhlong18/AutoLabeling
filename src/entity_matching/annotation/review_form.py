"""Offline reviewer form: local drafts and explicit JSON download, no network calls."""

import base64
import hashlib
import html
import json

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.review_session import SESSION_HTML, SESSION_SCRIPT

CSS = """
:root{font-family:Segoe UI,Arial,sans-serif;color:#183137;background:#f3f6f5}
body{max-width:1100px;margin:36px auto;padding:0 24px;line-height:1.55}
header,.panel{background:white;border:1px solid #dbe5e2;border-radius:18px;padding:24px;margin:18px 0}
h1{font-size:28px;margin:6px 0}h2{font-size:18px;margin:0 0 12px}.muted{color:#607579;font-size:14px}
.badge{font-size:12px;letter-spacing:1px;color:#087f76;font-weight:700}.pair{display:grid;grid-template-columns:1fr 1fr;gap:20px}
.record{background:#f7faf9;border:1px solid #e1e9e6;border-radius:12px;padding:20px;overflow-wrap:anywhere}
.name{font-size:21px;font-weight:600;white-space:pre-wrap;min-height:64px}.unit{margin:16px 0;color:#365d61}
.flags{font-size:12px;color:#7e6242}.toolbar,.choices{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
button,select{font:inherit;border:1px solid #bfcfcb;background:white;color:#183137;border-radius:9px;padding:10px 16px}
button{cursor:pointer}button:disabled{opacity:.45;cursor:default}button[aria-pressed=true],.primary{background:#087f76;color:white;border-color:#087f76}
select{max-width:100%}.spacer{flex:1}#message{color:#8b3e29;min-height:24px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px}
details{margin-top:16px}summary{cursor:pointer}.progress{font-size:18px;font-weight:600}a{color:#087f76}
@media(max-width:700px){.pair{grid-template-columns:1fr}body{padding:0 12px;margin-top:16px}}
"""

SCRIPT = r"""
'use strict';
const data=JSON.parse(document.getElementById('payload').textContent);
const packet=data.packet, tasks=packet.tasks, records=Object.fromEntries(data.records.map(r=>[r.record.entity_id,r]));
const storageKey='emlab.calibration.v1:'+data.packet_sha256;
const labels=['match','non_match','unknown'];
let state={index:0,answers:{},exportAt:null,exportFingerprint:null};
try{
 const saved=JSON.parse(localStorage.getItem(storageKey)||'null');
 if(saved&&typeof saved==='object'){
  state.index=Number.isInteger(saved.index)?Math.max(0,Math.min(tasks.length-1,saved.index)):0;
  for(const task of tasks){const a=saved.answers&&saved.answers[task.task_id];
   if(a&&labels.includes(a.label))state.answers[task.task_id]={label:a.label,reason:['insufficient_evidence','evidence_conflict'].includes(a.reason)?a.reason:''};}
  if(typeof saved.exportAt==='string'&&Number.isFinite(Date.parse(saved.exportAt))){state.exportAt=saved.exportAt;state.exportFingerprint=saved.exportFingerprint;}
 }
}catch(_){document.getElementById('message').textContent='Không đọc được bản nháp local; hãy kiểm tra trước khi tiếp tục.';}
function persist(){try{localStorage.setItem(storageKey,JSON.stringify(state));}catch(_){document.getElementById('message').textContent='Trình duyệt không lưu được draft. Hãy tải JSON trước khi đóng trang.';}}
function ready(a){return a&&labels.includes(a.label)&&(a.label!=='unknown'||['insufficient_evidence','evidence_conflict'].includes(a.reason));}
function judgments(){return tasks.filter(t=>ready(state.answers[t.task_id])).map(t=>{
 const a=state.answers[t.task_id];
 return {task_id:t.task_id,label:a.label,reason_codes:[a.label==='match'?'identity_supported':a.label==='non_match'?'identity_conflict':a.reason],
 evidence_ids:t.evidence.filter(e=>a.label==='unknown'||e.status==='observed').map(e=>e.evidence_id)};
});}
function text(id,value){document.getElementById(id).textContent=value;}
function renderRecord(side,reference){
 const record=records[reference.entity_id];
 const name=record.evidence.find(e=>e.reference.field==='raw.name');
 const unit=record.evidence.find(e=>e.reference.field==='trusted_unit_name');
 text(side+'-name',name.value);text(side+'-unit',unit.reference.status==='observed'?'Đơn vị trusted: '+unit.value:unit.reference.status==='missing'?'Đơn vị: thiếu evidence':'Đơn vị: untrusted, không dùng raw value');
 text(side+'-flags',record.quality_flags.length?'Quality flags: '+record.quality_flags.join(', '):'Không có quality flag');
 text(side+'-refs',JSON.stringify({entity_id:reference.entity_id,record_sha256:reference.record_sha256,evidence:record.evidence.map(e=>e.reference)},null,2));
}
function render(){
 const task=tasks[state.index], answer=state.answers[task.task_id];
 text('position','Cặp '+(state.index+1)+' / '+tasks.length);text('progress',judgments().length+' / '+tasks.length+' đã chọn đủ nhãn và reason');
 renderRecord('left',task.pair.left);renderRecord('right',task.pair.right);
 for(const label of labels)document.getElementById('label-'+label).setAttribute('aria-pressed',String(Boolean(answer&&answer.label===label)));
 const reason=document.getElementById('reason');reason.disabled=!(answer&&answer.label==='unknown');reason.value=answer&&answer.label==='unknown'?answer.reason:'';
 document.getElementById('previous').disabled=state.index===0;document.getElementById('next').disabled=state.index===tasks.length-1;
 document.getElementById('download').disabled=judgments().length===0;
 document.getElementById('finish').disabled=judgments().length!==tasks.length;
 persist();
}
function choose(label){const task=tasks[state.index];const old=state.answers[task.task_id];state.answers[task.task_id]={label,reason:label==='unknown'&&old?old.reason:''};state.exportAt=null;state.exportFingerprint=null;text('message','');render();}
for(const label of labels)document.getElementById('label-'+label).addEventListener('click',()=>choose(label));
document.getElementById('reason').addEventListener('change',event=>{state.answers[tasks[state.index].task_id].reason=event.target.value;state.exportAt=null;state.exportFingerprint=null;render();});
document.getElementById('previous').addEventListener('click',()=>{if(state.index>0){state.index--;render();}});
document.getElementById('next').addEventListener('click',()=>{if(state.index<tasks.length-1){state.index++;render();}});
function download(requireComplete){
 const items=judgments();if(!items.length||(requireComplete&&items.length!==tasks.length))return;
 const fingerprint=JSON.stringify(items);
 if(state.exportFingerprint!==fingerprint||!state.exportAt){state.exportAt=new Date().toISOString();state.exportFingerprint=fingerprint;}
 if(Date.parse(state.exportAt)<Date.parse(packet.created_at)){text('message','Đồng hồ máy đang trước thời gian tạo packet; cần chỉnh đồng hồ trước khi tải.');return;}
 const submission={schema_version:'annotation_submission.v1',packet_id:packet.packet_id,packet_sha256:data.packet_sha256,reviewer_id:packet.reviewer_id,submitted_at:state.exportAt,judgments:items};
 const blob=new Blob([JSON.stringify(submission,null,2)+'\n'],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');
 a.href=url;a.download='submission-'+packet.reviewer_id+'-'+data.packet_sha256.slice(0,12)+'.json';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);persist();
 text('message','Đã tạo file tải xuống. Gửi file JSON cho coordinator; trang này không tự gửi dữ liệu.');
}
document.getElementById('download').addEventListener('click',()=>download(false));
document.getElementById('finish').addEventListener('click',()=>download(true));
document.addEventListener('keydown',event=>{if(['SELECT','INPUT','TEXTAREA'].includes(event.target.tagName))return;
 if(['1','2','3'].includes(event.key)){event.preventDefault();choose(labels[Number(event.key)-1]);}
 if(event.key==='ArrowLeft')document.getElementById('previous').click();if(event.key==='ArrowRight')document.getElementById('next').click();});
text('reviewer',packet.reviewer_id);render();
"""


SCRIPT += SESSION_SCRIPT


def _integrity(value):
    return base64.b64encode(hashlib.sha256(value.encode("utf-8")).digest()).decode("ascii")


def render_review_form(packet, records) -> str:
    from entity_matching.annotation.calibration_packets import CalibrationPacketError, DisplayRecord
    from entity_matching.annotation.contracts import ReviewPacket

    try:
        packet = ReviewPacket.model_validate_json(packet.model_dump_json())
        records = tuple(DisplayRecord.model_validate_json(r.model_dump_json()) for r in records)
        expected = {r.entity_id: r for t in packet.tasks for r in (t.pair.left, t.pair.right)}
        supplied = {r.record.entity_id: r for r in records}
        if len(supplied) != len(records) or any(
            key not in supplied or supplied[key].record != ref for key, ref in expected.items()
        ):
            raise ValueError("Blind display record mismatch")
        # Only records referenced by this assignment enter the HTML, not an entire corpus.
        records = tuple(supplied[key] for key in sorted(expected))
        expected_evidence = {e for task in packet.tasks for e in task.evidence}
        actual_evidence = {e.reference for record in records for e in record.evidence}
        if expected_evidence != actual_evidence:
            raise ValueError("Blind display evidence differs from the authorized packet")
    except (ValueError, TypeError, AttributeError, KeyError):
        raise CalibrationPacketError("Blind review form input verification failed") from None
    data = json.dumps(
        {
            "packet": packet.model_dump(mode="json"),
            "packet_sha256": contract_sha256(packet),
            "records": [record.model_dump(mode="json") for record in records],
        },
        ensure_ascii=False,
    )
    for before, after in (
        ("&", "\\u0026"),
        ("<", "\\u003c"),
        (">", "\\u003e"),
        ("\u2028", "\\u2028"),
        ("\u2029", "\\u2029"),
    ):
        data = data.replace(before, after)
    csp = f"default-src 'none'; script-src 'sha256-{_integrity(SCRIPT)}'; style-src 'sha256-{_integrity(CSS)}'; base-uri 'none'; form-action 'none'"
    record_html = "".join(
        f'<section class="record"><h2>Phía {label}</h2><div class="name" id="{side}-name"></div><div class="unit" id="{side}-unit"></div><div class="flags" id="{side}-flags"></div><details><summary>Source references</summary><pre id="{side}-refs"></pre></details></section>'
        for side, label in (("left", "A"), ("right", "B"))
    )
    return f'''<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="{html.escape(csp, quote=True)}"><title>Calibration development · Review</title><style>{CSS}</style></head><body>
<header><div class="badge">DEVELOPMENT · HUMAN CALIBRATION</div><h1>Đối sánh hàng hóa</h1><div class="muted">Reviewer <span id="reviewer"></span> · <a href="guideline.html" target="_blank" rel="noopener">Đọc guideline</a></div><p>Chọn nhãn từ evidence của hai phía. Không đủ bằng chứng thì chọn unknown. Không trao đổi initial judgment với reviewer còn lại.</p><div id="progress" class="progress"></div></header>
<main><div class="toolbar"><strong id="position"></strong><span class="spacer"></span><button id="previous">← Cặp trước</button><button id="next">Cặp tiếp →</button></div><section class="panel pair">{record_html}</section>
<section class="panel"><h2>Judgment của bạn</h2><div class="choices"><button id="label-match" aria-pressed="false">1 · Match — cùng SKU</button><button id="label-non_match" aria-pressed="false">2 · Non-match — khác SKU</button><button id="label-unknown" aria-pressed="false">3 · Unknown — chưa đủ rõ</button></div><p><label for="reason">Reason cho unknown</label><br><select id="reason" disabled><option value="">— Chọn reason —</option><option value="insufficient_evidence">Thiếu evidence</option><option value="evidence_conflict">Evidence mâu thuẫn</option></select></p><p class="muted">Nhãn bắt đầu để trống. Tên hai phía và evidence observed được đính kèm khi bạn chọn nhãn; unknown giữ cả refs missing/untrusted. Không có score hoặc đề xuất nhãn.</p></section></main>
<footer class="panel"><div class="toolbar"><button id="download" disabled>Lưu JSON đã chọn</button><button id="finish" class="primary" disabled>Hoàn tất và tải JSON</button></div><p id="message" role="status"></p><div class="muted">Draft lưu trong browser trên máy hiện tại, theo từng packet. Trang không gọi mạng hoặc tự gửi dữ liệu. File JSON cần coordinator kiểm và import; đây chưa là gold. Timing và checkpoint được lưu/xuất riêng ở phần dưới.</div></footer>
{SESSION_HTML}<script type="application/json" id="payload">{data}</script><script>{SCRIPT}</script></body></html>'''


def render_guideline(document: str) -> str:
    csp = f"default-src 'none'; style-src 'sha256-{_integrity(CSS)}'; base-uri 'none'; form-action 'none'"
    return f'<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="{html.escape(csp, quote=True)}"><title>Guideline calibration</title><style>{CSS}</style></head><body><header><div class="badge">GUIDELINE · CALIBRATION SCOPE</div><h1>Hướng dẫn đối sánh</h1><p>Tài liệu được duyệt cho calibration development. Approval này chưa là QA hoặc gold release.</p></header><main class="panel"><pre>{html.escape(document)}</pre></main></body></html>'
