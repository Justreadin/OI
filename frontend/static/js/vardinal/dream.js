
import {get,post,patch,del,esc,date,statusBadge,fail,notify,notifyError} from './api.js';
import {icon,emptyState,skeletonRows,monogram,openModal,closeModal,confirmDialog,busy,relativeDays} from './ui.js';
import {getSubscription,meter,openUpgrade} from './billing.js';

/* Dream Companies: companies the candidate specifically wants to work for.
   Vardinal watches their career pages and matches new roles to the Professional Record.
   Dream-company status is a separate signal. It never alters fit ranking. */

const API='/api/dream-companies';

const list=d=>d?.companies||d?.dream_companies||d?.records||[];

const isPaused=c=>
  c.enabled===false||
  c.status==='paused'||
  c.paused===true||
  c.is_paused===true;

const careerUrl=c=>
  c.career_url||
  c.career_page_url||
  c.careers_url||
  '';

const kw=c=>c.target_roles||c.keywords||c.watch_keywords||[];

const matched=c=>Number(c.matched_count??c.total_opportunities_matched??c.total_matches??0);

const applied=c=>Number(c.applied_count??c.total_opportunities_applied??c.total_applications??0);

/* Canonical backend request payload.
   Backend expects career_url and target_roles. */

export const addPayload = ({ name, url, keywords = [] }) => ({
  name: String(name || '').trim(),
  career_url: String(url || '').trim(),
  target_roles: Array.isArray(keywords) ? keywords : []
});

const EVENT={
  added:'Company added',
  paused:'Monitoring paused',
  resumed:'Monitoring resumed',
  matched:'New match found',
  applied:'Application started',
  removed:'Company removed'
};

const eventLabel=e=>
  EVENT[String(e.type||e.event_type||e.event||'').toLowerCase()]||
  e.title||
  String(e.type||e.event_type||e.event||'Activity').replaceAll('_',' ');

/* Validate a public HTTPS careers URL before submission. */
function validateCareerUrl(value){
  try{
    const url=new URL(value);

    if(
      url.protocol!=='https:'||
      !url.hostname||
      url.username||
      url.password
    ){
      return false;
    }

    return true;
  }catch{
    return false;
  }
}

