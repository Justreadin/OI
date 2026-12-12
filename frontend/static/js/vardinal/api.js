import { initializeApp, getApps, getApp } from 'https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js';
import { getAuth, onAuthStateChanged, signOut } from 'https://www.gstatic.com/firebasejs/10.14.1/firebase-auth.js';

let auth = null;
let clientConfig = null;
let hadUser = false;
let authUser = null;
let authError = null;
let resolveAuth;
const authReady = new Promise(resolve => { resolveAuth = resolve; });

async function initialiseAuth(){
  try {
    const response = await fetch('/api/v16/client-config', {credentials:'same-origin'});
    if(!response.ok) throw new Error('Firebase client configuration is unavailable.');
    const config = await response.json();
    clientConfig = config;
    const firebaseConfig = { apiKey: config.apiKey, authDomain: config.authDomain, projectId: config.projectId, appId: config.appId };
    const app = getApps().length ? getApp() : initializeApp(firebaseConfig);
    auth = getAuth(app);
    onAuthStateChanged(auth, user => { const lost = hadUser && !user; authUser = user || null; if (user) hadUser = true; resolveAuth(authUser); if (lost) endSession(); });
  } catch(error) { authError = error; resolveAuth(null); }
}
initialiseAuth();

class VardinalApiError extends Error {
  constructor(message,status=0,data=null){ super(message); this.name='VardinalApiError'; this.status=status; this.data=data; }
}
export async function getClientConfig(){ await authReady; return clientConfig; }

/* Workspace pages carry data-page. Public pages (landing, share, pricing for visitors) do not. */
const inWorkspace=()=>!!document.body?.dataset?.page;
let ending=false;
/* The session is gone or expired: sign out quietly and go to sign-in. No error logs, no toasts. */
export function endSession(){
  if(ending||!inWorkspace())return false;
  ending=true;
  try{localStorage.removeItem('vd:signedin')}catch{}
  try{if(auth)signOut(auth)}catch{}
  const next=encodeURIComponent(location.pathname+location.search);
  location.replace(`/auth?mode=login&reason=expired&next=${next}`);
  return true;
}
export async function signOutUser(){ await authReady; try{ if(auth) await signOut(auth); }catch{} try{ sessionStorage.clear(); }catch{} location.replace('/auth?mode=login'); }
export async function currentUser(){ await authReady; return authUser; }
async function idToken(forceRefresh=false){
  await authReady;
  if(!authUser){ const e=new VardinalApiError('Your session has ended. Please sign in again.',401); e.silent=endSession(); throw e; }
  return authUser.getIdToken(forceRefresh);
}

/* Turn whatever the server sent back into one readable sentence. */
function readableDetail(detail){
  if(!detail) return '';
  if(typeof detail==='string') return detail;
  if(Array.isArray(detail)) return detail.map(d=>{
    if(typeof d==='string') return d;
    const field=Array.isArray(d?.loc)?d.loc.filter(x=>x!=='body'&&x!=='query').join(' › '):'';
    const msg=d?.msg||d?.message||'';
    return field?`${field}: ${msg}`:msg;
  }).filter(Boolean).join('. ');
  if(typeof detail==='object') return detail.message||detail.detail||detail.error||'';
  return String(detail);
}
async function api(path, options={}){
  const send=async token=>{
    const headers = new Headers(options.headers || {});
    headers.set('Authorization', `Bearer ${token}`);
    const isForm = options.body instanceof FormData;
    if(options.body && !isForm && !headers.has('Content-Type')) headers.set('Content-Type','application/json');
    try{ return await fetch(path,{...options,headers,credentials:'same-origin'}); }
    catch{ throw new VardinalApiError('Vardinal could not be reached. Check your connection and try again.',0); }
  };
  let response = await send(await idToken());
  if(response.status===401){
    /* One silent retry with a fresh token. If it still fails, the session is over. */
    let fresh=null; try{ fresh=await idToken(true); }catch{}
    if(fresh) response = await send(fresh);
    if(response.status===401){ const e=new VardinalApiError('Your session has ended. Please sign in again.',401); e.silent=endSession(); throw e; }
  }
  let data=null;
  const type=response.headers.get('content-type')||'';
  if(type.includes('application/json')) data=await response.json().catch(()=>null); else data=await response.text();
  if(!response.ok){
    const detail=readableDetail(typeof data==='object'&&data?(data.detail??data.message):data);
    const fallback=response.status===403?'You do not have access to this.':response.status===404?'That record could not be found.':response.status>=500?'Something went wrong on our side. Please try again in a moment.':`The request could not be completed (${response.status}).`;
    throw new VardinalApiError(detail&&detail.length<400&&!/^<!doctype|^<html/i.test(detail)?detail:fallback,response.status,data);
  }
  return data;
}
export const get=(path)=>api(path);
export const post=(path,body)=>api(path,{method:'POST',body:body instanceof FormData?body:JSON.stringify(body??{})});
export const put=(path,body)=>api(path,{method:'PUT',body:JSON.stringify(body??{})});
export const patch=(path,body)=>api(path,{method:'PATCH',body:JSON.stringify(body??{})});
export const del=(path)=>api(path,{method:'DELETE'});
export const qs=(values)=>{const p=new URLSearchParams();Object.entries(values||{}).forEach(([k,v])=>{if(v!==undefined&&v!==null&&v!=='')p.set(k,String(v))});return p.toString()};
export const esc=(v)=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const date=(v)=>{if(!v)return 'Not specified';const d=new Date(v);return Number.isNaN(d.getTime())?String(v):new Intl.DateTimeFormat(undefined,{day:'numeric',month:'short',year:'numeric'}).format(d)};
export const initials=(v)=>String(v||'V').trim().split(/[\s@._-]+/).filter(Boolean).slice(0,2).map(x=>x[0].toUpperCase()).join('')||'V';

