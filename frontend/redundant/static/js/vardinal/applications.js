import {currentUser,get,post,esc,date,statusBadge,fail,notify,notifyError,pageHost} from './api.js';
import {icon,emptyState,openModal,closeModal,busy} from './ui.js';
const host=await pageHost();
if(await currentUser()){
const PREPARING=['preparing','draft','needs_attention'];
const KIND_LABEL={screening_question:'Screening question',email_draft:'Email draft',opportunity_inspection:'Opportunity inspection',application_form_inspection:'Form inspection',application_preparation:'Application plan',manual_application:'Manual application'};
const kindLabel=k=>KIND_LABEL[k]||String(k||'Work item').replaceAll('_',' ');
let apps=[],items=[],tab='all';

const studio=id=>`/application-studio?id=${encodeURIComponent(id)}`;
const proof=(v)=>{const s=String(v||'').toLowerCase();if(!s||s==='not_started')return '';if(/acknowledg/.test(s))return '<span class="badge good" title="Employer confirmed receipt">Employer acknowledged</span>';if(/verified/.test(s))return '<span class="badge good" title="Evidence has been checked">Verified</span>';if(/accepted/.test(s))return '<span class="badge neutral" title="Accepted by the channel; not employer confirmation">Accepted by channel</span>';if(/report|submitted/.test(s))return '<span class="badge neutral" title="You reported this submission; receipt is not confirmed">Reported by you</span>';return ''};
function appRow(x){return `<a class="row app-row" href="${studio(x.id)}"><div class="row-main"><h4>${esc(x.title||'Untitled role')}</h4><p>${esc(x.employer||'Employer not specified')}</p></div><div class="app-meta"><span class="mono quiet">Rev ${esc(x.revision_number||1)}</span><span class="quiet small">Updated ${esc(date(x.updated_at))}</span></div><div class="row-aside">${proof(x.submission_status)}${statusBadge(x.status)}<span class="btn sm primary" aria-hidden="true">Open Studio ${icon('right')}</span></div></a>`}
function recordsHtml(){
  const list=tab==='preparing'?apps.filter(x=>PREPARING.includes(x.status)):tab==='submitted'?apps.filter(x=>x.status==='submitted'):apps;
  if(!apps.length)return emptyState({title:'No application records yet',text:'Explore an opportunity and select “Start application” to create your first record.',action:'<a class="btn primary" href="/explore">Find opportunities</a>'});
  if(!list.length)return emptyState({title:tab==='submitted'?'Nothing submitted yet':'Nothing in preparation',text:tab==='submitted'?'Applications you record as submitted will appear here.':'Applications you are still preparing will appear here.'});
  return `<div class="rows">${list.map(appRow).join('')}</div>`;
}
function workHtml(){
  if(!items.length)return emptyState({title:'No independent work yet',text:'Use “New action” to start an email, screening answer or inspection. You can attach it to an application later.'});
  const byId=new Map(apps.map(a=>[String(a.id),a]));
  return `<div class="panel"><div class="panel-body">${items.map(x=>{const linked=x.application_id?byId.get(String(x.application_id)):null;return `<div class="row"><div class="row-main"><h4>${esc(x.title||kindLabel(x.kind))}</h4><p>${esc(kindLabel(x.kind))} · ${esc(String(x.status||'open').replaceAll('_',' '))}</p></div><div class="row-aside">${x.application_id?`<span class="badge neutral">${icon('layers','sm')}${esc(linked?.title||'Linked')}</span>`:'<span class="badge warn plain">Not attached</span>'}${x.kind==='screening_question'?`<button class="btn sm" type="button" data-generate="${esc(x.id)}">Draft answer</button>`:''}<button class="btn sm" type="button" data-associate="${esc(x.id)}">${x.application_id?'Change':'Associate'}</button></div></div>`}).join('')}</div></div>`;
}
function paintRecords(){
  document.querySelector('#records').innerHTML=recordsHtml();
  document.querySelectorAll('.tab').forEach(t=>t.setAttribute('aria-selected',String(t.dataset.tab===tab)));
}
function associate(itemId){
  const options=apps.map(a=>`<option value="${esc(a.id)}">${esc(a.title||'Untitled role')} · ${esc(a.employer||'Employer')}</option>`).join('');
  const modal=openModal({title:'Attach to an application',description:'Linking brings this work into the application’s working context. You can change it later.',size:'narrow',
    body:apps.length?`<div class="field"><label for="applicationId">Application</label><select id="applicationId" data-autofocus>${options}</select></div>`:`<p class="muted">You have no application records yet. Start an application from an opportunity first, then attach this work to it.</p>`,
    foot:`<button class="btn quiet" type="button" data-close>Cancel</button>${apps.length?'<button class="btn primary" type="button" id="doAssociate">Attach work item</button>':'<a class="btn primary" href="/explore">Find opportunities</a>'}`});
  modal?.querySelector('#doAssociate')?.addEventListener('click',async e=>{
    const id=modal.querySelector('#applicationId').value;
    try{await busy(e.currentTarget,'Attaching…',()=>post(`/api/work-items/${itemId}/associate`,{application_id:id}));closeModal();notify('Work item attached to the application.');render()}catch(err){notifyError(err)}
  });
}
async function render(){
  host.innerHTML=`<div class="page-head"><div><div class="eyebrow">Your application portfolio</div><h1>Applications</h1></div></div><div class="skeleton" style="margin-top:8px"><div class="sk lg"></div><div class="sk w80"></div><div class="sk w60"></div></div>`;
  try{
    const [a,w]=await Promise.all([get('/api/candidate/applications?limit=100'),get('/api/work-items?limit=100')]);
    apps=a.records||[];items=w.records||[];
    const prep=apps.filter(x=>PREPARING.includes(x.status)).length,sub=apps.filter(x=>x.status==='submitted').length;
    host.innerHTML=`<div class="page-head"><div><div class="eyebrow">Your application portfolio</div><h1>Applications</h1><p class="lede">One record for every application, whether you apply by email, an employer portal or by hand.</p></div><div class="page-actions"><a class="btn" href="/correspondence">${icon('correspondence')} Correspondence</a><a class="btn primary" href="/explore">${icon('explore')} Find opportunities</a></div></div>
<div class="ledger"><div class="ledger-cell"><div class="ledger-label">Applications</div><div class="ledger-value">${apps.length}</div><div class="ledger-note">Candidate-owned records</div></div><div class="ledger-cell"><div class="ledger-label">Preparing</div><div class="ledger-value">${prep}</div><div class="ledger-note">Still in preparation</div></div><div class="ledger-cell"><div class="ledger-label">Work items</div><div class="ledger-value">${items.length}</div><div class="ledger-note">Independent and linked</div></div><div class="ledger-cell"><div class="ledger-label">Submitted</div><div class="ledger-value">${sub}</div><div class="ledger-note">Lifecycle status</div></div></div>
<section aria-labelledby="h-rec"><div class="section-head"><div><h2 id="h-rec">Application records</h2><p>Open any record to continue in its adaptive Studio.</p></div></div>
<div class="tabs" role="tablist" aria-label="Filter applications"><button class="tab" role="tab" data-tab="all" aria-selected="true">All<span class="count">${apps.length}</span></button><button class="tab" role="tab" data-tab="preparing" aria-selected="false">Preparing<span class="count">${prep}</span></button><button class="tab" role="tab" data-tab="submitted" aria-selected="false">Submitted<span class="count">${sub}</span></button></div>
<div id="records" role="tabpanel"></div></section>
<section aria-labelledby="h-work"><div class="section-head"><div><h2 id="h-work">Independent work</h2><p>Work can begin before an application exists and be attached later.</p></div></div>${workHtml()}</section>`;
    paintRecords();
    host.querySelector('.tabs').addEventListener('click',e=>{const t=e.target.closest('.tab');if(!t)return;tab=t.dataset.tab;paintRecords()});
    host.querySelectorAll('[data-generate]').forEach(b=>b.onclick=async()=>{
      try{const d=await busy(b,'Drafting…',()=>post(`/api/work-items/${b.dataset.generate}/generate-answer`,{}));notify(d.status==='needs_candidate_input'?'Add factual evidence before drafting.':'Draft created. Review it before use.');render()}catch(e){notifyError(e)}
    });
    host.querySelectorAll('[data-associate]').forEach(b=>b.onclick=()=>associate(b.dataset.associate));
  }catch(e){fail(host,e,render)}
}
render();
}
