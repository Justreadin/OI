import {currentUser,get,post,esc,date,statusBadge,fail,notify,notifyError,pageHost} from './api.js';
import {icon,emptyState,skeletonBlock,monogram,setCrumb,factsHtml} from './ui.js';
import {openShareModal} from './shareLinks.js';
const host=await pageHost();
if(await currentUser()){
const id=new URLSearchParams(location.search).get('id');
/* Integrity checks (employer identity, verification, eligibility) and listing history.
   Each block appears only when the backend returns something for it. */
async function loadIntel(id){
  const box=document.querySelector('#intel');if(!box)return;
  const q=encodeURIComponent(id);
  const [emp,ver,eli,his]=await Promise.all(['/api/intelligence/employer/'+q,'/api/intelligence/employer-verification/'+q,'/api/intelligence/eligibility-policy/'+q,'/api/discovery/opportunities/'+q+'/history'].map(u=>get(u).catch(()=>null)));
  const blocks=[];
  if(emp&&Object.keys(emp).length)blocks.push(['Employer identity','Who is offering this role, according to recorded sources.',factsHtml(emp.employer||emp)]);
  if(ver&&Object.keys(ver).length){const st=ver.status||ver.verification_status||ver.verdict;blocks.push(['Employer verification','Trust checks on the employer and the listing.',`${st?`<p style="margin-bottom:10px">${statusBadge(st)}</p>`:''}${factsHtml(ver,{skip:['status','verification_status','verdict']})}`])}
  if(eli&&Object.keys(eli).length)blocks.push(['Eligibility','What the listing says about who can apply.',factsHtml(eli.policy||eli)]);
  const obs=his?.observations||his?.history||his?.events||(Array.isArray(his)?his:[]);
  const checks=blocks.map(([t,d,h])=>h.trim()?`<div class="check-block"><div><h3>${t}</h3><p>${d}</p></div><div>${h}</div></div>`:'').join('');
  box.innerHTML=`${checks?`<section class="prose-block" aria-labelledby="h-int"><h2 id="h-int">Integrity checks</h2><div class="check-grid">${checks}</div></section>`:''}${obs.length?`<section class="prose-block" aria-labelledby="h-hist"><h2 id="h-hist">Listing history</h2><ol class="timeline">${obs.slice(0,10).map((o,i)=>`<li class="${i===0?'done':''}"><b>${esc(o.summary||o.change||o.title||o.event||'Listing observed')}</b><span>${esc(date(o.observed_at||o.seen_at||o.created_at))}${o.status?` · ${esc(String(o.status).replaceAll('_',' '))}`:''}</span></li>`).join('')}</ol></section>`:''}`;
}
async function render(){
  if(!id){host.innerHTML=emptyState({title:'No opportunity selected',text:'Choose an opportunity in Explore to read its full record.',action:'<a class="btn primary" href="/explore">Return to Explore</a>'});return}
  host.innerHTML=`<div class="skeleton" style="max-width:640px;margin-top:20px">${skeletonBlock()}</div>`;
  try{
    const x=await get(`/api/discovery/opportunities/${encodeURIComponent(id)}`);
    const company=x.company||x.employer||'Employer';
    const link=x.source_url||x.url;
    setCrumb(x.title||'Opportunity');
    const desc=x.description||x.summary||'';
    host.innerHTML=`
<a class="btn-link back" href="/explore">${icon('left','sm')} Back to Explore</a>
<div class="opp-detail"><article class="opp-read">
<header class="opp-hero">${monogram(company)}<div><h1>${esc(x.title||'Opportunity')}</h1><p class="opp-sub">${esc(company)} · ${esc(x.location||'Location not specified')}</p>${x.dream_company_id||x.dream_company?`<a class="badge neutral plain dream-flag" href="/explore?view=dream${x.dream_company_id?'&company='+encodeURIComponent(x.dream_company_id):''}">Found through your dream company${typeof x.dream_company==='string'?': '+esc(x.dream_company):''}</a>`:''}</div></header>
<dl class="kv" aria-label="Role overview"><dt>Employer</dt><dd>${esc(company)}</dd><dt>Location</dt><dd>${esc(x.location||'Not specified')}</dd><dt>Employment type</dt><dd>${esc(x.employment_type||x.type||'Not specified')}</dd><dt>Deadline</dt><dd>${esc(date(x.deadline||x.application_deadline))}</dd></dl>
<section class="prose-block" aria-labelledby="h-about"><h2 id="h-about">About the role</h2>${desc?`<div class="prose">${esc(desc)}</div>`:'<p class="quiet">No detailed description is available in the source record.</p>'}</section>
<div id="intel"></div>
${link?`<a class="btn" href="${esc(link)}" target="_blank" rel="noopener noreferrer">View original listing ${icon('up_right')}</a>`:''}
</article>
<aside class="opp-rail" aria-label="Application intelligence"><div class="rail-card">
<h2>Application intelligence</h2>
<div class="notice">${icon('info')}<span>The original employer source is authoritative. Vardinal separates what the listing says from what is inferred, and the destination must be verified before any consequential action.</span></div>
<dl class="kv tight"><dt>Source</dt><dd>${esc(x.source_name||x.source||'Recorded listing')}</dd><dt>Last seen</dt><dd>${esc(date(x.last_seen_at||x.updated_at))}</dd><dt>Eligibility</dt><dd>${esc(x.eligibility||'Needs assessment')}</dd></dl>
<p class="quiet small">Role information is shown as recorded by the opportunity source. Confirm current details with the employer before you apply.</p>
<div class="rail-actions"><button class="btn primary lg" id="apply" type="button">Start application ${icon('right')}</button><button class="btn" id="save" type="button">${icon('bookmark','sm')} Save opportunity</button><button class="btn quiet" id="share" type="button">${icon('send','sm')} Share</button></div></div></aside></div>`;
    loadIntel(id);
    document.querySelector('#share').onclick=()=>openShareModal({...x,id});
    document.querySelector('#save').onclick=async e=>{const b=e.currentTarget;b.disabled=true;try{await post(`/api/opportunities/${encodeURIComponent(id)}/save`,{notes:'',disposition:'saved',track:''});b.innerHTML=`${icon('check','sm')} Saved`;notify('Opportunity saved.')}catch(err){notifyError(err);b.disabled=false}};
    document.querySelector('#apply').onclick=async e=>{const b=e.currentTarget;b.disabled=true;b.firstChild.textContent='Creating application… ';try{const a=await post('/api/applications',{opportunity_id:id,title:x.title||'',employer:company,recipient:'',content:{opportunity:{title:x.title||'',employer:company,description:x.description||'',url:x.url||x.source_url||'',original_listing_url:x.url||x.source_url||'',location:x.location||''}}});location.href=`/application-studio?id=${encodeURIComponent(a.id)}`}catch(err){notifyError(err);b.disabled=false;b.firstChild.textContent='Start application '}};
  }catch(e){fail(host,e,render)}
}
render();
}
