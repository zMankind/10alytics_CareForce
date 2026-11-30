/* CareForce dashboard.
 * Reads only window.CF (dashboard/model_outputs.js, written by `python run_all.py`).
 * No network calls, no live model: every number shown comes from that file.
 */
(() => {
  'use strict';
  const CF = window.CF;
  if (!CF) {
    document.body.innerHTML = '<p class="empty">model_outputs.js could not be loaded. Run python run_all.py and keep model_outputs.js beside index.html.</p>';
    return;
  }

  // ---------- helpers ----------
  // Each tab is its own page with only its own section, so an element from another page is missing here:
  // $ then returns a detached stand-in, and that page's render writes to nothing.
  const $ = (s) => document.querySelector(s) || document.createElement('div');
  const fmt = (x, d = 1) => (Number.isFinite(x) ? x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) : '—');
  const signed = (x, d = 1) => (Number.isFinite(x) ? (x > 0 ? '+' : x < 0 ? '−' : '±') + fmt(Math.abs(x), d) : '—');
  const int = (x) => (Number.isFinite(x) ? Math.round(x).toLocaleString('en-US') : '—');
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const FOOT = CF.meta.chart_footer, SIMFOOT = CF.meta.sim_footer;
  const YEARS = CF.meta.years, LATEST = CF.meta.latest_year;
  const FEATURE_LABEL = {
    vacancy: 'Vacancy rate', burnout: 'Burnout index', staff: 'Doctors + nurses per 1,000', beds_t: 'Beds per 1,000',
    log_spend_t: 'Health spend per person (log)', resp_t: 'Respiratory illness %', icu_t: 'ICU occupancy %', t: 'Year',
    ed_t: "This year's ED 4-hour share", elective_t: "This year's elective wait",
  };
  const MODEL_LABEL = {
    baseline_persistence: "Baseline: last year's value", baseline_persistence_trend: 'Baseline: last year + average yearly change',
    pooled_linear: 'Pooled linear regression', gbm: 'Gradient boosting', gbm_with_lag: "Gradient boosting + last year's value",
    fe_regression: 'Country fixed-effects regression',
  };

  const countryById = new Map(CF.countries.map((c) => [String(c.country_id), c]));
  const regionById = new Map(CF.regions.map((r) => [String(r.system_id), r]));
  const flagById = new Map(CF.recruitment_flags.map((f) => [String(f.country_id), f]));
  const D_STEPS = [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5];
  const state = { country: 'all', year: LATEST, region: null, d: 3 };
  window.CF_STATE = state; // read by ask.js (Ask CareForce panel)

  // ---------- controls ----------
  $('#year').innerHTML = YEARS.map((y) => `<option value="${y}" ${y === LATEST ? 'selected' : ''}>${y}</option>`).join('');
  $('#country').innerHTML += CF.countries.slice().sort((a, b) => a.name.localeCompare(b.name))
    .map((c) => `<option value="${c.country_id}">${esc(c.name)}</option>`).join('');
  const params = new URLSearchParams(location.search);
  const linked = CF.countries.find((c) => c.iso3 === (params.get('country') || '').toUpperCase());
  if (linked) state.country = String(linked.country_id);
  if (YEARS.includes(Number(params.get('year')))) state.year = Number(params.get('year'));
  if (params.get('region') && regionById.has(params.get('region'))) {
    const r = regionById.get(params.get('region'));
    state.country = String(r.country_id); state.region = String(r.system_id);
  }
  if (params.get('d') !== null && D_STEPS.includes(Number(params.get('d')))) state.d = Number(params.get('d'));
  $('#dSlider').value = String(state.d);
  $('#country').value = state.country; $('#year').value = String(state.year);
  const isAll = () => state.country === 'all';
  const C = () => countryById.get(state.country);
  const scopeName = () => (state.region ? regionById.get(state.region).name : isAll() ? 'all countries' : C().name);
  document.querySelectorAll('[data-foot]').forEach((el) => { el.textContent = FOOT; });
  document.querySelectorAll('[data-simfoot]').forEach((el) => { el.textContent = `${SIMFOOT} ${FOOT}`; });
  $('#generatedAt').textContent = `Outputs generated ${CF.meta.generated_at} (seed ${CF.meta.seed}).`;

  // ---------- method dialog ----------
  const sourceRows = (keys) => CF.headline_numbers.filter((h) => keys.some((k) => String(h.metric).includes(k)));
  const rowsHtml = (rows) => (rows.length ? `<table class="datatable compact"><thead><tr><th>Number</th><th>Value</th><th>Filter</th></tr></thead><tbody>${
    rows.map((h) => `<tr><td>${esc(h.metric)}</td><td>${esc(h.value)} ${esc(h.unit)}</td><td>${esc(h.filter)}</td></tr>`).join('')}</tbody></table>` : '');
  const sim = CF.simulator, b = sim.beta_b, e = sim.beta_e;
  const nBoot = (CF.assumptions.find((a) => a.name.startsWith('Bootstrap')) || {}).value;
  const METHODS = {
    kpi_ed: ['ED patients seen within 4 hours', '<p>Share of emergency department patients admitted, transferred or discharged within 4 hours (<code>ed_4hr_pct</code>). Mean of the four quarters of the calendar year, then the unweighted mean of regions in scope.</p>', ['ed_4hr']],
    kpi_elective: ['Elective waiting time', '<p>Median wait for planned hospital treatment, in weeks (<code>elective_wait_weeks</code>). Mean of the four quarters of the calendar year, then the unweighted mean of regions in scope.</p>', ['elective']],
    kpi_vacancy: ['Staff shortage (vacancy rate)', '<p>Funded clinical posts vacant at the survey date, percent (<code>vacancy_rate_pct</code>), from the annual staff survey (fieldwork in Q4). Unweighted mean of regions in scope.</p>', ['vacancy_rate']],
    kpi_burnout: ['Staff burnout index', '<p>Burnout from the annual staff survey, 0 (none) to 100 (severe) (<code>burnout_index</code>). Unweighted mean of regions in scope.</p>', ['burnout_index']],
    strain: ['Strain index', `<p>${esc(CF.strain.method)}</p><p>Country score: population-weighted mean of its regions. Peer comparison: median country score in the same World Bank income group that year. Strain labels: countries ranked 1–11 = higher strain (top third), 12–21 = middle third, 22–32 = lower third. Region hotspot = top 20% of regions that year; rising = up more than 10 points in two years.</p><p>Robustness: first principal component loadings vacancy ${CF.strain.pca_loadings.vacancy}, burnout ${CF.strain.pca_loadings.burnout}, staff reversed ${CF.strain.pca_loadings.staff_reversed}; Spearman correlation with the equal-weight score ${CF.strain.spearman_equal_vs_pca}. ${esc(CF.strain.robustness_note)}</p><p><strong>Caveat:</strong> ${esc(CF.strain.caveat)}</p>`, []],
    posts: ['Posts to fill and the slider', `<p>Per region, ${sim.year} survey: filled posts F = (doctors + nurses per 1,000) × population in thousands. Funded posts P = F ÷ (1 − v). Vacant now = P × v. Posts to fill after a cut of d points = P × (v − v<sub>new</sub>), where v<sub>new</sub> = max(v − d, 0.5%).</p><p>Burnout change = −d × ${fmt(b.est, 3)} (within-country slope of burnout on vacancy, same survey year, country and year fixed effects). ED change = −d × ${fmt(e.est, 3)} (within-country slope of next year's ED 4-hour share on vacancy, without controlling for burnout).</p><p>Bands: ${esc(sim.band_meaning)} ${nBoot} draws resampling whole countries, seed ${CF.meta.seed}. Pooled (not within-country) burnout slope, for comparison: ${fmt(sim.pooled_burnout_slope, 2)}.</p>`, ['vacant']],
    recruitment: ['Recruitment check', `<p>Dependent: ${esc(CF.recruitment_meta.dependent_rule)} (threshold ${fmt(CF.recruitment_meta.dependent_threshold_pct, 2)}%). Vulnerable: ${esc(CF.recruitment_meta.vulnerable_rule)}. Both use official data (country mean of regions).</p><p>WHO health workforce support and safeguards list: ${esc(CF.recruitment_meta.who_safeguards_list)} The recommendation text follows the WHO Global Code of Practice on the International Recruitment of Health Personnel.</p><p>The source-country mix is <strong>simulated by our team</strong> (SIMULATED_SUPPLEMENTARY) and illustrative only.</p>`, ['doctors_per_1000']],
    model: ['Model card', `<ul>${CF.validation.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul><p>${esc(CF.shap.label)}</p>`, []],
  };
  function openMethod(key) {
    const [title, body, keys] = METHODS[key];
    $('#methodTitle').textContent = title;
    $('#methodBody').innerHTML = body + rowsHtml(sourceRows(keys)) + `<p class="muted small">${esc(FOOT)}</p>`;
    const dlg = $('#methodDialog');
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
  }
  document.addEventListener('click', (ev) => { const btn = ev.target.closest('[data-method]'); if (btn) openMethod(btn.dataset.method); });

  // ---------- data access ----------
  function kpis(y) {
    if (state.region) {
      const tr = regionById.get(state.region).trend.find((x) => x.t === y) || {};
      return { ed: tr.ed, elective: tr.elective, vacancy: tr.vacancy, burnout: tr.burnout };
    }
    if (isAll()) return CF.series.overall_by_year.find((x) => x.t === y) || {};
    return C().kpis_by_year[String(y)] || {};
  }
  const seriesOf = (field) => YEARS.map((y) => ({ x: y, y: kpis(y)[field] }));

  // ---------- charts ----------
  function lineChart(points, { color, lo, hi, label, W = 520, H = 200, band }) {
    const L = 45, R = 14, T = 12, B = 30;
    const ys = points.map((p) => p.y).filter(Number.isFinite);
    let min = Math.min(lo, Math.floor(Math.min(...ys))), max = Math.max(hi, Math.ceil(Math.max(...ys)));
    if (min === max) max = min + 1;
    const xs = points.map((p) => p.x), xmin = Math.min(...xs), xmax = Math.max(...xs);
    const X = (x) => L + ((x - xmin) / (xmax - xmin || 1)) * (W - L - R);
    const Y = (y) => T + ((max - y) / (max - min)) * (H - T - B);
    let svg = `<svg class="svgchart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">`;
    if (band) svg += `<rect x="${X(band[0])}" y="${T}" width="${X(band[1]) - X(band[0])}" height="${H - T - B}" fill="#eef1ec"/><text class="axislabel" x="${(X(band[0]) + X(band[1])) / 2}" y="${T + 14}" text-anchor="middle">Acute</text>`;
    for (let i = 0; i < 4; i++) {
      const v = min + ((max - min) * i) / 3, y = Y(v);
      svg += `<line class="axis" x1="${L}" y1="${y}" x2="${W - R}" y2="${y}"/><text class="axislabel" x="${L - 7}" y="${y + 4}" text-anchor="end">${fmt(v, 0)}</text>`;
    }
    const pts = points.filter((p) => Number.isFinite(p.y));
    svg += `<path class="line" stroke="${color}" d="${pts.map((p, i) => `${i ? 'L' : 'M'}${X(p.x)},${Y(p.y)}`).join(' ')}"/>`;
    for (const p of pts) svg += `<circle cx="${X(p.x)}" cy="${Y(p.y)}" r="3.4" fill="${color}"><title>${p.x}: ${fmt(p.y)}</title></circle>`;
    for (const x of xs.filter((x) => x % 2 === 0)) svg += `<text class="axislabel" x="${X(x)}" y="${H - 7}" text-anchor="middle">${x}</text>`;
    return svg + '</svg>';
  }
  const foot = (extra) => `<div class="chartfoot">${extra ? esc(extra) + ' · ' : ''}${esc(FOOT)}</div>`;
  const info = (key) => `<button class="infobtn" data-method="${key}" type="button" aria-label="Method">ⓘ</button>`;

  // ---------- banner, KPIs, overview ----------
  function renderBanner() {
    const g = CF.validation.gate.ed_next;
    $('#modeBanner').innerHTML = CF.validation.headline_mode === 'descriptive'
      ? `<strong>Descriptive mode.</strong> Our models did not beat last year's value plus the average yearly change at predicting ED performance (best model ${fmt(Math.abs(g.mae_improvement_pct), 1)}% worse on countries it never saw), so this dashboard shows associations only. <a href="#model">See the model card</a>.`
      : `<strong>Predictive mode.</strong> The best model beats the strongest baseline by ${fmt(g.mae_improvement_pct, 1)}% MAE. <a href="#model">See the model card</a>.`;
  }

  function renderKpis() {
    const y = state.year, k = kpis(y);
    const items = [
      ['kpi_ed', 'ED patients seen within 4 hours', `${fmt(k.ed)}%`, `${y} · mean of 4 quarters`, 'teal'],
      ['kpi_elective', 'Elective waiting time', `${fmt(k.elective)} weeks`, `${y} · median wait, mean of 4 quarters`, 'blue'],
      ['kpi_vacancy', 'Staff shortage (vacancy rate)', `${fmt(k.vacancy)}%`, `${y} staff survey`, 'coral'],
      ['kpi_burnout', 'Staff burnout index', fmt(k.burnout), `${y} staff survey · 0 none to 100 severe`, 'gold'],
    ];
    $('#kpis').innerHTML = items.map(([key, l, v, f, c]) =>
      `<div class="card"><div class="kpi-label"><i class="dot" style="background:var(--${c})"></i><span>${l}</span>${info(key)}</div><div class="kpi-value">${v}</div><div class="kpi-foot">${f}</div></div>`).join('');
    const name = scopeName();
    $('#scopeText').textContent = `${name.charAt(0).toUpperCase() + name.slice(1)} · ${y} · ${state.region ? 'one region' : isAll() ? 'mean of all 212 regions' : 'mean of its regions'}`;
  }

  function renderOverview() {
    const nm = scopeName();
    $('#performance').innerHTML =
      `<div class="card chartcard"><div class="chart-title"><div><h3>Emergency patients seen within 4 hours</h3><p>${esc(nm)} · % · higher is better</p></div>${info('kpi_ed')}</div>` +
      lineChart(seriesOf('ed'), { color: 'var(--teal)', lo: 55, hi: 90, label: 'ED four-hour share by year', band: [2020.25, 2021.75] }) + foot('Shaded: acute pandemic phase (2020 Q2 to 2021 Q3)') + '</div>' +
      `<div class="card chartcard"><div class="chart-title"><div><h3>Elective waiting time</h3><p>${esc(nm)} · weeks · lower is better</p></div>${info('kpi_elective')}</div>` +
      lineChart(seriesOf('elective'), { color: 'var(--coral)', lo: 5, hi: 25, label: 'Elective wait by year', band: [2020.25, 2021.75] }) + foot() + '</div>';
    $('#workforceCard').innerHTML =
      `<div class="chart-title"><div><h3>Vacancies and burnout over time</h3><p>${esc(nm)} · staff survey years</p></div>${info('kpi_vacancy')}</div>` +
      `<div class="minihead">Vacancy rate · %</div>${lineChart(seriesOf('vacancy'), { color: 'var(--teal)', lo: 4, hi: 13, label: 'Vacancy rate by year', H: 170 })}` +
      `<div class="minihead">Burnout index · 0–100</div>${lineChart(seriesOf('burnout'), { color: 'var(--coral)', lo: 50, hi: 80, label: 'Burnout index by year', H: 170 })}` + foot();

    const bs = seriesOf('burnout'), vs = seriesOf('vacancy');
    const peak = bs.reduce((m, p) => (p.y > m.y ? p : m), bs[0]);
    const first = bs[0], last = bs[bs.length - 1];
    const cid = isAll() ? null : state.country;
    const r = cid ? CF.series.corr_vacancy_burnout_by_country[cid] : CF.series.corr_vacancy_burnout_all;
    const n = cid ? CF.series.n_by_country[cid] : Object.values(CF.series.n_by_country).reduce((a, x) => a + x, 0);
    $('#insight').innerHTML =
      `<div class="eyebrow">Readout · ${esc(nm)}</div><h3>Burnout peaked in ${peak.x}, at ${fmt(peak.y)}.</h3>` +
      `<p>In ${last.x}, burnout was ${fmt(last.y)} and the vacancy rate ${fmt(vs[vs.length - 1].y)}%, against ${fmt(first.y)} and ${fmt(vs[0].y)}% in ${first.x}. ` +
      `Within countries, a 1-point higher vacancy rate goes with about ${fmt(b.est, 2)} more burnout points in the same year (80% band ${fmt(b.p10, 2)} to ${fmt(b.p90, 2)}). That is an association, not proof of cause.</p>` +
      `<div class="insightstats"><div><strong>r = ${fmt(r, 2)}</strong><small>vacancy vs burnout · ${cid ? esc(C().name) : 'all countries'} · ${n} region-years</small></div>` +
      `<div><strong>${fmt(b.est, 2)}</strong><small>burnout points per vacancy point, within countries</small></div></div>`;
  }

  // ---------- step 1: countries ----------
  const strainLabel = (rank) => (rank <= 11 ? ['high', 'Higher strain (top third)'] : rank <= 21 ? ['mid', 'Middle third'] : ['low', 'Lower third']);
  function renderCountries() {
    const y = String(state.year);
    const rows = CF.countries.slice().sort((a, c) => a.rank_by_year[y] - c.rank_by_year[y]);
    $('#countriesSub').textContent = `${y}: 32 countries ranked by strain index (population-weighted mean of regions). Select a row to open it.`;
    $('#countryTable').innerHTML = rows.map((c) => {
      const k = c.kpis_by_year[y], s = c.strain_by_year[y], peer = c.peer_median_income_by_year[y];
      const [cls, lab] = strainLabel(c.rank_by_year[y]);
      const diff = s - peer;
      return `<tr tabindex="0" data-country="${c.country_id}" class="${String(c.country_id) === state.country ? 'is-selected' : ''}">` +
        `<td><span class="rank">${String(c.rank_by_year[y]).padStart(2, '0')}</span></td><td><strong>${esc(c.name)}</strong><br><small class="muted">${esc(c.income_group)}</small></td>` +
        `<td><strong>${fmt(s)}</strong> <span class="chip ${cls}">${lab}</span></td>` +
        `<td>${Math.abs(diff) < 0.05 ? 'At the median' : `${diff > 0 ? 'Above' : 'Below'} median by ${fmt(Math.abs(diff))}`}</td>` +
        `<td>${fmt(k.burnout)}</td><td>${fmt(k.vacancy)}%</td><td>${fmt(k.ed)}%</td></tr>`;
    }).join('');
  }
  $('#countryTable').addEventListener('click', (ev) => { const tr = ev.target.closest('tr[data-country]'); if (tr) selectCountry(tr.dataset.country, true); });
  $('#countryTable').addEventListener('keydown', (ev) => {
    const tr = ev.target.closest('tr[data-country]');
    if (tr && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); selectCountry(tr.dataset.country, true); }
  });

  // ---------- step 2: regions ----------
  function renderRegions() {
    const y = String(state.year);
    if (isAll()) {
      $('#regionsSub').textContent = 'Choose a country first (step 1 or the Country menu).';
      $('#regionList').innerHTML = '<p class="muted">No country selected.</p>';
      $('#regionDetail').innerHTML = `<p class="muted">${esc(CF.strain.caveat)}</p>`;
      return;
    }
    const regs = CF.regions.filter((r) => String(r.country_id) === state.country).sort((a, c) => c.strain_by_year[y] - a.strain_by_year[y]);
    $('#regionsSub').textContent = `${C().name}, ${y}: regions sorted by strain, worst first. ${CF.strain.caveat}`;
    $('#regionList').innerHTML = `<h3>Regions in ${esc(C().name)}</h3><ul class="regionlist">${regs.map((r) =>
      `<li><button type="button" data-region="${r.system_id}" class="${String(r.system_id) === state.region ? 'is-selected' : ''}" aria-pressed="${String(r.system_id) === state.region}">` +
      `<span>${esc(r.name)}</span><strong>${fmt(r.strain_by_year[y])}</strong>` +
      `${r.hotspot_by_year[y] ? '<span class="chip high">Hotspot</span>' : ''}${r.rising_by_year[y] ? '<span class="chip warn">Rising</span>' : ''}</button></li>`).join('')}</ul>` +
      '<p class="muted small">Hotspot = top 20% of all regions this year. Rising = strain up more than 10 points in two years.</p>';
    const r = state.region ? regionById.get(state.region) : null;
    if (!r) { $('#regionDetail').innerHTML = '<p class="muted">Select a region to see its strain, trend and model view.</p>'; return; }
    const c = C(), s = r.strain_by_year[y];
    const trend = (field) => r.trend.map((x) => ({ x: x.t, y: x[field] }));
    const ex = CF.shap.by_region[String(r.system_id)];
    const contribs = ex ? ex.contribs.slice().sort((a, d) => Math.abs(d.value) - Math.abs(a.value)).slice(0, 6) : [];
    const cmax = Math.max(0.01, ...contribs.map((x) => Math.abs(x.value)));
    $('#regionDetail').innerHTML =
      `<h3>${esc(r.name)} <small class="muted">${esc(r.area_type)} · ${int(r.population_thousands * 1000)} people</small></h3>` +
      `<div class="compare"><div><span>Region strain</span><strong>${fmt(s)}</strong></div><div><span>${esc(c.name)}</span><strong>${fmt(c.strain_by_year[y])}</strong></div><div><span>${esc(c.income_group)} median</span><strong>${fmt(c.peer_median_income_by_year[y])}</strong></div></div>` +
      `<div class="minihead">Vacancy rate · %</div>${lineChart(trend('vacancy'), { color: 'var(--teal)', lo: 4, hi: 13, label: 'Region vacancy trend', W: 700, H: 150 })}` +
      `<div class="minihead">Burnout index</div>${lineChart(trend('burnout'), { color: 'var(--coral)', lo: 50, hi: 80, label: 'Region burnout trend', W: 700, H: 150 })}` +
      `<div class="minihead">ED seen within 4 hours · %</div>${lineChart(trend('ed'), { color: 'var(--blue)', lo: 55, hi: 90, label: 'Region ED trend', W: 700, H: 150 })}` + foot() +
      (ex ? `<details class="modelview"><summary>Model view: what moves this region's predicted 2025 ED share (the model did not beat the baseline)</summary>` +
        `<p class="small">${esc(CF.shap.prediction_label)} Prediction: <strong>${fmt(ex.prediction)}%</strong>. ${CF.shap.method === 'shap' ? 'SHAP values.' : 'Feature contribution (approximation): change in the prediction when one feature is set to its country median.'}</p>` +
        contribs.map((x) => `<div class="barrow"><span>${esc(FEATURE_LABEL[x.feature] || x.feature)}</span><div class="bartrack diverge"><div class="barfill ${x.value < 0 ? 'neg' : ''}" style="width:${(50 * Math.abs(x.value)) / cmax}%;${x.value < 0 ? 'right:50%' : 'left:50%'}"></div></div><strong>${signed(x.value, 2)}</strong></div>`).join('') + '</details>' : '');
  }
  $('#regionList').addEventListener('click', (ev) => {
    const btn = ev.target.closest('button[data-region]');
    if (btn) { state.region = btn.dataset.region; renderAll(); $('#regionDetail').scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }
  });

  // ---------- step 3: simulator ----------
  function simRows(d) {
    let regs = CF.regions;
    if (state.region) regs = [regionById.get(state.region)];
    else if (!isAll()) regs = regs.filter((r) => String(r.country_id) === state.country);
    return regs.map((r) => ({ r, s: sim.by_region[String(r.system_id)].find((x) => x.d === d) }));
  }
  function changes(rows, d) {
    const one = rows.length === 1 ? rows[0].s : null;
    const span = (beta) => [-d * beta.est, Math.min(-d * beta.p10, -d * beta.p90), Math.max(-d * beta.p10, -d * beta.p90)];
    return {
      one,
      burnout: one ? [one.d_burnout, one.d_burnout_p10, one.d_burnout_p90] : span(b),
      ed: one ? [one.d_ed, one.d_ed_p10, one.d_ed_p90] : span(e),
      posts: rows.reduce((a, x) => a + x.s.posts_to_fill, 0),
    };
  }
  function bandBar(label, [est, lo, hi], unit, scale) {
    const pos = (v) => Math.min(100, Math.max(0, 50 + (v / scale) * 50));
    const zero = lo <= 0 && hi >= 0;
    return `<div class="bandrow"><div class="bandhead"><span>${label}</span><strong>${signed(est, 2)}${unit}</strong></div>` +
      `<div class="bandtrack" role="img" aria-label="${esc(label)}: estimate ${signed(est, 2)}, range ${signed(lo, 2)} to ${signed(hi, 2)}" title="${esc(sim.band_meaning)}"><div class="bandzero"></div>` +
      `<div class="bandrange" style="left:${pos(lo)}%;width:${Math.max(0.8, pos(hi) - pos(lo))}%"></div><div class="bandest" style="left:${pos(est)}%"></div></div>` +
      `<div class="bandfoot">Range ${signed(lo, 2)} to ${signed(hi, 2)}${unit}. ${esc(sim.band_meaning)}${zero ? ' <strong>The range includes zero: no clear association.</strong>' : ''}</div></div>`;
  }
  function renderSim() {
    const d = state.d;
    const rows = simRows(d), ch = changes(rows, d);
    const vacant = rows.reduce((a, x) => a + x.s.vacant_now, 0);
    const funded = rows.reduce((a, x) => a + x.s.vacant_now / (x.s.v_now / 100), 0);
    $('#dLabel').textContent = `${fmt(d, 1)} points`;
    $('#simSub').textContent = `${sim.year} staff survey · scope: ${scopeName()}. Choose a region in step 2 to plan for one region.`;
    $('#simBaseline').innerHTML = `Vacancy now: <strong>${fmt((vacant / funded) * 100)}%</strong> of funded doctor and nurse posts (${int(vacant)} vacant posts, weighted by posts).`;
    $('#postsBig').textContent = int(ch.posts);
    $('#postsNote').textContent = `posts to fill to cut vacancies by ${fmt(d, 1)} points in ${rows.length === 1 ? rows[0].r.name : `each of ${rows.length} regions`} (never below 0.5%).`;
    $('#bands').innerHTML = `<p class="small muted">${ch.one ? 'For this region' : 'For a region whose vacancy rate falls by this many points'}, in our model:</p>` +
      bandBar('Burnout index change (same year)', ch.burnout, ' points', 6) + bandBar('ED 4-hour share change (next year)', ch.ed, ' pts', 1);
    const top = rows.filter((x) => x.s.posts_to_fill > 0).sort((a, c) => c.s.posts_to_fill - a.s.posts_to_fill).slice(0, 5);
    $('#topRegionsTitle').textContent = rows.length === 1 ? 'This region' : 'Regions with the most posts to fill';
    $('#topRegions').innerHTML = top.length ? top.map((x) => `<tr><td>${esc(x.r.name)}</td><td>${fmt(x.s.v_now)}%</td><td><strong>${int(x.s.posts_to_fill)}</strong></td></tr>`).join('')
      : '<tr><td colspan="3">Move the slider above 0 to see posts to fill.</td></tr>';
    renderBrief(rows, ch, d);
  }

  // ---------- step 4: recruitment ----------
  function renderRecruitment() {
    const y = String(state.year), ry = CF.recruitment_meta.year;
    if (isAll()) {
      const dep = CF.recruitment_flags.filter((f) => f.dependent), vul = CF.recruitment_flags.filter((f) => f.vulnerable);
      $('#recruitNote').innerHTML = `<div class="grid flaggrid"><div class="card flagcard"><h3><span class="chip high">Dependent</span> ${dep.length} countries</h3><p class="small">${esc(CF.recruitment_meta.dependent_rule)}</p><p>${dep.map((f) => `${esc(f.country_name)} (${fmt(f.intl_recruit_pct)}%)`).join(', ')}</p></div>` +
        `<div class="card flagcard"><h3><span class="chip warn">Vulnerable</span> ${vul.length} countries</h3><p class="small">${esc(CF.recruitment_meta.vulnerable_rule)}</p><p>${vul.map((f) => `${esc(f.country_name)} (${fmt(f.doctors_per_1000, 2)} per 1,000)`).join(', ')}</p></div></div>`;
    } else {
      const f = flagById.get(state.country), flagged = f.dependent || f.vulnerable;
      $('#recruitNote').innerHTML = `<div class="card flagnote ${flagged ? 'flagged' : ''}"><h3>${esc(f.country_name)}: ${f.dependent ? '<span class="chip high">Dependent on international recruitment</span> ' : ''}${f.vulnerable ? '<span class="chip warn">Vulnerable to outward recruitment</span> ' : ''}${!flagged ? '<span class="chip low">No recruitment flag</span>' : ''}</h3>` +
        `<p>${fmt(f.intl_recruit_pct)}% of practising doctors trained abroad and ${fmt(f.doctors_per_1000, 2)} doctors per 1,000 people (${ry}, official data).</p><p><strong>Recommendation:</strong> ${esc(f.recommendation)}</p></div>`;
    }
    const list = CF.countries.map((c) => ({ id: String(c.country_id), name: c.name, pct: c.kpis_by_year[y].intl_recruit }))
      .sort((a, c) => c.pct - a.pct).map((r, i) => ({ ...r, rank: i + 1 }));
    let show = list.slice(0, 8);
    const sel = list.find((r) => r.id === state.country);
    if (sel && !show.includes(sel)) show = [...show, sel];
    const max = Math.max(...show.map((r) => r.pct));
    $('#officialRecruitSub').textContent = `${y} · top 8 of 32 countries${sel && sel.rank > 8 ? `, plus ${sel.name}` : ''} · country mean of regions`;
    $('#officialRecruit').innerHTML = show.map((r) =>
      `<div class="barrow${sel && r.id === sel.id ? ' is-selected' : ''}"><span>${String(r.rank).padStart(2, '0')} ${esc(r.name)}</span><div class="bartrack"><div class="barfill" style="width:${(100 * r.pct) / max}%"></div></div><strong>${fmt(r.pct)}%</strong></div>`).join('');
    renderFlows();
  }
  function renderFlows() {
    const box = $('#flowChart');
    if (isAll()) { $('#flowSub').textContent = 'Select a country to see its illustrative source mix'; box.innerHTML = '<p class="muted">No country selected.</p>'; return; }
    const rows = CF.recruitment_flows.rows.filter((r) => String(r.destination_country_id) === state.country)
      .sort((a, c) => c.share_of_intl_trained_doctors_pct - a.share_of_intl_trained_doctors_pct).slice(0, 6);
    const exp = CF.recruitment_flows.exposure.rows.find((r) => String(r.source_country_id) === state.country);
    $('#flowSub').textContent = `Destination: ${C().name} · simulated by our team`;
    const max = Math.max(...rows.map((r) => r.share_of_intl_trained_doctors_pct));
    box.innerHTML = rows.map((r) => `<div class="barrow sim"><span>${esc(r.source_country)}</span><div class="bartrack"><div class="barfill" style="width:${(100 * r.share_of_intl_trained_doctors_pct) / max}%"></div></div><strong>${fmt(r.share_of_intl_trained_doctors_pct)}%</strong></div>`).join('') +
      (exp ? `<p class="small"><strong>As a source (simulated):</strong> ${esc(C().name)} appears in the mix of ${exp.dependent_destinations.length} dependent ${exp.dependent_destinations.length === 1 ? 'country' : 'countries'}: ${exp.dependent_destinations.map((x) => `${esc(x.destination)} ${fmt(x.share_pct)}%`).join(', ')}.</p>` : '') +
      '<p class="small">Shares are assumptions made by our team. They are not observed migration counts and must not be quoted as findings.</p>';
  }
  $('#flowToggle').addEventListener('click', () => {
    const box = $('#flowChart'), open = box.hidden;
    box.hidden = !open; $('#flowToggle').setAttribute('aria-expanded', String(open));
    $('#flowToggle').textContent = open ? 'Hide illustrative flows (simulated)' : 'Show illustrative flows (simulated)';
  });

  // ---------- step 5: brief ----------
  function renderBrief(rows, ch, d) {
    const flag = isAll()
      ? `${CF.recruitment_flags.filter((f) => f.dependent).length} countries are dependent on international recruitment and ${CF.recruitment_flags.filter((f) => f.vulnerable).length} are vulnerable to it`
      : flagById.get(state.country).recommendation;
    const where = state.region ? regionById.get(state.region).name : isAll() ? 'every region' : `every region of ${C().name}`;
    const [b0, b1, b2] = ch.burnout, [e0, e1, e2] = ch.ed;
    $('#briefText').textContent =
      `Reducing vacancies in ${where} by ${fmt(d, 1)} points means about ${int(ch.posts)} posts to fill (${sim.year} survey, head count). ` +
      `In our model this is associated with a burnout change of ${signed(b0, 1)} points (${signed(b1, 1)} to ${signed(b2, 1)}) and an ED 4-hour change of ${signed(e0, 2)} points (${signed(e1, 2)} to ${signed(e2, 2)})` +
      `${e1 <= 0 && e2 >= 0 ? ', a range that includes zero, so there is no clear association with ED performance' : ''}. ` +
      `Recruitment check: ${flag}${/[.!?]$/.test(flag) ? '' : '.'} Synthetic data; associations, not proven causes.`;
  }
  $('#copyBrief').addEventListener('click', async () => {
    const text = $('#briefText').textContent;
    try { await navigator.clipboard.writeText(text); $('#copyStatus').textContent = 'Copied.'; } catch {
      const range = document.createRange(); range.selectNodeContents($('#briefText'));
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
      $('#copyStatus').textContent = 'Selected. Press Ctrl+C (Cmd+C on Mac) to copy.';
    }
  });

  // ---------- model card, limits ----------
  function renderModel() {
    const v = CF.validation, card = v.model_card, g = v.gate;
    const loco = card.filter((r) => r.split === 'loco'), time = card.filter((r) => r.split === 'time');
    const tm = (m) => time.find((r) => r.model === m);
    $('#modelCard').innerHTML = "<h3>Predicting next year's ED 4-hour share</h3>" +
      (v.headline_mode === 'descriptive' ? "<p class=\"callout\"><strong>Our models did not beat the strongest baseline (last year's value plus the average yearly change); we show associations only.</strong></p>" : '') +
      `<div class="tablewrap"><table class="datatable compact"><thead><tr><th>Model</th><th>LOCO MAE</th><th>LOCO median R²</th><th>Time-split MAE</th><th>Error vs strongest baseline (LOCO)</th><th>n</th></tr></thead><tbody>${
        loco.map((r) => `<tr${r.model === g.ed_next.best_model ? ' class="is-selected"' : ''}><td>${esc(MODEL_LABEL[r.model] || r.model)}</td><td>${fmt(r.pooled_mae, 2)}</td><td>${fmt(r.median_fold_r2, 2)}</td><td>${tm(r.model) ? fmt(tm(r.model).pooled_mae, 2) : '—'}</td><td>${signed(-r.mae_improvement_pct, 1)}%</td><td>${r.n}</td></tr>`).join('')
      }</tbody></table></div>` +
      `<p class="small">LOCO = trained on 31 countries, tested on the 32nd, for all 32. MAE in percentage points; lower is better. A minus sign in the error column means better than the baseline. The time split (train 2018–2021, test 2022–2023) also tested a country fixed-effects regression: MAE ${fmt(tm('fe_regression') ? tm('fe_regression').pooled_mae : NaN, 2)}.</p>` +
      `<p class="small"><strong>Next-year burnout:</strong> ${esc(MODEL_LABEL[g.burnout_next.best_model])} ${g.burnout_next.beats_strongest_baseline ? 'beats' : 'does not beat'} the strongest baseline on LOCO by ${fmt(Math.abs(g.burnout_next.mae_improvement_pct), 1)}% MAE, but not on the time split. <strong>Elective waits:</strong> descriptive only; the best model is ${fmt(Math.abs(g.elective_next.mae_improvement_pct), 1)}% ${g.elective_next.beats_strongest_baseline ? 'better' : 'worse'} than the baseline.</p>` + foot();
    const gl = CF.shap.global.slice(0, 8), gmax = Math.max(...gl.map((x) => x.mean_abs));
    $('#importanceCard').innerHTML = `<h3>What the ED model relies on</h3><p class="small">${CF.shap.method === 'shap' ? 'Mean |SHAP value|.' : 'Permutation importance: how much the error rises when a feature is shuffled.'} Model: ${esc(MODEL_LABEL[CF.shap.model] || CF.shap.model)}.</p>` +
      gl.map((x) => `<div class="barrow"><span>${esc(FEATURE_LABEL[x.feature] || x.feature)}</span><div class="bartrack"><div class="barfill" style="width:${(100 * Math.max(0, x.mean_abs)) / gmax}%"></div></div><strong>${fmt(x.mean_abs, 2)}</strong></div>`).join('') + foot();
    $('#slopesCard').innerHTML = `<h3>Within-country associations</h3><p class="small">Fixed-effects regressions (country and year), standard errors clustered by country.</p><div class="tablewrap"><table class="datatable compact"><thead><tr><th>Model</th><th>Term</th><th>Coefficient</th><th>95% CI</th><th>n</th></tr></thead><tbody>${
      v.slopes.map((s) => `<tr><td>${esc(s.model)}</td><td>${esc(s.term)}</td><td>${fmt(s.coef, 3)}</td><td>${fmt(s.ci_low, 3)} to ${fmt(s.ci_high, 3)}</td><td>${s.n}</td></tr>`).join('')}</tbody></table></div>` + foot();
  }
  function renderLimits() {
    $('#canShow').innerHTML = CF.data_notes.can_show.map((x) => `<li>${esc(x)}</li>`).join('');
    $('#cantShow').innerHTML = CF.data_notes.cannot_show.map((x) => `<li>${esc(x)}</li>`).join('');
  }

  // ---------- state changes ----------
  function selectCountry(id, scroll) {
    state.country = String(id); state.region = null; $('#country').value = state.country;
    renderAll();
    if (scroll && !isAll()) location.href = pageUrl('regions.html');
  }
  $('#country').addEventListener('change', () => selectCountry($('#country').value, false));
  $('#year').addEventListener('change', () => { state.year = Number($('#year').value); renderAll(); });
  $('#dSlider').addEventListener('input', () => { state.d = Number($('#dSlider').value); renderSim(); document.dispatchEvent(new Event('cf:state')); });

  // ---------- pages: each tab is its own HTML file; the selection travels in the URL ----------
  const PAGE_FILES = { overview: 'index.html', countries: 'countries.html', regions: 'regions.html', simulator: 'simulator.html',
    recruitment: 'recruitment.html', brief: 'brief.html', model: 'model.html', limits: 'limits.html' };
  const FILES = new Set(Object.values(PAGE_FILES));
  function stateQuery() {
    const q = new URLSearchParams();
    if (state.region) q.set('region', state.region);
    else if (!isAll()) q.set('country', C().iso3);
    if (state.year !== LATEST) q.set('year', state.year);
    if (state.d !== 3) q.set('d', state.d);
    const s = q.toString();
    return s ? `?${s}` : '';
  }
  const pageUrl = (file) => file + stateQuery();
  // Old one-page links (index.html#regions, or #simulator inside an Ask answer) open the matching page.
  const legacy = PAGE_FILES[location.hash.slice(1)];
  if (legacy && legacy !== 'index.html' && document.body.dataset.page === 'overview') {
    location.replace(legacy + location.search);
    return;
  }
  // Every link to a dashboard page keeps the current country, year, region and slider.
  document.addEventListener('click', (ev) => {
    const a = ev.target.closest && ev.target.closest('a[href]');
    if (!a || a.target || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button !== 0) return;
    const raw = a.getAttribute('href');
    let file = null;
    if (raw.startsWith('#')) file = PAGE_FILES[raw.slice(1)] || null;
    else {
      const u = new URL(raw, location.href);
      const name = u.pathname.split('/').pop() || 'index.html';
      if (u.origin === location.origin && FILES.has(name)) {
        file = (u.hash && PAGE_FILES[u.hash.slice(1)]) || name;
        if (u.search) { ev.preventDefault(); location.href = file + u.search; return; }   // the link names its own selection
      }
    }
    if (!file) return;
    ev.preventDefault();
    location.href = pageUrl(file);
  });

  function renderAll() {
    renderKpis(); renderOverview(); renderCountries(); renderRegions(); renderSim(); renderRecruitment();
    document.dispatchEvent(new Event('cf:state')); // keeps the Ask CareForce context line in sync
  }
  renderBanner(); renderModel(); renderLimits(); renderAll();
})();
