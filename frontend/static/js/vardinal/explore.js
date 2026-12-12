
import {
  currentUser,
  get,
  post,
  esc,
  qs,
  statusBadge,
  fail,
  notify,
  notifyError,
  pageHost
} from './api.js';

import {
  icon,
  emptyState,
  skeletonRows,
  monogram,
  fitMeter,
  excerpt
} from './ui.js';

import {
  getSubscription,
  meter,
  openUpgrade
} from './billing.js';


const host = await pageHost();

if (await currentUser()) {

  const COUNTRIES = [
    ['', 'All countries'],
    ['NG', 'Nigeria'],
    ['GB', 'United Kingdom'],
    ['US', 'United States'],
    ['KE', 'Kenya'],
    ['GH', 'Ghana']
  ];

  const SCAN_POLL_INTERVAL = 5000;
  const SCAN_MAX_WAIT = 30 * 60 * 1000;

  let cursor = null;
  let rows = [];
  let country = '';
  let query = '';
  let hasMore = false;
  let seq = 0;
  let scanInProgress = false;

  const saved = new Set();
  const mounted = {};


  const countryName = c =>
    COUNTRIES.find(x => x[0] === c)?.[1] || c;


  // -----------------------------------------------------------
  // Opportunity cards
  // -----------------------------------------------------------

  function card(x) {

    const id = x.id || x.opportunity_id;
    const company = x.company || x.employer || 'Employer';

    const where =
      x.location ||
      x.country ||
      'Location not specified';

    const mode =
      x.workplace_type ||
      x.work_mode ||
      '';

    const desc =
      x.description ||
      x.summary ||
      '';

    const isSaved = saved.has(String(id));

    return `
      <article class="opp">
        <a
          class="opp-link"
          href="/opportunity?id=${encodeURIComponent(id)}"
          aria-label="Inspect ${esc(x.title || 'opportunity')}"
        ></a>

        ${monogram(company)}

        <div class="opp-body">
          <h3>
            ${esc(x.title || 'Untitled opportunity')}
            ${
              x.dream_company_id || x.dream_company
                ? '<span class="badge neutral plain dream-flag" title="From a company on your Dream Companies list">Dream company</span>'
                : ''
            }
          </h3>

          <div class="opp-meta">
            <span>${esc(company)}</span>
            <span>${esc(where)}</span>
            ${mode ? `<span>${esc(mode)}</span>` : ''}
          </div>

          ${
            desc
              ? `<p class="opp-desc clamp-2">${esc(excerpt(desc, 300))}</p>`
              : ''
          }

          <div class="opp-actions">
            <a
              class="btn sm primary"
              href="/opportunity?id=${encodeURIComponent(id)}"
            >
              Inspect opportunity
            </a>

            <button
              class="btn sm"
              type="button"
              data-save="${esc(id)}"
              ${isSaved ? 'disabled' : ''}
            >
              ${icon('bookmark', 'sm')}
              <span>${isSaved ? 'Saved' : 'Save'}</span>
            </button>
          </div>
        </div>

        <div class="opp-signal">
          ${x.fit_score != null ? fitMeter(x.fit_score) : ''}
          ${x.eligibility ? `<div>${statusBadge(x.eligibility)}</div>` : ''}
        </div>
      </article>
    `;
  }


  // -----------------------------------------------------------
  // Active filters
  // -----------------------------------------------------------

  function filtersHtml() {

    const active = [];

    if (query) {
      active.push(['q', `“${query}”`]);
    }

    if (country) {
      active.push(['country', countryName(country)]);
    }

    return active.length
      ? `
        <div class="active-filters" aria-label="Active filters">
          ${active.map(([k, label]) => `
            <button
              class="chip on"
              type="button"
              data-clear="${k}"
            >
              ${esc(label)}
              ${icon('close')}
            </button>
          `).join('')}

          <button
            class="btn-link"
            type="button"
            data-clear="all"
          >
            Clear all
          </button>
        </div>
      `
      : '';
  }


  function paintMeta(extra = '') {

    const count = document.querySelector('#count');

    if (count) {
      count.textContent =
        extra ||
        `${rows.length} ${rows.length === 1
          ? 'opportunity'
          : 'opportunities'
        } loaded`;
    }

    const filters = document.querySelector('#filters');

    if (filters) {
      filters.innerHTML = filtersHtml();
    }
  }


  // -----------------------------------------------------------
  // Load opportunities
  // -----------------------------------------------------------

  async function load(reset = true) {

    const mine = ++seq;

    const results = document.querySelector('#results');
    const more = document.querySelector('#more');

    if (!results || !more) return;

    if (reset) {

      cursor = null;
      rows = [];

      results.innerHTML = skeletonRows(4);

      results.setAttribute('aria-busy', 'true');

      paintMeta('Searching…');

      more.classList.add('hidden');

    } else {

      more.disabled = true;
      more.textContent = 'Loading…';
    }

    try {

      const data = await get(
        '/api/discovery/opportunities?' +
        qs({
          limit: 30,
          cursor,
          query,
          country_code: country
        })
      );

      if (mine !== seq) return;

      rows.push(...(data.opportunities || []));

      cursor = data.next_cursor || null;

      hasMore = !!data.has_more;

      results.innerHTML = rows.length
        ? rows.map(card).join('')
        : emptyState({
            title: 'No opportunities matched',
            text:
              query || country
                ? 'Try a broader search or remove a filter.'
                : 'No opportunities are available right now. Check back soon.',
            action:
              query || country
                ? '<button class="btn" type="button" data-clear="all">Clear filters</button>'
                : ''
          });

      more.classList.toggle('hidden', !hasMore);

      paintMeta();

    } catch (e) {

      if (mine !== seq) return;

      fail(results, e, () => load(reset));

      paintMeta('Could not load results');

    } finally {

      if (mine === seq) {
        results.setAttribute('aria-busy', 'false');

        more.disabled = false;
        more.textContent = 'Load more opportunities';
      }
    }
  }


  // -----------------------------------------------------------
  // Page layout
  // -----------------------------------------------------------

  host.innerHTML = `
    <div class="page-head">
      <div>
        <div class="eyebrow">Opportunity intelligence</div>
        <h1>Explore</h1>
        <p class="lede">
          Discover opportunities, inspect their source and understand
          the route into the application process.
        </p>
      </div>

      <div class="page-actions">
        <button class="btn" id="manageShares" type="button">
          ${icon('send', 'sm')}
          Shared links
        </button>
      </div>
    </div>

    <div
      class="tabs explore-tabs"
      role="tablist"
      aria-label="Explore sections"
    >
      <button
        class="tab"
        role="tab"
        data-view="jobs"
        aria-selected="true"
      >
        Jobs
      </button>

      <button
        class="tab"
        role="tab"
        data-view="companies"
        aria-selected="false"
      >
        Companies
      </button>

      <button
        class="tab"
        role="tab"
        data-view="dream"
        aria-selected="false"
      >
        Dream companies
      </button>
    </div>

    <div id="jobsView">

      <div class="scan-bar">
        <div>
          <b>Scan for new roles</b>
          <small id="scanNote" class="quiet">
            Checking your allowance…
          </small>
        </div>

        <button
          class="btn"
          id="scanBtn"
          type="button"
        >
          Scan opportunities
        </button>
      </div>

      <div class="finder" role="search">

        <div class="search-input">
          <label class="sr-only" for="q">
            Search roles, employers or skills
          </label>

          ${icon('explore')}

          <input
            id="q"
            type="search"
            placeholder="Search roles, employers or skills"
            autocomplete="off"
          >
        </div>

        <div
          class="chips"
          role="group"
          aria-label="Country"
        >
          ${COUNTRIES.map(([c, label]) => `
            <button
              class="chip"
              type="button"
              data-country="${c}"
              aria-pressed="${c === ''}"
            >
              ${esc(label)}
            </button>
          `).join('')}
        </div>

      </div>

      <div class="results-bar">
        <div>
          <h2 class="results-title">Opportunity feed</h2>
          <p
            id="count"
            class="quiet small"
            aria-live="polite"
          >
            Loading
          </p>
        </div>

        <div id="filters"></div>
      </div>

      <div
        class="feed"
        id="results"
        aria-busy="false"
      >
        ${skeletonRows(4)}
      </div>

      <div class="feed-more">
        <button
          class="btn hidden"
          id="more"
          type="button"
        >
          Load more opportunities
        </button>
      </div>

    </div>

    <div id="companiesView" class="hidden"></div>
    <div id="dreamView" class="hidden"></div>
    <div id="companyRolesView" class="hidden"></div>
  `;


  // -----------------------------------------------------------
  // Search and filters
  // -----------------------------------------------------------

  const input = document.querySelector('#q');

  let timer;

  input.addEventListener('input', () => {

    clearTimeout(timer);

    timer = setTimeout(() => {

      query = input.value.trim();

      load();

    }, 380);
  });


  input.addEventListener('keydown', e => {

    if (e.key === 'Enter') {

      clearTimeout(timer);

      query = input.value.trim();

      load();
    }
  });


  document.querySelector('.chips').addEventListener('click', e => {

    const button = e.target.closest('[data-country]');

    if (!button) return;

    country = button.dataset.country;

    document.querySelectorAll('[data-country]').forEach(item => {
      item.setAttribute(
        'aria-pressed',
        String(item === button)
      );
    });

    load();
  });


  document.querySelector('#more').onclick = () => {

    if (!hasMore) return;

    load(false);
  };


  host.addEventListener('click', e => {

    const clear = e.target.closest('[data-clear]');

    if (!clear) return;

    if (clear.dataset.clear !== 'country') {

      query = '';

      input.value = '';
    }

    if (clear.dataset.clear !== 'q') {

      country = '';

      document.querySelectorAll('[data-country]').forEach(item => {

        item.setAttribute(
          'aria-pressed',
          String(item.dataset.country === '')
        );
      });
    }

    load();
  });


  // -----------------------------------------------------------
  // Save opportunities
  // -----------------------------------------------------------

  document.querySelector('#results').addEventListener(
    'click',
    async e => {

      const button = e.target.closest('[data-save]');

      if (!button) return;

      if (button.disabled) return;

      button.disabled = true;

      try {

        await post(
          `/api/opportunities/${encodeURIComponent(button.dataset.save)}/save`,
          {
            notes: '',
            disposition: 'saved',
            track: ''
          }
        );

        saved.add(String(button.dataset.save));

        const label = button.querySelector('span');

        if (label) {
          label.textContent = 'Saved';
        }

        notify('Opportunity saved to your workspace.');

      } catch (err) {

        notifyError(err);

        button.disabled = false;
      }
    }
  );


  // -----------------------------------------------------------
  // Shared links
  // -----------------------------------------------------------

  document.querySelector('#manageShares').onclick = async () => {

    try {

      const { openManageLinks } = await import('./shareLinks.js');

      openManageLinks();

    } catch (err) {

      notifyError(err);
    }
  };


  // -----------------------------------------------------------
  // Discovery scan allowance
  // -----------------------------------------------------------

  function untilText(t) {

    if (!t) return '';

    const ms = new Date(t) - new Date();

    if (ms <= 0) return 'shortly';

    const hours = Math.floor(ms / 36e5);

    const minutes = Math.round(
      ms % 36e5 / 6e4
    );

    return hours
      ? `${hours}h ${minutes}m`
      : `${minutes}m`;
  }


  async function paintScan(force = false) {

    const button = document.querySelector('#scanBtn');
    const note = document.querySelector('#scanNote');

    if (!button || !note) return;

    try {

      const sub = await getSubscription(force);

      if (!button.isConnected || !note.isConnected) return;

      if (!sub) {

        button.dataset.locked = '';
        button.disabled = false;

        note.textContent =
          'Search the roles Vardinal has already found, or scan for new ones.';

        return;
      }

      const usage = meter(sub, 'scans');

      const noPlan = [
        'expired',
        'none',
        'cancelled'
      ].includes(sub.status);

      if (noPlan || usage.limit === 0) {

        note.textContent =
          'Scanning needs an active plan. You can still browse everything already found.';

        button.dataset.locked = '1';
        button.disabled = false;

        return;
      }

      button.dataset.locked = '';

      if (usage.limit == null) {

        button.disabled = false;

        note.textContent = 'Scan whenever you like.';

        return;
      }

      if (usage.remaining === 0) {

        note.textContent =
          `Next scan available in ${untilText(usage.resets_at) || 'a day'}. You can still browse everything already found.`;

        button.disabled = true;

        return;
      }

      button.disabled = false;

      note.textContent =
        `${usage.remaining} of ${usage.limit} scan${usage.limit === 1 ? '' : 's'} left today`;

    } catch (err) {

      console.error('Could not refresh scan allowance:', err);

      if (button.isConnected && note.isConnected) {

        button.dataset.locked = '';
        button.disabled = false;

        note.textContent =
          'Could not refresh your scan allowance. Please try again.';
      }
    }
  }


  // -----------------------------------------------------------
  // Manual discovery request lifecycle
  // -----------------------------------------------------------

  function scanStatus(data) {

    return String(
      data?.status ||
      data?.request?.status ||
      ''
    ).toLowerCase();
  }


  function scanPayload(data) {

    return data?.request || data || {};
  }


  async function waitForDiscoveryRequest(requestId) {

    const startedAt = Date.now();

    while (Date.now() - startedAt < SCAN_MAX_WAIT) {

      await new Promise(resolve =>
        setTimeout(resolve, SCAN_POLL_INTERVAL)
      );

      const response = await get(
        `/api/discovery/run/${encodeURIComponent(requestId)}`
      );

      const data = scanPayload(response);

      const status = scanStatus(data);

      if (status === 'completed') {

        return {
          ...data,
          status
        };
      }

      if (
        status === 'failed' ||
        status === 'rejected'
      ) {

        const message =
          data.error ||
          data.message ||
          `Discovery request ${status}.`;

        throw new Error(message);
      }

      if (
        status === 'queued' ||
        status === 'running' ||
        status === 'billing_pending'
      ) {

        const note = document.querySelector('#scanNote');

        if (note) {

          note.textContent =
            status === 'queued'
              ? 'Your scan is queued. Vardinal will start processing it shortly.'
              : status === 'running'
                ? 'Vardinal is scanning for opportunities…'
                : 'Confirming your scan allowance…';
        }

        continue;
      }

      throw new Error(
        'Vardinal returned an unrecognised discovery request status.'
      );
    }

    return {
      timedOut: true
    };
  }


  async function submitDiscoveryRequest() {

    return post(
      '/api/discovery/run',
      {
        query: query || null,
        country_code: country || null
      }
    );
  }


  // -----------------------------------------------------------
  // Manual scan button
  // -----------------------------------------------------------

  document.querySelector('#scanBtn').onclick = async e => {

    const button = e.currentTarget;

    if (scanInProgress) return;

    if (button.dataset.locked === '1') {

      openUpgrade({
        code: 'subscription_required'
      });

      return;
    }

    if (button.disabled) return;

    scanInProgress = true;

    button.disabled = true;

    const originalLabel = button.textContent;

    button.textContent = 'Submitting scan…';

    try {

      const submission = await submitDiscoveryRequest();

      const requestId =
        submission?.request_id ||
        submission?.id ||
        submission?.request?.request_id ||
        submission?.request?.id;

      if (!requestId) {

        const newCount =
          submission?.new_count ??
          submission?.new_opportunities ??
          submission?.created;

        notify(
          newCount != null
            ? `Scan finished. ${newCount} new role${newCount === 1 ? '' : 's'} found.`
            : 'Scan request submitted.'
        );

        await load();

        return;
      }

      button.textContent = 'Scan queued…';

      const result = await waitForDiscoveryRequest(requestId);

      if (result.timedOut) {

        notify(
          'Your scan is still processing in the background. You can continue browsing opportunities.'
        );

        return;
      }

      const newCount =
        result.new_count ??
        result.new_opportunities ??
        result.created ??
        0;

      notify(
        `Scan finished. ${newCount} new role${newCount === 1 ? '' : 's'} found.`
      );

      await load();

    } catch (err) {

      notifyError(err);

    } finally {

      button.textContent = originalLabel;

      scanInProgress = false;

      try {

        await paintScan(true);

      } catch (err) {

        console.error('Could not refresh scan allowance:', err);

        button.disabled = false;
      }
    }
  };


  paintScan();


  // -----------------------------------------------------------
  // Explore tabs
  // -----------------------------------------------------------

  async function setView(v) {

    const isCompanyRoles = v === 'company-roles';

    document.querySelectorAll('.explore-tabs .tab').forEach(tab => {

      tab.setAttribute(
        'aria-selected',
        String(tab.dataset.view === v)
      );
    });

    for (const [key, id] of [
      ['jobs', '#jobsView'],
      ['companies', '#companiesView'],
      ['dream', '#dreamView'],
      ['company-roles', '#companyRolesView']
    ]) {

      document.querySelector(id).classList.toggle(
        'hidden',
        key !== v
      );
    }

    const params = new URLSearchParams(location.search);

    if (v === 'jobs') {

      params.delete('view');
      params.delete('company');
      params.delete('company_id');

      const search = params.toString();

      history.replaceState(
        {},
        '',
        location.pathname + (search ? `?${search}` : '')
      );

      return;
    }

    params.set('view', v);

    if (v !== 'dream') {
      params.delete('company');
    }

    if (!isCompanyRoles) {
      params.delete('company_id');
    }

    history.replaceState(
      {},
      '',
      location.pathname + '?' + params.toString()
    );


    // ---------------------------------------------------------
    // Candidate-private company roles page
    // ---------------------------------------------------------

    if (isCompanyRoles) {

      const companyId = params.get('company_id');

      const rolesRoot = document.querySelector(
        '#companyRolesView'
      );

      if (!companyId) {

        rolesRoot.innerHTML = emptyState({
          title: 'Company not specified',
          text: 'Return to Companies and select an employer.'
        });

        return;
      }

      try {

        const { mountCompanyRoles } = await import(
          './companyRoles.js'
        );

        await mountCompanyRoles(
          rolesRoot,
          companyId
        );

      } catch (err) {

        fail(rolesRoot, err);

      }

      return;
    }


    // ---------------------------------------------------------
    // Dream Companies and Companies sections
    // ---------------------------------------------------------

    if (!mounted[v]) {

      const root = document.querySelector(
        v === 'dream'
          ? '#dreamView'
          : '#companiesView'
      );

      try {

        if (v === 'dream') {

          const { mountDream } = await import('./dream.js');

          await mountDream(root);

        } else if (v === 'companies') {

          const { mountCompanies } = await import('./companies.js');

          await mountCompanies(root);
        }

        mounted[v] = true;

      } catch (err) {

        fail(root, err);

      }
    }
  }


  document.querySelector('.explore-tabs').addEventListener(
    'click',
    e => {

      const tab = e.target.closest('.tab');

      if (tab) {
        setView(tab.dataset.view);
      }
    }
  );


  // -----------------------------------------------------------
  // Initial page load
  // -----------------------------------------------------------

  load();

  const initialView = new URLSearchParams(
    location.search
  ).get('view');

  if (
    initialView === 'dream' ||
    initialView === 'companies' ||
    initialView === 'company-roles'
  ) {

    setView(initialView);
  }
}
