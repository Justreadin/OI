import {esc} from './api.js';
export {safeHtml,toPlainText,excerpt,normalise,humanize} from './richtext.js';

/* ---------- Icons ---------------------------------------------------------- */
const PATHS={
  briefing:'<path d="M5 4h11a2 2 0 0 1 2 2v13a1 1 0 0 1-1 1H7a2 2 0 0 1-2-2z"/><path d="M9 8.5h6M9 12h6M9 15.5h3"/>',
  explore:'<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
  applications:'<rect x="3.5" y="7" width="17" height="12" rx="2"/><path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7M3.5 12.5h17"/>',
  correspondence:'<rect x="3.5" y="5.5" width="17" height="13" rx="2"/><path d="m4 7 8 6 8-6"/>',
  profile:'<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20c.6-3.6 3.4-5.5 7-5.5s6.4 1.9 7 5.5"/>',
  settings:'<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  refresh:'<path d="M20 11a8 8 0 0 0-14-4.5L4 9"/><path d="M4 4v5h5"/><path d="M4 13a8 8 0 0 0 14 4.5L20 15"/><path d="M20 20v-5h-5"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
  close:'<path d="M6 6l12 12M18 6 6 18"/>',
  right:'<path d="M5 12h14M13 6l6 6-6 6"/>',
  left:'<path d="M19 12H5M11 6l-6 6 6 6"/>',
  up_right:'<path d="M7 17 17 7M8 7h9v9"/>',
  check:'<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  alert:'<path d="M12 4 3 20h18z"/><path d="M12 10v4M12 17h.01"/>',
  lock:'<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  bookmark:'<path d="M7 4h10v16l-5-3.5L7 20z"/>',
  file:'<path d="M7 3h7l5 5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5"/>',
  send:'<path d="m4 12 16-8-6 16-3-7z"/>',
  calendar:'<rect x="4" y="5.5" width="16" height="14" rx="2"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/>',
  edit:'<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  chevron:'<path d="m7 15 5-5 5 5"/>',
  bell:'<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
  out:'<path d="M9 4H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h3"/><path d="M16 8l4 4-4 4M20 12H10"/>',
  card:'<rect x="3.5" y="6" width="17" height="12" rx="2"/><path d="M3.5 10h17"/>',
  layers:'<path d="m12 4 9 5-9 5-9-5z"/><path d="m3 14 9 5 9-5"/>'
};
export const icon=(name,cls='')=>`<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${PATHS[name]||''}</svg>`;

/* ---------- Dates ----------------------------------------------------------- */
export function greeting(now=new Date()){const h=now.getHours();return h<5?'Working late':h<12?'Good morning':h<18?'Good afternoon':'Good evening'}
export const longToday=()=>new Intl.DateTimeFormat(undefined,{weekday:'long',day:'numeric',month:'long'}).format(new Date());
export function dayParts(v){const d=new Date(v);if(Number.isNaN(d.getTime()))return{day:'–',mon:''};return{day:String(d.getDate()),mon:new Intl.DateTimeFormat(undefined,{month:'short'}).format(d)}}
export function relativeDays(v){
  const d=new Date(v);if(Number.isNaN(d.getTime()))return '';
  const start=x=>{const t=new Date(x);t.setHours(0,0,0,0);return t.getTime()};
  const n=Math.round((start(d)-start(new Date()))/86400000);
  if(n===0)return 'Today';if(n===1)return 'Tomorrow';if(n===-1)return 'Yesterday';
  return n>0?`In ${n} days`:`${Math.abs(n)} days ago`;
}

/* ---------- Reusable fragments ---------------------------------------------- */
export const emptyState=({title,text,action=''})=>`<div class="empty"><img src="/static/assets/brand/svg/vardinal-emblem-white.svg" alt="" width="34" height="34"><h4>${esc(title)}</h4>${text?`<p>${text}</p>`:''}${action}</div>`;
export const skeletonRows=(n=4)=>`<div class="skeleton" aria-hidden="true">${Array.from({length:n},()=>'<div class="sk-row"><div class="sk-box"></div><div class="skeleton"><div class="sk md w60"></div><div class="sk w80"></div><div class="sk w40"></div></div></div>').join('')}</div>`;
export const skeletonBlock=()=>`<div class="skeleton" aria-hidden="true"><div class="sk lg"></div><div class="sk w80"></div><div class="sk w60"></div></div>`;
export const monogram=(name)=>`<span class="monogram" aria-hidden="true">${esc(String(name||'?').trim().slice(0,1).toUpperCase()||'?')}</span>`;
export const fitMeter=(score)=>{const n=Math.max(0,Math.min(100,Number(score)));if(!Number.isFinite(n))return '';return `<div class="fit" title="Recorded fit score"><b>${Math.round(n)}</b><i style="--v:${n}%"></i><small>Fit score</small></div>`};

/* ---------- Modal ------------------------------------------------------------ */
const FOCUSABLE='a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
let active=null;

export function closeModal(){
  if(!active) return;
  const {root,returnTo,onClose,keyHandler}=active;
  document.removeEventListener('keydown',keyHandler,true);
  root.classList.remove('open');root.innerHTML='';
  document.body.style.overflow='';
  active=null;
  if(returnTo&&document.contains(returnTo))returnTo.focus({preventScroll:true});
  onClose?.();
}

