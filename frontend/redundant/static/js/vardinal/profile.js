import {currentUser,get,post,esc,cap,date,fail,notify,notifyError,pageHost} from './api.js';
import {icon,emptyState,openModal,closeModal,confirmDialog,busy} from './ui.js';
const host=await pageHost();
if(await currentUser()){
const CATS=[['cv','CV / Resume'],['cover_letter','Cover letter'],['portfolio','Portfolio'],['certificate','Certificate'],['transcript','Transcript'],['writing_sample','Writing sample'],['reference','Reference'],['supporting','Supporting']];
const RECORD_TYPES=[['summary','Professional summary'],['experience','Experience'],['achievement','Achievement'],['project','Project'],['education','Education'],['identity','Identity'],['evidence','Evidence']];
const catLabel=c=>CATS.find(x=>x[0]===c)?.[1]||String(c||'Supporting').replaceAll('_',' ');
const typeLabel=t=>RECORD_TYPES.find(x=>x[0]===t)?.[1]||String(t||'Record').replaceAll('_',' ');
let assets=[],records=[],view='record';
const stateOf=x=>x.current_version?.state||x.state||'draft';

function recordsHtml(){
  if(!records.length)return emptyState({title:'Your Professional Record is empty',text:'Add verified career information before relying on AI-drafted application content.',action:'<button class="btn primary" type="button" id="addRecord2">Add a record</button>'});
  const pub=records.filter(x=>stateOf(x)==='published'),dr=records.filter(x=>stateOf(x)!=='published');
  const row=x=>{const st=stateOf(x);const canPub=st!=='published'&&x.current_version?.version_id;return `<div class="row"><div class="row-main"><h4>${esc(x.title||typeLabel(x.record_type))}</h4><p>${esc(typeLabel(x.record_type))} · Updated ${esc(date(x.updated_at))}</p></div><div class="row-aside"><span class="badge ${st==='published'?'good':'warn'}">${esc(cap(st))}</span>${canPub?`<button class="btn sm" type="button" data-publish="${esc(x.id)}" data-version="${esc(x.current_version.version_id)}" data-title="${esc(x.title||typeLabel(x.record_type))}">Publish</button>`:''}</div></div>`};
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
function addRecord(){
  const modal=openModal({title:'Add Professional Record',description:'New records begin as drafts. Review and publish them before they are used as evidence.',body:`<form id="recordForm" class="form-stack"><div class="field"><label for="recordType">Record type</label><select id="recordType" data-autofocus>${RECORD_TYPES.map(([v,l])=>`<option value="${v}">${l}</option>`).join('')}</select></div><div class="field"><label for="recordTitle">Title</label><input id="recordTitle" required placeholder="e.g. Product engineering experience"></div><div class="field"><label for="recordContent">Content</label><textarea id="recordContent" required placeholder="Accurate information about your experience, responsibilities, actions and outcomes."></textarea></div></form>`,foot:'<button class="btn quiet" type="button" data-close>Cancel</button><button class="btn primary" type="button" id="saveRecord">Create draft</button>'});
  modal?.querySelector('#saveRecord').addEventListener('click',async e=>{
    const title=modal.querySelector('#recordTitle').value.trim(),text=modal.querySelector('#recordContent').value.trim();
    if(!title||!text){notify('Add a title and content.','error');return}
    try{await busy(e.currentTarget,'Creating…',()=>post('/api/workspace/profile-records',{record_type:modal.querySelector('#recordType').value,title,content:{text}}));closeModal();notify('Draft created. Review it, then publish it.');render()}catch(err){notifyError(err)}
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
