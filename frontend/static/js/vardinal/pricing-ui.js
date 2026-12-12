/* One pricing system, two presentations. These pieces are shared by the public page and the workspace page:
   the catalogue (pricing-data.js), regional resolution, entitlement differences and card markup. */
import {esc} from './api.js';
import {INTERVALS,REGIONS,LIMITS,RESOURCES,RESOURCE_ORDER,GROUPS,region,money,COUNTRY_TO_REGION,planName} from './pricing-data.js';

export const CHECK='<svg class="i sm" viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>';
export const enabledIntervals=()=>INTERVALS.filter(i=>i.enabled);
export const regionForCountry=c=>COUNTRY_TO_REGION[String(c||'').toUpperCase()]||null;

/* The server's prices (if it sent any) override the launch table for the chosen region. */
export function applyCatalog(cat,code){
  if(!(cat&&cat.plans&&cat.currency))return null;
  const base=region(cat.region||code);
  const pick=id=>{const p=cat.plans.find(x=>x.id===id);if(!p)return null;const o={};for(const k of ['monthly','quarterly','annual']){const a=p.prices?.[k];o[k]=a==null?null:(typeof a==='object'?a.amount:a)}return o};
  return {...base,currency:cat.currency,provider:cat.provider||base.provider,plus:pick('plus')||base.plus,pro:pick('pro')||base.pro};
}
export function priceOf(reg,planId,interval){
  const v=reg[planId]?.[interval];if(v==null)return null;
  const months=INTERVALS.find(i=>i.id===interval).months;
  return {total:v,totalText:money(v,reg),perText:money(Math.round(v/months*100)/100,reg)};
}
export function priceBlock(reg,planId,interval){
  const pr=priceOf(reg,planId,interval);
  if(!pr)return '<div class="price"><b>–</b></div><p class="billed">Not available for this period</p>';
  return `<div class="price"><b>${esc(pr.perText)}</b><span>/month</span></div><p class="billed">${interval==='monthly'?'Billed monthly':`${esc(pr.totalText)} billed ${interval==='annual'?'once a year':'every 3 months'}`}</p>`;
}
export function intervalBar(interval){
  return enabledIntervals().map(i=>`<button type="button" class="seg ${i.id===interval?'on':''}" role="tab" aria-selected="${i.id===interval}" data-i="${i.id}">${esc(i.label)}${i.badge?`<small>${esc(i.badge)}</small>`:''}</button>`).join('');
}
export function actionButton(c,primary){
  if(c.href)return `<a class="btn ${primary?'primary':''} lg" href="${c.href}">${esc(c.label)}</a>`;
  return `<button class="btn ${primary?'primary':''} lg" type="button" ${c.disabled?'disabled':''} data-act="${c.act||''}" data-plan="${c.plan||''}">${esc(c.label)}</button>`;
}
/* A plan card. `state` is 'current' in the workspace, otherwise empty. */
export function planCard(plan,{reg,interval,cta,state=''}){
  const trial=plan.id==='trial';
  const top=state==='current'?'<span class="ribbon-pop cur">Your plan</span>':plan.popular&&!state?'<span class="ribbon-pop">Most popular</span>':'';
  const priceHtml=trial?'<div class="price"><b>Free</b><span>for 7 days</span></div><p class="billed">No card needed. Nothing is charged automatically.</p>':priceBlock(reg,plan.id,interval);
  return `<article class="plan ${plan.popular&&!state?'popular':''} ${state==='current'?'current':''}" aria-labelledby="pl-${plan.id}">${top}<h3 id="pl-${plan.id}">${esc(plan.name)}</h3><p class="tag">${esc(plan.tagline)}</p>${priceHtml}${actionButton(cta,plan.popular&&!state)}<ul>${plan.highlights.map(h=>`<li>${CHECK}<span>${esc(h)}</span></li>`).join('')}</ul></article>`;
}
export const fmtLimit=l=>!l?'':l.limit==null?'No limit':`${l.limit.toLocaleString()}${l.period==='day'?' / day':l.period==='month'?' / month':l.period==='trial'?' total':''}`;
/* What changes between two plans, capacity by capacity. */
export function diffRows(fromId,toId){
  const A=LIMITS[fromId]||LIMITS.trial,B=LIMITS[toId];if(!B)return [];
  return RESOURCE_ORDER.map(k=>({k,label:RESOURCES[k].label,group:RESOURCES[k].group,from:fmtLimit(A[k]),to:fmtLimit(B[k]),changed:JSON.stringify(A[k])!==JSON.stringify(B[k]),up:(B[k].limit==null&&A[k].limit!=null)||(B[k].limit!=null&&A[k].limit!=null&&B[k].limit>A[k].limit)})).filter(r=>r.changed);
}
export function comparisonTable(){
  const cell=(plan,k)=>`<td>${esc(fmtLimit(LIMITS[plan][k]))}</td>`;
  return `<div class="table-wrap"><table class="cmp"><thead><tr><th scope="col">Capacity</th><th scope="col">Trial</th><th scope="col">Plus</th><th scope="col">Pro</th></tr></thead>${GROUPS.map(g=>`<tbody><tr class="grp"><th colspan="4" scope="colgroup">${esc(g)}</th></tr>${RESOURCE_ORDER.filter(k=>RESOURCES[k].group===g).map(k=>`<tr><th scope="row">${esc(RESOURCES[k].label)}</th>${cell('trial',k)}${cell('plus',k)}${cell('pro',k)}</tr>`).join('')}</tbody>`).join('')}</table></div>`;
}
