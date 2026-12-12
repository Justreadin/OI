import {currentUser,initials,esc,notify,post,signOutUser} from './api.js';
import {icon,openModal,closeModal,flash,takeFlash,go} from './ui.js';
import {getSubscription,planBadge,daysLeft} from './billing.js';

const links=[['briefing','Briefing','briefing','/briefing'],['explore','Explore','explore','/explore'],['applications','Applications','applications','/applications'],['correspondence','Correspondence','correspondence','/correspondence'],['profile','Profile','profile','/profile'],['settings','Settings','settings','/settings']];
let page=document.body.dataset.page||'briefing';
const trail={briefing:['Briefing'],explore:['Explore'],opportunity:['Explore','Opportunity'],applications:['Applications'],studio:['Applications','Studio'],correspondence:['Correspondence'],profile:['Profile'],settings:['Settings'],pricing:['Subscription']};
const parentHref={Explore:'/explore',Applications:'/applications'};
const root=document.querySelector('#shell');
const user=await currentUser();
if(!user){location.replace('/auth?mode=login&next='+encodeURIComponent(location.pathname+location.search));await new Promise(()=>{})}
try{localStorage.setItem('vd:signedin','1')}catch{}
const name=user?.displayName||user?.email||'Your workspace';
const active=k=>page===k||(page==='studio'&&k==='applications')||(page==='opportunity'&&k==='explore');

const navHtml=(list,aria)=>list.map(([key,label,ic,url])=>`<a href="${url}" data-nav="${key}" class="${active(key)?'active':''}" ${active(key)?'aria-current="page"':''}${aria?` aria-label="${label}"`:''}>${icon(ic)}<span>${label}</span></a>`).join('');
const nav=navHtml(links);
/* Phones show five destinations. Settings lives in the account menu. */
const mobile=navHtml(links.filter(l=>l[0]!=='settings'),true);
const crumbHtml=(extra='')=>{const t=trail[page]||['Workspace'];return t.map((x,i)=>{const last=i===t.length-1&&!extra;const el=last?`<b>${esc(x)}</b>`:parentHref[x]?`<a href="${parentHref[x]}">${esc(x)}</a>`:`<span>${esc(x)}</span>`;return (i?'<span class="sep">/</span>':'')+el}).join('')+(extra?`<span class="sep">/</span><b class="truncate" style="max-width:34ch">${esc(extra)}</b>`:'')};

root.innerHTML=`<div class="app-shell">
<aside class="sidebar"><a class="brand" href="/briefing" aria-label="Vardinal home"><img src="/static/assets/brand/svg/vardinal-emblem-white.svg" alt="" width="30" height="30"><span><strong>VARDINAL</strong><small>Career intelligence</small></span></a>
<nav class="nav" aria-label="Main navigation">${nav}</nav>
<div class="sidebar-foot"><button class="account" type="button" id="accountBtn" aria-haspopup="menu" aria-expanded="false" aria-label="Account menu"><div class="avatar" aria-hidden="true">${esc(initials(name))}</div><div><b class="truncate">${esc(name.length>26?name.slice(0,24)+'…':name)}</b><small>${esc(user?.email||'Not signed in')}</small></div>${icon('chevron','sm')}</button></div></aside>
<main class="main" id="main"><header class="topbar"><div class="crumb" id="crumb" aria-label="Breadcrumb">${crumbHtml()}</div><div class="top-actions"><a class="plan-chip hidden" id="planChip" href="/pricing"></a><button class="icon-btn mobile-account" id="accountBtnM" type="button" aria-haspopup="menu" aria-expanded="false" aria-label="Account menu"><span class="avatar sm" aria-hidden="true">${esc(initials(name))}</span></button><button class="icon-btn" id="refreshPage" title="Refresh page" aria-label="Refresh page">${icon('refresh')}</button><button class="btn primary new-action" id="newAction" type="button">${icon('plus')}<span>New action</span></button></div></header>
<div class="content" id="page-content"></div></main>
<nav class="mobile-nav" aria-label="Mobile navigation">${mobile}</nav>
<div class="toast" id="toast" role="status" aria-live="polite"></div><div class="modal-backdrop" id="modal-root"></div></div>`;

document.addEventListener('vardinal:crumb',e=>{const c=document.querySelector('#crumb');if(c)c.innerHTML=crumbHtml(e.detail||'')});
document.querySelector('#refreshPage')?.addEventListener('click',e=>{const b=e.currentTarget;b.classList.add('spinning');navigate(location.pathname+location.search+location.hash,{pop:true}).finally(()=>b.classList.remove('spinning'))});
const flashed=takeFlash();if(flashed)setTimeout(()=>notify(flashed.message,flashed.kind),250);

