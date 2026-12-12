import {get,post,del,esc,date,notify,notifyError} from './api.js';
import {icon,openModal,closeModal,confirmDialog,busy,emptyState} from './ui.js';

/* Share links: a controlled, expiring way to show ONE opportunity to someone outside
   your workspace. Recipients never see your profile, notes, documents or applications. */
const API='/api/discovery';
const EXPIRY=[[30,'30 days'],[90,'90 days (recommended)'],[180,'180 days'],[365,'1 year']];
/* The public URL: whatever the API returns, otherwise built from the opportunity id and token. */
export const shareUrl=(d,oppId)=>d?.url||d?.share_url||d?.link||(d?.token?`${location.origin}/share/${encodeURIComponent(oppId||d.opportunity_id||'')}/${encodeURIComponent(d.token)}`:'');
const list=d=>d?.links||d?.share_links||d?.records||(Array.isArray(d)?d:[]);

async function copy(text){
  try{await navigator.clipboard.writeText(text);notify('Link copied.');return true}
  catch{const i=document.createElement('input');i.value=text;document.body.appendChild(i);i.select();try{document.execCommand('copy');notify('Link copied.')}catch{notify('Copy the link manually.','error')}i.remove()}
}

export function openShareModal(opp){
  const title=opp.title||'this opportunity',company=opp.company||opp.employer||'';
  const modal=openModal({title:'Share this opportunity',description:`Create a secure link to <b>${esc(title)}</b>${company?` at ${esc(company)}`:''}. Anyone with the link can read the role. They cannot see anything else in your workspace.`,
    body:`<div class="share-privacy"><div><h4>They can see</h4><ul><li>Role, employer and location</li><li>The description and deadline</li><li>The original listing link</li></ul></div><div><h4>They can’t see</h4><ul class="no"><li>Your profile or CV</li><li>Your notes or applications</li><li>Anything else you’ve saved</li></ul></div></div>
<div class="field"><label for="shareExpiry">Link expires after</label><select id="shareExpiry" data-autofocus>${EXPIRY.map(([v,l])=>`<option value="${v}" ${v===90?'selected':''}>${l}</option>`).join('')}</select><span class="hint">You can revoke a link at any time.</span></div>`,
    foot:`<button class="btn quiet" type="button" data-manage>Manage shared links</button><span style="flex:1"></span><button class="btn quiet" type="button" data-close>Cancel</button><button class="btn primary" type="button" id="makeLink">${icon('send','sm')} Create link</button>`});
  if(!modal)return;
  modal.querySelector('[data-manage]').onclick=()=>{closeModal();openManageLinks()};
  modal.querySelector('#makeLink').onclick=async e=>{
    const days=Number(modal.querySelector('#shareExpiry').value)||90;
    try{
      const d=await busy(e.currentTarget,'Creating…',()=>post(`${API}/opportunities/${encodeURIComponent(opp.id||opp.opportunity_id)}/share`,{expires_in_days:days}));
      const url=shareUrl(d,opp.id||opp.opportunity_id);
      if(!url){notify('The link was created but no URL was returned. Open Manage shared links.','error');return}
      showResult(modal,url,d?.expires_at,days,title,company);
    }catch(err){notifyError(err)}
  };
}
function showResult(modal,url,expires,days,title,company){
  modal.querySelector('h2').textContent='Your link is ready';
  modal.querySelector('.modal-head p').innerHTML='Share it with a mentor, a friend or a community. It works without an account.';
  const text=`${title}${company?` at ${company}`:''} on Vardinal`;
  modal.querySelector('.modal-body').innerHTML=`<div class="share-link"><input id="shareOut" readonly value="${esc(url)}" aria-label="Share link"><button class="btn primary" type="button" id="copyBtn">${icon('check','sm')} Copy</button></div>
<p class="hint">${expires?`Expires ${esc(date(expires))}.`:`Expires in ${days} days.`} Revoke it any time from Manage shared links.</p>
<div class="cluster share-actions"><a class="btn" target="_blank" rel="noopener" href="https://wa.me/?text=${encodeURIComponent(text+' '+url)}">WhatsApp</a><a class="btn" href="mailto:?subject=${encodeURIComponent(text)}&body=${encodeURIComponent(url)}">Email</a>${navigator.share?'<button class="btn" type="button" id="nativeShare">More…</button>':''}</div>`;
  modal.querySelector('.modal-foot').innerHTML='<button class="btn quiet" type="button" data-manage>Manage shared links</button><span style="flex:1"></span><button class="btn" type="button" data-close>Done</button>';
  modal.querySelector('[data-close]').onclick=closeModal;
  modal.querySelector('[data-manage]').onclick=()=>{closeModal();openManageLinks()};
  const out=modal.querySelector('#shareOut');out.focus();out.select();
  modal.querySelector('#copyBtn').onclick=()=>copy(url);
  modal.querySelector('#nativeShare')?.addEventListener('click',()=>navigator.share({title:text,url}).catch(()=>{}));
}

export async function openManageLinks(){
  const modal=openModal({title:'Shared links',size:'wide',description:'Links you have created. Revoking a link stops it working immediately.',body:'<div class="loading" style="padding:36px"><span>Loading your links…</span></div>',foot:'<button class="btn" type="button" data-close>Close</button>'});
  if(!modal)return;
  const body=modal.querySelector('.modal-body');
  async function load(){
    try{
      const links=list(await get(`${API}/share-links`));
      body.innerHTML=links.length?`<div class="rows">${links.map(l=>{const id=l.id||l.share_id;const url=shareUrl(l,l.opportunity_id);const expired=l.status==='expired'||l.status==='revoked'||(l.expires_at&&new Date(l.expires_at)<new Date());return `<div class="row"><div class="row-main"><h4>${esc(l.title||l.opportunity_title||'Shared opportunity')}</h4><p>${l.created_at?`Created ${esc(date(l.created_at))} · `:''}${l.expires_at?`${expired?'Expired':'Expires'} ${esc(date(l.expires_at))}`:'No expiry recorded'}${l.view_count!=null?` · ${esc(l.view_count)} views`:''}</p></div><div class="row-aside"><span class="badge ${expired?'bad':'good'}">${expired?'Inactive':'Active'}</span>${url&&!expired?`<button class="btn sm" type="button" data-copy="${esc(url)}">Copy</button>`:''}<button class="btn sm danger" type="button" data-revoke="${esc(id)}" data-name="${esc(l.title||l.opportunity_title||'this link')}">Revoke</button></div></div>`}).join('')}</div>`:emptyState({title:'No shared links yet',text:'Open any opportunity and choose Share to create one.'});
      body.querySelectorAll('[data-copy]').forEach(b=>b.onclick=()=>copy(b.dataset.copy));
      body.querySelectorAll('[data-revoke]').forEach(b=>b.onclick=async()=>{
        const ok=await confirmDialog({title:'Revoke this link?',danger:true,confirmLabel:'Revoke link',body:`<p>Anyone holding the link to <b>${esc(b.dataset.name)}</b> will lose access immediately. This can’t be undone, but you can create a new link.</p>`});
        if(!ok)return;
        try{await del(`${API}/share-links/${encodeURIComponent(b.dataset.revoke)}`);notify('Link revoked.');openManageLinks()}catch(err){notifyError(err)}
      });
    }catch(err){body.innerHTML=`<div class="error" role="alert"><div><b>Your links could not be loaded</b>${esc(err.message)}</div></div>`}
  }
  load();
}
