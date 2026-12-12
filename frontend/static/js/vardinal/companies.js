
import {
  get,
  post,
  esc,
  date,
  fail,
  notify,
  notifyError
} from './api.js';

import {
  icon,
  emptyState,
  skeletonRows,
  monogram,
  busy
} from './ui.js';

import { addPayload } from './dream.js';


const EMPLOYERS = '/api/discovery/employers';
const COMPANIES = '/api/discovery/companies';

const SCAN_COMPANY =
  '/api/discovery/opportunities/scan-company';


const VERIFIED_STATUSES = new Set([
  'verified_for_user',
  'candidate_verified',
  'promoted_to_directory',
  'verified'
]);

const PENDING_STATUSES = new Set([
  'submitted_for_review',
  'pending_review'
]);

const MERGED_STATUSES = new Set([
  'merged_into_verified',
  'merged_into_submission'
]);

const NON_COMPANY_PREFIXES = new Set([
  'www',
  'careers',
  'career',
  'jobs',
  'job',
  'apply'
]);


const firstValue = (...values) => {
  return values.find(value =>
    value !== undefined &&
    value !== null &&
    String(value).trim() !== ''
  );
};


// -------------------------------------------------------------
// URL normalization
// -------------------------------------------------------------

const normalizeWebsite = (value) => {
  if (!value) return '';

  let url = String(value).trim();

  if (!url) return '';

  if (!/^https?:\/\//i.test(url)) {
    url = `https://${url}`;
  }

  try {
    const parsed = new URL(url);

    if (parsed.protocol === 'http:') {
      parsed.protocol = 'https:';
    }

    if (parsed.protocol !== 'https:') {
      throw new Error(
        'Company websites must use HTTPS.'
      );
    }

    if (
      !parsed.hostname ||
      !parsed.hostname.includes('.')
    ) {
      throw new Error(
        'Please provide a valid company website URL.'
      );
    }

    if (parsed.username || parsed.password) {
      throw new Error(
        'Website URLs must not contain login credentials.'
      );
    }

    return parsed.toString().replace(/\/$/, '');

  } catch (error) {
    throw new Error(
      error.message ||
      'Please provide a valid company website URL.'
    );
  }
};


const hostnameOf = (value) => {
  if (!value) return '';

  try {
    return new URL(normalizeWebsite(value))
      .hostname
      .toLowerCase()
      .replace(/^www\./i, '')
      .replace(/\.$/, '');
  } catch {
    return '';
  }
};


// -------------------------------------------------------------
// Company identity and website helpers
// -------------------------------------------------------------

const companyWebsite = (company) => {
  if (!company || typeof company !== 'object') {
    return '';
  }

  return firstValue(
    company.official_website,
    company.website,
    company.website_url,
    company.corporate_website,
    company.domain,
    company.canonical_domain,
    company.website_domain,
    company.careers_url,
    company.career_url,
    company.careers_page_url,
    company.career_page_url,
    company.jobs_url,
    company.careers_domain,
    company.final_url
  ) || '';
};


// Only use fields that represent a careers or jobs source.
// Do not fall back to the employer's general homepage.
const companyCareerUrl = (company) => {
  if (!company || typeof company !== 'object') {
    return '';
  }

  return firstValue(
    company.careers_url,
    company.career_url,
    company.careers_page_url,
    company.career_page_url,
    company.jobs_url,
    company.final_url
  ) || '';
};


// Validate the URL before adding a company to Dream Companies.
const dreamCareerUrl = (company) => {
  const rawUrl = companyCareerUrl(company);

  if (!rawUrl) {
    throw new Error(
      'This employer does not have a recorded public careers URL. ' +
      'Please update its careers page before adding it to Dream Companies.'
    );
  }

  const url = normalizeWebsite(rawUrl);

  if (!url || url.length > 2000) {
    throw new Error(
      'The careers URL must be valid and no longer than 2,000 characters.'
    );
  }

  return url;
};


const site = company => companyWebsite(company);


const discoverCompanyName = (website) => {
  const hostname = hostnameOf(website);

  if (!hostname) return 'Employer';

  const labels = hostname.split('.');

  while (
    labels.length > 2 &&
    NON_COMPANY_PREFIXES.has(labels[0])
  ) {
    labels.shift();
  }

  const name = labels[0] || 'Employer';

  return name
    .split(/[-_]+/)
    .filter(Boolean)
    .map(part =>
      part.charAt(0).toUpperCase() + part.slice(1)
    )
    .join(' ');
};