const GOOD=['submitted','verified','approved','sent','completed','connected','published','acknowledged','employer_acknowledged'];
const BAD=['blocked','failed','rejected','revoked','expired','disconnected'];
const WARN=['pending','draft','preparing','in_progress','unknown','needs_attention','needs_candidate_input','needs_review','review','evidence','approval','not_started'];
export const cap=(v)=>{const t=String(v??'').replaceAll('_',' ');return t.charAt(0).toUpperCase()+t.slice(1)};
export const statusBadge=(v)=>{const s=String(v||'unknown').toLowerCase();const kind=GOOD.includes(s)?'good':BAD.includes(s)?'bad':WARN.includes(s)?'warn':'neutral';return `<span class="badge ${kind}">${esc(cap(s))}</span>`};

/* Shared page chrome helpers */
export async function pageHost(){
  await authReady;
  let node=document.querySelector('#page-content');
  for(let i=0;!node&&i<200;i++){ await new Promise(r=>setTimeout(r,16)); node=document.querySelector('#page-content'); }
  return node;
}
export function notify(message,kind='success'){
  const node=document.querySelector('#toast'); if(!node) return;
  const icon=kind==='error'
    ?'<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5h.01"/></svg>'
    :'<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>';
  node.className='toast'+(kind==='error'?' error':'');
  node.innerHTML=`${icon}<span>${esc(message)}</span>`;
  requestAnimationFrame(()=>node.classList.add('show'));
  clearTimeout(window.__vdToastTimer);
  window.__vdToastTimer=setTimeout(()=>node.classList.remove('show'),kind==='error'?5600:3600);
}
/* Quota and entitlement errors open the upgrade prompt instead of a plain toast. */
export const notifyError=(error)=>{
  if(error?.silent)return;
  const d=error?.data?.detail;
  const quota=error?.status===402||(d&&typeof d==='object'&&/^(quota_exceeded|entitlement_required|subscription_required|plan_required)$/.test(d.code||''))||(error?.status===403&&/reached your limit|upgrade to|active plan/i.test(String(error?.message||'')));
  if(quota){import('./billing.js').then(b=>b.openUpgrade(b.quotaInfo(error)||{})).catch(()=>notify(error?.message||'This needs an active plan.','error'));return}
  notify(error?.message||'Something went wrong. Please try again.','error');
};
export function fail(host,error,retry){
  if(!host||error?.silent) return;
  host.innerHTML=`<div class="error" role="alert"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 3 20h18z"/><path d="M12 10v4M12 17h.01"/></svg><div><b>This could not be loaded</b>${esc(error?.message||'Something went wrong. Please try again.')}${retry?'<div><button class="btn sm" type="button" data-retry>Try again</button></div>':''}</div></div>`;
  if(retry) host.querySelector('[data-retry]')?.addEventListener('click',retry);
}
export function loading(host,label='Loading your workspace…'){
  if(host) host.innerHTML=`<div class="loading" role="status" aria-live="polite"><img src="/static/assets/brand/svg/vardinal-emblem-white.svg" alt="" width="40" height="40"><span>${esc(label)}</span></div>`;
}