/* ---------- New action -------------------------------------------------------- */
const CHOICES=[
  ['email','Application email','Draft a message and keep it with your correspondence.'],
  ['inspect','Inspect opportunity','Review a role and its original application route.'],
  ['form','Inspect employer form','Look at a form without submitting anything.'],
  ['screen','Screening question','Prepare an evidence-grounded answer.'],
  ['prepare','Application plan','Build a structured plan around a role.'],
  ['manual','Manual application','Record an application you are completing yourself.']
];
const DEFAULT_TITLE={email:'Application email',inspect:'Opportunity to inspect',form:'Employer application form',screen:'Screening question',prepare:'Application plan',manual:'Manual application'};
const KIND={email:'email_draft',inspect:'opportunity_inspection',form:'application_form_inspection',screen:'screening_question',prepare:'application_preparation',manual:'manual_application'};

function openNewAction(){
  const choiceList=`<div class="choices">${CHOICES.map(([k,t,d])=>`<button class="choice" type="button" data-kind="${k}"><span><b>${t}</b><small>${d}</small></span>${icon('right')}</button>`).join('')}</div>`;
  const modal=openModal({title:'What would you like to work on?',description:'Start with one clear task. You can connect it to an application later.',body:choiceList});
  if(!modal)return;
  modal.querySelectorAll('[data-kind]').forEach(btn=>btn.onclick=()=>showForm(modal,btn.dataset.kind,choiceList));
}
function showForm(modal,selected,choiceList){
  const label=CHOICES.find(c=>c[0]===selected)[1];
  const hasUrl=['inspect','form'].includes(selected);
  modal.querySelector('h2').textContent=label;
  modal.querySelector('.modal-head p').textContent=CHOICES.find(c=>c[0]===selected)[2];
  const body=modal.querySelector('.modal-body');
  body.innerHTML=`<form id="newActionForm" class="form-stack" novalidate><div class="field"><label for="actionTitle">Title</label><input id="actionTitle" name="title" required maxlength="180" value="${esc(DEFAULT_TITLE[selected])}" data-autofocus></div>${hasUrl?'<div class="field"><label for="actionUrl">Source URL <span class="opt">(optional)</span></label><input id="actionUrl" name="url" type="url" placeholder="https://"></div>':''}<div class="field"><label for="actionDetails">Notes or instructions <span class="opt">(optional)</span></label><textarea id="actionDetails" name="details" placeholder="${selected==='screen'?'Paste the screening question and any relevant context.':'Add context, instructions, or what you want to accomplish.'}"></textarea></div><div class="modal-actions" style="margin-top:4px"><button class="btn quiet" type="button" id="backChoices">${icon('left')} Back</button><button class="btn primary" type="submit">Create work item</button></div></form>`;
  const form=body.querySelector('form');
  const titleInput=form.querySelector('#actionTitle');titleInput.focus();titleInput.select();
  body.querySelector('#backChoices').onclick=()=>{modal.querySelector('h2').textContent='What would you like to work on?';modal.querySelector('.modal-head p').textContent='Start with one clear task. You can connect it to an application later.';body.innerHTML=choiceList;body.querySelectorAll('[data-kind]').forEach(b=>b.onclick=()=>showForm(modal,b.dataset.kind,choiceList))};
  form.onsubmit=async e=>{
    e.preventDefault();
    const title=titleInput.value.trim(),url=(form.querySelector('#actionUrl')?.value||'').trim(),details=form.querySelector('#actionDetails').value.trim();
    if(!title){titleInput.closest('.field').classList.add('invalid');titleInput.focus();return}
    const submit=form.querySelector('[type=submit]');submit.disabled=true;submit.textContent='Creating…';
    try{
      if(selected==='prepare'){await post('/api/application-intelligence/plan',{opportunity:{title},instructions:details,destinations:[],selected_destination_url:null,form_inspected:false,screening_questions_discovered:false,candidate_context:{}});flash('Application plan created.');closeModal();go('/applications');return}
      if(selected==='email'){await post('/api/correspondence',{kind:'application_email',to:'',subject:title,body:details,application_id:null,source:'candidate_composed'});flash('Draft created. Add a recipient and review it before sending.');closeModal();go('/correspondence');return}
      if(selected==='form'&&url){await post('/api/browser/inspect',{url});flash('Form inspection completed. No fields were submitted.');closeModal();go('/applications');return}
      const context=selected==='screen'?{candidate_context:details}:{notes:details};
      await post('/api/work-items',{kind:KIND[selected],title,source_url:url||null,input_text:details,context,opportunity_id:null});
      closeModal();
      if(selected==='inspect'){flash('Work item created.');go('/explore');return}
      if(page==='applications'){notify('Work item created.');navigate(location.pathname+location.search,{pop:true});return}
      notify('Work item created. Find it under Independent work in Applications.');
    }catch(err){notify(err.message,'error');submit.disabled=false;submit.textContent='Create work item'}
  };
}
document.querySelector('#newAction')?.addEventListener('click',openNewAction);

