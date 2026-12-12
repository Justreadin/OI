import {currentUser,get,esc,date,statusBadge,loading,fail,pageHost} from './api.js';
import {icon,emptyState,greeting,longToday,dayParts,relativeDays} from './ui.js';
const host=await pageHost();
const user=await currentUser();
if(user){
const first=(user.displayName||'').trim().split(/\s+/)[0];
const plural=(n,one,many)=>`${n} ${n===1?one:many}`;
function situation(s,apps){
  const active=s.active_applications??0,attn=s.applications_needing_attention??0,commit=s.open_commitments??0;
  if(!active&&!apps.length)return 'Your workspace is ready. Find an opportunity to start your first application.';
  const parts=[`You have ${plural(active,'active application','active applications')}`];
  if(attn)parts.push(`${attn===1?'one needs':attn+' need'} your attention`);
  if(commit)parts.push(`${plural(commit,'commitment is','commitments are')} still open`);
  return parts.join('; ')+'.';
}
async function render(){
  loading(host,'Assembling your briefing from saved Vardinal records…');
  try{
    const [d,dc]=await Promise.all([get('/api/briefings?horizon_days=30'),get('/api/dream-companies').catch(()=>null)]);
    const dream=(dc?.companies||dc?.dream_companies||dc?.records||[]).slice().sort((a,b)=>Number(b.matched_count??b.total_matches??0)-Number(a.matched_count??a.total_matches??0)).slice(0,4);
    const s=d.summary||{},actions=d.recommended_actions||[],deadlines=d.upcoming_deadlines||[],apps=d.applications||[],recent=d.recent_activity||[];
    const studio=id=>`/application-studio?id=${encodeURIComponent(id)}`;
    const [lead,...rest]=actions;
    const leadHtml=lead?`<article class="lead-action ${lead.priority==='high'?'is-high':''}"><div class="cluster">${lead.priority==='high'?'<span class="badge warn">Priority</span>':'<span class="badge neutral plain">Next up</span>'}</div><h3>${esc(lead.title)}</h3><p>${esc(lead.description||'Review this item in your workspace.')}</p>${lead.application_id?`<a class="btn primary" href="${studio(lead.application_id)}">Open in Studio ${icon('right')}</a>`:''}</article>`:'';
    const restHtml=rest.length?`<div class="rows action-list">${rest.map(a=>`<div class="row"><div class="row-main"><div class="cluster" style="gap:10px"><h4>${esc(a.title)}</h4>${a.priority==='high'?'<span class="badge warn">Priority</span>':''}</div><p>${esc(a.description||'Review this item in your workspace.')}</p></div>${a.application_id?`<a class="btn sm" href="${studio(a.application_id)}">Open ${icon('right')}</a>`:''}</div>`).join('')}</div>`:'';
    host.innerHTML=`
<div class="page-head brief-head"><div><div class="eyebrow">${esc(longToday())}</div><h1>${greeting()}${first?`, ${esc(first)}`:''}.</h1><p class="lede keep">${esc(situation(s,apps))}</p></div><div class="page-actions"><a class="btn primary lg" href="/explore">${icon('explore')} Explore opportunities</a></div></div>
<div class="ledger" role="list" aria-label="Workspace summary">
<div class="ledger-cell" role="listitem"><div class="ledger-label">Active applications</div><div class="ledger-value">${s.active_applications??0}</div><div class="ledger-note">Across your current pipeline</div></div>
<div class="ledger-cell ${(s.applications_needing_attention??0)>0?'alert':''}" role="listitem"><div class="ledger-label">Needing attention</div><div class="ledger-value">${s.applications_needing_attention??0}</div><div class="ledger-note">Issues requiring a decision</div></div>
<div class="ledger-cell" role="listitem"><div class="ledger-label">Open commitments</div><div class="ledger-value">${s.open_commitments??0}</div><div class="ledger-note">Recorded follow-ups and tasks</div></div>
<div class="ledger-cell" role="listitem"><div class="ledger-label">Upcoming dates</div><div class="ledger-value">${s.upcoming_deadlines??0}</div><div class="ledger-note">Within the next 30 days</div></div></div>
<div class="brief-grid"><div class="brief-main">
<section aria-labelledby="h-next"><div class="section-head"><div><h2 id="h-next">Recommended next actions</h2><p>Prioritised from your actual application records.</p></div></div>
${actions.length?leadHtml+restHtml:emptyState({title:'Nothing needs you right now',text:'Your recorded applications are up to date. Explore new opportunities or review your portfolio.',action:'<a class="btn" href="/explore">Explore opportunities</a>'})}</section>
<section aria-labelledby="h-port"><div class="section-head"><div><h2 id="h-port">Application portfolio</h2><p>Your most recent application records.</p></div><a class="btn-link" href="/applications">View all ${icon('right','sm')}</a></div>
${apps.length?`<div class="panel"><div class="panel-body">${apps.slice(0,6).map(a=>`<a class="row port-row" href="${studio(a.id)}"><div class="row-main"><h4>${esc(a.title)}</h4><p>${esc(a.employer||'Employer not specified')} · Updated ${esc(date(a.updated_at))}</p></div><div class="row-aside">${statusBadge(a.status)}${icon('right','sm')}</div></a>`).join('')}</div></div>`:emptyState({title:'No applications yet',text:'Applications you create will appear here. Start with an opportunity in Explore.',action:'<a class="btn primary" href="/explore">Find an opportunity</a>'})}</section></div>
<aside class="brief-rail" aria-label="Dates and activity">
<section aria-labelledby="h-soon"><div class="section-head"><div><h2 id="h-soon">Coming up</h2><p>Dates already recorded in Vardinal.</p></div></div>
${deadlines.length?`<ul class="dates">${deadlines.slice(0,8).map(x=>{const p=dayParts(x.due_at);return `<li><div class="date-block"><b>${esc(p.day)}</b><span>${esc(p.mon)}</span></div><div class="date-body"><b>${esc(x.title)}</b><span>${esc(x.employer||x.type||'Commitment')}</span></div><span class="date-rel">${esc(relativeDays(x.due_at))}</span></li>`}).join('')}</ul>`:'<p class="quiet small rail-empty">No upcoming dates have been recorded.</p>'}</section>
${dream.length?`<section aria-labelledby="h-dream"><div class="section-head"><div><h2 id="h-dream">Dream companies</h2><p>Roles found at employers you are watching.</p></div><a class="btn-link" href="/explore?view=dream">Manage ${icon('right','sm')}</a></div><ul class="dates">${dream.map(c=>{const n=Number(c.matched_count??c.total_matches??0);return `<li><a class="dream-mini" href="/explore?view=dream&company=${encodeURIComponent(c.id)}"><span class="monogram" style="width:36px;height:36px;font-size:18px">${esc(String(c.name||'?').slice(0,1).toUpperCase())}</span><span class="date-body"><b>${esc(c.name)}</b><span>${c.status==='paused'||c.paused?'Paused':'Monitoring'}</span></span><span class="date-rel">${n} matched</span></a></li>`}).join('')}</ul></section>`:''}
<section aria-labelledby="h-act"><div class="section-head"><div><h2 id="h-act">Recent activity</h2><p>Changes across your workspace.</p></div></div>
${recent.length?`<ol class="timeline">${recent.slice(0,6).map((x,i)=>`<li class="${i===0?'done':''}"><b>${esc(x.title||x.outcome||'Application update')}</b><span>${esc(date(x.occurred_at))}</span></li>`).join('')}</ol>`:'<p class="quiet small rail-empty">Your recent activity will appear here.</p>'}</section></aside></div>
<p class="foot-note">${icon('info','sm')} Briefing reflects information explicitly stored in Vardinal. It does not infer employer deadlines or monitor external inboxes.</p>`;
  }catch(e){fail(host,e,render)}
}
render();
}
