import {
  get,
  esc,
  date,
  fail
} from './api.js';

import {
  icon,
  emptyState,
  skeletonRows,
  monogram,
  excerpt
} from './ui.js';


const API = '/api/discovery/companies';


function safeRoleUrl(value) {
  if (!value) return '';

  try {
    const url = new URL(String(value));

    if (url.protocol !== 'https:') {
      return '';
    }

    return url.toString();

  } catch {
    return '';
  }
}


function scalar(value) {
  if (
    typeof value === 'string' ||
    typeof value === 'number'
  ) {
    return String(value).trim();
  }

  return '';
}


function formatDate(value) {
  if (!value) return '';

  try {
    return date(value);
  } catch {
    return '';
  }
}


function roleSource(role) {
  if (Array.isArray(role.source_names)) {
    return role.source_names
      .filter(Boolean)
      .join(', ');
  }

  return scalar(role.source_names) ||
    scalar(role.source) ||
    'Company careers source';
}


function roleCard(role, companyName) {
  const title = scalar(role.title) || 'Untitled role';

  const company =
    scalar(role.company) ||
    companyName ||
    'Employer';

  const location =
    scalar(role.location) ||
    'Location not specified';

  const description =
    scalar(role.description);

  const source = roleSource(role);

  const applicationMethod =
    scalar(role.application_method);

  const publishedAt =
    formatDate(role.published_at);

  const discoveredAt =
    formatDate(
      role.first_seen_at ||
      role.discovered_at ||
      role.last_seen_at
    );

  const url = safeRoleUrl(
    role.url || role.canonical_url
  );

  return `
    <article class="opp company-role">

      ${monogram(company)}

      <div class="opp-body">

        <h3>
          ${esc(title)}
        </h3>

        <div class="opp-meta">
          <span>${esc(company)}</span>
          <span>${esc(location)}</span>
          ${source ? `<span>${esc(source)}</span>` : ''}
        </div>

        ${
          description
            ? `
              <p class="opp-desc clamp-2">
                ${esc(excerpt(description, 320))}
              </p>
            `
            : ''
        }

        <div class="opp-meta">
          <span class="badge neutral plain">
            Source observed
          </span>

          ${
            applicationMethod
              ? `<span>${esc(applicationMethod)}</span>`
              : ''
          }

          ${
            publishedAt
              ? `<span>Published ${esc(publishedAt)}</span>`
              : ''
          }

          ${
            discoveredAt
              ? `<span>First observed ${esc(discoveredAt)}</span>`
              : ''
          }
        </div>

        ${
          url
            ? `
              <div class="opp-actions">
                <a
                  class="btn sm primary"
                  href="${esc(url)}"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  View source role
                  ${icon('up_right', 'sm')}
                </a>
              </div>
            `
            : ''
        }

      </div>

    </article>
  `;
}


export async function mountCompanyRoles(root, companyId) {
  const id = String(companyId || '').trim();

  if (!id) {
    root.innerHTML = emptyState({
      title: 'Company not specified',
      text: 'Return to Companies and select an employer.'
    });

    return;
  }

  root.innerHTML = skeletonRows(4);

  try {
    const response = await get(
      `${API}/${encodeURIComponent(id)}/roles?limit=100`
    );

    const company = response?.company || {};

    const roles = Array.isArray(response?.roles)
      ? response.roles
      : [];

    const companyName =
      scalar(company.name) ||
      'Company';

    const website =
      safeRoleUrl(company.website);

    const totalActive = Number(
      response.total_active ??
      company.role_count ??
      roles.length
    );

    const lastScan =
      response.last_scan || {};

    const scanAt = formatDate(
      lastScan.at ||
      company.last_scanned_at
    );

    const discovered = Number(
      lastScan.discovered ??
      roles.length
    );

    root.innerHTML = `
      <div class="company-roles-page">

        <button
          class="btn-link back"
          type="button"
          id="backCompanies"
        >
          ${icon('left', 'sm')}
          All companies
        </button>

        <div class="dream-head">

          ${monogram(companyName)}

          <div>
            <h2>${esc(companyName)}</h2>

            <p class="quiet small">
              ${
                website
                  ? `
                    <a
                      href="${esc(website)}"
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      ${esc(company.website)}
                      ${icon('up_right', 'sm')}
                    </a>
                  `
                  : 'Company careers source'
              }
            </p>
          </div>

        </div>

        <div class="section-head">
          <div>
            <h2>Company roles</h2>

            <p>
              ${totalActive} role${totalActive === 1 ? '' : 's'}
              currently recorded for this company.
              ${
                scanAt
                  ? `Last scanned ${esc(scanAt)}.`
                  : ''
              }
            </p>
          </div>
        </div>

        <div class="notice">
          ${icon('info')}

          <span>
            These roles were observed on public company or application
            sources. Availability and application details can change.
            Confirm each listing on its original source before applying.
          </span>
        </div>

        <div class="finder">
          <div class="search-input">
            ${icon('explore')}

            <label
              class="sr-only"
              for="companyRolesSearch"
            >
              Search this company's roles
            </label>

            <input
              id="companyRolesSearch"
              type="search"
              placeholder="Search roles, locations or skills"
              autocomplete="off"
            >
          </div>
        </div>

        <div class="results-bar">
          <div>
            <h2 class="results-title">
              Discovered roles
            </h2>

            <p
              id="companyRolesCount"
              class="quiet small"
              aria-live="polite"
            >
              ${roles.length} role${roles.length === 1 ? '' : 's'} loaded
            </p>
          </div>
        </div>

        <div
          class="feed"
          id="companyRolesResults"
        ></div>

      </div>
    `;

    const results = root.querySelector(
      '#companyRolesResults'
    );

    const count = root.querySelector(
      '#companyRolesCount'
    );

    const search = root.querySelector(
      '#companyRolesSearch'
    );

    function paintRoles() {
      const query = search.value
        .trim()
        .toLowerCase();

      const filtered = query
        ? roles.filter(role => {
            const searchable = [
              role.title,
              role.company,
              role.location,
              role.description,
              role.source,
              role.application_method
            ]
              .map(value => scalar(value))
              .join(' ')
              .toLowerCase();

            return searchable.includes(query);
          })
        : roles;

      count.textContent =
        `${filtered.length} of ${roles.length} role` +
        `${roles.length === 1 ? '' : 's'} shown`;

      results.innerHTML = filtered.length
        ? filtered
            .map(role => roleCard(role, companyName))
            .join('')
        : emptyState({
            title: query
              ? 'No roles matched'
              : 'No roles discovered yet',

            text: query
              ? 'Try a different search term.'
              : (
                  'Vardinal has not extracted any role records ' +
                  'from this company’s public careers sources yet.'
                )
          });
    }

    search.addEventListener('input', paintRoles);

    root.querySelector('#backCompanies').onclick = () => {
      window.location.assign('/explore?view=companies');
    };

    paintRoles();

  } catch (error) {
    fail(
      root,
      error,
      () => mountCompanyRoles(root, id)
    );
  }
}