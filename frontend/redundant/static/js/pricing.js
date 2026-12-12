import { currentUser, esc, getClientConfig } from './vardinal/api.js';
import { getSubscription, getCatalog, startCheckout, startTrial, isPaid } from './vardinal/billing.js';
import { INTERVALS, REGIONS, PLANS, TRIAL, TRIAL_DAYS, LIMITS, RESOURCES, RESOURCE_ORDER, ALWAYS_INCLUDED, region, guessRegion, money, perMonth, limitText } from './vardinal/pricing-data.js';

const q = new URLSearchParams(location.search);
const on = INTERVALS.filter(i => i.enabled);
let interval = on.find(i => i.id === q.get('interval'))?.id || 'monthly';
let regionCode = (() => { try { return localStorage.getItem('vd:region') } catch { return null } })() || guessRegion();
let highlight = q.get('plan') || 'plus';
let user = null, sub = null, apiReg = null;

const $ = s => document.querySelector(s);
const CHECK = '<svg class="i sm" viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>';

let paddleInitPromise = null;

/* Initialize Paddle once. Paddle.js consumes the _ptxn parameter on the
   configured default payment-link page and opens the matching transaction. */
async function initialisePaddle() {
  if (paddleInitPromise) return paddleInitPromise;

  paddleInitPromise = (async () => {
    const config = await getClientConfig();

    if (!config?.paddleClientSideToken) {
      throw new Error('Paddle client-side token is not configured.');
    }
    if (!window.Paddle) {
      throw new Error('Paddle.js has not loaded.');
    }

    if (String(config.paddleEnvironment || '').toLowerCase() === 'sandbox') {
      window.Paddle.Environment.set('sandbox');
    }

    window.Paddle.Initialize({
      token: config.paddleClientSideToken
    });
    return true;
  })();

  try {
    return await paddleInitPromise;
  } catch (error) {
    paddleInitPromise = null;
    throw error;
  }
}

/* Backend prices (if available) override the launch table for the chosen region. */
async function refreshCatalog() {
  apiReg = null;
  const cat = await getCatalog(regionCode);
  if (cat && cat.plans && cat.currency) {
    const base = region(cat.region || regionCode);
    const pick = id => { const p = cat.plans.find(x => x.id === id); if (!p) return null; const o = {}; for (const k of ['monthly', 'quarterly', 'annual']) { const a = p.prices?.[k]; o[k] = a == null ? null : (typeof a === 'object' ? a.amount : a) } return o };
    apiReg = { ...base, currency: cat.currency, provider: cat.provider || base.provider, plus: pick('plus') || base.plus, pro: pick('pro') || base.pro };
  }
  render();
}
const reg = () => apiReg || region(regionCode);

