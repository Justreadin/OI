import {currentUser,get,post,patch,esc,date,statusBadge,fail,notify,notifyError,pageHost} from './api.js';
import {icon,emptyState,skeletonRows,busy,relativeDays} from './ui.js';
const host=await pageHost();
if(await currentUser()){
const KINDS=[['general_career_email','General career email'],['application_email','Application email'],['recruiter_reply','Recruiter reply'],['follow_up','Follow-up']];
const kindLabel=k=>KINDS.find(x=>x[0]===k)?.[1]||String(k||'Career email').replaceAll('_',' ');
const PHRASE='SEND THIS CORRESPONDENCE';
let records=[],apps=[],gmail={connected:false},tab='all',selected=null,draftSeed=null,dirty=false;
const isSent=r=>r?.transport_status==='sent';
const when=r=>r.updated_at||r.created_at;

function listHtml(){
  const list=tab==='draft'?records.filter(r=>r.status==='draft'&&!isSent(r)):tab==='sent'?records.filter(isSent):records;
  if(!records.length)return emptyState({title:'No correspondence yet',text:'Compose a message to start. You can link it to an application so its history stays with the work.',action:'<button class="btn primary" type="button" data-compose>Compose a message</button>'});
  if(!list.length)return `<p class="quiet small" style="padding:28px 4px">${tab==='sent'?'Nothing has been sent through Gmail yet.':'No drafts. Everything is sent or archived.'}</p>`;
  return list.map(r=>`<button class="msg ${selected?.id===r.id?'is-open':''}" type="button" data-open="${esc(r.id)}" ${selected?.id===r.id?'aria-current="true"':''}><span class="msg-top"><b class="truncate">${esc(r.subject||'(No subject)')}</b><span class="quiet xs nowrap">${esc(relativeDays(when(r))||'')}</span></span><span class="msg-to truncate">${esc(r.to||'No recipient')} · ${esc(kindLabel(r.kind))}</span><span class="msg-preview clamp-2">${esc((r.body||'').replace(/\s+/g,' ').slice(0,140))}</span><span class="msg-foot">${isSent(r)?'<span class="badge good">Sent</span>':statusBadge(r.status)}</span></button>`).join('');
}
function appOptions(current){
  const has=apps.some(a=>String(a.id)===String(current));
  return `<option value="">Not linked to an application</option>${!has&&current?`<option value="${esc(current)}" selected>Linked application</option>`:''}${apps.map(a=>`<option value="${esc(a.id)}" ${String(a.id)===String(current)?'selected':''}>${esc(a.title||'Untitled role')} · ${esc(a.employer||'Employer')}</option>`).join('')}`;
}
function paneHtml(){
  const r=selected||draftSeed;
  if(!r)return `<div class="pane-empty"><img src="/static/assets/brand/svg/vardinal-emblem-white.svg" alt="" width="34" height="34"><h3>Select a message</h3><p>Open a draft to keep working on it, or compose a new message.</p><button class="btn" type="button" data-compose>${icon('plus','sm')} Compose</button></div>`;
  const sent=isSent(r),isNew=!r.id;
  const canSend=!isNew&&!sent&&gmail.connected;
  return `<form class="compose" id="composeForm" novalidate>
<div class="pane-bar"><button class="btn quiet sm pane-back" type="button" data-back>${icon('left','sm')} Messages</button><span class="pane-title">${isNew?'New message':sent?'Sent message':'Draft'}</span>${sent?'<span class="badge good">Sent via Gmail</span>':isNew?'':statusBadge(r.status)}</div>
<div class="compose-head">
<div class="form-grid"><div class="field"><label for="kind">Message type</label><select id="kind" ${(!isNew)?'disabled':''}>${KINDS.map(([v,l])=>`<option value="${v}" ${(r.kind||'general_career_email')===v?'selected':''}>${l}</option>`).join('')}</select></div>
<div class="field"><label for="to">To</label><input id="to" type="email" value="${esc(r.to||'')}" placeholder="recruiter@example.com" ${sent?'disabled':''} autocomplete="off"></div></div>
<div class="field"><label for="subject">Subject</label><input id="subject" value="${esc(r.subject||'')}" placeholder="Subject" ${sent?'disabled':''}></div>
<div class="field"><label for="application">Application <span class="opt">(optional)</span></label><select id="application" ${sent?'disabled':''}>${appOptions(r.application_id)}</select></div></div>
<div class="field"><label class="sr-only" for="body">Message</label><textarea class="paper-input" id="body" placeholder="Write your message…" ${sent?'readonly':''}>${esc(r.body||'')}</textarea></div>
<div class="compose-foot"><div class="cluster">${sent?'':'<button class="btn" type="submit" id="save">Save draft</button>'}${sent?'':`<button class="btn primary" type="button" id="send" ${canSend?'':'disabled'}>${icon('send','sm')} Send via Gmail</button>`}</div>
${sent?`<p class="hint">${icon('info','sm')} Gmail accepted this message for delivery. That is not proof the employer received it.</p>`:!isNew&&!gmail.connected?`<p class="hint">${icon('lock','sm')} Gmail is not connected. <a class="btn-link" href="/settings#integrations">Connect it in Settings</a> to send.</p>`:isNew?'<p class="hint">Save the draft first. Sending needs a verified email, a connected Gmail and your confirmation.</p>':'<p class="hint">Sending needs a verified email, a connected Gmail and your explicit confirmation.</p>'}</div>
<div id="sendGate"></div></form>`;
}
function paint(){
  document.querySelector('#msgList').innerHTML=listHtml();
  document.querySelector('#pane').innerHTML=paneHtml();
  document.querySelector('.desk').classList.toggle('show-pane',!!(selected||draftSeed));
  document.querySelectorAll('.tab').forEach(t=>t.setAttribute('aria-selected',String(t.dataset.tab===tab)));
  bindPane();
}
function bindPane(){
  const form=document.querySelector('#composeForm');if(!form)return;
  dirty=false;form.addEventListener('input',()=>{dirty=true});
  form.addEventListener('submit',e=>{e.preventDefault();saveDraft(true)});
  document.querySelector('#send')?.addEventListener('click',openGate);
}
async function saveDraft(announce){
  const r=selected||draftSeed;if(!r)return null;
  const g=id=>document.querySelector('#'+id);
  const payload={kind:g('kind').value,to:g('to').value.trim(),subject:g('subject').value.trim(),body:g('body').value,application_id:g('application').value||null,source:'candidate_composed'};
  const btn=g('save');
  const run=async()=>{
    if(r.id){
      try{await patch(`/api/correspondence/${r.id}`,{subject:payload.subject,body:payload.body,to:payload.to,application_id:payload.application_id})}
      catch(e){if(e.status===400||e.status===422){await patch(`/api/correspondence/${r.id}`,{subject:payload.subject,body:payload.body})}else throw e}
      return r.id;
    }
    const created=await post('/api/correspondence',payload);return created?.id||created?.record?.id||null;
  };
  try{
    const id=await (btn?busy(btn,'Saving…',run):run());
    if(announce)notify('Draft saved.');
    await load(id||r.id);dirty=false;return id||r.id;
  }catch(e){notifyError(e);return null}
}
function openGate(){
  const gate=document.querySelector('#sendGate');
  const to=document.querySelector('#to').value.trim(),subject=document.querySelector('#subject').value.trim();
  if(!to){notify('Add a recipient before sending.','error');document.querySelector('#to').focus();return}
  gate.innerHTML=`<div class="send-gate"><div class="notice warn">${icon('alert')}<span><b>You are about to send this through Gmail.</b><br>To <b>${esc(to)}</b> with the subject “${esc(subject||'(No subject)')}”. Check the recipient, subject and message. Gmail accepting it does not confirm the employer received it.</span></div><div class="field"><label for="sendPhrase">Type <span class="mono">${PHRASE}</span> to confirm</label><input id="sendPhrase" autocomplete="off" spellcheck="false" placeholder="Confirmation phrase"></div><div class="cluster"><button class="btn quiet" type="button" id="cancelSend">Cancel</button><button class="btn primary" type="button" id="confirmSend" disabled>Confirm and send</button></div></div>`;
  const input=gate.querySelector('#sendPhrase'),send=gate.querySelector('#confirmSend');
  input.focus();gate.scrollIntoView({block:'nearest',behavior:'smooth'});
  input.oninput=()=>{send.disabled=input.value!==PHRASE};
  gate.querySelector('#cancelSend').onclick=()=>{gate.innerHTML=''};
  send.onclick=async()=>{
    try{
      await busy(send,'Sending…',async()=>{
        if(dirty){const ok=await saveDraft(false);if(!ok)throw new Error('Save the draft before sending.')}
        const id=(selected||draftSeed).id;
        await post(`/api/correspondence/${id}/send`,{confirmation:PHRASE,idempotency_key:crypto.randomUUID()});
        return id;
      });
      notify('Gmail accepted the message. Employer receipt is not confirmed.');await load(selected?.id);
    }catch(e){notifyError(e)}
  };
}
async function load(keepId){
  try{
    const [d,g,a]=await Promise.all([get('/api/correspondence?limit=100'),get('/api/integrations/gmail'),get('/api/candidate/applications?limit=100').catch(()=>({records:[]}))]);
    records=d.records||[];gmail=g||{connected:false};apps=a.records||[];
    selected=keepId?records.find(r=>String(r.id)===String(keepId))||null:selected&&records.find(r=>r.id===selected.id)||null;
    if(keepId)draftSeed=null;
    paintHeader();paint();
  }catch(e){fail(host,e,()=>boot())}
}
function paintHeader(){
  const b=document.querySelector('#gmailBadge');
  if(b){b.className=`badge ${gmail.connected?'good':'warn'}`;b.textContent=`Gmail ${gmail.connected?'connected':'not connected'}`;b.title=gmail.email||''}
  const counts={all:records.length,draft:records.filter(r=>r.status==='draft'&&!isSent(r)).length,sent:records.filter(isSent).length};
  document.querySelectorAll('.tab .count').forEach(c=>{c.textContent=counts[c.closest('.tab').dataset.tab]});
}
function compose(seed={}){selected=null;draftSeed={kind:seed.kind||'general_career_email',application_id:seed.application_id||'',to:'',subject:'',body:''};paint();document.querySelector('#to')?.focus()}
async function boot(){
  host.innerHTML=`<div class="page-head"><div><div class="eyebrow">Career communications</div><h1>Correspondence</h1></div></div>${skeletonRows(3)}`;
  host.innerHTML=`<div class="page-head"><div><div class="eyebrow">Career communications</div><h1>Correspondence</h1><p class="lede">Compose, review and link career messages to the application they belong to. Gmail sending is separate from employer receipt.</p></div><div class="page-actions"><span class="badge warn" id="gmailBadge">Gmail …</span><button class="btn primary" type="button" data-compose>${icon('plus')} Compose</button></div></div>
<div class="desk"><section class="desk-list" aria-label="Messages"><div class="tabs" role="tablist" aria-label="Filter messages"><button class="tab" role="tab" data-tab="all" aria-selected="true">All<span class="count">0</span></button><button class="tab" role="tab" data-tab="draft" aria-selected="false">Drafts<span class="count">0</span></button><button class="tab" role="tab" data-tab="sent" aria-selected="false">Sent<span class="count">0</span></button></div><div id="msgList" class="msg-list">${skeletonRows(3)}</div></section><section class="desk-pane" id="pane" aria-label="Message"></section></div>`;
  host.addEventListener('click',e=>{
    if(e.target.closest('[data-compose]')){compose();return}
    const t=e.target.closest('.tab');if(t){tab=t.dataset.tab;paint();return}
    const o=e.target.closest('[data-open]');if(o){selected=records.find(r=>String(r.id)===o.dataset.open)||null;draftSeed=null;paint();return}
    if(e.target.closest('[data-back]')){selected=null;draftSeed=null;paint()}
  });
  const q=new URLSearchParams(location.search);
  await load(q.get('open'));
  if(q.get('compose'))compose({application_id:q.get('application_id'),kind:q.get('application_id')?'application_email':undefined});
  if(q.has('open')||q.has('compose'))history.replaceState({},'',location.pathname);
}
boot();
}