/* ---------- Account menu ---------------------------------------------------------- */
let menu=null;
function closeMenu(){if(!menu)return;menu.remove();menu=null;document.querySelectorAll('#accountBtn,#accountBtnM').forEach(b=>b.setAttribute('aria-expanded','false'));document.removeEventListener('keydown',onKey,true);document.removeEventListener('click',onOutside,true)}
function onKey(e){if(e.key==='Escape'){closeMenu();document.querySelector('#accountBtn')?.focus()}}
function onOutside(e){if(menu&&!menu.contains(e.target)&&!e.target.closest('#accountBtn,#accountBtnM'))closeMenu()}
function openMenu(anchor){
  if(menu){closeMenu();return}
  menu=document.createElement('div');menu.className='acct-menu';menu.setAttribute('role','menu');
  const sub=window.__vdSub,badge=planBadge(sub);
  menu.innerHTML=`<div class="acct-id"><b>${esc(name)}</b><small>${esc(user?.email||'')}</small></div><a role="menuitem" href="/settings#billing">${icon('card')} Subscription${badge?`<span class="badge ${badge.tone} acct-plan">${esc(badge.text)}</span>`:''}</a><a role="menuitem" href="/settings">${icon('settings')} Settings</a><a role="menuitem" href="/learn" target="_blank" rel="noopener">${icon('info')} Guides and help</a><hr><button role="menuitem" type="button" id="signOut">${icon('out')} Sign out</button>`;
  document.body.appendChild(menu);
  const r=anchor.getBoundingClientRect(),mobile=innerWidth<=860;
  menu.style.cssText=mobile?`top:${r.bottom+8}px;right:12px`:`left:${r.left}px;bottom:${innerHeight-r.top+8}px;width:${Math.max(r.width,230)}px`;
  anchor.setAttribute('aria-expanded','true');
  menu.querySelector('#signOut').onclick=async e=>{e.currentTarget.disabled=true;e.currentTarget.lastChild.textContent=' Signing out…';await signOutUser()};
  menu.querySelector('a')?.focus();
  document.addEventListener('keydown',onKey,true);setTimeout(()=>document.addEventListener('click',onOutside,true),0);
}
document.querySelectorAll('#accountBtn,#accountBtnM').forEach(b=>b.addEventListener('click',()=>openMenu(b)));

/* ---------- Plan awareness: chip, banner ------------------------------------------- */
if(user){
  getSubscription().then(sub=>{
    window.__vdSub=sub;if(!sub)return;
    const chip=document.querySelector('#planChip'),b=planBadge(sub);
    const needsPlan=['expired','none','cancelled'].includes(sub.status);
    if(chip&&b&&sub.status!=='active'){
      chip.className='plan-chip '+b.tone;chip.href=sub.status==='past_due'?'/settings#billing':'/pricing';
      chip.textContent=needsPlan?'Choose a plan':sub.status==='past_due'?'Fix payment':b.text+' · Choose a plan';
    }
    const msg=sub.status==='past_due'?['We couldn’t renew your plan. Update your payment method to keep access.','Update payment','/settings#billing']:needsPlan?[sub.status==='none'?'Start your 7-day trial to scan opportunities, draft with AI and send email.':'Your plan has ended. Your data is safe. Choose a plan to keep scanning, drafting and sending.','See plans','/pricing']:null;
    if(msg&&!sessionStorage.getItem('vd:banner-off')){
      const bar=document.createElement('div');bar.className='plan-banner';bar.setAttribute('role','status');
      bar.innerHTML=`<span>${esc(msg[0])}</span><a class="btn sm primary" href="${msg[2]}">${esc(msg[1])}</a><button class="icon-btn" type="button" aria-label="Dismiss">${icon('close','sm')}</button>`;
      bar.querySelector('button').onclick=()=>{sessionStorage.setItem('vd:banner-off','1');bar.remove()};
      document.querySelector('.topbar')?.after(bar);
    }
  });
}


