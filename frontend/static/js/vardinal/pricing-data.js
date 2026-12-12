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

/* Resources that cost money or invite abuse, each mapped to the backend endpoint that must enforce it.
   Core trust features and a user's own data are never limited. */
export const RESOURCES = {
  scans:               {group:'Discovery',          label:'Discovery scans',               unit:'per day',   endpoint:'POST /api/discovery/run'},
  site_scans:          {group:'Discovery',          label:'Company site scans',            unit:'per month', endpoint:'POST /api/discovery/opportunities/scan-company'},
  dream_companies:     {group:'Discovery',          label:'Dream companies watched',       unit:'at a time', endpoint:'POST /api/dream-companies'},
  share_links:         {group:'Discovery',          label:'Active share links',            unit:'at a time', endpoint:'POST /api/discovery/opportunities/{id}/share'},
  browser_inspections: {group:'Application Studio', label:'Employer form inspections',     unit:'per month', endpoint:'POST /api/browser/inspect'},
  ai_application_prep: {group:'Application Studio', label:'AI cover-letter drafts',        unit:'per month', endpoint:'POST /api/applications/{id}/cover-letter/draft'},
  ai_screening:        {group:'Application Studio', label:'AI screening answers',          unit:'per month', endpoint:'POST /api/applications/{id}/screening-answers/{id}/generate'},
  ai_planning:         {group:'Application Studio', label:'AI application plans',          unit:'per month', endpoint:'POST /api/applications/{id}/plan'},
  ai_assessments:      {group:'Application Studio', label:'AI assessments',                unit:'per month', endpoint:'POST /api/assessments'},
  ai_email_drafts:     {group:'Application Studio', label:'AI email drafts',               unit:'per month', endpoint:'POST /api/applications/{id}/email-draft'},
  profile_records:     {group:'Profile & evidence', label:'Professional Record entries',   unit:'at a time', endpoint:'POST /api/workspace/profile-records'},
  cv_variants:         {group:'Profile & evidence', label:'CV variants stored',            unit:'at a time', endpoint:'POST /api/workspace/evidence-assets (category cv)'},
  evidence_files:      {group:'Profile & evidence', label:'Evidence files stored',         unit:'at a time', endpoint:'POST /api/workspace/evidence-assets'},
  emails_sent:         {group:'Correspondence',     label:'Emails sent through Gmail',     unit:'per month', endpoint:'POST /api/integrations/gmail/send and /api/correspondence/{id}/send'}
};
export const RESOURCE_ORDER = Object.keys(RESOURCES);
export const GROUPS = ['Discovery','Application Studio','Profile & evidence','Correspondence'];

/* null limit = not limited on that plan. 'trial' period = total across the 7-day trial. */
const L=(limit,period)=>({limit,period});
export const LIMITS = {
  trial:{scans:L(1,'day'),site_scans:L(3,'trial'),dream_companies:L(1,'active'),share_links:L(3,'active'),browser_inspections:L(3,'day'),ai_application_prep:L(5,'trial'),ai_screening:L(5,'trial'),ai_planning:L(3,'trial'),ai_assessments:L(5,'trial'),ai_email_drafts:L(3,'trial'),profile_records:L(5,'active'),cv_variants:L(3,'active'),evidence_files:L(10,'active'),emails_sent:L(3,'trial')},
  plus: {scans:L(5,'day'),site_scans:L(15,'month'),dream_companies:L(10,'active'),share_links:L(25,'active'),browser_inspections:L(25,'month'),ai_application_prep:L(30,'month'),ai_screening:L(30,'month'),ai_planning:L(15,'month'),ai_assessments:L(30,'month'),ai_email_drafts:L(10,'month'),profile_records:L(50,'active'),cv_variants:L(10,'active'),evidence_files:L(50,'active'),emails_sent:L(50,'month')},
  pro:  {scans:L(15,'day'),site_scans:L(50,'month'),dream_companies:L(30,'active'),share_links:L(100,'active'),browser_inspections:L(100,'month'),ai_application_prep:L(100,'month'),ai_screening:L(100,'month'),ai_planning:L(50,'month'),ai_assessments:L(100,'month'),ai_email_drafts:L(50,'month'),profile_records:L(null,'active'),cv_variants:L(20,'active'),evidence_files:L(250,'active'),emails_sent:L(250,'month')}
};

/* Included on every plan: architectural invariants, never gated, never degraded. */
export const ALWAYS_INCLUDED = [
  'Unlimited opportunity search and browsing',
  'Unlimited applications and the full Application Studio, including manual work',
  'Manual form filling and external submission, always yours to press',
  'Immutable application revisions and exact evidence version locking',
  'Revision-bound approvals and submission proof',
  'Candidate-controlled correspondence linked to applications'
];

export const PLANS = [
  {id:'plus', name:'Plus', tagline:'Everything you need for a focused job search.', popular:true,
   highlights:['5 discovery scans a day and 15 company site scans a month','10 dream companies watched','30 AI assessments, cover letters and screening answers a month','25 employer form inspections and 10 AI email drafts a month','10 CV variants, 50 evidence files and 50 profile entries','50 emails a month through Gmail']},
  {id:'pro', name:'Pro', tagline:'For intensive searches and career changes.',
   highlights:['15 discovery scans a day and 50 company site scans a month','30 dream companies watched','100 AI assessments, cover letters and screening answers a month','100 employer form inspections and 50 AI email drafts a month','20 CV variants, 250 evidence files and unlimited profile entries','250 emails a month through Gmail']}
];
export const TRIAL = {id:'trial', name:'7-day trial', tagline:'Try the full workflow. No card needed.',
  highlights:['1 discovery scan a day and 3 company site scans','1 dream company watched','5 AI assessments, cover letters and screening answers in total','3 form inspections a day and 3 AI email drafts','3 CV variants and 10 evidence files','Same discovery and AI quality as paid plans']};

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
