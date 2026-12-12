import {currentUser,get,post,esc,cap,date,fail,notify,notifyError,pageHost} from './api.js';
import {icon,emptyState,openModal,closeModal,confirmDialog,busy} from './ui.js';
const host=await pageHost();
if(await currentUser()){
const CATS=[['cv','CV / Resume'],['cover_letter','Cover letter'],['portfolio','Portfolio'],['certificate','Certificate'],['transcript','Transcript'],['writing_sample','Writing sample'],['reference','Reference'],['supporting','Supporting']];
const RECORD_TYPES=[['experience','Experience'],['education','Education'],['certification','Certification'],['project','Project'],['achievement','Achievement'],['summary','Professional summary'],['identity','Identity']];
const catLabel=c=>CATS.find(x=>x[0]===c)?.[1]||String(c||'Supporting').replaceAll('_',' ');
const typeLabel=t=>RECORD_TYPES.find(x=>x[0]===t)?.[1]||String(t||'Record').replaceAll('_',' ');
let assets=[],records=[],view='record';
const stateOf=x=>x.current_version?.state||x.state||'draft';

function recordsHtml(){
  if(!records.length)return emptyState({title:'Your Professional Record is empty',text:'Add verified career information before relying on AI-drafted application content.',action:'<button class="btn primary" type="button" id="addRecord2">Add a record</button>'});
  const pub=records.filter(x=>stateOf(x)==='published'),dr=records.filter(x=>stateOf(x)!=='published');
  const row=x=>{const st=stateOf(x);const canPub=st!=='published'&&x.current_version?.version_id;return `<div class="row"><div class="row-main"><h4>${esc(x.title||typeLabel(x.record_type))}</h4><p>${esc(typeLabel(x.record_type))} · ${esc(subtitleOf(x.record_type,x.content||x.current_version?.content)||('Updated '+date(x.updated_at)))}</p></div><div class="row-aside"><span class="badge ${st==='published'?'good':'warn'}">${esc(cap(st))}</span>${canPub?`<button class="btn sm" type="button" data-publish="${esc(x.id)}" data-version="${esc(x.current_version.version_id)}" data-title="${esc(x.title||typeLabel(x.record_type))}">Publish</button>`:''}</div></div>`};
  return `${dr.length?`<div class="group"><h3 class="group-title">Drafts <span class="quiet">awaiting your review</span></h3>${dr.map(row).join('')}</div>`:''}${pub.length?`<div class="group"><h3 class="group-title">Published <span class="quiet">used as canonical evidence</span></h3>${pub.map(row).join('')}</div>`:''}`;
}
function assetsHtml(){
  if(!assets.length)return emptyState({title:'No evidence uploaded yet',text:'Add existing CVs, certificates, transcripts or supporting documents. Each upload is stored as a versioned file.',action:'<button class="btn primary" type="button" id="upload2">Add evidence</button>'});
  const groups=CATS.map(([k,l])=>[k,l,assets.filter(a=>(a.category||'supporting')===k)]).filter(g=>g[2].length);
  return groups.map(([k,l,list])=>`<div class="group"><h3 class="group-title">${l} <span class="quiet mono">${list.length}</span></h3>${list.map(x=>`<div class="row"><div class="row-main file"><span class="file-ico">${icon('file')}</span><div><h4>${esc(x.title||x.original_filename||'Evidence asset')}</h4><p>${esc(x.status||'active')} · <span class="mono">${esc(String(x.current_version_id||'No current version').slice(0,14))}</span></p></div></div><div class="row-aside"><button class="btn sm" type="button" data-versions="${esc(x.asset_id||x.id)}" data-name="${esc(x.title||x.original_filename||'Evidence asset')}">Versions</button></div></div>`).join('')}</div>`).join('');
}
function paint(){
  document.querySelector('#recordBody').innerHTML=recordsHtml();
  document.querySelector('#assetBody').innerHTML=assetsHtml();
  document.querySelector('#addRecord2')?.addEventListener('click',addRecord);
  document.querySelector('#upload2')?.addEventListener('click',upload);
  document.querySelectorAll('.vault-tab').forEach(t=>t.setAttribute('aria-selected',String(t.dataset.view===view)));
  document.querySelector('.vault').dataset.view=view;
}
async function render(){
  host.innerHTML=`<div class="page-head"><div><div class="eyebrow">Candidate identity and evidence</div><h1>Profile</h1></div></div><div class="skeleton" style="margin-top:8px"><div class="sk lg"></div><div class="sk w80"></div></div>`;
  try{
    const [a,r]=await Promise.all([get('/api/workspace/evidence-assets'),get('/api/workspace/profile-records')]);
    assets=a.assets||[];records=r.records||[];
    const cvs=assets.filter(x=>x.category==='cv'&&x.status==='active').length,pub=records.filter(x=>stateOf(x)==='published').length;
    host.innerHTML=`<div class="page-head"><div><div class="eyebrow">Candidate identity and evidence</div><h1>Profile</h1><p class="lede">Your Professional Record is the source of truth for application content. Evidence files stay yours: versioned, and never rewritten.</p></div><div class="page-actions"><button class="btn" type="button" id="addRecord">${icon('plus')} Professional Record</button><button class="btn primary" type="button" id="upload">${icon('plus')} Add evidence</button></div></div>
<div class="ledger"><div class="ledger-cell"><div class="ledger-label">Professional records</div><div class="ledger-value">${records.length}</div><div class="ledger-note">${pub} published, ${records.length-pub} draft</div></div><div class="ledger-cell"><div class="ledger-label">Evidence assets</div><div class="ledger-value">${assets.length}</div><div class="ledger-note">Files in your library</div></div><div class="ledger-cell"><div class="ledger-label">CV variants</div><div class="ledger-value">${cvs}</div><div class="ledger-note">Existing versions only</div></div><div class="ledger-cell"><div class="ledger-label">AI CV editing</div><div class="ledger-value text">Disabled</div><div class="ledger-note">Vardinal never generates or modifies a CV</div></div></div>
<div class="tabs vault-tabs" role="tablist"><button class="tab vault-tab" role="tab" data-view="record" aria-selected="true">Professional Record</button><button class="tab vault-tab" role="tab" data-view="evidence" aria-selected="false">Evidence library</button></div>
<div class="vault" data-view="record"><section class="vault-col" data-col="record" aria-labelledby="h-rec"><div class="section-head"><div><h2 id="h-rec">Professional Record</h2><p>Verified information. Drafts become evidence only once you publish them.</p></div></div><div class="panel"><div class="panel-body" id="recordBody"></div></div></section>
<section class="vault-col" data-col="evidence" aria-labelledby="h-ev"><div class="section-head"><div><h2 id="h-ev">Evidence library</h2><p>Original files and their immutable versions.</p></div></div><div class="panel"><div class="panel-body" id="assetBody"></div></div></section></div>
<div class="notice integrity">${icon('lock')}<span><b>CV integrity.</b> Application Studio can select an exact existing CV version. AI can draft cover letters and screening answers from your evidence, but cannot create or edit your CV.</span></div>`;
    paint();
    document.querySelector('#upload').onclick=upload;document.querySelector('#addRecord').onclick=addRecord;
    host.querySelector('.vault-tabs').addEventListener('click',e=>{const t=e.target.closest('.vault-tab');if(!t)return;view=t.dataset.view;paint()});
    host.querySelector('.vault').addEventListener('click',async e=>{
      const p=e.target.closest('[data-publish]');
      if(p){
        const ok=await confirmDialog({title:'Publish this record?',confirmLabel:'Publish record',body:`<p><b>${p.dataset.title}</b> will become verified candidate evidence.</p><p style="margin-top:10px">Published records can be used to ground AI-drafted cover letters and screening answers. Only publish information you have checked is accurate.</p>`});
        if(!ok)return;
        try{await post(`/api/workspace/profile-records/${p.dataset.publish}/publish`,{change_note:'Candidate reviewed and published from Profile.',expected_draft_version_id:p.dataset.version});notify('Record published.');render()}catch(err){notifyError(err)}
        return;
      }
      const v=e.target.closest('[data-versions]');
      if(v)showVersions(v.dataset.versions,v.dataset.name);
    });
  }catch(e){fail(host,e,render)}
}
async function showVersions(id,name){
  try{
    const d=await get(`/api/workspace/evidence-assets/${id}/versions`);const vs=d.versions||[];
    openModal({title:'Versions',size:'wide',description:esc(name),body:vs.length?`<div class="rows">${vs.map(v=>`<div class="row"><div class="row-main"><h4>Version ${esc(v.version_number||'')} <span class="quiet small" style="font-weight:400">· ${esc(v.original_filename||'')}</span></h4><p>${esc(date(v.created_at))}</p><p class="mono hash-line">SHA-256 ${esc(v.sha256||'not recorded')}</p></div><a class="btn sm" href="/api/workspace/evidence-assets/${encodeURIComponent(id)}/versions/${encodeURIComponent(v.id||v.version_id)}/download" target="_blank" rel="noopener">Open ${icon('up_right','sm')}</a></div>`).join('')}</div>`:'<p class="muted">No versions recorded for this asset.</p>',foot:'<button class="btn" type="button" data-close>Close</button>'});
  }catch(err){notifyError(err)}
}
/* ---------- Professional Record: each type asks only for what it needs ----------------- */
const F=(k,label,o={})=>({k,label,...o});
const SPEC={
  experience:{hint:'A role you have held.',fields:[F('title','Job title',{req:1,ph:'Product Manager',span:1}),F('organisation','Company',{req:1,ph:'Paystack',span:1}),F('location','Location',{ph:'Lagos, Nigeria'}),F('employment_type','Type',{type:'select',options:['','Full-time','Part-time','Contract','Internship','Freelance']}),F('start','Start',{type:'month',req:1}),F('end','End',{type:'month',endOf:'start',offBy:'current'}),F('current','I currently work here',{type:'check',wide:1}),F('description','What you did and achieved',{type:'textarea',wide:1,ph:'Responsibilities, decisions and results. Include numbers where you can.'})]},
  education:{hint:'A degree, diploma or programme.',fields:[F('institution','University or institution',{req:1,ph:'University of Ibadan',wide:1}),F('qualification','Degree or qualification',{req:1,ph:'BSc'}),F('field','Field of study',{ph:'Computer Science'}),F('start_year','Start year',{type:'year',ph:'2019'}),F('end_year','End year',{type:'year',ph:'2023',offBy:'expected'}),F('expected','Still studying or expected',{type:'check',wide:1}),F('grade','Grade or classification',{ph:'Second Class Upper',wide:1}),F('description','Honours, activities or notes',{type:'textarea',wide:1,opt:1})]},
  certification:{hint:'A licence or certificate you hold. Upload the document itself as Evidence.',fields:[F('name','Certification',{req:1,ph:'PMP, AWS Solutions Architect',wide:1}),F('issuer','Issued by',{req:1,ph:'Project Management Institute'}),F('issued','Issued',{type:'month'}),F('expires','Expires',{type:'month',offBy:'no_expiry'}),F('no_expiry','Does not expire',{type:'check'}),F('credential_id','Credential ID',{opt:1}),F('credential_url','Verification link',{type:'url',ph:'https://',opt:1,wide:1})]},
  project:{hint:'Work you built or led.',fields:[F('name','Project name',{req:1,wide:1}),F('role','Your role',{ph:'Lead designer'}),F('link','Link',{type:'url',ph:'https://',opt:1}),F('start','Start',{type:'month'}),F('end','End',{type:'month',endOf:'start'}),F('description','What it was and what it achieved',{type:'textarea',wide:1,req:1})]},
  achievement:{hint:'A result you can stand behind.',fields:[F('title','Achievement',{req:1,ph:'Cut onboarding drop-off by 18%',wide:1}),F('context','Where',{ph:'Company or role'}),F('date','When',{type:'month'}),F('description','What happened and the result',{type:'textarea',wide:1,req:1})]},
  summary:{hint:'Two or three sentences on who you are professionally.',fields:[F('text','Summary',{type:'textarea',wide:1,req:1,ph:'A product manager with six years in payments…'})]},
  identity:{hint:'How you present yourself.',fields:[F('headline','Headline',{req:1,ph:'Product leader in fintech',wide:1}),F('location','Location',{ph:'Ibadan, Nigeria'}),F('contact_email','Contact email',{type:'email',opt:1}),F('links','Website or portfolio',{type:'url',ph:'https://',opt:1,wide:1})]}
};
const monthText=v=>{if(!v)return '';const d=new Date(v+'-01T00:00:00');return Number.isNaN(d.getTime())?v:new Intl.DateTimeFormat('en',{month:'short',year:'numeric'}).format(d)};
const range=(a,b,now)=>{const A=monthText(a),B=now?'Present':monthText(b);return A&&B?`${A} to ${B}`:A||B||''};
const yearRange=(a,b,exp)=>{const B=b?(exp?`${b} (expected)`:b):(exp?'Expected':'');return a&&B?`${a} to ${B}`:a||B||''};
function titleOf(t,v){
  switch(t){
    case 'experience':return [v.title,v.organisation].filter(Boolean).join(' · ');
    case 'education':return [[v.qualification,v.field].filter(Boolean).join(' in '),v.institution].filter(Boolean).join(' · ');
    case 'certification':return [v.name,v.issuer].filter(Boolean).join(' · ');
    case 'project':return v.name||'';
    case 'achievement':return v.title||'';
    case 'identity':return v.headline||'';
    default:return 'Professional summary';
  }
}
function subtitleOf(t,c){
  const v=c||{};if(!Object.keys(v).length)return '';
  switch(t){
    case 'experience':return [v.organisation,range(v.start,v.end,v.current)].filter(Boolean).join(' · ');
    case 'education':return [v.institution,yearRange(v.start_year,v.end_year,v.expected)].filter(Boolean).join(' · ');
    case 'certification':return [v.issuer,v.issued?monthText(v.issued):''].filter(Boolean).join(' · ');
    case 'project':return [v.role,range(v.start,v.end)].filter(Boolean).join(' · ');
    case 'achievement':return [v.context,monthText(v.date)].filter(Boolean).join(' · ');
    default:return '';
  }
}
/* A plain-language rendering of the fields. Kept in content.text so drafting still works from one readable string. */
function composeText(t,v){
  const s=(...a)=>a.filter(Boolean).join(' ').replace(/\s+/g,' ').trim();
  switch(t){
    case 'experience':return s(`${v.title} at ${v.organisation}${v.location?`, ${v.location}`:''}.`,range(v.start,v.end,v.current)+(range(v.start,v.end,v.current)?'.':''),v.employment_type?`${v.employment_type}.`:'',v.description);
    case 'education':return s(`${[v.qualification,v.field].filter(Boolean).join(' in ')} at ${v.institution}.`,yearRange(v.start_year,v.end_year,v.expected)?yearRange(v.start_year,v.end_year,v.expected)+'.':'',v.grade?`Grade: ${v.grade}.`:'',v.description);
    case 'certification':return s(`${v.name}, issued by ${v.issuer}${v.issued?` (${monthText(v.issued)})`:''}.`,v.no_expiry?'Does not expire.':v.expires?`Expires ${monthText(v.expires)}.`:'',v.credential_id?`Credential ID ${v.credential_id}.`:'');
    case 'project':return s(`${v.name}${v.role?` (${v.role})`:''}.`,range(v.start,v.end)?range(v.start,v.end)+'.':'',v.description);
    case 'achievement':return s(`${v.title}${v.context?` (${v.context})`:''}${v.date?`, ${monthText(v.date)}`:''}.`,v.description);
    case 'identity':return s(`${v.headline}.`,v.location?`${v.location}.`:'');
    default:return v.text||'';
  }
}
function fieldHtml(f){
  const id='rf_'+f.k,lab=`${esc(f.label)}${f.opt?' <span class="opt">(optional)</span>':''}`;
  if(f.type==='check')return `<label class="check ${f.wide?'wide':''}" data-wrap="${f.k}"><input type="checkbox" id="${id}"><span><b>${esc(f.label)}</b></span></label>`;
  if(f.type==='textarea')return `<div class="field ${f.wide?'wide':''}" data-wrap="${f.k}"><label for="${id}">${lab}</label><textarea id="${id}" placeholder="${esc(f.ph||'')}"></textarea><span class="field-err" id="err_${f.k}" role="alert"></span></div>`;
  if(f.type==='select')return `<div class="field ${f.wide?'wide':''}" data-wrap="${f.k}"><label for="${id}">${lab}</label><select id="${id}">${f.options.map(o=>`<option value="${esc(o)}">${esc(o||'Select')}</option>`).join('')}</select></div>`;
  const type=f.type==='year'?'number':f.type||'text';
  return `<div class="field ${f.wide?'wide':''}" data-wrap="${f.k}"><label for="${id}">${lab}</label><input id="${id}" type="${type}" ${f.type==='year'?'inputmode="numeric" min="1950" max="2100"':''} ${type==='text'?'autocomplete="off"':''} placeholder="${esc(f.ph||'')}"><span class="field-err" id="err_${f.k}" role="alert"></span></div>`;
}
function addRecord(){
  const modal=openModal({title:'Add to your Professional Record',size:'wide',description:'New entries start as drafts. Review and publish them before they are used as evidence. Upload documents, such as certificates, under Evidence.',
    body:`<div class="field"><label for="recordType">What are you adding?</label><select id="recordType" data-autofocus>${RECORD_TYPES.map(([v,l])=>`<option value="${v}">${l}</option>`).join('')}</select><span class="hint" id="recordHint"></span></div><form id="recordForm" class="rec-grid" novalidate></form>`,
    foot:'<button class="btn quiet" type="button" data-close>Cancel</button><button class="btn primary" type="button" id="saveRecord">Save draft</button>'});
  if(!modal)return;
  const form=modal.querySelector('#recordForm'),sel=modal.querySelector('#recordType');
  const draw=()=>{
    const spec=SPEC[sel.value];modal.querySelector('#recordHint').textContent=spec.hint;
    form.innerHTML=spec.fields.map(fieldHtml).join('');
    /* a checkbox can switch off the date or year it replaces */
    spec.fields.filter(f=>f.offBy).forEach(f=>{const box=form.querySelector('#rf_'+f.offBy),inp=form.querySelector('#rf_'+f.k);if(!box||!inp)return;const sync=()=>{inp.disabled=box.checked;if(box.checked)inp.value='';form.querySelector(`[data-wrap="${f.k}"]`).style.opacity=box.checked?.45:''};box.onchange=sync;sync()});
  };
  sel.onchange=draw;draw();
  modal.querySelector('#saveRecord').addEventListener('click',async e=>{
    const type=sel.value,spec=SPEC[type],v={};let bad=null;
    form.querySelectorAll('.field-err').forEach(x=>x.textContent='');
    for(const f of spec.fields){
      const el=form.querySelector('#rf_'+f.k);if(!el)continue;
      const val=f.type==='check'?el.checked:String(el.value||'').trim();
      if(f.req&&!val&&!el.disabled){const m=form.querySelector('#err_'+f.k);if(m)m.textContent='Required.';bad=bad||el}
      else if(val)v[f.k]=val;
    }
    if(!bad){for(const f of spec.fields){if(f.endOf&&v[f.k]&&v[f.endOf]&&v[f.k]<v[f.endOf]){form.querySelector('#err_'+f.k).textContent='End must be after the start.';bad=form.querySelector('#rf_'+f.k);break}}}
    if(!bad&&type==='education'&&v.start_year&&v.end_year&&Number(v.end_year)<Number(v.start_year)){form.querySelector('#err_end_year').textContent='End year must be after the start year.';bad=form.querySelector('#rf_end_year')}
    if(bad){bad.focus();return}
    const title=titleOf(type,v);
    const content={...v,text:composeText(type,v)};
    try{await busy(e.currentTarget,'Saving…',()=>post('/api/workspace/profile-records',{record_type:type,title,content}));closeModal();notify('Saved as a draft. Review it, then publish it.');render()}catch(err){notifyError(err)}
  });
}
function upload(){
  const modal=openModal({title:'Add existing evidence',description:'Files are stored as candidate-owned, versioned evidence. The backend validates and scans every upload.',body:`<form id="uploadForm" class="form-stack"><div class="field"><label for="file">Document</label><input type="file" id="file" required></div><div class="field"><label for="category">Category</label><select id="category">${CATS.map(([v,l])=>`<option value="${v}">${l}</option>`).join('')}</select></div><div class="field"><label for="title">Title <span class="opt">(optional)</span></label><input id="title" placeholder="Document title"></div></form>`,foot:'<button class="btn quiet" type="button" data-close>Cancel</button><button class="btn primary" type="button" id="doUpload">Upload evidence</button>'});
  modal?.querySelector('#doUpload').addEventListener('click',async e=>{
    const f=modal.querySelector('#file').files[0];if(!f){notify('Choose a file to upload.','error');return}
    const fd=new FormData();fd.append('file',f);fd.append('category',modal.querySelector('#category').value);fd.append('title',modal.querySelector('#title').value);
    try{await busy(e.currentTarget,'Uploading…',()=>post('/api/workspace/evidence-assets',fd));closeModal();notify('Evidence uploaded.');render()}catch(err){notifyError(err)}
  });
}
render();
}