const cleanName = (company) => {
  if (!company) return 'Employer';

  const name = String(company.name || '').trim();

  if (name && !/^https?:\/\//i.test(name)) {
    return name;
  }

  const website = companyWebsite(company);

  if (website) {
    return discoverCompanyName(website);
  }

  if (name) {
    return discoverCompanyName(name);
  }

  return 'Employer';
};


const discoverPayload = (input) => {
  const url = normalizeWebsite(input);

  return {
    name: discoverCompanyName(url),
    careers_url: url,
    website: url
  };
};


const scanPayload = (company) => {
  const rawWebsite = companyCareerUrl(company);

  if (!rawWebsite) {
    throw new Error(
      'No company careers URL has been recorded. ' +
      'Rediscover the employer using its public careers page.'
    );
  }

  const website = normalizeWebsite(rawWebsite);

  const payload = {
    name: cleanName(company),
    website
  };

  console.log(
    'Vardinal company scan payload:',
    payload
  );

  return payload;
};


// -------------------------------------------------------------
// Company identity and roles navigation
// -------------------------------------------------------------

const cid = (company) => {
  return (
    company?.id ||
    company?.company_id ||
    company?.employer_id ||
    company?.submission_id ||
    ''
  );
};


const companyRolesPageUrl = (
  companyId,
  candidateUrl = ''
) => {
  const id = String(companyId || '').trim();

  const fallback =
    `/explore?view=company-roles&company_id=${encodeURIComponent(id)}`;

  if (!id || !candidateUrl) {
    return fallback;
  }

  try {
    const parsed = new URL(
      String(candidateUrl),
      window.location.origin
    );

    if (
      parsed.origin !== window.location.origin ||
      parsed.pathname !== '/explore'
    ) {
      return fallback;
    }

    parsed.searchParams.set(
      'view',
      'company-roles'
    );

    parsed.searchParams.set(
      'company_id',
      id
    );

    return `${parsed.pathname}${parsed.search}`;

  } catch {
    return fallback;
  }
};


// -------------------------------------------------------------
// Company status helpers
// -------------------------------------------------------------

const statusOf = (company) => {
  return String(
    company?.discovery_status ||
    company?.company_status ||
    ''
  ).trim().toLowerCase();
};


const isVerified = (company) => {
  return VERIFIED_STATUSES.has(statusOf(company));
};


const isPending = (company) => {
  const status = statusOf(company);

  if (isVerified(company)) {
    return false;
  }

  if (MERGED_STATUSES.has(status)) {
    return false;
  }

  if (PENDING_STATUSES.has(status)) {
    return true;
  }

  if (status) {
    return false;
  }

  return Boolean(company?._pending);
};


const priorityOf = (company) => {
  if (isVerified(company)) return 3;
  if (isPending(company)) return 2;
  return 1;
};


const ats = (company) => {
  if (!company) return '';

  if (
    typeof company.ats === 'object' &&
    company.ats !== null
  ) {
    return company.ats.provider || '';
  }

  return (
    company.ats_provider ||
    company.ats ||
    company.ats_type ||
    ''
  );
};


const normalizeEmployer = (company) => {
  const website = companyWebsite(company);
  const careersUrl = companyCareerUrl(company);

  return {
    ...company,

    id: cid(company),

    name: cleanName(company),

    website,
    website_url: website,

    official_website: firstValue(
      company.official_website,
      website
    ),

    careers_url: careersUrl,

    discovery_status: statusOf(company),

    _pending: isPending(company),
    _verified: isVerified(company)
  };
};


// -------------------------------------------------------------
// Domain-based deduplication
// -------------------------------------------------------------

const companyDomainKey = (company) => {
  const raw = firstValue(
    company.canonical_domain,
    company.careers_domain,
    company.website_domain,
    company.domain,
    companyCareerUrl(company),
    companyWebsite(company)
  );

  const hostname = hostnameOf(raw);

  if (!hostname) {
    return cleanName(company).toLowerCase();
  }

  const labels = hostname.split('.');

  if (
    labels.length > 2 &&
    NON_COMPANY_PREFIXES.has(labels[0])
  ) {
    labels.shift();
  }

  return labels.join('.');
};


