/* Single source for plans, limits and regional launch prices on the frontend.
   The backend (GET /api/billing/plans) is authoritative and may override any value here.
   This file is also the offline fallback, so the pricing page always renders.
   Entitlements MUST be enforced server-side. Nothing here grants access. */

export const INTERVALS = [
  {id:'monthly',   label:'Monthly',  months:1,  enabled:true},
  {id:'quarterly', label:'3 months', months:3,  enabled:true, badge:'Save ~15%'},   // set enabled:false to remove
  {id:'annual',    label:'Annual',   months:12, enabled:true, badge:'2 months free'}
];

export const TRIAL_DAYS = 7;

/* amount per interval, in major units, per plan. Fixed regional prices (never live FX). */
const P=(m,q,a)=>({monthly:m,quarterly:q,annual:a});
export const REGIONS = [
  {code:'US', label:'United States and rest of world', currency:'USD', locale:'en-US', provider:'paddle',   plus:P(29,75,290),        pro:P(49,125,490)},
  {code:'GB', label:'United Kingdom',                  currency:'GBP', locale:'en-GB', provider:'paddle',   plus:P(23,59,230),        pro:P(39,99,390)},
  {code:'EU', label:'Europe (euro)',                   currency:'EUR', locale:'en-IE', provider:'paddle',   plus:P(27,69,270),        pro:P(45,115,450)},
  {code:'BR', label:'Brazil',                          currency:'BRL', locale:'pt-BR', provider:'paddle',   plus:P(99,249,990),       pro:P(169,429,1690)},
  {code:'ZA', label:'South Africa',                    currency:'ZAR', locale:'en-ZA', provider:'paddle',   plus:P(349,890,3490),     pro:P(599,1520,5990)},
  {code:'NG', label:'Nigeria',                         currency:'NGN', locale:'en-NG', provider:'paystack', plus:P(7500,19000,75000), pro:P(12500,31500,125000)},
  {code:'IN', label:'India',                           currency:'INR', locale:'en-IN', provider:'paddle',   plus:P(799,1990,7990),    pro:P(1299,3290,12990)}
];

/* Countries that map to a pricing region (everything else uses US / global USD). The backend does the real mapping. */
export const COUNTRY_TO_REGION = {
  US:'US',CA:'US',AU:'US',GB:'GB',NG:'NG',IN:'IN',BR:'BR',ZA:'ZA',
  IE:'EU',DE:'EU',FR:'EU',ES:'EU',IT:'EU',NL:'EU',BE:'EU',PT:'EU',AT:'EU',FI:'EU',GR:'EU',LU:'EU',SK:'EU',SI:'EU',EE:'EU',LV:'EU',LT:'EU',MT:'EU',CY:'EU',HR:'EU'
};
/* Display-only guess used when the API is unreachable. Never used to decide a charge. */
const TZ_TO_COUNTRY = {'Africa/Lagos':'NG','Asia/Kolkata':'IN','Asia/Calcutta':'IN','America/Sao_Paulo':'BR','Africa/Johannesburg':'ZA','Europe/London':'GB','Europe/Dublin':'IE','Europe/Berlin':'DE','Europe/Paris':'FR','Europe/Madrid':'ES','Europe/Rome':'IT','Europe/Amsterdam':'NL'};
export function guessRegion(){
  try{const c=TZ_TO_COUNTRY[Intl.DateTimeFormat().resolvedOptions().timeZone];return COUNTRY_TO_REGION[c]||'US'}catch{return 'US'}
}

