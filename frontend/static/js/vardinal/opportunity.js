import {currentUser,get,post,esc,date,statusBadge,fail,notify,notifyError,pageHost} from './api.js';
import {icon,emptyState,skeletonBlock,monogram,setCrumb,safeHtml,toPlainText,humanize,go} from './ui.js';
import {openShareModal} from './shareLinks.js';
const host=await pageHost();
if(await currentUser()){
const id=new URLSearchParams(location.search).get('id');

/* ---------- Integrity checks ----------------------------------------------------------
   Rendered with care: Vardinal shows what it knows, what it does not, and never turns
   incomplete evidence into certainty. Each block appears only when the backend returns data. */
const STATUS_KEYS=['status','verification_status','verdict','confidence','decision','candidate_decision','eligibility'];
const HIDE=['id','opportunity_id','status_code','created_at','updated_at'];
const toneOf=v=>/verified|eligible$|^high$|confirmed|^yes$/i.test(v)&&!/not|in/i.test(v.replace(/ineligible/i,'x'))?'good':/insufficient|unassessed|unknown|verify|low|no_explicit|pending|not_/i.test(v)?'warn':/conflict|mismatch|reject|fail|ineligible|blocked/i.test(v)?'bad':'neutral';
const badge=(label,v)=>`<span class="badge ${toneOf(String(v))}">${esc(label?label+': ':'')}${esc(humanize(v))}</span>`;
function listFrom(o){
  const out=[];
  for(const [k,v] of Object.entries(o||{})){if(Array.isArray(v)&&v.length)out.push([k,v.map(x=>typeof x==='string'?x:x?.message||x?.label||x?.title||x?.rule||x?.description||x?.signal||x?.name||'').filter(Boolean)])}
  return out;
}
function intelBlock(obj){
  const o=obj||{};
  const badges=STATUS_KEYS.filter(k=>typeof o[k]==='string'&&o[k]).map(k=>badge(k==='status'||k==='verdict'?'':humanize(k),o[k]));
  const rows=Object.entries(o).filter(([k,v])=>!STATUS_KEYS.includes(k)&&!HIDE.includes(k)&&v!==null&&v!==''&&typeof v!=='object').slice(0,8);
  const lists=listFrom(o);
  return `${badges.length?`<div class="cluster" style="margin-bottom:10px">${badges.join('')}</div>`:''}${rows.length?`<dl class="kv tight">${rows.map(([k,v])=>`<dt>${esc(humanize(k))}</dt><dd>${esc(humanize(v))}</dd>`).join('')}</dl>`:''}${lists.map(([k,items])=>`<div class="intel-list"><b>${esc(humanize(k))}</b><ul class="facts-list">${items.slice(0,8).map(x=>`<li>${esc(toPlainText(x))}</li>`).join('')}</ul></div>`).join('')}`;
}
async function loadIntel(id,x){
  const box=document.querySelector('#intel');if(!box)return;
  const q=encodeURIComponent(id);
  const [emp,ver,eli,his]=await Promise.all(['/api/intelligence/employer/'+q,'/api/intelligence/employer-verification/'+q,'/api/intelligence/eligibility-policy/'+q,'/api/discovery/opportunities/'+q+'/history'].map(u=>get(u).catch(()=>null)));
  const blocks=[];
  if(emp&&Object.keys(emp).length)blocks.push(['Employer identity','Who is offering this role, according to recorded sources.',intelBlock(emp.employer||emp)]);
  if(ver&&Object.keys(ver).length)blocks.push(['Employer verification','Automated signals are not legal identity or domain verification. A job board or ATS hosting a listing does not show the employer authorised it.',intelBlock(ver)]);
  if(eli&&Object.keys(eli).length){const p=eli.policy||eli;blocks.push(['Eligibility','What the listing says about who can apply. This is not permission to apply.',intelBlock(p)+(p.sponsorship==null?'<dl class="kv tight" style="margin-top:8px"><dt>Sponsorship</dt><dd>Not established</dd></dl>':'')])}
  const obs=his?.observations||his?.history||his?.events||(Array.isArray(his)?his:[]);
  const checks=blocks.map(([t,d,h])=>h.trim()?`<div class="check-block"><div><h3>${t}</h3><p>${d}</p></div><div>${h}</div></div>`:'').join('');
  box.innerHTML=`${checks?`<section class="prose-block" aria-labelledby="h-int"><h2 id="h-int">Integrity checks</h2><div class="check-grid">${checks}</div></section>`:''}${obs.length?`<section class="prose-block" aria-labelledby="h-hist"><h2 id="h-hist">Listing history</h2><ol class="timeline">${obs.slice(0,10).map((o,i)=>`<li class="${i===0?'done':''}"><b>${esc(o.summary||o.change||o.title||o.event||'Listing observed')}</b><span>${esc(date(o.observed_at||o.seen_at||o.created_at))}${o.status?` · ${esc(humanize(o.status))}`:''}</span></li>`).join('')}</ol></section>`:''}`;
}
/* The structured field wins. If it is missing, use what the listing itself says, and label it. */
function employmentType(x,descText){
  if(x.employment_type||x.type)return {value:humanize(x.employment_type||x.type),fromText:false};
  const m=/employment\s*type\s*[:\-]\s*([A-Za-z][A-Za-z \-\/]{1,30})/i.exec(descText||'');
  return m?{value:m[1].trim().replace(/\s+/g,' '),fromText:true}:{value:'Not specified',fromText:false};
}

async function render(){
  if(!id){host.innerHTML=emptyState({title:'No opportunity selected',text:'Choose an opportunity in Explore to read its full record.',action:'<a class="btn primary" href="/explore">Return to Explore</a>'});return}
  host.innerHTML=`<div class="skeleton" style="max-width:640px;margin-top:20px">${skeletonBlock()}</div>`;
  try{
    const x=await get(`/api/discovery/opportunities/${encodeURIComponent(id)}`);
    const company=x.company||x.employer||'Employer';
    const link=x.source_url||x.url;
    setCrumb(x.title||'Opportunity');
    const rawDesc=x.description||x.summary||'';
    const descText=toPlainText(rawDesc);
    const et=employmentType(x,descText);
    const source=x.source_name||x.source||'';
    host.innerHTML=`
<a class="btn-link back" href="/explore">${icon('left','sm')} Back to Explore</a>
<div class="opp-detail"><article class="opp-read">
<header class="opp-hero">${monogram(company)}<div><h1>${esc(x.title||'Opportunity')}</h1><p class="opp-sub">${esc(company)} · ${esc(x.location||'Location not specified')}</p>${x.dream_company_id||x.dream_company?`<a class="badge neutral plain dream-flag" href="/explore?view=dream${x.dream_company_id?'&company='+encodeURIComponent(x.dream_company_id):''}">Found through your dream company${typeof x.dream_company==='string'?': '+esc(x.dream_company):''}</a>`:''}</div></header>
<dl class="kv" aria-label="Role overview"><dt>Employer</dt><dd>${esc(company)}</dd><dt>Location</dt><dd>${esc(x.location||'Not specified')}</dd><dt>Employment type</dt><dd>${esc(et.value)}${et.fromText?' <span class="quiet small">· from the listing text</span>':''}</dd><dt>Deadline</dt><dd>${esc(date(x.deadline||x.application_deadline))}</dd></dl>
<section class="prose-block" aria-labelledby="h-about"><h2 id="h-about">About the role</h2>${descText?`<div class="prose rich">${safeHtml(rawDesc)}</div>`:'<p class="quiet">No detailed description is available in the source record.</p>'}</section>
<div id="intel"></div>
${link?`<a class="btn" href="${esc(link)}" target="_blank" rel="noopener noreferrer">View original listing ${icon('up_right')}</a>`:''}
</article>
<aside class="opp-rail" aria-label="Application intelligence"><div class="rail-card">
<h2>Application intelligence</h2>
<dl class="kv tight"><dt>Source</dt><dd>${esc(source||'Recorded listing')}</dd><dt>Last seen</dt><dd>${esc(date(x.last_seen_at||x.updated_at))}</dd><dt>Eligibility</dt><dd>${esc(humanize(x.eligibility)||'Not assessed')}</dd></dl>
<p class="quiet small">${source?`Found on ${esc(source)}. `:''}A listing source does not confirm the employer authorised it. The employer’s own page is the source of truth.</p>
<div class="rail-actions"><button class="btn primary lg" id="apply" type="button">Start application ${icon('right')}</button><button class="btn" id="save" type="button">${icon('bookmark','sm')} Save</button><button class="btn quiet" id="share" type="button">${icon('send','sm')} Share</button></div></div></aside></div>`;
    loadIntel(id,x);
    document.querySelector('#share').onclick=()=>openShareModal({...x,id});
    document.querySelector('#save').onclick=async e=>{const b=e.currentTarget;b.disabled=true;try{await post(`/api/opportunities/${encodeURIComponent(id)}/save`,{notes:'',disposition:'saved',track:''});b.innerHTML=`${icon('check','sm')} Saved`;notify('Opportunity saved.')}catch(err){notifyError(err);b.disabled=false}};
    document.querySelector('#apply').onclick=async e=>{
      const b=e.currentTarget;b.disabled=true;b.firstChild.textContent='Creating application… ';
      try{
        const opp={title:x.title||'',employer:company,description:rawDesc,url:x.url||x.source_url||'',original_listing_url:x.url||x.source_url||'',location:x.location||'',employment_type:et.value==='Not specified'?'':et.value,source_name:source};
        const a=await post('/api/applications',{opportunity_id:id,title:x.title||'',employer:company,recipient:'',content:{opportunity:opp}});
        go(`/application-studio?id=${encodeURIComponent(a.id)}`);
      }catch(err){notifyError(err);b.disabled=false;b.firstChild.textContent='Start application '}
    };
  }catch(e){fail(host,e,render)}
}
render();
}