const deduplicateEmployers = (records) => {
  const grouped = new Map();

  for (const raw of records) {
    if (!raw || typeof raw !== 'object') {
      continue;
    }

    const status = statusOf(raw);

    if (MERGED_STATUSES.has(status)) {
      continue;
    }

    const company = normalizeEmployer(raw);

    const key = companyDomainKey(company);

    if (!key) continue;

    const existing = grouped.get(key);

    if (!existing) {
      grouped.set(key, company);
      continue;
    }

    const newPriority = priorityOf(company);
    const oldPriority = priorityOf(existing);

    const winner = (
      newPriority > oldPriority
    ) ? company : existing;

    const fallback = (
      newPriority > oldPriority
    ) ? existing : company;

    const merged = {
      ...fallback,
      ...winner,

      website: firstValue(
        winner.website,
        fallback.website
      ),

      website_url: firstValue(
        winner.website_url,
        fallback.website_url
      ),

      official_website: firstValue(
        winner.official_website,
        fallback.official_website
      ),

      careers_url: firstValue(
        winner.careers_url,
        fallback.careers_url
      ),

      ats: winner.ats || fallback.ats,

      role_count: firstValue(
        winner.role_count,
        fallback.role_count,
        0
      ),

      roles_page_url: firstValue(
        winner.roles_page_url,
        fallback.roles_page_url
      ),

      roles_api_url: firstValue(
        winner.roles_api_url,
        fallback.roles_api_url
      ),

      last_scanned_at: firstValue(
        winner.last_scanned_at,
        fallback.last_scanned_at
      ),

      last_scan_status: firstValue(
        winner.last_scan_status,
        fallback.last_scan_status
      )
    };

    merged._verified = isVerified(merged);
    merged._pending = isPending(merged);

    grouped.set(key, merged);
  }

  return [...grouped.values()];
};


// -------------------------------------------------------------
// Load the current candidate's companies
// -------------------------------------------------------------

const list = (data) => {
  if (Array.isArray(data)) return data;

  return (
    data?.employers ||
    data?.companies ||
    data?.submissions ||
    data?.records ||
    []
  );
};


async function loadEmployers() {
  const response = await get(EMPLOYERS);

  return deduplicateEmployers(
    list(response)
  );
}


// -------------------------------------------------------------
// Presentation helpers
// -------------------------------------------------------------

function pendingBadge(company) {
  if (!isPending(company)) return '';

  return `
    <span
      class="badge warn plain"
      title="This employer's careers source is awaiting verification">
      Pending review
    </span>
  `;
}


function verifiedBadge(company) {
  if (!isVerified(company)) return '';

  return `
    <span
      class="badge neutral plain"
      title="This careers source has been verified for your account">
      Verified
    </span>
  `;
}


function companyBadges(company) {
  return `
    ${pendingBadge(company)}
    ${verifiedBadge(company)}

    ${
      ats(company)
        ? `
          <span class="badge neutral plain">
            ${esc(ats(company))}
          </span>
        `
        : ''
    }
  `;
}


const HIDE = new Set([
  'id',
  'company_id',
  'employer_id',
  'submission_id',
  'owner_uid',
  'discovered_by_uid',

  'name',
  'website',
  'website_url',
  'official_website',
  'corporate_website',

  'careers_url',
  'career_url',
  'careers_page_url',
  'career_page_url',
  'jobs_url',
  'final_url',

  'domain',
  'canonical_domain',
  'careers_domain',
  'website_domain',

  'description',
  'summary',

  'ats',
  'ats_provider',
  'ats_type',

  'created_at',
  'updated_at',
  'last_seen_at',
  'last_checked_at',
  'verified_at',

  'verification_evidence',
  'verification_level',

  'discovery_status',
  'company_status',
  'submission_kind',
  'proposed_canonical_key',

  'monitoring_status',
  'observation_sources',

  'role_count',
  'total_active_roles',
  'roles_page_url',
  'roles_api_url',

  'last_scanned_at',
  'last_scan_at',
  'last_scan_status',
  'last_scan_discovered',
  'last_scan_new',
  'last_scan_updated',
  'last_scan_rejected',

  '_pending',
  '_verified'
]);


// -------------------------------------------------------------
// Main Companies interface
// -------------------------------------------------------------

