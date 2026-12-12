import {currentUser,initials,esc,notify,post,signOutUser} from './api.js';
import {icon,openModal,closeModal,flash,takeFlash} from './ui.js';
import {getSubscription,planBadge,daysLeft} from './billing.js';

const links=[['briefing','Briefing','briefing','/briefing'],['explore','Explore','explore','/explore'],['applications','Applications','applications','/applications'],['correspondence','Correspondence','correspondence','/correspondence'],['profile','Profile','profile','/profile'],['settings','Settings','settings','/settings']];
const page=document.body.dataset.page||'briefing';
const trail={briefing:['Briefing'],explore:['Explore'],opportunity:['Explore','Opportunity'],applications:['Applications'],studio:['Applications','Studio'],correspondence:['Correspondence'],profile:['Profile'],settings:['Settings']};
const parentHref={Explore:'/explore',Applications:'/applications'};
const root=document.querySelector('#shell');
const user=await currentUser();
const name=user?.displayName||user?.email||'Your workspace';
const active=k=>page===k||(page==='studio'&&k==='applications')||(page==='opportunity'&&k==='explore');

const nav=links.map(([key,label,ic,url])=>`<a href="${url}" class="${active(key)?'active':''}" ${active(key)?'aria-current="page"':''}>${icon(ic)}<span>${label}</span></a>`).join('');
const mobile=links.map(([key,label,ic,url])=>`<a href="${url}" class="${active(key)?'active':''}" ${active(key)?'aria-current="page"':''} aria-label="${label}">${icon(ic)}<span>${key==='correspondence'?'Messages':label}</span></a>`).join('');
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
document.querySelector('#refreshPage')?.addEventListener('click',e=>{e.currentTarget.classList.add('spinning');location.reload()});
const flashed=takeFlash();if(flashed)setTimeout(()=>notify(flashed.message,flashed.kind),250);

if(!user){
  const host=document.querySelector('#page-content');
  const next=encodeURIComponent(location.pathname+location.search);
  host.innerHTML=`<div class="page-head"><div><h1>Welcome to Vardinal.</h1><p class="lede">Your career decisions deserve a considered place to live. Sign in to continue to your opportunities, applications and professional evidence.</p></div></div><div class="notice">${icon('lock')}<span>Your existing Vardinal account protects this workspace. Nothing is shown until you sign in.</span></div><p style="margin-top:20px"><a class="btn primary lg" href="/auth?mode=login&next=${next}">Continue to sign in ${icon('right')}</a></p>`;
  document.querySelector('#newAction')?.setAttribute('disabled','');
}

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
      if(selected==='prepare'){await post('/api/application-intelligence/plan',{opportunity:{title},instructions:details,destinations:[],selected_destination_url:null,form_inspected:false,screening_questions_discovered:false,candidate_context:{}});flash('Application plan created.');closeModal();location.href='/applications';return}
      if(selected==='email'){await post('/api/correspondence',{kind:'application_email',to:'',subject:title,body:details,application_id:null,source:'candidate_composed'});flash('Draft created. Add a recipient and review it before sending.');closeModal();location.href='/correspondence';return}
      if(selected==='form'&&url){await post('/api/browser/inspect',{url});flash('Form inspection completed. No fields were submitted.');closeModal();location.href='/applications';return}
      const context=selected==='screen'?{candidate_context:details}:{notes:details};
      await post('/api/work-items',{kind:KIND[selected],title,source_url:url||null,input_text:details,context,opportunity_id:null});
      closeModal();
      if(selected==='inspect'){flash('Work item created.');location.href='/explore';return}
      if(page==='applications'){flash('Work item created.');location.reload();return}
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
