import {currentUser,get,patch,post,del,esc,cap,date,statusBadge,fail,notify,notifyError,pageHost} from './api.js';
import {icon,confirmDialog,busy,openModal,closeModal} from './ui.js';
import {getSubscription,clearSubscription,planBadge,daysLeft,isPaid,meter,meterRow,RESOURCE_ORDER,GROUPS,openPortal} from './billing.js';
import {planName,money,region,INTERVALS,RESOURCES} from './pricing-data.js';
const host=await pageHost();
if(await currentUser()){
let prefs={};
const sel=(id,opts,val)=>`<select id="${id}">${opts.map(([v,l])=>`<option value="${v}" ${String(val)===v?'selected':''}>${l}</option>`).join('')}</select>`;
async function render(){
  host.innerHTML=`<div class="page-head"><div><h1>Settings</h1></div></div><div class="skeleton"><div class="sk lg"></div><div class="sk w80"></div></div>`;
  try{
    const user=(await currentUser())||{};
    const [p,g]=await Promise.all([get('/api/preferences'),get('/api/integrations/gmail')]);prefs=p;
    const n=p.notifications||{};
    const cur=['NGN','USD','GBP','EUR','CAD','AUD','ZAR','INR'].map(c=>[c,c]);
    host.innerHTML=`<div class="page-head"><div><h1>Settings</h1><p class="lede">Your regional identity, opportunity preferences and connected services.</p></div></div>
<div class="settings"><nav class="set-nav" aria-label="Settings sections"><a href="#general" class="on">General</a><a href="#billing">Plan &amp; billing</a><a href="#opportunity">Opportunity preferences</a><a href="#notifications">Notifications</a><a href="#integrations">Integrations</a><a href="#coverage">Global coverage</a><a href="#privacy">Privacy &amp; data</a></nav>
<div class="set-body">
<section id="general" class="set-sec"><div class="set-head"><h2>General</h2><p>Where you are and how Vardinal should present it.</p></div><div class="set-card"><div class="form-grid">
<div class="field"><label for="locale">Language</label>${sel('locale',[['en','English']],p.locale||'en')}</div>
<div class="field"><label for="timezone">Timezone</label><input id="timezone" value="${esc(p.timezone||'Africa/Lagos')}"></div>
<div class="field"><label for="residence_country">Residence country</label><input id="residence_country" value="${esc(p.residence_country||'')}" placeholder="Nigeria"></div>
<div class="field"><label for="citizenship">Citizenship</label><input id="citizenship" value="${esc(p.citizenship||'')}" placeholder="Nigeria"></div>
<div class="field"><label for="compensation_currency">Preferred currency</label>${sel('compensation_currency',cur,p.compensation_currency||'NGN')}</div>
<div class="field"><label for="minimum_fit_score">Minimum fit score</label><input type="number" id="minimum_fit_score" min="0" max="100" value="${esc(p.minimum_fit_score??65)}"><span class="hint">Opportunities scoring below this are de-emphasised (0–100).</span></div></div>
<div class="set-foot"><button class="btn primary" id="saveGeneral" type="button">Save general settings</button></div></div></section>
<section id="billing" class="set-sec"><div class="set-head"><h2>Plan &amp; billing</h2><p>Your plan, what you’ve used and how to change it.</p></div><div class="set-card" id="billingBody"><div class="skeleton" aria-hidden="true"><div class="sk w60"></div><div class="sk w80"></div></div></div></section>
<section id="opportunity" class="set-sec"><div class="set-head"><h2>Opportunity preferences</h2><p>What you are looking for and what you will accept.</p></div><div class="set-card"><div class="form-grid">
<div class="field"><label for="work_authorisation_mode">Work authorisation</label>${sel('work_authorisation_mode',[['unknown','Not specified'],['any','Show all; flag for review'],['authorised_only','Prioritise authorised countries'],['sponsorship_or_authorised','Authorisation or sponsorship']],p.work_authorisation_mode||'unknown')}</div>
<div class="field"><label for="relocation_willingness">Relocation</label>${sel('relocation_willingness',[['open','Open to relocation'],['case_by_case','Case by case'],['remote_only','Remote only']],p.relocation_willingness||'open')}</div>
<div class="field"><label for="compensation_minimum">Minimum compensation</label><input type="number" id="compensation_minimum" inputmode="numeric" value="${esc(p.compensation_minimum||'')}"></div>
<div class="field"><label for="compensation_target">Target compensation</label><input type="number" id="compensation_target" inputmode="numeric" value="${esc(p.compensation_target||'')}"></div></div>
<div class="field" style="margin-top:18px"><label for="tracks">Career tracks</label><input id="tracks" value="${esc((p.tracks||[]).join(', '))}" placeholder="Product, Growth, Operations"><span class="hint">Separate tracks with commas.</span></div>
<div class="set-foot"><button class="btn primary" id="saveOpportunity" type="button">Save opportunity preferences</button></div></div></section>
<section id="notifications" class="set-sec"><div class="set-head"><h2>Notifications</h2><p>Quiet by default. Get a nudge only when something deserves your attention.</p></div><div class="set-card">
<label class="check"><input type="checkbox" id="n_enabled" ${n.email_enabled!==false?'checked':''}><span><b>Email me about my opportunities</b><small>Sent to ${esc(user.email||'your account email')}. Every email has a one-click unsubscribe.</small></span></label>
<div class="notif-body" id="notifBody">
<div class="form-grid" style="margin-top:22px"><div class="field"><label for="n_digest">Summary email</label>${sel('n_digest',[['weekly','Weekly summary'],['daily','Daily summary'],['off','No summary']],n.digest_frequency||'weekly')}<span class="hint">New roles, upcoming deadlines and what needs you.</span></div>
<div class="field"><label for="n_dream">Dream company matches</label>${sel('n_dream',[['instant','Right away'],['digest','In my summary'],['off','Never']],n.dream_company_matches||'instant')}<span class="hint">When a watched employer posts a role that fits you.</span></div></div>
<div class="stack" style="margin-top:22px;--stack:16px"><label class="check"><input type="checkbox" id="n_deadlines" ${n.deadlines!==false?'checked':''}><span><b>Deadline reminders</b><small>Before the deadline of a saved role or application in progress.</small></span></label>
<label class="check"><input type="checkbox" id="n_stalled" ${n.stalled_drafts!==false?'checked':''}><span><b>Unfinished applications</b><small>A single reminder if a draft has been untouched for several days.</small></span></label>
<label class="check"><input type="checkbox" id="n_paused" ${n.paused?'checked':''}><span><b>Pause all alerts</b><small>Take a break without losing your settings.</small></span></label></div></div>
<div class="set-foot"><button class="btn primary" id="saveNotifications" type="button">Save notification settings</button></div></div></section>
<section id="integrations" class="set-sec"><div class="set-head"><h2>Integrations</h2><p>Connected services. Each external action still needs its own confirmation.</p></div><div class="set-card flush">
<div class="row int"><div class="row-main"><h4>Gmail</h4><p>${g.connected?`Connected as ${esc(g.email||'your account')}`:'Connect Gmail to send candidate-reviewed correspondence.'}</p><p class="small">Inbox synchronisation is not available. Sending does not prove employer receipt.</p></div><div class="row-aside"><span class="badge ${g.connected?'good':'warn'}">${g.connected?'Connected':'Not connected'}</span><button class="btn ${g.connected?'danger':'primary'}" id="gmail" type="button">${g.connected?'Disconnect':'Connect Gmail'}</button></div></div>
<div class="row int"><div class="row-main"><h4>Browser assistance</h4><p>Inspect employer forms and fill only the fields you select. Final submission is disabled.</p></div><span class="badge warn">Capability gated</span></div>
<div class="row int"><div class="row-main"><h4>Evidence storage</h4><p>Profile assets use the configured secure evidence storage pipeline.</p></div><span class="badge good">Integrated</span></div></div></section>
<section id="coverage" class="set-sec"><div class="set-head"><h2>Global coverage</h2><p>Where Vardinal looks for opportunities, and how fresh that data is.</p></div><div class="set-card" id="coverageBody"><div class="skeleton" aria-hidden="true"><div class="sk w60"></div><div class="sk w80"></div></div></div></section>
<section id="privacy" class="set-sec"><div class="set-head"><h2>Privacy &amp; data</h2><p>How your records are scoped and protected.</p></div><div class="set-card"><ul class="promises"><li>Application records are scoped to your account.</li><li>Your Professional Record and evidence assets are scoped to your account.</li><li>Approval is bound to one exact revision.</li><li>Every external action needs its own confirmation.</li></ul><p class="quiet small" style="margin-top:16px">Password and sign-in security are managed in your account pages.</p></div>
<div class="set-card danger-zone" id="deletionBody" style="margin-top:18px"></div></section>
</div></div>`;
    for(const id of ['locale','work_authorisation_mode','relocation_willingness']){const el=document.getElementById(id);if(el&&prefs[id])el.value=prefs[id]}
    document.querySelector('#saveGeneral').onclick=e=>save(e.currentTarget,['locale','timezone','residence_country','citizenship','compensation_currency','minimum_fit_score']);
    const master=document.querySelector('#n_enabled'),body=document.querySelector('#notifBody');
    const sync=()=>{body.classList.toggle('is-off',!master.checked);body.querySelectorAll('input,select').forEach(x=>x.disabled=!master.checked)};master.onchange=sync;sync();
    document.querySelector('#saveNotifications').onclick=async e=>{
      const notifications={email_enabled:master.checked,digest_frequency:document.querySelector('#n_digest').value,dream_company_matches:document.querySelector('#n_dream').value,deadlines:document.querySelector('#n_deadlines').checked,stalled_drafts:document.querySelector('#n_stalled').checked,paused:document.querySelector('#n_paused').checked};
      try{await busy(e.currentTarget,'Saving…',()=>patch('/api/preferences',{notifications}));notify('Notification settings saved.')}catch(err){notifyError(err)}
    };
    document.querySelector('#saveOpportunity').onclick=e=>save(e.currentTarget,['work_authorisation_mode','relocation_willingness','compensation_minimum','compensation_target','tracks']);
    document.querySelector('#gmail').onclick=async e=>{
      try{
        if(g.connected){
          const ok=await confirmDialog({title:'Disconnect Gmail?',danger:true,confirmLabel:'Disconnect Gmail',body:'<p>You will no longer be able to send correspondence through Gmail from Vardinal. Existing drafts and sent records stay in your workspace.</p>'});
          if(!ok)return;
          await del('/api/integrations/gmail');notify('Gmail disconnected.');render();return;
        }
        const d=await busy(e.currentTarget,'Connecting…',()=>post('/api/integrations/gmail/connect',{}));location.href=d.authorization_url;
      }catch(err){notifyError(err)}
    };
    loadCoverage();loadDeletion();loadBilling();
    const links=[...document.querySelectorAll('.set-nav a')];
    links.forEach(a=>a.addEventListener('click',()=>{links.forEach(x=>x.classList.toggle('on',x===a))}));
    if('IntersectionObserver' in window){const io=new IntersectionObserver(es=>{es.forEach(en=>{if(en.isIntersecting){links.forEach(x=>x.classList.toggle('on',x.getAttribute('href')==='#'+en.target.id))}})},{rootMargin:'-20% 0px -70% 0px'});document.querySelectorAll('.set-sec').forEach(s=>io.observe(s))}
    if(location.hash){document.querySelector(location.hash)?.scrollIntoView()}
  }catch(e){fail(host,e,render)}
}
const pairs=v=>(Array.isArray(v)?v.map(i=>[i.country_name||i.country||i.country_code||i.source||i.name||i.key||i.label||'Unknown',Number(i.count??i.total??i.value??0)]):Object.entries(v||{}).map(([k,n])=>[k,Number(typeof n==='object'&&n?(n.count??n.total??0):n)])).filter(p=>Number.isFinite(p[1])).sort((a,b)=>b[1]-a[1]);
const bars=(title,data)=>{const p=pairs(data).slice(0,8);if(!p.length)return '';const max=Math.max(...p.map(x=>x[1]))||1;return `<div class="cov-group"><h3>${esc(title)}</h3>${p.map(([k,n])=>`<div class="cov-row"><span class="truncate">${esc(k)}</span><i style="--v:${Math.round(n/max*100)}%"></i><b class="mono">${n}</b></div>`).join('')}</div>`};
const scalars=o=>Object.entries(o||{}).filter(([,v])=>v!==null&&v!==''&&typeof v!=='object').slice(0,8).map(([k,v])=>`<dt>${esc(String(k).replaceAll('_',' '))}</dt><dd>${esc(String(v))}</dd>`).join('');
const sources=cat=>{const arr=Array.isArray(cat)?cat:cat?.sources||cat?.catalog||cat?.records||[];if(!arr.length)return '';return `<h3 class="cov-h">Source availability</h3><div class="src-list">${arr.slice(0,30).map(x=>{const name=x.name||x.label||x.key||x.id||'Source';const st=String(x.status||(x.enabled===false?'unavailable':x.enabled?'available':'')).toLowerCase();const ok=['active','available','healthy','enabled','ok'].includes(st);return `<span class="src"><i class="${ok?'on':''}"></i>${esc(name)}${x.country||x.region?` <small>${esc(x.country||x.region)}</small>`:''}</span>`}).join('')}</div>`};
async function loadCoverage(){
  const box=document.querySelector('#coverageBody');if(!box)return;
  const [a,b,cat]=await Promise.all([get('/api/discovery/coverage').catch(()=>null),get('/api/discovery/companies/coverage/summary').catch(()=>null),get('/api/discovery/source-catalog').catch(()=>null)]);
  if(!a&&!b&&!cat){box.innerHTML='<p class="quiet small">Coverage information is not available right now.</p>';return}
  const c=a?.coverage||a||{};
  const fresh=scalars(c.freshness||c.data_freshness);
  box.innerHTML=`<div class="notice">${icon('info')}<span>This describes a bounded sample of opportunities Vardinal has observed. It is not a census of global employment, and a missing country or source does not mean it has no opportunities.</span></div>
<div class="cov-grid">${bars('By country',c.countries||c.country_distribution||c.by_country)}${bars('By source',c.sources||c.source_distribution||c.by_source)}</div>
${scalars(c)||fresh?`<h3 class="cov-h">Opportunity data</h3><dl class="kv tight">${fresh||scalars(c)}</dl>`:''}
${sources(cat)}
${b?`<h3 class="cov-h">Company intelligence</h3><dl class="kv tight">${scalars(b?.summary||b)||'<dt>Status</dt><dd>No summary recorded</dd>'}</dl>`:''}`;
}
/* ---------- Plan & billing ---------- */
async function loadBilling(){
  const box=document.querySelector('#billingBody');if(!box)return;
  const q=new URLSearchParams(location.search),co=q.get('checkout');
  if(co==='cancelled'){notify('Checkout was cancelled. You have not been charged.');history.replaceState({},'',location.pathname+location.hash)}
  let sub=await getSubscription(true);
  if(co==='success'){
    box.innerHTML='<div class="loading" style="padding:30px"><span>Confirming your payment…</span></div>';
    for(let i=0;i<12&&!(isPaid(sub)&&sub.status==='active');i++){await new Promise(r=>setTimeout(r,2000));clearSubscription();sub=await getSubscription(true)}
    history.replaceState({},'',location.pathname+location.hash);
    notify(isPaid(sub)?`You’re on ${planName(sub.plan_id)}. Thank you.`:'We’re still confirming your payment. This page will update shortly.');
  }
  paintBilling(box,sub);
}
function paintBilling(box,sub){
  if(!sub){box.innerHTML='<p class="quiet small">Billing information is not available right now.</p>';return}
  const b=planBadge(sub),paid=isPaid(sub),trial=sub.status==='trialing',ended=['expired','none','cancelled'].includes(sub.status);
  const byCode=sub.source==='access_code'||sub.provider==='access_code';
  const price=sub.price_amount!=null&&sub.currency?new Intl.NumberFormat(undefined,{style:'currency',currency:sub.currency,maximumFractionDigits:0}).format(sub.price_amount):'';
  const intervalLabel=INTERVALS.find(i=>i.id===sub.billing_interval)?.label?.toLowerCase();
  const line=trial?`Your trial ends ${esc(date(sub.trial_ends_at))}. No card is needed, and nothing is charged automatically.`
    :paid&&byCode?`Activated with an access code. ${esc(planName(sub.plan_id))} runs until ${esc(date(sub.current_period_end||sub.expires_at))}, with no payment needed.`
    :paid?(sub.cancel_at_period_end?`Cancels on ${esc(date(sub.current_period_end))}. You keep full access until then.`:`${price?`${esc(price)} ${intervalLabel?`billed ${esc(intervalLabel==='3 months'?'every 3 months':intervalLabel)}`:''}. `:''}Renews ${esc(date(sub.current_period_end))}.`)
    :sub.status==='past_due'?'We couldn’t renew your plan. Update your payment method to keep access.'
    :'Your data is safe and stays accessible. Choose a plan to scan, draft with AI and send email again.';
  const meters=RESOURCE_ORDER.map(k=>meter(sub,k));
  box.innerHTML=`<div class="plan-head"><div><div class="cluster"><h3>${esc(ended?'Basic':planName(sub.plan_id))}</h3>${b?`<span class="badge ${b.tone}">${esc(b.text)}</span>`:''}</div><p class="muted small" style="margin-top:6px;max-width:56ch">${line}</p></div>
<div class="cluster">${paid&&!byCode?`<button class="btn" type="button" id="portalBtn">Payment and invoices</button>`:''}<a class="btn ${paid?'':'primary'}" href="/pricing${sub.plan_id==='plus'?'?plan=pro':''}">${paid?'Change plan':'Choose a plan'}</a></div></div>
<details class="usage-wrap" ${innerWidth>640?'open':''}><summary>Your usage</summary>${GROUPS.map(g=>`<div class="usage"><h4 class="usage-group">${esc(g)}</h4>${meters.filter(m=>RESOURCES[m.key]?.group===g).map(meterRow).join('')}</div>`).join('')}</details>
<div class="redeem" id="redeem"><div><h3>Have an access code?</h3><p class="muted small">Enter a code from Vardinal or an authorised partner to activate your subscription benefits.</p></div><form class="redeem-form" id="redeemForm" novalidate><label class="sr-only" for="redeemCode">Access code</label><input id="redeemCode" class="control" placeholder="Enter access code" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="64"><button class="btn primary" type="submit" id="redeemBtn">Redeem</button></form><p class="field-note" id="redeemMsg" role="status" aria-live="polite"></p></div>
${sub.billing_country?`<p class="hint" style="margin-top:14px">Billing country: ${esc(region(sub.billing_country)?.label||sub.billing_country)}${sub.currency?` · ${esc(sub.currency)}`:''}. Prices are set for your region and are fixed for your subscription.</p>`:''}
${paid&&!byCode?`<div class="set-foot">${sub.cancel_at_period_end?'<button class="btn" type="button" id="resumeBtn">Resume plan</button>':'<button class="btn danger" type="button" id="cancelBtn">Cancel plan</button>'}</div>`:''}
<div id="referral"></div>`;
  const rf=box.querySelector('#redeemForm'),msg=box.querySelector('#redeemMsg');
  rf.onsubmit=async e=>{
    e.preventDefault();const input=box.querySelector('#redeemCode'),code=input.value.trim().replace(/\s+/g,'').toUpperCase();msg.className='field-note';
    if(code.length<4){msg.textContent='Enter the code exactly as you received it.';msg.classList.add('bad');input.focus();return}
    try{
      const d=await busy(box.querySelector('#redeemBtn'),'Redeeming…',()=>post('/api/billing/redeem',{code}));
      clearSubscription();const fresh=await getSubscription(true);
      notify(`${planName(fresh?.plan_id||d?.plan_id)} activated${fresh?.current_period_end?` until ${date(fresh.current_period_end)}`:''}.`);
      paintBilling(box,fresh);
    }catch(err){msg.textContent=err.message||'That code could not be redeemed.';msg.classList.add('bad')}
  };
  box.querySelector('#portalBtn')?.addEventListener('click',async e=>{try{await busy(e.currentTarget,'Opening…',openPortal)}catch(err){notifyError(err)}});
  box.querySelector('#cancelBtn')?.addEventListener('click',async()=>{
    const ok=await confirmDialog({title:'Cancel your plan?',danger:true,confirmLabel:'Cancel plan',cancelLabel:'Keep my plan',body:`<p>You’ll keep full access until <b>${esc(date(sub.current_period_end))}</b>, then move to Basic. Your data is never deleted, and you can resume any time before then.</p>`});
    if(!ok)return;
    try{await post('/api/billing/cancel',{at_period_end:true});clearSubscription();notify('Your plan will end at the close of this period.');paintBilling(box,await getSubscription(true))}catch(err){notifyError(err)}
  });
  box.querySelector('#resumeBtn')?.addEventListener('click',async e=>{try{await busy(e.currentTarget,'Resuming…',()=>post('/api/billing/resume',{}));clearSubscription();notify('Your plan will continue.');paintBilling(box,await getSubscription(true))}catch(err){notifyError(err)}});
  loadReferral(box.querySelector('#referral'));
}
/* Invite friends: both people get extra trial or plan days. GET /api/referrals/me */
async function loadReferral(host){
  const r=await get('/api/referrals/me').catch(()=>null);if(!host||!r)return;
  const url=r.url||(r.code?`${location.origin}/?ref=${encodeURIComponent(r.code)}`:'');if(!url)return;
  const days=r.days_per_referral||7;
  host.innerHTML=`<div class="invite-box"><div><h3>Invite a friend, get ${days} days</h3><p class="muted small">When someone joins with your link, you both get ${days} extra days. ${r.converted!=null?`${esc(r.invited??0)} invited · ${esc(r.converted)} joined · ${esc(r.days_earned??0)} days earned.`:''}</p></div><div class="share-link"><input readonly value="${esc(url)}" aria-label="Your invite link"><button class="btn" type="button" id="copyInvite">Copy</button></div></div>`;
  host.querySelector('#copyInvite').onclick=async()=>{try{await navigator.clipboard.writeText(url);notify('Invite link copied.')}catch{notify('Copy the link manually.','error')}};
}
/* Account deletion: requesting is not the same as deleting. The UI shows the real status. */
const PHRASE='DELETE MY ACCOUNT';
async function loadDeletion(){
  const box=document.querySelector('#deletionBody');if(!box)return;
  const cur=await get('/api/account/deletion-request').catch(()=>null);
  paintDeletion(box,cur&&(cur.status||cur.request?.status)?cur.request||cur:null);
}
function paintDeletion(box,req){
  const st=String(req?.status||'').toLowerCase();
  const active=req&&!['cancelled','canceled','none'].includes(st);
  const copy={pending:'Your request has been received. Your data has not been deleted yet.',processing:'Your request is being processed. Some data may already be removed.',completed:'Deletion is complete.',failed:'We couldn’t complete the deletion. Nothing further will happen until you or support follow up.'}[st]||'Your request has been recorded.';
  box.innerHTML=`<div class="dz-head"><div><h3>Delete your account</h3><p>Permanently remove your Vardinal account and associated personal information.</p></div>${active?statusBadge(st||'pending'):''}</div>
${active?`<div class="notice ${st==='failed'?'bad':'warn'}">${icon(st==='failed'?'alert':'info')}<span><b>${esc(cap(st||'pending'))}.</b> ${esc(copy)}${req.requested_at||req.created_at?` Requested ${esc(date(req.requested_at||req.created_at))}.`:''} Requesting deletion and completing it are separate steps, and we won’t say your data is deleted until it is.</span></div>`
:`<ul class="dz-list"><li>Your Professional Record, evidence files, applications, correspondence and preferences are removed.</li><li>Gmail is disconnected.</li><li>Some information may be kept where the law requires it. We’ll tell you what and why.</li><li>This can’t be undone once it completes.</li></ul><div><button class="btn danger" type="button" id="reqDelete">Request account deletion</button></div>`}`;
  box.querySelector('#reqDelete')?.addEventListener('click',()=>{
    const modal=openModal({title:'Delete your account?',size:'narrow',description:'This starts a deletion request. Your data is not removed until the request is processed.',
      body:`<div class="notice warn">${icon('alert')}<span>You will lose access to your records and applications. Download anything you need first.</span></div><label class="check"><input type="checkbox" id="dzAck"><span><b>I understand</b><small>Deletion is permanent once it completes. Some information may be retained where legally required.</small></span></label><div class="field"><label for="dzPhrase">Type <span class="mono">${PHRASE}</span> to confirm</label><input id="dzPhrase" autocomplete="off" spellcheck="false" placeholder="Confirmation phrase"></div>`,
      foot:'<button class="btn quiet" type="button" data-close>Keep my account</button><button class="btn danger" type="button" id="dzGo" disabled>Request deletion</button>'});
    if(!modal)return;
    const ack=modal.querySelector('#dzAck'),ph=modal.querySelector('#dzPhrase'),go=modal.querySelector('#dzGo');
    const ready=()=>{go.disabled=!(ack.checked&&ph.value===PHRASE)};ack.onchange=ready;ph.oninput=ready;
    go.onclick=async()=>{
      try{const d=await busy(go,'Submitting…',()=>post('/api/account/deletion-request',{confirmation:PHRASE,acknowledge:true}));closeModal();notify('Deletion request received. Your data has not been deleted yet.');paintDeletion(box,d&&(d.status||d.request)?d.request||d:{status:'pending',requested_at:new Date().toISOString()})}
      catch(err){notifyError(err)}
    };
  });
}
async function save(btn,fields){
  const data={};
  for(const f of fields){const el=document.getElementById(f);if(!el)continue;let v=el.value;if(['minimum_fit_score','compensation_minimum','compensation_target'].includes(f))v=v===''?null:Number(v);if(f==='tracks')v=v.split(',').map(x=>x.trim()).filter(Boolean);data[f]=v}
  if(data.minimum_fit_score!=null&&(data.minimum_fit_score<0||data.minimum_fit_score>100)){notify('Minimum fit score must be between 0 and 100.','error');return}
  try{await busy(btn,'Saving…',()=>patch('/api/preferences',data));notify('Settings saved.')}catch(e){notifyError(e)}
}
render();
}