export async function mountCompanies(root) {
  let employers = [];
  let filter = '';

  // -----------------------------------------------------------
  // Load companies
  // -----------------------------------------------------------

  async function showList() {
    root.innerHTML = skeletonRows(3);

    try {
      employers = await loadEmployers();
      paintList();

    } catch (error) {
      fail(root, error, showList);
    }
  }


  // -----------------------------------------------------------
  // Render employer rows
  // -----------------------------------------------------------

  function rows() {
    const query = filter.toLowerCase();

    const items = query
      ? employers.filter(company => {
          const searchable = [
            company.name,
            site(company),
            company.careers_url,
            company.canonical_domain,
            ats(company)
          ].join(' ').toLowerCase();

          return searchable.includes(query);
        })
      : employers;

    if (!items.length) {
      return emptyState({
        title: query
          ? 'No employers match that'
          : 'No employers recorded yet',

        text: query
          ? 'Try another company name or careers page URL.'
          : (
              'Discover an employer using its public careers page. ' +
              'Its details and verification status will be saved to your account.'
            )
      });
    }

    return `
      <div class="company-rows">

        ${items.map(company => `
          <button
            class="company-row"
            type="button"
            data-company="${esc(cid(company))}">

            <div class="row-main">
              <h4>${esc(cleanName(company))}</h4>

              <p>
                ${esc(
                  site(company) || 'Website not recorded'
                )}
              </p>
            </div>

            <div class="company-badges">
              ${companyBadges(company)}
              ${icon('right', 'sm')}
            </div>

          </button>
        `).join('')}

      </div>
    `;
  }


  // -----------------------------------------------------------
  // Main list layout
  // -----------------------------------------------------------

  function paintList() {
    root.innerHTML = `
      <div class="dream-intro">
        <p>
          Discover and inspect employers. Vardinal resolves who the
          employer is and where its roles are published, so you can
          judge a company before you apply.
        </p>
      </div>

      <form class="discover" id="discoverForm" novalidate>

        <div class="search-input">
          ${icon('explore')}

          <label
            class="sr-only"
            for="discoverQ">
            Employer careers page URL
          </label>

          <input
            id="discoverQ"
            type="url"
            placeholder="Enter a careers page URL (e.g. https://monzo.com/careers)"
            autocomplete="url">
        </div>

        <button
          class="btn"
          type="submit"
          id="discoverBtn">
          Discover employer
        </button>

      </form>

      <div id="empRows" style="margin-top:8px">
        ${rows()}
      </div>
    `;

    const input = root.querySelector('#discoverQ');

    input.addEventListener('input', () => {
      filter = input.value.trim();

      root.querySelector('#empRows').innerHTML = rows();

      bindRows();
    });


    root.querySelector('#discoverForm').onsubmit = async event => {
      event.preventDefault();

      const value = input.value.trim();

      if (!value) {
        input.focus();
        return;
      }

      try {
        const payload = discoverPayload(value);

        console.log(
          'Vardinal employer discovery payload:',
          payload
        );

        await busy(
          root.querySelector('#discoverBtn'),
          'Discovering…',
          () => post(
            `${EMPLOYERS}/discover`,
            payload
          )
        );

        notify(
          `${payload.name} submitted for review.`
        );

        filter = '';

        employers = await loadEmployers();

        paintList();

      } catch (error) {
        notifyError(error);
      }
    };

    bindRows();
  }


  // -----------------------------------------------------------
  // Bind company rows
  // -----------------------------------------------------------

  function bindRows() {
    root.querySelectorAll('[data-company]').forEach(button => {
      button.onclick = () => {
        showCompany(button.dataset.company);
      };
    });
  }


  // -----------------------------------------------------------
  // Company detail
  // -----------------------------------------------------------

  async function showCompany(id) {
    root.innerHTML = skeletonRows(2);

    try {
      let company = employers.find(
        item => String(cid(item)) === String(id)
      );

      if (!company) {
        employers = await loadEmployers();

        company = employers.find(
          item => String(cid(item)) === String(id)
        );
      }

      if (!company) {
        throw new Error(
          'This employer could not be found in your company list.'
        );
      }

      let intel = {};

      if (isVerified(company)) {
        intel = await get(
          `${COMPANIES}/${encodeURIComponent(id)}`
        ).catch(error => {
          console.warn(
            'Company detail lookup failed:',
            error
          );

          return {};
        });
      }

      company = normalizeEmployer({
        ...company,
        ...(intel?.company || intel || {}),
        id
      });

      const website = companyWebsite(company);
      const careerUrl = companyCareerUrl(company);

      let websiteLink = '';
      let careerLink = '';

      try {
        if (website) {
          websiteLink = normalizeWebsite(website);
        }
      } catch {
        websiteLink = '';
      }

      try {
        if (careerUrl) {
          careerLink = normalizeWebsite(careerUrl);
        }
      } catch {
        careerLink = '';
      }

      const details = Object.entries(company)
        .filter(([key, value]) =>
          !HIDE.has(key) &&
          value !== null &&
          value !== undefined &&
          value !== '' &&
          typeof value !== 'object' &&
          !String(key).startsWith('_')
        )
        .slice(0, 10);

      const pending = isPending(company);
      const verified = isVerified(company);

      const roleCount = Number(
        company.role_count ??
        company.total_active_roles ??
        0
      );

      const hasPreviousScan = Boolean(
        company.last_scanned_at ||
        company.last_scan_at ||
        company.last_scan_status
      );

      const showRolesButton =
        roleCount > 0 || hasPreviousScan;


      root.innerHTML = `
        <button
          class="btn-link back"
          type="button"
          id="backEmp">

          ${icon('left', 'sm')}
          All employers

        </button>

        <div class="dream-head">

          ${monogram(cleanName(company))}

          <div>
            <h2>${esc(cleanName(company))}</h2>

            <p class="quiet small">

              ${
                websiteLink
                  ? `
                    <a
                      class="btn-link"
                      href="${esc(websiteLink)}"
                      target="_blank"
                      rel="noopener noreferrer">

                      ${esc(website)}
                      ${icon('up_right', 'sm')}

                    </a>
                  `
                  : 'Website not recorded'
              }

              ${
                ats(company)
                  ? ` · Applications run on ${esc(ats(company))}`
                  : ''
              }

            </p>

            <div class="company-badges" style="margin-top:8px">
              ${companyBadges(company)}
            </div>
          </div>

          <div class="cluster">

            <button
              class="btn sm"
              type="button"
              id="scanBtn">

              Scan for roles

            </button>

            ${
              showRolesButton
                ? `
                  <button
                    class="btn sm"
                    type="button"
                    id="viewCompanyRoles">

                    View roles
                    ${
                      roleCount > 0
                        ? `(${roleCount})`
                        : ''
                    }

                  </button>
                `
                : ''
            }

            <button
              class="btn primary sm"
              type="button"
              id="addDream">

              ${icon('plus', 'sm')}
              Add to dream companies

            </button>

          </div>
        </div>

        ${
          company.description || company.summary
            ? `
              <p
                class="prose"
                style="max-width:68ch;margin-bottom:26px;white-space:normal">

                ${esc(
                  company.description || company.summary
                )}

              </p>
            `
            : ''
        }

        ${
          pending
            ? `
              <div class="notice warn">
                ${icon('info')}

                <span>
                  This employer's public careers source is awaiting
                  verification. It is visible only in your account.
                </span>
              </div>
            `
            : ''
        }

        ${
          verified
            ? `
              <div class="notice">
                ${icon('check')}

                <span>
                  This employer's public careers source has been
                  verified for your account.
                </span>
              </div>
            `
            : ''
        }

        <div class="notice">
          ${icon('info')}

          <span>
            Employer information comes from public sources and may
            be incomplete. The employer's own website remains the
            source of truth.
          </span>
        </div>

        ${
          careerLink
            ? `
              <div class="section-head">
                <div>
                  <h2>Careers page</h2>
                  <p>
                    <a
                      href="${esc(careerLink)}"
                      target="_blank"
                      rel="noopener noreferrer">
                      ${esc(careerUrl)}
                      ${icon('up_right', 'sm')}
                    </a>
                  </p>
                </div>
              </div>
            `
            : ''
        }

        <div class="section-head">
          <div>
            <h2>Recorded details</h2>

            <p>
              ${
                company.updated_at || company.last_checked_at
                  ? `Last updated ${esc(date(
                      company.updated_at ||
                      company.last_checked_at
                    ))}`
                  : 'What Vardinal has on file'
              }
            </p>
          </div>
        </div>

        ${
          details.length
            ? `
              <dl class="kv">

                ${details.map(([key, value]) => `
                  <dt>
                    ${esc(
                      String(key).replaceAll('_', ' ')
                    )}
                  </dt>

                  <dd>${esc(String(value))}</dd>

                `).join('')}

              </dl>
            `
            : `
              <p class="quiet small">
                No further details have been recorded for this employer yet.
              </p>
            `
        }
      `;


      // -------------------------------------------------------
      // Back to company list
      // -------------------------------------------------------

      root.querySelector('#backEmp').onclick = () => {
        paintList();
      };


      // -------------------------------------------------------
      // Open private company roles page
      // -------------------------------------------------------

      const viewRolesButton = root.querySelector(
        '#viewCompanyRoles'
      );

      if (viewRolesButton) {
        viewRolesButton.onclick = () => {
          window.location.assign(
            companyRolesPageUrl(
              id,
              company.roles_page_url
            )
          );
        };
      }


      // -------------------------------------------------------
      // Scan company and navigate to its private roles page
      // -------------------------------------------------------

      root.querySelector('#scanBtn').onclick = async event => {
        try {
          const payload = scanPayload(company);

          const result = await busy(
            event.currentTarget,
            'Scanning…',
            () => post(
              SCAN_COMPANY,
              payload
            )
          );

          const rolesDiscovered = Number(
            result?.roles_discovered ??
            result?.role_count ??
            0
          );

          const rolesNew = Number(
            result?.roles_new ?? 0
          );

          const rolesUpdated = Number(
            result?.roles_updated ?? 0
          );

          const rolesRejected = Number(
            result?.roles_rejected ?? 0
          );

          const totalRoles = Number(
            result?.total_active_roles ??
            result?.role_count ??
            rolesDiscovered
          );

          const errors = Array.isArray(result?.scan_errors)
            ? result.scan_errors
            : [];

          console.log(
            'Vardinal private company role scan:',
            {
              company: payload.name,
              website: payload.website,
              companyId: result?.company_id || id,
              scanStatus: result?.scan_status,
              companyStatus: result?.company_status,
              discoveryStatus: result?.discovery_status,
              rolesDiscovered,
              rolesNew,
              rolesUpdated,
              rolesRejected,
              totalRoles,
              rolesPageUrl: result?.roles_page_url,
              errors,
              fullResponse: result
            }
          );


          // ---------------------------------------------------
          // Accurate scan result message
          // ---------------------------------------------------

          if (result?.scan_status === 'partial') {
            notify(
              `Scan partially completed. ${rolesDiscovered} role records discovered.`
            );

          } else if (rolesDiscovered > 0) {
            notify(
              `Scan completed. ${rolesDiscovered} role records discovered, ` +
              `${rolesNew} new and ${rolesUpdated} updated.`
            );

          } else {
            notify(
              'Scan completed. No role records were extracted. ' +
              'The company source is still saved in your account.'
            );
          }


          // ---------------------------------------------------
          // Diagnostics
          // ---------------------------------------------------

          if (errors.length) {
            console.warn(
              'Vardinal company scan extraction errors:',
              errors
            );
          }


          // ---------------------------------------------------
          // Navigate to candidate-private company roles
          // ---------------------------------------------------

          const destinationId =
            result?.company_id || id;

          const destination = companyRolesPageUrl(
            destinationId,
            result?.roles_page_url
          );

          window.setTimeout(() => {
            window.location.assign(destination);
          }, 900);

        } catch (error) {
          notifyError(error);
        }
      };


      // -------------------------------------------------------
      // Add company to Dream Companies
      // -------------------------------------------------------

      root.querySelector('#addDream').onclick = async event => {
        const button = event.currentTarget;

        try {
          // Important: use the actual careers URL.
          // Never substitute the employer's general homepage.
          const careerUrl = dreamCareerUrl(company);

          const payload = addPayload({
            name: cleanName(company),
            url: careerUrl,
            keywords: []
          });

          console.log(
            'Vardinal Dream Company payload:',
            payload
          );

          await busy(
            button,
            'Adding…',
            () => post(
              '/api/dream-companies',
              payload
            )
          );

          notify(
            `${cleanName(company)} added to your dream companies.`
          );

        } catch (error) {
          notifyError(error);
        }
      };

    } catch (error) {
      fail(
        root,
        error,
        () => showCompany(id)
      );
    }
  }


  // -------------------------------------------------------------
  // Initial page render
  // -------------------------------------------------------------

  await showList();
}