/* ---------- Persistent shell: client-side navigation -------------------------------------
   The sidebar, top bar, account menu and plan chip stay put. Only the content area changes.
   Each page module renders into #page-content when imported; a fresh import re-runs it. */
const ROUTES={
  '/':{page:'briefing',mod:'briefing.js',css:'briefing.css',title:'Briefing'},
  '/briefing':{page:'briefing',mod:'briefing.js',css:'briefing.css',title:'Briefing'},
  '/explore':{page:'explore',mod:'explore.js',css:'explore.css',title:'Explore'},
  '/opportunity':{page:'opportunity',mod:'opportunity.js',css:'opportunity.css',title:'Opportunity'},
  '/applications':{page:'applications',mod:'applications.js',css:'applications.css',title:'Applications'},
  '/application-studio':{page:'studio',mod:'studio.js',css:'application-studio.css',title:'Application Studio'},
  '/correspondence':{page:'correspondence',mod:'correspondence.js',css:'correspondence.css',title:'Correspondence'},
  '/profile':{page:'profile',mod:'profile.js',css:'profile.css',title:'Profile'},
  '/settings':{page:'settings',mod:'settings.js',css:'settings.css',title:'Settings'},
  '/pricing':{page:'pricing',mod:'pricing-workspace.js',css:'pricing.css',title:'Subscription'}
};
const routeFor=path=>ROUTES[path.replace(/\/+$/,'')||'/'];
let navSeq=0;
function paintNav(){
  document.querySelectorAll('[data-nav]').forEach(a=>{const on=active(a.dataset.nav);a.classList.toggle('active',on);on?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current')});
  const c=document.querySelector('#crumb');if(c)c.innerHTML=crumbHtml();
}
async function ensureCss(file){
  const want='/static/css/pages/'+file;
  const links=[...document.querySelectorAll('link[rel=stylesheet][href*="/css/pages/"]')];
  let el=links.find(l=>l.getAttribute('href').split('?')[0]===want);
  if(!el){el=document.createElement('link');el.rel='stylesheet';el.href=want;document.head.appendChild(el);await new Promise(r=>{el.onload=el.onerror=r;setTimeout(r,1500)})}
  links.forEach(l=>{if(l!==el)l.remove()});
}
async function navigate(url,{replace=false,pop=false}={}){
  const u=new URL(url,location.origin);const r=routeFor(u.pathname);
  if(!r||u.origin!==location.origin){location.href=url;return}
  const target=u.pathname+u.search+u.hash;
  if(!pop){const same=u.pathname===location.pathname&&u.search===location.search;history[replace||same?'replaceState':'pushState']({},'',target)}
  const my=++navSeq;
  closeMenu();closeModal();
  page=r.page;document.body.dataset.page=r.page;document.title=`${r.title} · Vardinal`;
  paintNav();
  const old=document.querySelector('#page-content');
  const fresh=document.createElement('div');fresh.className='content';fresh.id='page-content';
  fresh.innerHTML='<div class="loading" role="status"><img src="/static/assets/brand/svg/vardinal-emblem-white.svg" alt="" width="40" height="40"><span>Loading…</span></div>';
  old.replaceWith(fresh);
  window.scrollTo({top:0,behavior:'instant'});
  await ensureCss(r.css);
  if(my!==navSeq)return;
  try{await import(`./${r.mod}?n=${my}`)}
  catch(err){if(my===navSeq&&!err?.silent){fresh.innerHTML='<div class="error" role="alert"><div><b>This page could not be loaded</b>Please try again.<div><a class="btn sm" href="'+target+'" data-reload>Reload</a></div></div></div>'}}
  if(my===navSeq){document.querySelector('#main')?.focus?.({preventScroll:true})}
}
window.__vdRouter={navigate};
document.querySelector('#main')?.setAttribute('tabindex','-1');
document.addEventListener('click',e=>{
  if(e.defaultPrevented||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  const a=e.target.closest('a[href]');if(!a||a.hasAttribute('data-reload'))return;
  if((a.target&&a.target!=='_self')||a.hasAttribute('download'))return;
  let u;try{u=new URL(a.href,location.href)}catch{return}
  if(u.origin!==location.origin||!routeFor(u.pathname))return;
  if(u.pathname===location.pathname&&u.search===location.search&&u.hash&&a.getAttribute('href').startsWith('#'))return;
  e.preventDefault();navigate(u.pathname+u.search+u.hash);
});
window.addEventListener('popstate',()=>navigate(location.pathname+location.search+location.hash,{pop:true}));
