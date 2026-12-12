import {get,post,esc,date,fail,notify,notifyError} from './api.js';
import {icon,emptyState,skeletonRows,monogram,busy} from './ui.js';
import {addPayload} from './dream.js';

/* Company Discovery: find and inspect employers.
   Uses the existing discovery endpoints. Request bodies for the two POST calls
   are defined in one place below so they are easy to adjust. */
const EMPLOYERS='/api/discovery/employers';
const discoverPayload=(q)=>{const isUrl=/^https?:\/\//i.test(q)||/^[\w-]+(\.[\w-]+)+/.test(q);return isUrl?{website_url:q.startsWith('http')?q:`https://${q}`}:{name:q}};
const scanPayload=(c)=>({company_id:c.id,website_url:c.website||c.website_url||c.careers_url||null});

const list=d=>d?.employers||d?.companies||d?.records||[];
const cid=c=>c.id||c.company_id||c.employer_id;
const site=c=>c.website||c.website_url||c.domain||'';
const ats=c=>c.ats_provider||c.ats||c.ats_type||'';
const count=c=>c.opportunity_count??c.opportunities_count??c.open_roles;
const HIDE=new Set(['id','company_id','employer_id','name','website','website_url','domain','description','summary','ats','ats_provider','ats_type','created_at','updated_at','last_seen_at','logo_url']);

async function loadEmployers(){
  const a=list(await get('/api/discovery/companies').catch(()=>null));
  return a.length?a:list(await get(EMPLOYERS));
}
export async function mountCompanies(root){
  let employers=[],filter='';
  async function showList(){
    root.innerHTML=skeletonRows(3);
    try{
      employers=await loadEmployers();
      paintList();
    }catch(e){fail(root,e,showList)}
  }
  function rows(){
    const q=filter.toLowerCase();
    const items=q?employers.filter(c=>`${c.name||''} ${site(c)}`.toLowerCase().includes(q)):employers;
    return items.length?`<div class="rows dream-rows">${items.map(c=>`<button class="row dream-row" type="button" data-company="${esc(cid(c))}">${monogram(c.name)}<div class="row-main"><h4>${esc(c.name||'Employer')}</h4><p>${esc(site(c)||'Website not recorded')}</p></div><div class="dream-stats">${count(c)!=null?`<span><b>${esc(count(c))}</b> roles</span>`:''}</div><div class="row-aside">${ats(c)?`<span class="badge neutral plain">${esc(ats(c))}</span>`:''}${icon('right','sm')}</div></button>`).join('')}</div>`:emptyState({title:q?'No employers match that':'No employers recorded yet',text:q?'Try a different name, or discover this employer below.':'Discover an employer to see its identity, application system and open roles.'});
  }
  function paintList(){
    root.innerHTML=`<div class="dream-intro"><p>Discover and inspect employers. Vardinal resolves who the employer is and where its roles are published, so you can judge a company before you apply.</p></div>
<form class="discover" id="discoverForm" novalidate><div class="search-input">${icon('explore')}<label class="sr-only" for="discoverQ">Employer name or website</label><input id="discoverQ" placeholder="Search employers, or enter a name or website to discover" autocomplete="off"></div><button class="btn" type="submit" id="discoverBtn">Discover employer</button></form>
<div id="empRows" style="margin-top:8px">${rows()}</div>`;
    const input=root.querySelector('#discoverQ');
    input.addEventListener('input',()=>{filter=input.value.trim();root.querySelector('#empRows').innerHTML=rows();bindRows()});
    root.querySelector('#discoverForm').onsubmit=async e=>{
      e.preventDefault();const q=input.value.trim();if(!q){input.focus();return}
      try{await busy(root.querySelector('#discoverBtn'),'Discovering…',()=>post(`${EMPLOYERS}/discover`,discoverPayload(q)));notify('Employer discovery finished.');filter='';employers=await loadEmployers();paintList()}catch(err){notifyError(err)}
    };
    bindRows();
  }
  const bindRows=()=>root.querySelectorAll('[data-company]').forEach(b=>b.onclick=()=>showCompany(b.dataset.company));

  async function showCompany(id){
    root.innerHTML=skeletonRows(2);
    try{
      const base=employers.find(c=>String(cid(c))===String(id))||{};
      const intel=await get(`/api/discovery/companies/${encodeURIComponent(id)}`).catch(()=>({}));
      const c={...base,...(intel?.company||intel||{}),id};
      const extra=Object.entries(c).filter(([k,v])=>!HIDE.has(k)&&v!==null&&v!==''&&typeof v!=='object').slice(0,10);
      root.innerHTML=`<button class="btn-link back" type="button" id="backEmp">${icon('left','sm')} All employers</button>
<div class="dream-head">${monogram(c.name)}<div><h2>${esc(c.name||'Employer')}</h2><p class="quiet small">${site(c)?`<a class="btn-link" href="${esc(/^http/.test(site(c))?site(c):'https://'+site(c))}" target="_blank" rel="noopener noreferrer">${esc(site(c))} ${icon('up_right','sm')}</a>`:'Website not recorded'}${ats(c)?` · Applications run on ${esc(ats(c))}`:''}</p></div><div class="cluster"><button class="btn sm" type="button" id="scanBtn">Scan for roles</button><button class="btn primary sm" type="button" id="addDream">${icon('plus','sm')} Add to dream companies</button></div></div>
${c.description||c.summary?`<p class="prose" style="max-width:68ch;margin-bottom:26px;white-space:normal">${esc(c.description||c.summary)}</p>`:''}
<div class="notice">${icon('info')}<span>Employer details come from public sources and may be incomplete. The employer’s own website remains the source of truth.</span></div>
<div class="section-head"><div><h2>Recorded details</h2><p>${c.updated_at||c.last_seen_at?`Last updated ${esc(date(c.updated_at||c.last_seen_at))}`:'What Vardinal has on file'}</p></div></div>
${extra.length?`<dl class="kv">${extra.map(([k,v])=>`<dt>${esc(String(k).replaceAll('_',' '))}</dt><dd>${esc(String(v))}</dd>`).join('')}</dl>`:'<p class="quiet small">No further details have been recorded for this employer yet.</p>'}`;
      root.querySelector('#backEmp').onclick=paintList;
      root.querySelector('#scanBtn').onclick=async e=>{try{const d=await busy(e.currentTarget,'Scanning…',()=>post('/api/discovery/opportunities/scan-company',scanPayload(c)));const n=d?.found??d?.count??d?.opportunities?.length;notify(n!=null?`Scan finished. ${n} role${n===1?'':'s'} found.`:'Scan finished.')}catch(err){notifyError(err)}};
      root.querySelector('#addDream').onclick=async e=>{try{await busy(e.currentTarget,'Adding…',()=>post('/api/dream-companies',addPayload({name:c.name||'',url:site(c)?(/^http/.test(site(c))?site(c):'https://'+site(c)):'',keywords:[]})));notify(`${c.name} added to your dream companies.`)}catch(err){notifyError(err)}};
    }catch(e){fail(root,e,()=>showCompany(id))}
  }
  showList();
}