/* Resources that cost money or invite abuse. Core trust features are never limited. */
export const RESOURCES = {
  scans:               {label:'Opportunity scans',            unit:'per day',   short:'scans today'},
  dream_companies:     {label:'Dream companies watched',      unit:'at a time', short:'watched'},
  ai_application_prep: {label:'AI cover-letter drafts',       unit:'per month', short:'drafts'},
  ai_screening:        {label:'AI screening answers',         unit:'per month', short:'answers'},
  ai_planning:         {label:'AI application plans',         unit:'per month', short:'plans'},
  cv_variants:         {label:'CV variants stored',           unit:'at a time', short:'CVs'},
  evidence_files:      {label:'Evidence files stored',        unit:'at a time', short:'files'},
  emails_sent:         {label:'Emails sent through Gmail',    unit:'per month', short:'emails'},
  share_links:         {label:'Active share links',           unit:'at a time', short:'links'}
};
export const RESOURCE_ORDER = Object.keys(RESOURCES);

/* null limit = not limited on that plan. 'trial' period = total across the 7-day trial. */
const L=(limit,period)=>({limit,period});
export const LIMITS = {
  trial:{scans:L(1,'day'),dream_companies:L(1,'active'),ai_application_prep:L(5,'trial'),ai_screening:L(5,'trial'),ai_planning:L(3,'trial'),cv_variants:L(2,'active'),evidence_files:L(10,'active'),emails_sent:L(5,'trial'),share_links:L(3,'active')},
  plus: {scans:L(5,'day'),dream_companies:L(10,'active'),ai_application_prep:L(30,'month'),ai_screening:L(30,'month'),ai_planning:L(15,'month'),cv_variants:L(5,'active'),evidence_files:L(50,'active'),emails_sent:L(60,'month'),share_links:L(25,'active')},
  pro:  {scans:L(15,'day'),dream_companies:L(30,'active'),ai_application_prep:L(100,'month'),ai_screening:L(100,'month'),ai_planning:L(50,'month'),cv_variants:L(25,'active'),evidence_files:L(250,'active'),emails_sent:L(300,'month'),share_links:L(100,'active')}
};

/* Included on every plan, never limited, never degraded. */
export const ALWAYS_INCLUDED = [
  'Unlimited opportunity browsing, search and details',
  'Unlimited applications and the full Application Studio',
  'Employer, eligibility and integrity checks',
  'Revision-bound approval and submission proof',
  'Professional Record, evidence versions and export',
  'Correspondence drafts linked to applications'
];

export const PLANS = [
  {id:'plus', name:'Plus', tagline:'Everything you need for a focused job search.', popular:true,
   highlights:['5 opportunity scans a day','10 dream companies watched','30 AI cover-letter drafts and 30 screening answers a month','5 CV variants and 50 evidence files','60 emails a month through Gmail']},
  {id:'pro', name:'Pro', tagline:'For intensive searches and career changes.',
   highlights:['15 opportunity scans a day','30 dream companies watched','100 AI cover-letter drafts and 100 screening answers a month','25 CV variants and 250 evidence files','300 emails a month through Gmail']}
];
export const TRIAL = {id:'trial', name:'7-day trial', tagline:'Try the full workflow. No card needed.',
  highlights:['1 opportunity scan a day','1 dream company','5 AI drafts and 5 screening answers in total','2 CV variants','Same discovery quality as paid plans']};

/* ---------- helpers ---------- */
export const region = code => REGIONS.find(r=>r.code===code)||REGIONS[0];
export function money(amount,reg){
  const r=typeof reg==='string'?region(reg):reg;
  try{return new Intl.NumberFormat(r.locale,{style:'currency',currency:r.currency,maximumFractionDigits:0,minimumFractionDigits:0}).format(amount)}
  catch{return `${r.currency} ${amount}`}
}
export function perMonth(plan,interval,reg){
  const r=typeof reg==='string'?region(reg):reg;const months=INTERVALS.find(i=>i.id===interval)?.months||1;
  return r[plan][interval]/months;
}
export const limitText=(l)=>{
  if(!l)return '';if(l.limit==null)return 'No limit';
  const per={day:'a day',month:'a month',active:'at a time',trial:'during the trial'}[l.period]||'';
  return `${l.limit.toLocaleString()} ${per}`.trim();
};
export const planName=id=>({trial:'Trial',plus:'Plus',pro:'Pro',basic:'Basic'}[id]||'Plan');
