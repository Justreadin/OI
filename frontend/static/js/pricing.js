import {currentUser, esc, getClientConfig} from './vardinal/api.js';
import {getSubscription, getCatalog, startCheckout, startTrial, isPaid} from './vardinal/billing.js';
import {PLANS, TRIAL, REGIONS, region, guessRegion} from './vardinal/pricing-data.js';
import {applyCatalog, planCard, intervalBar, enabledIntervals, comparisonTable} from './vardinal/pricing-ui.js';

/* ---------- Paddle ----------------------------------------------------------------------
   Paddle.js consumes the _ptxn parameter on this page (the default payment link). It is
   initialised first, whoever is looking at the page. */
let paddleInitPromise = null;
async function initialisePaddle() {
  if (paddleInitPromise) return paddleInitPromise;
  paddleInitPromise = (async () => {
    const config = await getClientConfig();
    if (!config?.paddleClientSideToken) throw new Error('Paddle client-side token is not configured.');
    if (!window.Paddle) throw new Error('Paddle.js has not loaded.');
    if (String(config.paddleEnvironment || '').toLowerCase() === 'sandbox') window.Paddle.Environment.set('sandbox');
    window.Paddle.Initialize({token: config.paddleClientSideToken});
    return true;
  })();
  try { return await paddleInitPromise; } catch (error) { paddleInitPromise = null; throw error; }
}
initialisePaddle().catch(error => console.error('[Vardinal] Paddle initialization failed:', error));

const user = await currentUser().catch(() => null);
document.documentElement.classList.remove('app-pending');

if (user) {
  /* Signed in: the same page becomes part of the workspace. */
  document.body.removeAttribute('class');
  document.body.dataset.page = 'pricing';
  document.body.innerHTML = '<div id="shell"></div>';
  await import('./vardinal/shell.js');
  await import('./vardinal/pricing-workspace.js');
} else {
  /* ---------- Public: acquisition ---------- */
  const q = new URLSearchParams(location.search);
  const on = enabledIntervals();
  let interval = on.find(i => i.id === q.get('interval'))?.id || 'monthly';
  let regionCode = (() => { try { return localStorage.getItem('vd:region'); } catch { return null; } })() || guessRegion();
  let apiReg = null;
  const $ = s => document.querySelector(s);
  const reg = () => apiReg || region(regionCode);
  const publicCta = () => ({label: 'Start 7-day trial', href: '/auth?mode=signup'});

  async function refreshCatalog() {
    apiReg = applyCatalog(await getCatalog(regionCode), regionCode);
    render();
  }
  function render() {
    const r = reg();
    $('#plans').innerHTML = planCard(TRIAL, {reg: r, interval, cta: publicCta()}) + PLANS.map(p => planCard(p, {reg: r, interval, cta: publicCta()})).join('');
    $('#intervals').innerHTML = intervalBar(interval);
    $('#region').innerHTML = REGIONS.map(x => `<option value="${x.code}" ${x.code === regionCode ? 'selected' : ''}>${esc(x.label)} · ${x.currency}</option>`).join('');
    $('#providerNote').innerHTML = r.provider === 'paystack'
      ? `Pay in naira by card or direct debit through Paystack. <button class="btn-link" type="button" data-region="US">Prefer to pay in US dollars?</button>`
      : `Pay in ${esc(r.currency)} through Paddle, our payment partner. Tax is calculated and shown at checkout.${r.code === 'US' ? '' : ' <button class="btn-link" type="button" data-region="US">Use US dollar pricing instead</button>'}`;
    $('#cmp').innerHTML = comparisonTable();
    document.querySelectorAll('[data-i]').forEach(b => b.onclick = () => { interval = b.dataset.i; render(); });
    document.querySelectorAll('[data-region]').forEach(b => b.onclick = () => setRegion(b.dataset.region));
  }
  function setRegion(code) { regionCode = code; try { localStorage.setItem('vd:region', code); } catch {} refreshCatalog(); }
  $('#region').addEventListener('change', e => setRegion(e.target.value));
  render();
  refreshCatalog();
}