export async function mountDream(root){

  let companies=[];
  let openId=new URLSearchParams(location.search).get('company');

  const setUrl=id=>{
    const q=new URLSearchParams(location.search);
    q.set('view','dream');
    id?q.set('company',id):q.delete('company');
    history.replaceState({},'',location.pathname+'?'+q);
  };

  async function showList(){

    openId=null;
    setUrl(null);

    root.innerHTML=skeletonRows(3);

    try{

      companies=list(await get(API));

      const sub=await getSubscription();
      const lim=sub?meter(sub,'dream_companies').limit:null;

      const m=companies.reduce((a,c)=>a+matched(c),0);
      const ap=companies.reduce((a,c)=>a+applied(c),0);
      const live=companies.filter(c=>!isPaused(c)).length;

      root.innerHTML=`
<div class="dream-intro">
  <p>Companies you specifically want to work for. Vardinal watches their career pages and matches new roles to your profile.</p>
  <button class="btn primary" type="button" id="addCompany">
    ${icon('plus')} Add a company
  </button>
</div>

<div class="ledger" style="--cols:3">
  <div class="ledger-cell">
    <div class="ledger-label">Companies</div>
    <div class="ledger-value">${companies.length}</div>
    <div class="ledger-note">${live} being monitored${lim!=null?` · plan limit ${lim}`:''}</div>
  </div>

  <div class="ledger-cell">
    <div class="ledger-label">Matched opportunities</div>
    <div class="ledger-value">${m}</div>
    <div class="ledger-note">Across all companies</div>
  </div>

  <div class="ledger-cell">
    <div class="ledger-label">Applications</div>
    <div class="ledger-value">${ap}</div>
    <div class="ledger-note">Started from a match</div>
  </div>
</div>

<div class="notice" style="margin-top:22px">
  ${icon('info')}
  <span>A dream company is a separate signal. It never changes how an opportunity is ranked by candidate fit, and a match never becomes an application until you choose to start one.</span>
</div>

<div id="dreamRows">
  ${
    companies.length
      ? `<div class="rows dream-rows">${companies.map(row).join('')}</div>`
      : emptyState({
          title:'No dream companies yet',
          text:'Add an employer you would love to join. Vardinal will tell you when it posts a role that matches your profile.',
          action:'<button class="btn primary" type="button" data-add>Add your first company</button>'
        })
  }
</div>`;

      const guarded=()=>{
        if(lim!=null&&companies.length>=lim){
          openUpgrade({
            code:'quota_exceeded',
            resource:'dream_companies',
            limit:lim,
            used:companies.length
          });
          return;
        }

        addCompany();
      };

      root.querySelector('#addCompany').onclick=guarded;

      root.querySelector('[data-add]')?.addEventListener('click',guarded);

      root.querySelectorAll('[data-company]').forEach(b=>{
        b.onclick=()=>showCompany(b.dataset.company);
      });

    }catch(e){
      fail(root,e,showList);
    }
  }

  const row=c=>`
<button class="row dream-row" type="button" data-company="${esc(c.id)}">
  ${monogram(c.name)}

  <div class="row-main">
    <h4>${esc(c.name)}</h4>
    <p>
      ${esc(isPaused(c)?'Monitoring paused':'Monitoring career page')}
      ${c.last_checked_at?` · Checked ${esc(relativeDays(c.last_checked_at).toLowerCase())}`:''}
    </p>
  </div>

  <div class="dream-stats">
    <span><b>${matched(c)}</b> matched</span>
    <span><b>${applied(c)}</b> applied</span>
  </div>

  <div class="row-aside">
    <span class="badge ${isPaused(c)?'warn':'good'}">
      ${isPaused(c)?'Paused':'Monitoring'}
    </span>
    ${icon('right','sm')}
  </div>
</button>`;

  /* ---------------------------------------------------------
     Add Dream Company
  --------------------------------------------------------- */

  function addCompany(){

    const modal=openModal({
      title:'Add a dream company',
      description:'Tell Vardinal who to watch. You can remove a company at any time.',

      body:`
<form class="form-stack" novalidate>

  <div class="field">
    <label for="dcName">Company name</label>
    <input
      id="dcName"
      placeholder="e.g. Paystack"
      maxlength="240"
      required
      data-autofocus
    >
  </div>

  <div class="field">
    <label for="dcUrl">
      Career page URL
      <span class="required">(required)</span>
    </label>

    <input
      id="dcUrl"
      type="url"
      placeholder="https://company.com/careers"
      maxlength="2000"
      required
    >

    <span class="hint">
      Enter the employer's public HTTPS careers page.
      This is the source Vardinal uses to watch new roles.
    </span>
  </div>

  <div class="field">
    <label for="dcKw">
      Keywords you expect to see
      <span class="opt">(optional)</span>
    </label>

    <input
      id="dcKw"
      placeholder="product, payments, growth"
    >

    <span class="hint">
      Separate with commas. Vardinal will show which ones matched and which never appear.
    </span>
  </div>

</form>`,

      foot:`
<button class="btn quiet" type="button" data-close>Cancel</button>
<button class="btn primary" type="button" id="saveCompany">Add company</button>`
    });

    if(!modal)return;

    modal.querySelector('#saveCompany').addEventListener('click',async e=>{

      const nameInput=modal.querySelector('#dcName');
      const urlInput=modal.querySelector('#dcUrl');
      const kwInput=modal.querySelector('#dcKw');

      const name=nameInput.value.trim();
      const url=urlInput.value.trim();

      /* Company name validation */

      if(!name){
        notify('Enter the company name.','error');
        nameInput.focus();
        return;
      }

      if(name.length>240){
        notify('Company name must not exceed 240 characters.','error');
        nameInput.focus();
        return;
      }

      /* Career URL validation */

      if(!url){
        notify('Enter the company careers page URL.','error');
        urlInput.focus();
        return;
      }

      if(url.length>2000){
        notify('Career page URL must not exceed 2000 characters.','error');
        urlInput.focus();
        return;
      }

      if(!validateCareerUrl(url)){
        notify('Enter a valid public HTTPS careers URL.','error');
        urlInput.focus();
        return;
      }

      /* Keyword processing */

      const keywords=kwInput.value
        .split(',')
        .map(x=>x.trim())
        .filter(Boolean);

      if(keywords.length>30){
        notify('You can add a maximum of 30 keywords.','error');
        kwInput.focus();
        return;
      }

      if(keywords.some(x=>x.length>100)){
        notify('Each keyword must be 100 characters or fewer.','error');
        kwInput.focus();
        return;
      }

      /* Submit canonical backend payload */

      const payload=addPayload({
        name,
        url,
        keywords
      });

      try{

        await busy(
          e.currentTarget,
          'Adding…',
          ()=>post(API,payload)
        );

        closeModal();

        notify(`${name} added. Vardinal will start watching it.`);

        companies=[];
        await showList();

      }catch(err){

        console.error(
          'Dream company creation failed:',
          err?.response?.data||err
        );

        notifyError(err);
      }
    });
  }

  /* ---------------------------------------------------------
     Dream Company Details
  --------------------------------------------------------- */

  async function showCompany(id){

    openId=id;
    setUrl(id);

    root.innerHTML=skeletonRows(2);

    try{

      if(!companies.length){
        companies=list(await get(API));
      }

      const c=companies.find(x=>String(x.id)===String(id));

      if(!c){
        notify('That company could not be found.','error');
        return showList();
      }

      const [md,hd]=await Promise.all([
        get(`${API}/${encodeURIComponent(id)}/matches`).catch(()=>({})),
        get(`${API}/${encodeURIComponent(id)}/history`).catch(()=>({}))
      ]);

      const matches=md?.matches||md?.opportunities||md?.records||[];
      const events=hd?.events||hd?.history||hd?.records||[];

      const hit=new Set(
        matches
          .flatMap(m=>m.matched_keywords||[])
          .map(x=>String(x).toLowerCase())
      );

      const expected=[
        ...new Set([
          ...kw(c),
          ...matches.flatMap(m=>
            m.unmatched_keywords||m.expected_unmatched_keywords||m.missing_keywords||[]
          )
        ])
      ];

      const missing=expected.filter(k=>!hit.has(String(k).toLowerCase()));
      const present=[...hit];

      const url=careerUrl(c);

      root.innerHTML=`
<button class="btn-link back" type="button" id="backDream">
  ${icon('left','sm')} All dream companies
</button>

<div class="dream-head">

  ${monogram(c.name)}

  <div>
    <h2>${esc(c.name)}</h2>

    <p class="quiet small">
      ${
        url
          ? `<a class="btn-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Career page ${icon('up_right','sm')}</a> · `
          : ''
      }
      Added ${esc(date(c.created_at))}
    </p>
  </div>

  <div class="cluster">
    <span class="badge ${isPaused(c)?'warn':'good'}">
      ${isPaused(c)?'Paused':'Monitoring'}
    </span>

    <button class="btn sm" type="button" id="toggleCompany">
      ${isPaused(c)?'Resume monitoring':'Pause monitoring'}
    </button>

    <button class="btn danger sm" type="button" id="removeCompany">
      Remove
    </button>
  </div>

</div>

<div class="ledger" style="--cols:3">

  <div class="ledger-cell">
    <div class="ledger-label">Matched opportunities</div>
    <div class="ledger-value">${matched(c)||matches.length}</div>
  </div>

  <div class="ledger-cell">
    <div class="ledger-label">Applications</div>
    <div class="ledger-value">${applied(c)}</div>
  </div>

  <div class="ledger-cell">
    <div class="ledger-label">Keywords matched</div>
    <div class="ledger-value">
      ${present.length}
      <span class="quiet" style="font-size:1.2rem">
        / ${present.length+missing.length}
      </span>
    </div>
  </div>

</div>

<div class="dream-cols">

  <section>

    <div class="section-head">
      <div>
        <h2>Matching opportunities</h2>
        <p>Roles found on this company's career page.</p>
      </div>
    </div>

    ${
      matches.length
        ? `<div class="panel">
            <div class="panel-body">
              ${matches.map(m=>{
                const oid=m.opportunity_id||m.id;

                return `
<a class="row" href="/opportunity?id=${encodeURIComponent(oid)}">

  <div class="row-main">
    <h4>${esc(m.title||'Untitled opportunity')}</h4>

    <p>
      ${esc(m.location||'Location not specified')}
      ${m.discovered_at?` · Found ${esc(date(m.discovered_at))}`:''}
    </p>

    ${
      (m.matched_keywords||[]).length
        ? `<div class="kw-row">
            ${m.matched_keywords.map(k=>`<span class="kw hit">${esc(k)}</span>`).join('')}
          </div>`
        : ''
    }
  </div>

  <div class="row-aside">
    ${m.application_id||m.applied?'<span class="badge neutral">Application started</span>':''}
    ${icon('right','sm')}
  </div>

</a>`;
              }).join('')}
            </div>
          </div>`
        : emptyState({
            title:'No matching roles yet',
            text:isPaused(c)
              ?'Monitoring is paused, so no new roles are being checked.'
              :'Nothing on this career page matches your profile right now. Vardinal keeps checking.'
          })
    }

  </section>

  <aside>

    <div class="section-head">
      <div>
        <h2>Keyword intelligence</h2>
        <p>What matched, and what you expected but never saw.</p>
      </div>
    </div>

    <div class="panel">
      <div class="panel-body pad stack">

        ${
          present.length||missing.length
            ? `
              ${
                present.length
                  ? `<div>
                      <div class="ledger-label">Matched</div>
                      <div class="kw-row">
                        ${present.map(k=>`<span class="kw hit">${icon('check','sm')}${esc(k)}</span>`).join('')}
                      </div>
                    </div>`
                  : ''
              }

              ${
                missing.length
                  ? `<div>
                      <div class="ledger-label">Expected, not matched</div>
                      <div class="kw-row">
                        ${missing.map(k=>`<span class="kw miss">${esc(k)}</span>`).join('')}
                      </div>
                      <p class="hint" style="margin-top:8px">
                        These never appear in any current match. The company may not hire for them yet.
                      </p>
                    </div>`
                  : ''
              }
            `
            : '<p class="quiet small">Add expected keywords to see what this company does and does not hire for.</p>'
        }

      </div>
    </div>

    <div class="section-head">
      <div>
        <h2>History</h2>
        <p>Monitoring, matches and applications.</p>
      </div>
    </div>

    ${
      events.length
        ? `<ol class="timeline">
            ${events.slice(0,12).map((e,i)=>`
              <li class="${i===0?'done':''}">
                <b>${esc(eventLabel(e))}</b>
                <span>
                  ${esc(date(e.occurred_at||e.created_at))}
                  ${e.title&&e.title!==eventLabel(e)?` · ${esc(e.title)}`:''}
                </span>
              </li>
            `).join('')}
          </ol>`
        : '<p class="quiet small">No history has been recorded yet.</p>'
    }

  </aside>

</div>`;

      /* Back navigation */

      root.querySelector('#backDream').onclick=showList;

      /* Pause / Resume */

      root.querySelector('#toggleCompany').onclick=async e=>{

        const pausing=!isPaused(c);

        try{

          await busy(
            e.currentTarget,
            pausing?'Pausing…':'Resuming…',
            ()=>patch(
              `${API}/${encodeURIComponent(id)}`,
              {enabled:!pausing}
            )
          );

          companies=[];

          notify(
            pausing
              ?`Monitoring paused for ${c.name}.`
              :`Monitoring resumed for ${c.name}.`
          );

          showCompany(id);

        }catch(err){
          notifyError(err);
        }
      };

      /* Remove */

      root.querySelector('#removeCompany').onclick=async()=>{

        const ok=await confirmDialog({
          title:`Remove ${c.name}?`,
          danger:true,
          confirmLabel:'Remove company',
          body:'<p>Vardinal will stop watching this company. Opportunities and applications you already have stay in your workspace.</p>'
        });

        if(!ok)return;

        try{

          await del(`${API}/${encodeURIComponent(id)}`);

          companies=[];

          notify(`${c.name} removed.`);

          showList();

        }catch(err){
          notifyError(err);
        }
      };

    }catch(e){
      fail(root,e,()=>showCompany(id));
    }
  }

  /* Initial rendering */

  openId?showCompany(openId):showList();
}
