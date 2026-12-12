import {currentUser,esc,date,notify,notifyError,pageHost,fail} from './api.js';
import {icon,busy,confirmDialog} from './ui.js';
import {getSubscription,getCatalog,startCheckout,startTrial,isPaid,meter,planBadge,daysLeft,openPortal,clearSubscription,cancelPlanFlow,resumePlanFlow} from './billing.js';
import {PLANS,RESOURCES,RESOURCE_ORDER,TRIAL_DAYS,region,guessRegion,planName,INTERVALS} from './pricing-data.js';
import {applyCatalog,planCard,intervalBar,enabledIntervals,regionForCountry,diffRows,priceOf} from './pricing-ui.js';

/* Workspace pricing: an extension of the account, not a second landing page.
   Same catalogue, same regional resolution, same checkout as the public page. */
const host=await pageHost();
if(await currentUser()){
let sub=null,interval='monthly',apiReg=null,regionCode=null;
const q=new URLSearchParams(location.search);
const on=enabledIntervals();

const NEXT={trial:'plus',basic:'plus',plus:'pro',pro:'plus'};
const currentId=()=>isPaid(sub)||sub?.status==='cancelled'&&sub?.plan_id?sub.plan_id:(sub?.status==='trialing'?'trial':'basic');
function ctaFor(p){
  const cur=currentId(),paid=isPaid(sub);
  if(paid&&sub.plan_id===p.id)return {label:'Your current plan',disabled:true};
  if(!paid)return {label:`Choose ${p.name}`,act:'checkout',plan:p.id};
  const up=p.id==='pro';
  return {label:up?'Upgrade to Pro':'Switch to Plus',act:'checkout',plan:p.id};
}
function currentCard(){
  const b=planBadge(sub),paid=isPaid(sub),trial=sub.status==='trialing',code=sub.source==='access_code'||sub.provider==='access_code';
  const reg=apiReg||region(regionCode);
  const price=sub.price_amount!=null&&sub.currency?new Intl.NumberFormat(undefined,{style:'currency',currency:sub.currency,maximumFractionDigits:0}).format(sub.price_amount):'';
  const ivl=sub.billing_interval==='quarterly'?'3-month':sub.billing_interval||'';
  const d=daysLeft(sub);
  let lines='';
  if(trial)lines=`<p class="muted">Your trial ends ${esc(date(sub.trial_ends_at))}. No card is needed, and nothing is charged automatically.</p><div class="trial-bar" role="img" aria-label="${d} of ${TRIAL_DAYS} trial days left"><i style="width:${Math.max(4,Math.round((d||0)/TRIAL_DAYS*100))}%"></i></div><p class="hint">${d} of ${TRIAL_DAYS} days left</p>`;
  else if(paid&&code)lines=`<p class="muted">Activated with an access code. Runs until ${esc(date(sub.current_period_end||sub.expires_at))}. No payment needed.</p>`;
  else if(paid)lines=`<p class="muted">${esc(ivl?`${ivl.charAt(0).toUpperCase()+ivl.slice(1)} subscription`:'Subscription')}${sub.currency?` · ${esc(sub.currency)}`:''}${price?` · ${esc(price)}`:''}</p><p class="muted small">${sub.cancel_at_period_end?`Cancels on ${esc(date(sub.current_period_end))}. You keep full access until then.`:`Renews ${esc(date(sub.current_period_end))}.`}</p>`;
  else if(sub.status==='past_due')lines='<p class="muted">We couldn’t renew your plan. Update your payment method to keep access.</p>';
  else lines='<p class="muted">Your data is safe and stays accessible. Choose a plan to scan, draft with AI and send email again.</p>';
  const actions=paid&&!code?`<button class="btn" type="button" id="portalBtn">Payment and invoices</button>${sub.cancel_at_period_end?'<button class="btn" type="button" id="resumeBtn">Resume plan</button>':'<button class="btn quiet" type="button" id="cancelBtn">Cancel plan</button>'}`:sub.status==='past_due'?'<button class="btn primary" type="button" id="portalBtn">Update payment</button>':'';
  return `<section class="sub-card" aria-labelledby="sub-h"><div class="sub-main"><div class="cluster"><h2 id="sub-h">${esc(paid||trial?planName(sub.plan_id):'Basic')}</h2>${b?`<span class="badge ${b.tone}">${esc(b.text)}</span>`:''}</div>${lines}</div><div class="cluster sub-actions">${actions}</div></section>`;
}
function usageCard(){
  const ms=RESOURCE_ORDER.map(k=>meter(sub,k)).filter(m=>m.limit!=null).map(m=>({...m,pct:m.limit?m.used/m.limit:0})).sort((a,b)=>b.pct-a.pct).slice(0,4);
  if(!ms.length)return '';
  return `<section class="ws-sec" aria-labelledby="use-h"><div class="spread"><h2 id="use-h">Your usage</h2><a class="btn-link" href="/settings#billing">All usage ${icon('right','sm')}</a></div><div class="use-grid">${ms.map(m=>`<div class="use"><div><b>${esc(RESOURCES[m.key].label)}</b><small>${esc({day:'per day',month:'per month',active:'at a time',trial:'during the trial'}[m.period]||RESOURCES[m.key].unit)}</small></div><div class="usage-bar ${m.pct>=.9?'hot':''}"><i style="width:${Math.min(100,Math.round(m.pct*100))}%"></i></div><span class="mono">${m.used} / ${m.limit}</span></div>`).join('')}</div></section>`;
}
function diffCard(){
  const cur=currentId(),from=cur==='basic'?'trial':cur;
  const to=isPaid(sub)||sub.status==='trialing'?NEXT[sub.plan_id]||'plus':'plus';
  const rows=diffRows(from,to);if(!rows.length)return '';
  const up=rows.some(r=>r.up);
  const title=cur==='pro'?'What Plus changes':`What ${planName(to)} ${cur==='trial'||cur==='basic'?'unlocks':'adds'}`;
  return `<section class="ws-sec" aria-labelledby="diff-h"><h2 id="diff-h">${title}</h2><div class="table-wrap"><table class="cmp"><thead><tr><th scope="col">Capacity</th><th scope="col">${cur==='basic'?'Trial':planName(cur)}</th><th scope="col">${planName(to)}</th></tr></thead><tbody>${rows.map(r=>`<tr><th scope="row">${esc(r.label)}</th><td>${esc(r.from)}</td><td class="${r.up?'up':'down'}">${esc(r.to)}</td></tr>`).join('')}</tbody></table></div></section>`;
}
const CHANGE=[
  ['Upgrading','Takes effect straight away. The charge for the rest of your current period is calculated and shown before you pay.'],
  ['Downgrading','Takes effect at the end of your current period. Until then you keep what you have now.'],
  ['Your data','Never deleted when you change or cancel a plan. If a lower plan has smaller limits, your existing records stay readable. You just cannot add more until you are under the limit.'],
  ['Your price','Stays fixed for your region while you stay subscribed.']
];
const FAQ=[
  ['When does my plan renew?','On the date shown above. You are reminded by email before a renewal where your payment provider supports it.'],
  ['Where are my invoices?','Open “Payment and invoices” to see invoices and update your card or payment method.'],
  ['What happens if I cancel?','You keep full access until the end of the period you paid for. After that your account moves to Basic and your data stays yours.']
];
function render(){
  const r=apiReg||region(regionCode),cur=currentId(),paid=isPaid(sub);
  host.innerHTML=`<div class="page-head"><div><div class="eyebrow">Plan and billing</div><h1>Your subscription</h1></div><div class="page-actions"><a class="btn quiet" href="/settings#billing">Access code</a></div></div>
${currentCard()}
${usageCard()}
<section class="ws-sec" aria-labelledby="plans-h"><div class="spread wrap-s"><h2 id="plans-h">${paid?'Change plan':'Choose a plan'}</h2><div class="segs" id="intervals" role="tablist" aria-label="Billing period">${intervalBar(interval)}</div></div>
<p class="provider-note" id="pn">${r.provider==='paystack'?'Billed in naira through Paystack.':`Billed in ${esc(r.currency)} through Paddle. Tax is shown at checkout.`}</p>
<div class="plans two" id="plans">${PLANS.map(p=>planCard(p,{reg:r,interval,cta:ctaFor(p),state:paid&&sub.plan_id===p.id?'current':''})).join('')}</div><p class="err-line" id="planError" role="alert" hidden></p></section>
${diffCard()}
<section class="ws-sec" aria-labelledby="chg-h"><h2 id="chg-h">What happens when you change plans</h2><dl class="kv">${CHANGE.map(([a,b])=>`<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl></section>
<section class="ws-sec" aria-labelledby="faq-h"><h2 id="faq-h">Billing questions</h2><div class="faq-list">${FAQ.map(([a,b])=>`<details><summary>${a}</summary><div class="ans"><p>${b}</p></div></details>`).join('')}</div></section>`;
  host.querySelectorAll('[data-i]').forEach(b=>b.onclick=()=>{interval=b.dataset.i;render()});
  host.querySelectorAll('[data-act="checkout"]').forEach(b=>b.onclick=async()=>{
    b.disabled=true;const label=b.textContent;b.textContent='One moment…';
    try{await startCheckout({plan_id:b.dataset.plan,interval,billing_country:sub.billing_country||regionCode,billing_region:regionCode})}
    catch(e){if(e.silent)return;b.disabled=false;b.textContent=label;const p=host.querySelector('#planError');p.textContent=e.message||'That did not work. Please try again.';p.hidden=false}
  });
  host.querySelector('#portalBtn')?.addEventListener('click',async e=>{try{await busy(e.currentTarget,'Opening…',openPortal)}catch(err){notifyError(err)}});
  host.querySelector('#cancelBtn')?.addEventListener('click',async()=>{try{if(await cancelPlanFlow(sub)){notify('Your plan will end at the close of this period.');await load()}}catch(err){notifyError(err)}});
  host.querySelector('#resumeBtn')?.addEventListener('click',async e=>{try{await busy(e.currentTarget,'Resuming…',resumePlanFlow);notify('Your plan will continue.');await load()}catch(err){notifyError(err)}});
}
async function load(){
  clearSubscription();sub=await getSubscription(true);
  if(!sub){fail(host,new Error('Your subscription could not be loaded.'),load);return}
  regionCode=regionForCountry(sub.billing_country)||(()=>{try{return localStorage.getItem('vd:region')}catch{return null}})()||guessRegion();
  const pq=q.get('plan');if(pq&&on.find(()=>true))interval=on.find(i=>i.id===q.get('interval'))?.id||interval;
  apiReg=applyCatalog(await getCatalog(regionCode),regionCode);
  render();
}
host.innerHTML='<div class="skeleton" style="margin-top:20px"><div class="sk lg"></div><div class="sk w80"></div></div>';
load();
}