/* openModal({title, description, body, foot, size, labelledBy}) -> modal element */
export function openModal({title='',description='',body='',foot='',size='',onClose}={}){
  const root=document.querySelector('#modal-root');
  if(!root) return null;
  if(active) closeModal();
  const id='modalTitle';
  root.innerHTML=`<section class="modal ${size}" role="dialog" aria-modal="true" aria-labelledby="${id}"><header class="modal-head"><div><h2 id="${id}">${esc(title)}</h2>${description?`<p>${description}</p>`:''}</div><button class="icon-btn" type="button" data-close aria-label="Close">${icon('close')}</button></header><div class="modal-body">${body}</div>${foot?`<footer class="modal-foot">${foot}</footer>`:''}</section>`;
  const modal=root.firstElementChild;
  const keyHandler=e=>{
    if(e.key==='Escape'){e.stopPropagation();closeModal();return}
    if(e.key!=='Tab')return;
    const nodes=[...modal.querySelectorAll(FOCUSABLE)].filter(n=>n.offsetParent!==null);
    if(!nodes.length)return;
    const first=nodes[0],last=nodes[nodes.length-1];
    if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus()}
    else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus()}
  };
  active={root,returnTo:document.activeElement,onClose,keyHandler};
  document.addEventListener('keydown',keyHandler,true);
  root.onclick=e=>{if(e.target===root)closeModal()};
  modal.querySelectorAll('[data-close]').forEach(b=>b.addEventListener('click',closeModal));
  root.classList.add('open');
  document.body.style.overflow='hidden';
  const first=modal.querySelector('[data-autofocus]')||modal.querySelector('.modal-body '+FOCUSABLE.split(',').join(',.modal-body '))||modal.querySelector('[data-close]');
  requestAnimationFrame(()=>first?.focus({preventScroll:true}));
  return modal;
}

/* confirmDialog -> Promise<boolean>. Explains the consequence before the action. */
export function confirmDialog({title,body,confirmLabel='Confirm',cancelLabel='Cancel',danger=false}){
  return new Promise(resolve=>{
    let settled=false;
    const finish=v=>{if(settled)return;settled=true;closeModal();resolve(v)};
    const modal=openModal({title,size:'narrow',body:`<div class="muted" style="line-height:1.65">${body}</div>`,foot:`<button class="btn quiet" type="button" data-cancel>${esc(cancelLabel)}</button><button class="btn ${danger?'danger':'primary'}" type="button" data-confirm data-autofocus>${esc(confirmLabel)}</button>`,onClose:()=>{if(!settled){settled=true;resolve(false)}}});
    if(!modal){resolve(window.confirm(title));return}
    modal.querySelector('[data-cancel]').onclick=()=>finish(false);
    modal.querySelector('[data-confirm]').onclick=()=>finish(true);
  });
}

/* Disable a button while an async action runs, restoring it afterwards. */
export async function busy(button,label,work){
  if(!button)return work();
  const original=button.innerHTML;button.disabled=true;button.setAttribute('aria-busy','true');
  if(label)button.textContent=label;
  try{return await work()}finally{button.disabled=false;button.removeAttribute('aria-busy');button.innerHTML=original}
}

/* Messages that must survive a page change (toasts are lost on navigation). */
export const flash=(message,kind='success')=>{try{sessionStorage.setItem('vd:flash',JSON.stringify({message,kind}))}catch{}};
export const takeFlash=()=>{try{const v=sessionStorage.getItem('vd:flash');if(!v)return null;sessionStorage.removeItem('vd:flash');return JSON.parse(v)}catch{return null}};
/* Let a page name the record being viewed in the top-bar breadcrumb. */
export const setCrumb=(label)=>document.dispatchEvent(new CustomEvent('vardinal:crumb',{detail:label}));

/* Render an unknown-but-readable record: scalar fields as a list, plus the first list found. */
export function factsHtml(obj,{max=8,skip=[]}={}){
  const o=obj||{};const hide=new Set(['id','status_code',...skip]);
  const rows=Object.entries(o).filter(([k,v])=>!hide.has(k)&&v!==null&&v!==''&&typeof v!=='object').slice(0,max);
  const listEntry=Object.entries(o).find(([,v])=>Array.isArray(v)&&v.length);
  const nice=k=>esc(String(k).replaceAll('_',' '));
  const items=listEntry?listEntry[1].slice(0,10).map(x=>typeof x==='string'?x:(x.label||x.title||x.name||x.rule||x.signal||x.message||x.description||'')).filter(Boolean):[];
  return `${rows.length?`<dl class="kv tight">${rows.map(([k,v])=>`<dt>${nice(k)}</dt><dd>${esc(String(v))}</dd>`).join('')}</dl>`:''}${items.length?`<ul class="facts-list">${items.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:''}`||'';
}

/* In-app navigation. Uses the persistent shell's router when present, otherwise a normal page load. */
export function go(url){if(window.__vdRouter?.navigate)window.__vdRouter.navigate(url);else location.href=url}
