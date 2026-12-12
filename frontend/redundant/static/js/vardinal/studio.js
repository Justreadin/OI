import {currentUser,get,post,put,esc,cap,date,statusBadge,fail,notify,notifyError,pageHost} from './api.js';
import {icon,emptyState,openModal,closeModal,busy,setCrumb,skeletonBlock} from './ui.js';
const host=await pageHost();
if(await currentUser()){
const appId=new URLSearchParams(location.search).get('id');
const spaces=[
 ['overview','Overview','Application status, requirements and next actions'],
 ['application_materials','Application Materials','Select existing CV versions and prepare cover letters'],
 ['screening_questions','Screening Questions','Analyse employer questions and prepare grounded answers'],
 ['application_form','Application Form','Inspect employer forms and fill selected fields'],
 ['correspondence','Correspondence','Application-related emails and follow-ups'],
 ['review_approval','Review & Approval','Review the exact revision and approve it'],
 ['submission_tracking','Submission & Tracking','Submission attempts, evidence and acknowledgements']];
const REQ_STATUS=[['not_started','Not started'],['in_progress','In progress'],['completed','Completed'],['needs_candidate_input','Needs candidate input'],['needs_review','Needs review'],['not_applicable','Not applicable'],['blocked','Blocked']];
const MODES=[['manual','Manual','You do the work. Vardinal only keeps the record.'],['ai_assisted','AI-assisted','Vardinal drafts from your evidence. You review everything.'],['hybrid','Hybrid','Vardinal prepares; you decide each step.'],['delegated','Delegated','Not enabled for final submission.']];
let state=null,cvRows=[],cvVersions={},profileAssets=[],workItems=[],selectedSpace='overview',formInspection=null,filled=new Set();
const current=()=>state?.revision?.payload||{};
const plan=()=>state?.plan||current().application_plan||{};
const app=()=>state?.application||{};
const words=t=>(String(t||'').trim().match(/\S+/g)||[]).length;
const human=v=>String(v??'').replaceAll('_',' ');
const selectedMaterials=()=>state?.materials?.selected||[];

async function refresh(){
  state=await get(`/api/applications/${encodeURIComponent(appId)}/studio`);
  const [cv,wi,assets]=await Promise.all([get(`/api/applications/${encodeURIComponent(appId)}/materials/cv-variants`),get(`/api/applications/${encodeURIComponent(appId)}/work-items`),get('/api/workspace/evidence-assets')]);
  cvRows=cv.cv_variants||[];workItems=wi.records||[];profileAssets=assets.assets||[];cvVersions={};
  await Promise.all(cvRows.map(async row=>{try{const d=await get(`/api/workspace/evidence-assets/${encodeURIComponent(row.asset_id)}/versions`);cvVersions[row.asset_id]=d.versions||[]}catch{cvVersions[row.asset_id]=[]}}));
  const inspected=workItems.find(x=>x.kind==='application_form_inspection'&&x.status==='completed');
  if(inspected?.context?.inspection)formInspection={...inspected.context.inspection,workflow_id:inspected.context.workflow_id,url:inspected.source_url};
}

/* ---------- Header and persistent state ledger ------------------------------ */
function pageHeader(){
  const a=app();const title=a.title||current().title||'Application Studio';
  setCrumb(title);
  return `<a class="btn-link back" href="/applications">${icon('left','sm')} All applications</a>
<div class="page-head studio-head"><div><h1>${esc(title)}</h1><p class="lede">${esc(a.employer||current().employer||'Employer not specified')} · ${esc(current().opportunity?.location||'Application workspace')} · <span class="mono">Revision ${esc(state.revision?.number||1)}</span></p></div><div class="page-actions"><span class="badge neutral">${esc(cap(plan().process_classification?.method||'unclassified process'))}</span></div></div>`;
}
function stateLedger(){
  const p=plan(),a=app();
  return `<div class="ledger studio-ledger" aria-label="Application state">
<div class="ledger-cell"><div class="ledger-label">Process</div><div class="ledger-value text">${esc(human(p.process_classification?.method||'Unknown'))}</div><div class="ledger-note">Confidence: ${esc(p.process_classification?.confidence||'unknown')}</div></div>
<div class="ledger-cell"><div class="ledger-label">Destination</div><div class="ledger-value text">${esc(human(p.destination_resolution?.state||'Unresolved'))}</div><div class="ledger-note">Resolution state</div></div>
<div class="ledger-cell"><div class="ledger-label">Approval</div><div class="ledger-value text">${esc(human(state.integrity?.approval_status||'pending'))}</div><div class="ledger-note">${state.integrity?.approval_current?'Current revision approved':'Not approved for this revision'}</div></div>
<div class="ledger-cell"><div class="ledger-label">Submission</div><div class="ledger-value text">${esc(human(a.submission_status||'not started'))}</div><div class="ledger-note">Tracked separately from approval</div></div></div>`;
}

/* ---------- Workspace rail ------------------------------------------------------ */
function railMeta(key){
  const reqs=plan().requirements||[];
  if(key==='overview')return reqs.length?`${reqs.filter(r=>r.status==='completed').length} of ${reqs.length} requirements done`:'';
  if(key==='application_materials'){const n=selectedMaterials().length;return n?`${n} attached`:'Nothing attached'}
  if(key==='screening_questions'){const n=workItems.filter(x=>x.kind==='screening_question').length;return n?`${n} question${n===1?'':'s'}`:'None added'}
  if(key==='application_form')return formInspection?`${(formInspection.fields||[]).length} fields inspected`:'Not inspected';
  if(key==='review_approval')return human(state.integrity?.approval_status||'pending');
  if(key==='submission_tracking')return human(app().submission_status||'not started');
  return '';
}
function renderNav(){
  const rows=state.workspaces||plan().workspaces||[];
  const order=plan().studio_configuration?.ordered_workspaces||rows.map(x=>x.key);
  const lookup=new Map(rows.map(x=>[x.key,x]));
  const ordered=[...order.map(k=>lookup.get(k)).filter(Boolean),...spaces.map(([key,label])=>lookup.get(key)||({key,label,relevant:false,priority:'available',accessible:true})).filter(x=>!order.includes(x.key))];
  const entry=plan().studio_configuration?.recommended_entry_workspace;
  return `<nav class="space-nav" aria-label="Studio workspaces"><p class="space-hint">All workspaces stay open. Relevant ones are marked.</p>${ordered.map(x=>{const def=spaces.find(s=>s[0]===x.key);const meta=railMeta(x.key);return `<button type="button" class="space ${selectedSpace===x.key?'active':''} ${x.relevant?'relevant':''}" data-space="${esc(x.key)}" ${selectedSpace===x.key?'aria-current="true"':''}><span class="space-dot" aria-hidden="true"></span><span class="space-text"><b>${esc(x.label||def?.[1]||x.key)}</b><small>${esc(entry===x.key?'Recommended start':x.relevant?'Relevant':'Available')}${meta?` · ${esc(meta)}`:''}</small></span></button>`}).join('')}</nav>`;
}

/* ---------- Workspaces ------------------------------------------------------------- */
const intro=(title,text)=>`<header class="ws-head"><h2>${title}</h2><p>${text}</p></header>`;

function wsOverview(){
  const p=plan(),req=p.requirements||[];const done=req.filter(r=>r.status==='completed').length;
  const reqHtml=req.length?`<div class="panel"><div class="panel-body">${req.map(r=>`<div class="req"><div class="req-main"><div class="cluster"><span class="badge neutral plain">${esc(human(r.classification||'unknown'))}</span>${r.workspace?`<button class="btn-link" type="button" data-space="${esc(r.workspace)}">${esc(spaces.find(s=>s[0]===r.workspace)?.[1]||human(r.workspace))}</button>`:''}</div><b>${esc(r.label||r.title||r.description||'Requirement')}</b>${r.description||r.reason?`<small>${esc(r.description||r.reason)}</small>`:''}</div><div class="req-state"><label class="sr-only" for="req-${esc(r.id)}">Status for ${esc(r.label||'requirement')}</label><select class="control sm-select" id="req-${esc(r.id)}" data-req-status="${esc(r.id)}">${REQ_STATUS.map(([v,l])=>`<option value="${v}" ${(r.status||'not_started')===v?'selected':''}>${l}</option>`).join('')}</select></div></div>`).join('')}</div></div>`
   :emptyState({title:'No requirements extracted yet',text:'Configure the plan using the employer’s actual instructions and Vardinal will list what is required.',action:'<button class="btn" type="button" data-action="plan">Configure plan</button>'});
  return `${intro('Overview','The Studio adapts to this opportunity’s application method. Every workspace stays open; this is not a fixed sequence.')}
<section class="panel"><div class="panel-head"><h3>Application plan</h3><div class="cluster"><span class="badge ${p.studio_configuration?.mode==='job_adaptive'?'good':'warn'}">${esc(cap(p.studio_configuration?.mode||'Not configured'))}</span><button class="btn sm" type="button" data-action="plan">Configure plan</button></div></div><div class="panel-body pad stack">
<div class="notice">${icon('info')}<span>${esc(p.process_classification?.rationale||'Provide employer instructions and a destination to generate a process-specific plan.')}</span></div>
<dl class="kv tight"><dt>Destination confidence</dt><dd>${statusBadge(p.destination_resolution?.confidence||'unknown')}</dd><dt>Selected destination</dt><dd>${esc(p.destination_resolution?.selected?.url||p.destination_resolution?.selected?.recipient_email||'Not selected. Vardinal does not guess destinations.')}</dd><dt>Recommended start</dt><dd>${esc(human(p.studio_configuration?.recommended_entry_workspace||'Overview'))}</dd></dl></div></section>
<div class="section-head"><div><h2>Requirements</h2><p>Employer requirements, optional items and Vardinal’s recommendations stay distinct.</p></div>${req.length?`<span class="req-count"><b>${done}</b> of ${req.length} done<i style="--v:${Math.round(done/req.length*100)}%"></i></span>`:''}</div>${reqHtml}
<div class="section-head"><div><h2>Working mode</h2><p>How much you want Vardinal to do. It never grants external authority.</p></div></div>
<div class="panel"><div class="panel-body pad stack"><div class="mode-grid" role="radiogroup" aria-label="Preferred working mode">${MODES.map(([v,l,d])=>`<label class="mode ${v==='delegated'?'is-off':''}"><input type="radio" name="executionPreference" value="${v}" ${(current().execution_preference||'manual')===v?'checked':''}><span><b>${l}</b><small>${d}</small></span></label>`).join('')}</div><div><button class="btn" type="button" id="saveExecution">Save working mode</button></div></div></div>`;
}

function wsMaterials(){
  const payload=current();const selCv=selectedMaterials().find(x=>x.material_type==='cv');
  const checkedIx=Math.max(0,cvRows.findIndex(x=>x.asset_id===selCv?.asset_id));
  const cvHtml=cvRows.length?cvRows.map((x,i)=>{const isSel=selCv?.asset_id===x.asset_id;const wanted=isSel?selCv.version_id:x.current_version_id;return `<div class="cv ${isSel?'is-selected':''}"><label class="check"><input type="radio" name="cv-choice" value="${i}" ${i===checkedIx?'checked':''}><span><b>${esc(x.title||x.variant_label||'Existing CV')}</b><small>${esc(x.cv_track||'Unspecified track')} · Match signal ${esc(x.score??0)} · ${esc(x.rationale||'Candidate review required')}</small></span></label>${isSel?'<span class="badge good">Selected</span>':''}<div class="field cv-version"><label for="cvv-${i}">Exact file version</label><select id="cvv-${i}" data-cv-version="${esc(x.asset_id)}">${(cvVersions[x.asset_id]||[]).map(v=>{const vid=v.version_id||v.id;return `<option value="${esc(vid)}" ${vid===wanted?'selected':''}>Version ${esc(v.version_number||'')} · ${esc(v.original_filename||'File')} · ${esc(date(v.created_at))}</option>`}).join('')}</select></div></div>`}).join(''):emptyState({title:'No active CV found',text:'Add an existing CV in Profile before selecting application materials.',action:'<a class="btn" href="/profile">Open Profile</a>'});
  const extras=profileAssets.filter(x=>x.status==='active'&&['cover_letter','portfolio','certificate','transcript','writing_sample','supporting'].includes(x.category));
  const attached=selectedMaterials().filter(x=>x.material_type!=='cv');
  const letter=payload.cover_letter_draft?.text||'';
  return `${intro('Application Materials','Choose an exact version from your Profile library. Vardinal never generates or edits a CV.')}
<section class="panel"><div class="panel-head"><h3>Existing CV variants</h3><span class="badge good">Linked to Profile</span></div><div class="panel-body pad stack"><div class="cv-list">${cvHtml}</div><div><button class="btn primary" type="button" id="selectCv" ${cvRows.length?'':'disabled'}>Use this CV version</button></div></div></section>
<section class="panel"><div class="panel-head"><h3>Supporting materials</h3><span class="quiet small">${attached.length} attached</span></div><div class="panel-body pad stack">
${attached.length?`<div class="rows">${attached.map(x=>`<div class="row"><div class="row-main"><h4>${esc(x.label||x.title||human(x.material_type))}</h4><p>${esc(human(x.material_type))} · <span class="mono">${esc(x.version_id)}</span></p></div><span class="badge good">Attached</span></div>`).join('')}</div>`:'<p class="quiet small">No supporting materials attached yet.</p>'}
<div class="attach"><div class="field"><label for="extraAsset">Profile evidence asset</label><select id="extraAsset"><option value="">Choose an existing asset</option>${extras.map(x=>`<option value="${esc(x.id||x.asset_id)}">${esc(x.title||x.original_filename||x.category)} · ${esc(human(x.category))}</option>`).join('')}</select></div><button class="btn" type="button" id="attachExtra" ${extras.length?'':'disabled'}>Attach current version</button></div></div></section>
<div class="section-head"><div><h2>Cover letter</h2><p>Drafted from your evidence. You review every claim before it is saved.</p></div></div>
<div class="letter-grid"><div class="letter-controls panel"><div class="panel-body pad stack">
<div class="context-chip">${icon('layers','sm')}<span><b>The draft will use</b>${selCv?`<br>${esc(selCv.label||'Selected CV')} · <span class="mono">${esc(selCv.version_id)}</span>`:'<br>No CV selected yet'}<br>Your published Professional Record</span></div>
<div class="field"><label for="letterTone">Tone</label><select id="letterTone"><option value="professional">Professional</option><option value="confident">Confident</option><option value="warm">Warm</option><option value="concise">Concise</option></select></div>
<div class="field"><label for="letterContext">Additional context <span class="opt">(optional)</span></label><input id="letterContext" placeholder="Facts you want considered"></div>
<div class="field"><label for="letterInstructions">Instructions <span class="opt">(optional)</span></label><input id="letterInstructions" placeholder="Emphasis, length or role-specific focus"></div>
<button class="btn" type="button" id="generateLetter">Generate draft</button></div></div>
<div class="letter-sheet"><label class="sr-only" for="letterText">Cover letter draft</label><textarea class="paper-input" id="letterText" placeholder="Your cover letter draft will appear here. You can also write or edit it yourself.">${esc(letter)}</textarea>
<div class="paper-meta"><span id="letterCount">${words(letter)} words</span><span>Saving creates a new revision and clears any earlier approval.</span></div>
<div class="sheet-actions"><button class="btn primary" type="button" id="saveLetter" ${letter.trim().length>=100?'':'disabled'}>Save reviewed letter</button><span class="hint" id="letterHint">${letter.trim().length>=100?'':'At least 100 characters are needed to save.'}</span></div></div></div>
<div class="notice">${icon('lock')}<span><b>CV protection is on.</b> This tool writes cover-letter text only. It cannot replace or modify any CV file.</span></div>`;
}

function wsScreening(){
  const rows=workItems.filter(x=>x.kind==='screening_question');
  return `${intro('Screening Questions','Add the employer’s actual questions. Answers use only evidence you supply and ask for missing facts instead of inventing them.')}
<section class="panel"><div class="panel-head"><h3>Add an employer question</h3></div><div class="panel-body pad stack">
<div class="field"><label for="screenQuestion">Question</label><textarea id="screenQuestion" placeholder="Paste the exact employer question"></textarea></div>
<div class="form-grid"><div class="field"><label for="screenLimit">Word limit <span class="opt">(optional)</span></label><input id="screenLimit" type="number" min="1" max="5000" inputmode="numeric"></div><div class="field"><label for="screenFormat">Format requirement <span class="opt">(optional)</span></label><input id="screenFormat" placeholder="e.g. STAR, short paragraph"></div></div>
<div class="field"><label for="screenContext">Your factual context or example</label><textarea id="screenContext" placeholder="Describe your actual role, actions, evidence and outcomes. Do not add unsupported claims."></textarea><span class="hint">A missing fact stays missing until you supply it.</span></div>
<div><button class="btn primary" type="button" id="addQuestion">Add question</button></div></div></section>
<div class="section-head"><div><h2>Questions and answers</h2><p>${rows.length} recorded</p></div></div>
${rows.length?`<div class="qa-list">${rows.map((x,i)=>{const limit=x.word_limit??x.context?.word_limit;const fmt=x.format_requirement??x.context?.format_requirement;const ev=x.context?.candidate_context;const n=words(x.answer);return `<article class="qa" data-qa="${esc(x.id)}">
<div class="qa-q"><div class="spread"><span class="qa-tag">Employer question</span>${statusBadge(x.answer_status||x.status)}</div><blockquote>${esc(x.input_text||x.title||`Question ${i+1}`)}</blockquote>${limit||fmt?`<div class="cluster">${limit?`<span class="badge neutral plain">Limit: ${esc(limit)} words</span>`:''}${fmt?`<span class="badge neutral plain">Format: ${esc(fmt)}</span>`:''}</div>`:''}</div>
${ev?`<div class="qa-ev"><span class="qa-tag">Your evidence</span><p>${esc(ev)}</p></div>`:''}
<div class="qa-a"><span class="qa-tag">Candidate answer</span><label class="sr-only" for="ans-${esc(x.id)}">Answer</label><textarea class="paper-input short" id="ans-${esc(x.id)}" data-answer="${esc(x.id)}" data-limit="${esc(limit||'')}" placeholder="Draft from evidence, or write it yourself.">${esc(x.answer||'')}</textarea><div class="paper-meta"><span data-wc="${esc(x.id)}">${n} words${limit?` of ${esc(limit)}`:''}</span><span>Saved answers are marked as candidate-reviewed.</span></div></div>
${(x.missing_information||[]).length?`<div class="notice warn">${icon('alert')}<span><b>Missing information:</b> ${esc(x.missing_information.join(' · '))}</span></div>`:''}
<div class="cluster"><button class="btn" type="button" data-generate="${esc(x.id)}">Draft from evidence</button><button class="btn primary" type="button" data-save-answer="${esc(x.id)}">Save answer</button></div></article>`}).join('')}</div>`:emptyState({title:'No screening questions recorded',text:'Add the employer’s actual questions to begin. Vardinal won’t guess what they ask.'})}`;
}

function fieldRow(f,i){
  const isFilled=filled.has(i);
  return `<div class="fld ${isFilled?'is-filled':''}" data-fld="${i}"><label class="check"><input type="checkbox" data-fill-select="${i}" ${isFilled?'disabled':''}><span><b>${esc(f.label||f.name||f.selector_key||`Field ${i+1}`)}</b><small>${esc(f.type||'text')} · ${f.required?'Required':'Optional'}${f.selector_key?` · <span class="mono">${esc(f.selector_key)}</span>`:''}</small></span></label><div class="fld-side"><input class="control" data-fill-value="${i}" placeholder="Value to fill" aria-label="Value for ${esc(f.label||f.name||`field ${i+1}`)}" ${isFilled?'disabled':''}><span class="badge ${isFilled?'good':'neutral'} plain" data-fld-state>${isFilled?'Filled · not submitted':'Not selected'}</span></div></div>`;
}
function renderFields(inspection){
  const fields=inspection.fields||[];
  return `<div class="notice success">${icon('check')}<span><b>Inspection complete.</b> ${fields.length} field${fields.length===1?'':'s'} detected. Select the ones you want filled and give each a value.</span></div>
<div class="fld-list">${fields.map(fieldRow).join('')}</div>
<div class="fill-bar"><button class="btn primary" type="button" id="fillSelected" disabled>Fill selected fields</button><span class="hint" id="fillHint">Select at least one field and provide its value.</span></div>
<p class="quiet small">${icon('lock','sm')} Filling never submits the form. Review the employer’s page and press its submit button yourself.</p>`;
}
function wsForm(){
  return `${intro('Application Form','Inspection and filling are separate. Vardinal can read a form and fill the fields you choose. It will never press the employer’s final Submit.')}
<section class="panel"><div class="panel-head"><h3>Inspect an employer form</h3><span class="badge warn">Capability gated</span></div><div class="panel-body pad stack">
<div class="field"><label for="formUrl">Verified employer form URL</label><input id="formUrl" type="url" placeholder="https://employer.example/apply" value="${esc(current().application_destination?.selected?.url||formInspection?.url||'')}"><span class="hint">Inspecting reads the form. It does not submit anything.</span></div>
<div><button class="btn primary" type="button" id="inspectForm">Inspect form structure</button></div>
<div id="formFields">${formInspection?renderFields(formInspection):emptyState({title:'No form inspected yet',text:'Enter the verified employer form URL to see its fields here.'})}</div></div></section>`;
}

function wsCorrespondence(){
  return `${intro('Correspondence','Messages are shared career records. This view shows only those linked to this application.')}
<section class="panel"><div class="panel-head"><h3>Application correspondence</h3><div class="cluster"><a class="btn sm" href="/correspondence?compose=1&application_id=${encodeURIComponent(appId)}">${icon('plus','sm')} Compose</a><a class="btn sm quiet" href="/correspondence">All correspondence ${icon('up_right','sm')}</a></div></div><div class="panel-body" id="corrBody"><div class="loading" style="padding:40px"><span>Loading application messages…</span></div></div></section>`;
}

function wsReview(){
  const a=app();const stage=a.studio_stage||'review';const approved=!!state.integrity?.approval_current;
  const warnings=state.integrity?.warnings||state.warnings||[];
  const stages=[['evidence','Evidence'],['draft','Draft'],['approval','Approval']];
  const ix=stages.findIndex(s=>s[0]===stage);
  return `${intro('Review & Approval','Approval applies to one exact revision. It is not permission to submit anywhere.')}
<div class="approval-grid"><article class="paper folded approval-record"><div class="paper-pad stack">
<div><span class="rec-tag">Approval record</span><h3>${esc(a.title||current().title||'Application')}</h3><p class="muted small">${esc(a.employer||current().employer||'')}</p></div>
<dl class="rec"><dt>Revision</dt><dd>${esc(state.revision?.number||1)} <span class="mono">${esc(state.revision?.id||'')}</span></dd><dt>Fingerprint (SHA-256)</dt><dd class="mono hash">${esc(state.revision?.sha256||'Not available')}</dd><dt>Review stage</dt><dd>${esc(cap(stage))}</dd><dt>Approval</dt><dd>${esc(cap(state.integrity?.approval_status||'pending'))}${approved?' · current':''}</dd></dl>
<div class="means"><div><h4>Approval means</h4><ul><li>You reviewed this exact revision.</li><li>It is bound to the fingerprint above.</li><li>Any later change invalidates it.</li></ul></div><div><h4>Approval does not mean</h4><ul class="not"><li>The application was submitted.</li><li>Vardinal will submit for you.</li><li>An employer has received it.</li></ul></div></div></div></article>
<div class="stack approval-actions">
${warnings.length?`<div class="notice warn">${icon('alert')}<span><b>Unresolved warnings</b><br>${warnings.map(w=>esc(typeof w==='string'?w:w.message||w.title||JSON.stringify(w))).join('<br>')}</span></div>`:''}
<section class="panel"><div class="panel-head"><h3>Review stage</h3></div><div class="panel-body pad stack">
<ol class="stepper" aria-label="Review stages">${stages.map(([k,l],i)=>`<li class="${i<ix?'done':''} ${i===ix?'now':''}"><span>${i<ix?icon('check','sm'):i+1}</span>${l}</li>`).join('')}</ol>
<div class="field"><label for="stageTarget">Move to stage</label><select id="stageTarget">${stages.map(([k,l])=>`<option value="${k}" ${k===stage?'selected':''}>${l}</option>`).join('')}</select></div>
<label class="check"><input id="ackGap" type="checkbox"><span><b>Acknowledge evidence gap</b><small>Only if you intentionally continue without attached evidence. This does not make missing evidence verified.</small></span></label>
<div><button class="btn" type="button" id="advanceStage">Update review stage</button></div></div></section>
<section class="panel"><div class="panel-head"><h3>Approve this revision</h3>${approved?'<span class="badge good">Approved</span>':''}</div><div class="panel-body pad stack">
${approved?`<div class="notice success">${icon('check')}<span>This exact revision is approved. It has <b>not</b> been submitted.</span></div>`:`<div class="notice warn">${icon('alert')}<span>If any material changes, this approval becomes invalid. Final external submission remains disabled.</span></div>`}
<div class="field"><label for="approvalPhrase">Type <span class="mono">APPROVE THIS APPLICATION</span> to confirm</label><input id="approvalPhrase" autocomplete="off" spellcheck="false" placeholder="Confirmation phrase" ${approved?'disabled':''}><span class="hint" id="approveHint">${stage==='approval'?'':'Move the review stage to Approval first.'}</span></div>
<div><button class="btn primary" type="button" id="approve" disabled>Approve current revision</button></div></div></section></div></div>`;
}

function wsSubmission(){
  const sub=state.submission||{};const attempts=sub.attempts||[];
  const statuses=[app().submission_status,...attempts.map(x=>x.status)].map(x=>String(x||'').toLowerCase());
  const has=re=>statuses.some(s=>re.test(s));
  const ladder=[
    ['Candidate reported','You told Vardinal you submitted outside it.',attempts.length>0],
    ['Accepted by the channel','The portal or mail provider accepted it.',has(/accepted/)],
    ['Verified','Evidence of submission has been checked.',has(/verified/)],
    ['Employer acknowledged','The employer confirmed receipt.',has(/acknowledg/)]];
  return `${intro('Submission & Tracking','Record what happened outside Vardinal. Each state is shown only when there is something to support it.')}
<div class="notice warn">${icon('lock')}<span>Final delegated submission is disabled. Vardinal won’t press an employer’s Submit button or claim receipt without evidence.</span></div>
<section class="panel"><div class="panel-head"><h3>Submission evidence</h3></div><div class="panel-body pad"><ol class="timeline ladder">${ladder.map(([t,d,ok])=>`<li class="${ok?'done':'muted-step'}"><b>${t}</b><span>${ok?d:'No evidence recorded'}</span></li>`).join('')}</ol></div></section>
<section class="panel"><div class="panel-head"><h3>Record a submission you completed</h3></div><div class="panel-body pad stack">
<div class="form-grid"><div class="field"><label for="reportMethod">Method</label><select id="reportMethod"><option value="manual">Manual</option><option value="email">Email</option><option value="browser">Browser / employer portal</option><option value="external_platform">External platform</option></select></div><div class="field"><label for="externalRef">External reference <span class="opt">(optional)</span></label><input id="externalRef" placeholder="Confirmation number or URL"></div></div>
<div class="field"><label for="submissionNote">Evidence note</label><textarea id="submissionNote" placeholder="Describe what you completed and any confirmation you received."></textarea></div>
<div><button class="btn primary" type="button" id="reportSubmission">Record candidate-reported submission</button></div></div></section>
<section class="panel"><div class="panel-head"><h3>Audit trail</h3><span class="quiet small">Revisions, approvals, submissions and messages</span></div><div class="panel-body pad" id="auditBody"><div class="loading" style="padding:28px"><span>Reading recorded history…</span></div></div></section>
<div class="section-head"><div><h2>Submission history</h2><p>Recorded attempts and their evidence.</p></div></div>
${attempts.length?`<ol class="timeline history">${attempts.map(x=>`<li class="done"><b>${esc(human(x.method||'Submission'))} <span class="inline">${statusBadge(x.status)}</span></b><span>${esc(date(x.reported_at||x.created_at))} · ${esc(x.external_reference||'No external reference')}</span>${x.note?`<span class="note">${esc(x.note)}</span>`:''}</li>`).join('')}</ol>`:emptyState({title:'No submission attempts recorded',text:'When you submit through the employer’s channel, record it here.'})}`;
}

function renderWorkspace(){
  const bodies={overview:wsOverview,application_materials:wsMaterials,screening_questions:wsScreening,application_form:wsForm,correspondence:wsCorrespondence,review_approval:wsReview,submission_tracking:wsSubmission};
  return `<div class="studio-layout">${renderNav()}<section class="workspace" aria-live="polite">${(bodies[selectedSpace]||wsOverview)()}</section></div>`;
}

/* ---------- Behaviour --------------------------------------------------------------- */
function bind(){
  document.querySelectorAll('[data-space]').forEach(b=>b.onclick=()=>{selectedSpace=b.dataset.space;draw(true)});
  document.querySelectorAll('[data-action="plan"]').forEach(b=>b.onclick=()=>configurePlan());
  document.querySelectorAll('[data-req-status]').forEach(sel=>sel.onchange=async()=>{
    sel.disabled=true;
    try{await post(`/api/applications/${appId}/requirements/progress`,{requirement_id:sel.dataset.reqStatus,status:sel.value,note:''});await refresh();draw();notify('Requirement updated.')}catch(e){notifyError(e);sel.disabled=false}
  });
  document.querySelector('#saveExecution')?.addEventListener('click',async e=>{
    const preference=document.querySelector('input[name=executionPreference]:checked')?.value||'manual';
    try{await busy(e.currentTarget,'Saving…',()=>put(`/api/applications/${appId}/execution-preference`,{preference,notes:'Candidate preference; this does not grant external-action authority.'}));await refresh();draw();notify('Working mode saved.')}catch(err){notifyError(err)}
  });
  document.querySelector('#selectCv')?.addEventListener('click',async e=>{
    const ix=Number(document.querySelector('input[name="cv-choice"]:checked')?.value||0);const cv=cvRows[ix];if(!cv)return;
    try{
      await busy(e.currentTarget,'Selecting…',async()=>{
        const version=document.querySelector(`#cvv-${ix}`)?.value||cv.current_version_id;
        if(!version)throw new Error('This CV has no available version. Open Profile to review its versions.');
        const items=selectedMaterials().filter(x=>x.material_type!=='cv');
        items.push({material_type:'cv',asset_id:cv.asset_id,version_id:version,label:cv.title||cv.variant_label||'Selected CV'});
        await put(`/api/applications/${appId}/materials`,items);
      });
      await refresh();draw();notify('CV version selected. The original file was not changed.');
    }catch(err){notifyError(err)}
  });
  document.querySelector('#attachExtra')?.addEventListener('click',async e=>{
    const id=document.querySelector('#extraAsset').value;if(!id){notify('Choose an existing Profile evidence asset.','error');return}
    const asset=profileAssets.find(x=>(x.id||x.asset_id)===id);
    if(!asset?.current_version_id){notify('This asset has no current version. Review it in Profile.','error');return}
    const map={cover_letter:'cover_letter',portfolio:'portfolio',certificate:'certificate',transcript:'transcript',writing_sample:'writing_sample',supporting:'other'};
    const items=selectedMaterials().filter(x=>x.asset_id!==id);
    items.push({material_type:map[asset.category]||'other',asset_id:id,version_id:asset.current_version_id,label:asset.title||asset.original_filename||asset.category});
    try{await busy(e.currentTarget,'Attaching…',()=>put(`/api/applications/${appId}/materials`,items));await refresh();draw();notify('Evidence attached to this application.')}catch(err){notifyError(err)}
  });
  const letter=document.querySelector('#letterText');
  if(letter){
    const paint=()=>{const t=letter.value;document.querySelector('#letterCount').textContent=`${words(t)} words`;const ok=t.trim().length>=100;document.querySelector('#saveLetter').disabled=!ok;document.querySelector('#letterHint').textContent=ok?'':'At least 100 characters are needed to save.'};
    letter.addEventListener('input',paint);
  }
  document.querySelector('#generateLetter')?.addEventListener('click',async e=>{
    try{
      const d=await busy(e.currentTarget,'Drafting…',()=>{const cv=selectedMaterials().find(x=>x.material_type==='cv');return post(`/api/applications/${appId}/cover-letter/draft`,{tone:document.querySelector('#letterTone').value,candidate_context:document.querySelector('#letterContext').value,instructions:document.querySelector('#letterInstructions').value,selected_cv_asset_id:cv?.asset_id||null,selected_cv_version_id:cv?.version_id||null})});
      if(d.status!=='draft'){notify((d.missing_information||[]).join(' ')||human(d.status),'error');return}
      await refresh();draw();notify('Draft generated. Review every claim before saving.');
    }catch(err){notifyError(err)}
  });
  document.querySelector('#saveLetter')?.addEventListener('click',async e=>{
    const text=document.querySelector('#letterText').value;
    if(text.trim().length<100){notify('A cover letter needs at least 100 characters.','error');return}
    try{await busy(e.currentTarget,'Saving…',()=>put(`/api/applications/${appId}/cover-letter/draft`,{text,candidate_reviewed:true}));await refresh();draw();notify('Saved as a candidate-reviewed revision.')}catch(err){notifyError(err)}
  });
  document.querySelector('#addQuestion')?.addEventListener('click',async e=>{
    const question=document.querySelector('#screenQuestion').value.trim();
    if(question.length<5){notify('Paste the employer’s actual question.','error');document.querySelector('#screenQuestion').focus();return}
    try{await busy(e.currentTarget,'Adding…',()=>post(`/api/applications/${appId}/screening-questions`,{question,word_limit:Number(document.querySelector('#screenLimit').value)||null,format_requirement:document.querySelector('#screenFormat').value,candidate_context:document.querySelector('#screenContext').value,evidence:[]}));await refresh();draw();notify('Question added. Studio configuration updated.')}catch(err){notifyError(err)}
  });
  document.querySelectorAll('[data-answer]').forEach(t=>t.addEventListener('input',()=>{const limit=Number(t.dataset.limit)||0;const n=words(t.value);const out=document.querySelector(`[data-wc="${t.dataset.answer}"]`);if(out){out.textContent=`${n} words${limit?` of ${limit}`:''}`;out.style.color=limit&&n>limit?'#9A3B45':''}}));
  document.querySelectorAll('[data-generate]').forEach(b=>b.onclick=async()=>{
    try{const d=await busy(b,'Drafting…',()=>post(`/api/applications/${appId}/screening-answers/${b.dataset.generate}/generate`,{}));await refresh();draw();notify(d.status==='needs_candidate_input'?'Add factual evidence before drafting.':'Draft prepared. Review it for accuracy.')}catch(e){notifyError(e)}
  });
  document.querySelectorAll('[data-save-answer]').forEach(b=>b.onclick=async()=>{
    const answer=document.querySelector(`[data-answer="${b.dataset.saveAnswer}"]`).value;
    if(!answer.trim()){notify('Write or draft an answer before saving.','error');return}
    try{await busy(b,'Saving…',()=>put(`/api/applications/${appId}/screening-answers/${b.dataset.saveAnswer}`,{answer,candidate_reviewed:true}));await refresh();draw();notify('Answer saved as candidate-reviewed.')}catch(e){notifyError(e)}
  });
  document.querySelector('#inspectForm')?.addEventListener('click',async e=>{
    const url=document.querySelector('#formUrl').value.trim();if(!url){notify('Enter the verified employer form URL.','error');return}
    try{const d=await busy(e.currentTarget,'Inspecting…',()=>post('/api/browser/inspect',{application_id:appId,url}));formInspection=d.inspection||d;filled=new Set();await refresh();draw();notify('Inspection complete. Nothing was submitted.')}catch(err){notifyError(err)}
  });
  const fillBar=()=>{const fields=formInspection?.fields||[];const picked=fields.map((f,i)=>i).filter(i=>document.querySelector(`[data-fill-select="${i}"]`)?.checked);const ready=picked.filter(i=>String(document.querySelector(`[data-fill-value="${i}"]`)?.value||'').trim());const btn=document.querySelector('#fillSelected');if(!btn)return;btn.disabled=!ready.length;document.querySelector('#fillHint').textContent=ready.length?`${ready.length} field${ready.length===1?'':'s'} ready to fill.`:'Select at least one field and provide its value.';picked.forEach(i=>{const s=document.querySelector(`[data-fld="${i}"] [data-fld-state]`);if(s&&!filled.has(i)){s.textContent='Selected';s.className='badge warn plain'}});fields.forEach((f,i)=>{if(!picked.includes(i)&&!filled.has(i)){const s=document.querySelector(`[data-fld="${i}"] [data-fld-state]`);if(s){s.textContent='Not selected';s.className='badge neutral plain'}}})};
  document.querySelectorAll('[data-fill-select],[data-fill-value]').forEach(el=>el.addEventListener('input',fillBar));
  document.querySelector('#fillSelected')?.addEventListener('click',async e=>{
    const fields=formInspection?.fields||[];
    const idx=fields.map((f,i)=>i).filter(i=>document.querySelector(`[data-fill-select="${i}"]`)?.checked&&String(document.querySelector(`[data-fill-value="${i}"]`).value||'').trim());
    if(!idx.length){notify('Select at least one field and provide its value.','error');return}
    const selected=idx.map(i=>({...fields[i],value:document.querySelector(`[data-fill-value="${i}"]`).value}));
    try{
      await busy(e.currentTarget,'Filling…',()=>post('/api/browser/fill',{workflow_id:formInspection.workflow_id||formInspection.workflow?.id,url:document.querySelector('#formUrl').value.trim(),fields:selected}));
      idx.forEach(i=>{filled.add(i);const row=document.querySelector(`[data-fld="${i}"]`);row?.classList.add('is-filled');row?.querySelectorAll('input').forEach(x=>x.disabled=true);const s=row?.querySelector('[data-fld-state]');if(s){s.textContent='Filled · not submitted';s.className='badge good plain'}});
      fillBar();notify('Fields filled. Review the employer page; nothing was submitted.');
    }catch(err){notifyError(err)}
  });
  document.querySelector('#advanceStage')?.addEventListener('click',async e=>{
    try{await busy(e.currentTarget,'Updating…',()=>post(`/api/applications/${appId}/studio/transition`,{target_stage:document.querySelector('#stageTarget').value,acknowledge_warnings:document.querySelector('#ackGap').checked,note:'Candidate advanced review stage from Application Studio.'}));await refresh();draw();notify('Review stage updated.')}catch(err){notifyError(err)}
  });
  const phrase=document.querySelector('#approvalPhrase'),approveBtn=document.querySelector('#approve');
  if(phrase&&approveBtn){
    const ready=()=>{const ok=phrase.value.trim()==='APPROVE THIS APPLICATION'&&(app().studio_stage||'review')==='approval'&&!state.integrity?.approval_current;approveBtn.disabled=!ok};
    phrase.addEventListener('input',ready);ready();
    approveBtn.addEventListener('click',async()=>{
      if(phrase.value.trim()!=='APPROVE THIS APPLICATION'){notify('Enter the exact approval phrase.','error');return}
      if((app().studio_stage||'review')!=='approval'){notify('Move the application to the Approval stage first.','error');return}
      try{await busy(approveBtn,'Approving…',()=>post(`/api/applications/${appId}/approve`,{confirmation:'APPROVE THIS APPLICATION'}));await refresh();draw();notify('This exact revision is approved. It has not been submitted.')}catch(err){notifyError(err)}
    });
  }
  document.querySelector('#reportSubmission')?.addEventListener('click',async e=>{
    try{await busy(e.currentTarget,'Recording…',()=>post(`/api/applications/${appId}/submission-reports`,{method:document.querySelector('#reportMethod').value,external_reference:document.querySelector('#externalRef').value,note:document.querySelector('#submissionNote').value,evidence:{}}));await refresh();draw();notify('Recorded as candidate-reported. Employer receipt is not confirmed.')}catch(err){notifyError(err)}
  });
}
function draw(jump=false){
  const y=window.scrollY;
  host.innerHTML=`${pageHeader()}${stateLedger()}${renderWorkspace()}`;
  bind();
  if(selectedSpace==='correspondence')loadCorrespondence();
  if(selectedSpace==='submission_tracking')loadAudit();
  const layout=document.querySelector('.studio-layout');
  const top=layout?Math.max(0,layout.getBoundingClientRect().top+window.scrollY-72):0;
  window.scrollTo({top:jump&&y>top?top:y,behavior:'instant'});
  const nav=document.querySelector('.space-nav'),on=nav?.querySelector('.space.active');
  if(nav&&on&&nav.scrollWidth>nav.clientWidth)nav.scrollLeft=Math.max(0,on.offsetLeft-16);
}
/* Audit trail: prefers a unified endpoint; until it exists, composes the same story
   from revisions, submission history, correspondence and the current approval record. */
const AUDIT_TAG={revision:'Revision',approval:'Approval',submission:'Submission',message:'Correspondence',event:'Event'};
async function loadAudit(){
  const box=document.querySelector('#auditBody');if(!box)return;
  const id=encodeURIComponent(appId);
  try{
    let events=null,unified=false;
    const u=await get(`/api/applications/${id}/audit-trail`).catch(()=>null);
    const ue=u?.events||u?.records||u?.trail;
    if(Array.isArray(ue)){unified=true;events=ue.map(e=>({at:e.occurred_at||e.created_at||e.at,tag:String(e.category||e.kind||'event').toLowerCase(),title:e.title||e.summary||e.action||e.type||'Event',detail:e.detail||e.description||e.actor||''}))}
    else{
      const [rv,sh,co]=await Promise.all([get(`/api/candidate/applications/${id}/revisions`).catch(()=>null),get(`/api/applications/${id}/submission-history`).catch(()=>null),get(`/api/correspondence?application_id=${id}&limit=50`).catch(()=>null)]);
      events=[];
      (rv?.revisions||rv?.records||[]).forEach(r=>events.push({at:r.created_at,tag:'revision',title:`Revision ${r.number??r.revision_number??''} saved`.trim(),detail:r.change_note||r.reason||(r.sha256?`Fingerprint ${String(r.sha256).slice(0,12)}…`:'')}));
      (sh?.events||sh?.history||sh?.records||sh?.attempts||[]).forEach(r=>events.push({at:r.occurred_at||r.reported_at||r.created_at,tag:'submission',title:human(r.event_type||r.status||r.method||'Submission recorded'),detail:r.note||r.external_reference||''}));
      (co?.records||[]).forEach(r=>events.push({at:r.updated_at||r.created_at,tag:'message',title:r.transport_status==='sent'?`Sent: ${r.subject||'(No subject)'}`:`Drafted: ${r.subject||'(No subject)'}`,detail:r.to||''}));
      if(state.integrity?.approval_current)events.push({at:state.integrity.approved_at||state.revision?.approved_at||null,tag:'approval',title:`Revision ${state.revision?.number||''} approved`.trim(),detail:'Approval is bound to this exact revision. It is not a submission.'});
    }
    events=events.filter(e=>e.title).sort((a,b)=>(new Date(b.at||0))-(new Date(a.at||0)));
    box.innerHTML=events.length?`<ol class="timeline audit">${events.slice(0,40).map((e,i)=>`<li class="${i===0?'done':''}"><b>${esc(e.title)} <span class="inline"><span class="badge neutral plain">${esc(AUDIT_TAG[e.tag]||cap(e.tag))}</span></span></b><span>${e.at?esc(date(e.at)):'Time not recorded'}${e.detail?` · ${esc(e.detail)}`:''}</span></li>`).join('')}</ol><p class="hint" style="margin-top:14px">${unified?'Showing the full application audit trail.':'Built from recorded revisions, submissions, approvals and messages.'}</p>`:`<p class="quiet small">Nothing has been recorded for this application yet. Revisions, approvals, submissions and messages will appear here as they happen.</p>`;
  }catch(e){fail(box,e,loadAudit)}
}
async function loadCorrespondence(){
  const box=document.querySelector('#corrBody');
  try{
    const d=await get(`/api/correspondence?application_id=${encodeURIComponent(appId)}&limit=50`);const rows=d.records||[];
    box.innerHTML=rows.length?`<div class="rows">${rows.map(x=>`<a class="row" href="/correspondence?open=${encodeURIComponent(x.id)}"><div class="row-main"><h4>${esc(x.subject||'(No subject)')}</h4><p>${esc(x.to||'No recipient')} · ${esc(date(x.created_at))}</p></div><div class="row-aside">${statusBadge(x.status)}</div></a>`).join('')}</div>`:emptyState({title:'No messages linked yet',text:'Compose a message and link it to this application to keep its history here.',action:`<a class="btn" href="/correspondence?compose=1&application_id=${encodeURIComponent(appId)}">Compose a message</a>`});
  }catch(e){fail(box,e,loadCorrespondence)}
}
function configurePlan(){
  const o=current().opportunity||{};
  const modal=openModal({title:'Configure application plan',size:'wide',description:'Use employer instructions and destinations you can substantiate. Vardinal does not invent application destinations.',
    body:`<div class="field"><label for="instructions">Employer instructions or application text</label><textarea id="instructions" placeholder="Paste the relevant employer application instructions…" data-autofocus></textarea></div>
<div class="form-grid"><div class="field"><label for="destUrl">Application destination URL</label><input id="destUrl" type="url" value="${esc(o.application_url||o.employer_careers_url||'')}" placeholder="https://…"></div><div class="field"><label for="destEmail">Recipient email <span class="opt">(only if explicit)</span></label><input id="destEmail" type="email" placeholder="careers@example.com"></div></div>
<div class="form-grid"><div class="field"><label for="destKind">Destination type</label><select id="destKind"><option value="unknown">Unknown / not confirmed</option><option value="employer_portal">Employer portal</option><option value="ats_portal">ATS portal</option><option value="external_platform">External platform</option><option value="direct_email">Direct email</option></select></div><div class="field"><label for="destEvidence">Where you found it</label><input id="destEvidence" placeholder="e.g. The job posting’s Apply button"></div></div>`,
    foot:`<button class="btn quiet" type="button" data-close>Cancel</button><button class="btn primary" type="button" id="buildPlan">Generate application plan</button>`});
  modal?.querySelector('#buildPlan').addEventListener('click',async e=>{
    const url=modal.querySelector('#destUrl').value.trim(),email=modal.querySelector('#destEmail').value.trim(),kind=modal.querySelector('#destKind').value;
    const destinations=[];if(url||email)destinations.push({url:url||null,recipient_email:email||null,kind,source:'candidate_supplied',evidence:modal.querySelector('#destEvidence').value,is_selected:true,is_alternative:false,is_required:false});
    try{
      await busy(e.currentTarget,'Generating…',async()=>{
        await post(`/api/applications/${appId}/plan`,{opportunity:{title:app().title,employer:app().employer,original_listing_url:o.original_listing_url||o.url||'',employer_careers_url:o.employer_careers_url||''},instructions:modal.querySelector('#instructions').value,destinations,selected_destination_url:url||null,form_inspected:false,screening_questions_discovered:workItems.some(x=>x.kind==='screening_question'),candidate_context:{}});
        await post(`/api/applications/${appId}/studio/reconfigure`,{}).catch(()=>{});
      });
      closeModal();await refresh();selectedSpace='overview';draw();notify('Plan updated. Check the destination confidence and requirements.');
    }catch(err){notifyError(err)}
  });
}
async function start(){
  if(!appId){host.innerHTML=`<div class="page-head"><div><h1>Select an application</h1><p class="lede">Open an existing application from your portfolio, or start from Explore.</p></div></div><a class="btn primary" href="/applications">View applications</a>`;return}
  host.innerHTML=`<div class="skeleton" style="max-width:720px;margin-top:24px">${skeletonBlock()}<div class="sk w80"></div><div class="sk w60"></div></div>`;
  try{await refresh();const preferred=plan().studio_configuration?.recommended_entry_workspace;if(preferred&&spaces.some(x=>x[0]===preferred))selectedSpace=preferred;draw()}catch(e){fail(host,e,start)}
}
start();
}