function price(plan) {
  const r = reg(), v = r[plan]?.[interval];
  if (v == null) return null;
  const months = INTERVALS.find(i => i.id === interval).months;
  return { total: v, perMonth: v / months, totalText: money(v, r), perText: money(Math.round(v / months * 100) / 100, r) };
}
function cta(planId) {
  if (!user) return { label: 'Start 7-day trial', href: '/auth?mode=signup' };
  const paid = isPaid(sub);
  if (paid && sub.plan_id === planId) return { label: 'Your current plan', disabled: true };
  if (planId === 'trial') return sub?.status === 'trialing' ? { label: 'You’re on the trial', disabled: true } : sub?.status === 'none' || !sub ? { label: 'Start 7-day trial', act: 'trial' } : { label: 'Trial used', disabled: true };
  return { label: paid ? `Switch to ${planId === 'pro' ? 'Pro' : 'Plus'}` : `Choose ${planId === 'pro' ? 'Pro' : 'Plus'}`, act: 'checkout', plan: planId };
}
function card(p, isTrial) {
  const c = cta(p.id); const pr = isTrial ? null : price(p.id);
  const iv = INTERVALS.find(i => i.id === interval);
  const priceHtml = isTrial ? `<div class="price"><b>Free</b><span>for ${TRIAL_DAYS} days</span></div><p class="billed">No card needed. Nothing is charged automatically.</p>`
    : pr ? `<div class="price"><b>${esc(pr.perText)}</b><span>/month</span></div><p class="billed">${interval === 'monthly' ? 'Billed monthly' : `${esc(pr.totalText)} billed ${interval === 'annual' ? 'once a year' : 'every 3 months'}`}</p>`
      : `<div class="price"><b>–</b></div><p class="billed">Not available for this interval</p>`;
  const act = c.href ? `<a class="btn ${p.popular ? 'primary' : ''} lg" href="${c.href}">${esc(c.label)}</a>` : `<button class="btn ${p.popular ? 'primary' : ''} lg" type="button" ${c.disabled ? 'disabled' : ''} data-act="${c.act || ''}" data-plan="${c.plan || ''}">${esc(c.label)}</button>`;
  return `<article class="plan ${p.popular ? 'popular' : ''} ${highlight === p.id && !p.popular ? 'pick' : ''}" aria-labelledby="pl-${p.id}">${p.popular ? '<span class="ribbon-pop">Most popular</span>' : ''}<h3 id="pl-${p.id}">${esc(p.name)}</h3><p class="tag">${esc(p.tagline)}</p>${priceHtml}${act}<ul>${p.highlights.map(h => `<li>${CHECK}<span>${esc(h)}</span></li>`).join('')}</ul></article>`;
}
function table() {
  const cell = (plan, k) => { const l = LIMITS[plan][k]; return `<td>${l.limit == null ? 'No limit' : l.limit.toLocaleString()}${l.period === 'day' ? ' / day' : l.period === 'month' ? ' / month' : l.period === 'trial' ? ' total' : ''}</td>` };
  return `<div class="table-wrap"><table class="cmp"><thead><tr><th scope="col">Capacity</th><th scope="col">Trial</th><th scope="col">Plus</th><th scope="col">Pro</th></tr></thead><tbody>${RESOURCE_ORDER.map(k => `<tr><th scope="row">${esc(RESOURCES[k].label)}</th>${cell('trial', k)}${cell('plus', k)}${cell('pro', k)}</tr>`).join('')}</tbody></table></div>`;
}
function render() {
  const r = reg(), single = on.length > 1;
  $('#plans').innerHTML = card(TRIAL, true) + PLANS.map(p => card(p, false)).join('');
  $('#intervals').innerHTML = on.map(i => `<button type="button" class="seg ${i.id === interval ? 'on' : ''}" role="tab" aria-selected="${i.id === interval}" data-i="${i.id}">${esc(i.label)}${i.badge ? `<small>${esc(i.badge)}</small>` : ''}</button>`).join('');
  $('#region').innerHTML = REGIONS.map(x => `<option value="${x.code}" ${x.code === regionCode ? 'selected' : ''}>${esc(x.label)} · ${x.currency}</option>`).join('');
  $('#providerNote').innerHTML = r.provider === 'paystack'
    ? `Pay in naira by card or direct debit through Paystack. <button class="btn-link" type="button" data-region="US">Prefer to pay in US dollars?</button>`
    : `Pay in ${esc(r.currency)} through Paddle, our payment partner. Tax is calculated and shown at checkout.${r.code === 'US' ? '' : ' <button class="btn-link" type="button" data-region="US">Use US dollar pricing instead</button>'}`;
  $('#cmp').innerHTML = table();
  bind();
}
function bind() {
  document.querySelectorAll('[data-i]').forEach(b => b.onclick = () => { interval = b.dataset.i; render() });
  document.querySelectorAll('[data-region]').forEach(b => b.onclick = () => setRegion(b.dataset.region));
  document.querySelectorAll('[data-act]').forEach(b => b.onclick = async () => {
    const act = b.dataset.act; if (!act) return; b.disabled = true; const label = b.textContent; b.textContent = 'One moment…';
    try {
      if (act === 'trial') { await startTrial(); location.href = '/briefing' }
      else await startCheckout({ plan_id: b.dataset.plan, interval, billing_country: regionCode, billing_region: regionCode });
    } catch (e) { b.disabled = false; b.textContent = label; $('#planError').textContent = e.message || 'That didn’t work. Please try again.'; $('#planError').hidden = false }
  });
}
function setRegion(code) { regionCode = code; try { localStorage.setItem('vd:region', code) } catch { } refreshCatalog() }

$('#region').addEventListener('change', e => setRegion(e.target.value));

(async () => {
  user = await currentUser().catch(() => null);
  if (user) sub = await getSubscription();
  render();
  refreshCatalog();

  initialisePaddle().catch(error => {
    console.error('[Vardinal] Paddle initialization failed:', error);
  });
})();