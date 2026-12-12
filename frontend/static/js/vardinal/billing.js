import {get,post,esc,date,notify,notifyError} from './api.js';
import {icon,openModal,closeModal,busy,confirmDialog} from './ui.js';
import {RESOURCES,RESOURCE_ORDER,GROUPS,LIMITS,planName,region,guessRegion,REGIONS,PLANS,TRIAL_DAYS,INTERVALS,money} from './pricing-data.js';

/* ---------- Subscription state (GET /api/billing/subscription) ---------- */
let cache=null,inflight=null;
export async function getSubscription(force=false){
  if(cache&&!force)return cache;
  if(inflight&&!force)return inflight;
  inflight=get('/api/billing/subscription').then(d=>{cache=normalise(d);return cache}).catch(()=>{cache=null;return null}).finally(()=>{inflight=null});
  return inflight;
}
export const clearSubscription=()=>{cache=null};
function normalise(d){
  if(!d)return null;
  const s=d.subscription||d;
  const status=String(s.status||'none').toLowerCase();
  return {...s,status,plan_id:s.plan_id||(status==='trialing'?'trial':status==='none'||status==='expired'?'basic':null),
    entitlements:s.entitlements||s.limits||{},usage:s.usage||{}};
}
export const isPaid=s=>s&&['active','past_due'].includes(s.status)&&['plus','pro'].includes(s.plan_id);
export const daysLeft=s=>{const t=s?.trial_ends_at;if(!t)return null;const n=Math.ceil((new Date(t)-new Date())/864e5);return Math.max(0,n)};
export function planBadge(s){
  if(!s)return null;
  if(s.status==='trialing'){const d=daysLeft(s);return {tone:'warn',text:d==null?'Trial':`Trial · ${d} day${d===1?'':'s'} left`}}
  if(s.status==='past_due')return {tone:'bad',text:'Payment issue'};
  if(isPaid(s))return {tone:'good',text:planName(s.plan_id)};
  if(['expired','none','cancelled'].includes(s.status))return {tone:'neutral',text:'Basic'};
  return null;
}
/* Limit and usage for one resource. Prefers server values, falls back to plan defaults. */
export function meter(s,key){
  const u=s?.usage?.[key]||{},ent=s?.entitlements?.[key];
  const def=(LIMITS[s?.plan_id]||{})[key];
  const limit=u.limit!==undefined?u.limit:(ent!==undefined?(typeof ent==='object'?ent.limit:ent):def?.limit);
  const used=Number(u.used??0);
  return {key,used,limit,period:u.period||def?.period||'',resets_at:u.resets_at||null,remaining:limit==null?null:Math.max(0,limit-used)};
}

/* ---------- Catalog (GET /api/billing/plans?billing_country=XX) ---------- */
export async function getCatalog(country){
  try{
    const d=await get('/api/billing/plans'+(country?`?billing_country=${encodeURIComponent(country)}`:''));
    return d;
  }catch{return null}
}

/* ---------- Checkout (POST /api/billing/checkout) ---------- */
export async function startCheckout({plan_id,interval,billing_country,provider}){
  const d=await post('/api/billing/checkout',{plan_id,billing_interval:interval,billing_country,...(provider?{force_provider:provider}:{})});
  const url=d?.checkout_url||d?.url||d?.authorization_url;
  if(!url)throw new Error('Checkout could not be started. Please try again.');
  location.href=url;
}
export async function startTrial(){
  const d=await post('/api/billing/trial',{});clearSubscription();return d;
}
export async function openPortal(){
  const d=await post('/api/billing/portal',{});
  if(d?.url)window.open(d.url,'_blank','noopener');else throw new Error('The billing portal is not available right now.');
}

/* ---------- Quota errors → upgrade prompt ---------- */
/* Backend contract: HTTP 402 (or 429 for rate limits) with
   detail: {code:'quota_exceeded'|'entitlement_required', resource:'scans', limit, used, resets_at, plan_id} */
export function quotaInfo(err){
  const d=err?.data?.detail;
  if(d&&typeof d==='object'&&/^(quota_exceeded|entitlement_required|subscription_required|plan_required)$/.test(d.code||''))return d;
  if(err?.status===402)return {code:'subscription_required'};
  /* Some endpoints answer 403 with a plain message such as "You have reached your limit for AI email drafts. Upgrade to Pro for more." */
  if(err?.status===403&&/reached your limit|upgrade to|active plan|subscription/i.test(String(err.message||'')))return {code:'quota_exceeded',message:err.message};
  return null;
}
export async function openUpgrade(info={}){
  const s=await getSubscription();
  const res=RESOURCES[info.resource];
  const expired=['expired','none','cancelled'].includes(s?.status)||info.code==='subscription_required';
  const onPlus=s?.plan_id==='plus'&&isPaid(s),onPro=s?.plan_id==='pro';
  const title=expired?'Choose a plan to continue':onPro?'You’ve reached your Pro limit':'You’ve reached your limit';
  let body;
  if(expired)body='Your data is safe and still yours. Scanning, AI drafting and sending need an active plan.';
  else if(info.message&&!res)body=esc(info.message);
  else if(res){
    const reset=info.resets_at?` It resets ${esc(date(info.resets_at))}.`:'';
    body=`You’ve used ${info.used!=null?`${esc(info.used)} of ${esc(info.limit)}`:'all'} of your ${esc(res.label.toLowerCase())} (${esc(res.unit)}).${reset}`;
  }else body='This needs a higher plan.';
  const cta=onPro?`<a class="btn primary" href="/contact">Ask about custom capacity</a>`:`<a class="btn primary" href="/pricing${onPlus?'?plan=pro':''}">${expired?'See plans':onPlus?'Compare with Pro':'Choose a plan'}</a>`;
  openModal({title,size:'narrow',body:`<p class="muted" style="line-height:1.65">${body}</p>${!expired&&!onPro?`<p class="hint">Pro raises ${res?esc(res.label.toLowerCase()):'these limits'} and every other capacity.</p>`:''}`,
    foot:`<button class="btn quiet" type="button" data-close>Not now</button>${cta}`});
}

/* ---------- Usage meter markup ---------- */
export function meterRow(m){
  const R=RESOURCES[m.key];if(!R)return '';
  const unl=m.limit==null;const pct=unl?0:Math.min(100,Math.round(m.used/Math.max(1,m.limit)*100));
  const warn=!unl&&pct>=90;
  return `<div class="usage-row"><div><b>${esc(R.label)}</b><small>${esc({day:'per day',month:'per month',active:'at a time',trial:'during the trial'}[m.period]||R.unit)}</small></div><div class="usage-bar ${warn?'hot':''}" role="img" aria-label="${unl?'No limit':`${m.used} of ${m.limit} used`}"><i style="width:${pct}%"></i></div><span class="mono">${unl?'No limit':`${m.used} / ${m.limit}`}</span></div>`;
}
export {RESOURCE_ORDER,GROUPS};

/* Cancel at period end, or undo it. Shared by Settings and the workspace pricing page. */
export async function cancelPlanFlow(sub){
  const ok=await confirmDialog({title:'Cancel your plan?',danger:true,confirmLabel:'Cancel plan',cancelLabel:'Keep my plan',body:`<p>You keep full access until <b>${esc(date(sub?.current_period_end))}</b>, then move to Basic. Your data is never deleted, and you can resume any time before then.</p>`});
  if(!ok)return false;
  await post('/api/billing/cancel',{at_period_end:true});clearSubscription();return true;
}
export async function resumePlanFlow(){await post('/api/billing/resume',{});clearSubscription();return true}
