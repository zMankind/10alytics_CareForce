/* CareForce Twin dashboard.
 * Every number is computed in the browser from data.js (official 10Alytics
 * tables, plus one SIMULATED_SUPPLEMENTARY table used only in the
 * recruitment section, where it is labelled). Averages are unweighted means
 * over region rows unless a label says otherwise.
 */
(() => {
  'use strict';
  const D = window.CAREFORCE_DATA;
  if (!D) {
    document.body.innerHTML = '<p class="empty">Dashboard data could not be loaded. Keep data.js beside index.html.</p>';
    return;
  }

  // ---------- helpers ----------
  const $ = (s) => document.querySelector(s);
  const num = Number;
  const mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : NaN);
  const fmt = (x, d = 1) => (Number.isFinite(x) ? x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) : '—');
  const int = (x) => (Number.isFinite(x) ? Math.round(x).toLocaleString('en-US') : '—');
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pearson = (xs, ys) => {
    const n = xs.length;
    if (n < 3) return NaN;
    const mx = mean(xs), my = mean(ys);
    let sxy = 0, sxx = 0, syy = 0;
    for (let i = 0; i < n; i++) { const a = xs[i] - mx, b = ys[i] - my; sxy += a * b; sxx += a * a; syy += b * b; }
    return sxy / Math.sqrt(sxx * syy);
  };
  const SYNTH = 'Synthetic data: simulated for the 10Alytics challenge, not real-world evidence.';

  const countryMap = new Map(D.countries.map((c) => [String(c.country_id), c]));
  const systemMap = new Map(D.systems.map((s) => [String(s.system_id), s]));
  const yearOfDate = new Map(D.dates.map((d) => [String(d.date_id), num(d.year)]));
  const countryName = (id) => countryMap.get(String(id))?.country_name || 'Unknown';
  const years = [...new Set(D.workforce.map((r) => num(r.survey_year)))].sort((a, b) => a - b);
  const latestYear = years[years.length - 1];

  // ---------- controls ----------
  $('#year').innerHTML = years.map((y) => `<option value="${y}" ${y === latestYear ? 'selected' : ''}>${y}</option>`).join('');
  $('#country').innerHTML += D.countries.slice().sort((a, b) => a.country_name.localeCompare(b.country_name))
    .map((c) => `<option value="${esc(c.country_id)}">${esc(c.country_name)}</option>`).join('');
  // Shareable links: ?country=GBR&year=2022 (ISO3 code, survey year).
  const params = new URLSearchParams(location.search);
  const iso = (params.get('country') || '').toUpperCase();
  const linked = D.countries.find((c) => c.iso3 === iso);
  if (linked) $('#country').value = String(linked.country_id);
  if (years.includes(num(params.get('year')))) $('#year').value = params.get('year');
  const selected = () => $('#country').value;
  const isAll = () => selected() === 'all';
  const year = () => num($('#year').value);
  const scopeName = () => (isAll() ? 'All countries' : countryName(selected()));
  const inScope = (r) => isAll() || String(r.country_id) === String(selected());

  const perfRows = () => D.performance.filter(inScope);
  const wfRows = (y) => D.workforce.filter((r) => inScope(r) && (y === undefined || num(r.survey_year) === y));
  const perfYearMean = (rows, metric, y) => mean(rows.filter((r) => yearOfDate.get(String(r.date_id)) === y).map((r) => num(r[metric])));

  // ---------- line chart (axis grows to fit the data) ----------
  function lineChart(points, { color, lo, hi, label, W = 520, H = 220 }) {
    const L = 45, R = 14, T = 12, B = 30;
    const ys = points.map((p) => p.y).filter(Number.isFinite);
    let min = Math.min(lo, Math.floor(Math.min(...ys)));
    let max = Math.max(hi, Math.ceil(Math.max(...ys)));
    if (min === max) max = min + 1;
    const xs = points.map((p) => p.x), xmin = Math.min(...xs), xmax = Math.max(...xs);
    const X = (x) => L + ((x - xmin) / (xmax - xmin || 1)) * (W - L - R);
    const Y = (y) => T + ((max - y) / (max - min)) * (H - T - B);
    let svg = `<svg class="svgchart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">`;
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
  const footer = (extra) => `<div class="chartfoot">${extra ? esc(extra) + ' · ' : ''}${SYNTH}</div>`;

  // ---------- KPIs ----------
  function renderKpis() {
    const y = year(), pr = perfRows(), wr = wfRows(y);
    const items = [
      ['ED patients seen within 4 hours', `${fmt(perfYearMean(pr, 'ed_4hr_pct', y))}%`, `${y} mean of region-quarters`, 'teal'],
      ['Elective waiting time', `${fmt(perfYearMean(pr, 'elective_wait_weeks', y))} weeks`, `${y} mean of region-quarters`, 'blue'],
      ['Staff shortage (vacancy rate)', `${fmt(mean(wr.map((r) => num(r.vacancy_rate_pct))))}%`, `${y} staff survey, mean of regions`, 'coral'],
      ['Staff burnout index', fmt(mean(wr.map((r) => num(r.burnout_index)))), `${y} staff survey · 0 none to 100 severe`, 'gold'],
    ];
    $('#kpis').innerHTML = items.map(([l, v, f, c]) =>
      `<div class="card"><div class="kpi-label"><i class="dot" style="background:var(--${c})"></i>${l}</div><div class="kpi-value">${v}</div><div class="kpi-foot">${f}</div></div>`).join('');
    $('#scopeText').textContent = `${scopeName()} · ${y} · synthetic data`;
  }

  // ---------- service performance ----------
  function annual(rows, metric) {
    return years.map((y) => ({ x: y, y: perfYearMean(rows, metric, y) }));
  }
  function renderPerf() {
    const pr = perfRows();
    $('#performance').innerHTML =
      `<div class="card chartcard"><div class="chart-title"><div><h3>Emergency patients seen within 4 hours</h3><p>${esc(scopeName())} · annual mean of 4 quarters · higher is better</p></div></div>` +
      lineChart(annual(pr, 'ed_4hr_pct'), { color: 'var(--teal)', lo: 55, hi: 90, label: 'ED four-hour performance by year (%)' }) +
      footer('Percent of ED patients') + '</div>' +
      `<div class="card chartcard"><div class="chart-title"><div><h3>Elective waiting time</h3><p>${esc(scopeName())} · annual mean of 4 quarters · lower is better</p></div></div>` +
      lineChart(annual(pr, 'elective_wait_weeks'), { color: 'var(--coral)', lo: 5, hi: 25, label: 'Median elective wait by year (weeks)' }) +
      footer('Median wait, weeks') + '</div>';
  }

  // ---------- workforce ----------
  function renderWorkforce() {
    const byYear = (field) => years.map((y) => ({ x: y, y: mean(wfRows(y).map((r) => num(r[field]))) }));
    const v = byYear('vacancy_rate_pct'), b = byYear('burnout_index');
    $('#workforceChart').innerHTML =
      `<div class="twin"><div><div class="minihead">Vacancy rate · %</div>${lineChart(v, { color: 'var(--teal)', lo: 4, hi: 13, label: 'Vacancy rate by year (%)', H: 170 })}</div>` +
      `<div><div class="minihead">Burnout index · 0–100</div>${lineChart(b, { color: 'var(--coral)', lo: 50, hi: 80, label: 'Burnout index by year', H: 170 })}</div></div>` +
      footer(`${scopeName()} · mean of regions per survey year`);

    const y = year(), wr = wfRows(y);
    const peak = b.reduce((m, p) => (p.y > m.y ? p : m), b[0]);
    const first = b[0], last = b[b.length - 1], vFirst = v[0], vLast = v[v.length - 1];
    const both = last.y > first.y && vLast.y > vFirst.y;
    const all = wfRows();
    const r = pearson(all.map((x) => num(x.vacancy_rate_pct)), all.map((x) => num(x.burnout_index)));
    $('#insight').innerHTML =
      `<div class="eyebrow">Readout · ${esc(scopeName())}</div>` +
      `<h3>Burnout peaked in ${peak.x}, at ${fmt(peak.y)}.</h3>` +
      `<p>In ${last.x}, burnout was ${fmt(last.y)} and the vacancy rate ${fmt(vLast.y)}%, against ${fmt(first.y)} and ${fmt(vFirst.y)}% in ${first.x}. ` +
      `${both ? `Both are still above their ${first.x} level.` : `At least one is back at or below its ${first.x} level.`} This is a pattern in the data, not proof of cause.</p>` +
      `<div class="insightstats"><div><strong>${fmt(mean(wr.map((x) => num(x.vacancy_rate_pct))))}%</strong><small>vacancy · ${y}</small></div>` +
      `<div><strong>${fmt(mean(wr.map((x) => num(x.burnout_index))))}</strong><small>burnout · ${y}</small></div>` +
      `<div><strong>r = ${fmt(r, 2)}</strong><small>vacancy vs burnout · ${all.length} region-years</small></div></div>`;
  }

  // ---------- country table ----------
  function renderTable() {
    const y = year();
    const rows = D.countries.map((c) => {
      const p = D.performance.filter((r) => String(r.country_id) === String(c.country_id));
      const w = D.workforce.filter((r) => String(r.country_id) === String(c.country_id) && num(r.survey_year) === y);
      return {
        id: String(c.country_id), name: c.country_name, income: c.income_group,
        ed: perfYearMean(p, 'ed_4hr_pct', y), wait: perfYearMean(p, 'elective_wait_weeks', y),
        doctors: mean(w.map((r) => num(r.doctors_per_1000))), vac: mean(w.map((r) => num(r.vacancy_rate_pct))),
      };
    }).sort((a, b) => b.wait - a.wait).map((r, i) => ({ ...r, rank: i + 1 }));
    const shown = isAll() ? rows : rows.filter((r) => r.id === String(selected()));
    $('#tableTitle').textContent = `${y}: countries ranked by elective waiting time, longest first`;
    $('#countryTable').innerHTML = shown.map((r) =>
      `<tr><td><span class="rank">${String(r.rank).padStart(2, '0')}</span>&nbsp; ${esc(r.name)}</td><td>${esc(r.income)}</td><td>${fmt(r.ed)}%</td><td><strong>${fmt(r.wait)}</strong> wk</td><td>${fmt(r.doctors, 2)}</td><td>${fmt(r.vac)}%</td></tr>`).join('') ||
      '<tr><td colspan="6">No rows available.</td></tr>';
  }

  // ---------- posts-to-fill scenario ----------
  // Per region: filled = (doctors + nurses per 1,000) x population in thousands (a head count).
  // funded = filled / (1 - v); open now = funded x v; posts to fill = funded x (v - target), at least 0.
  // Funded posts are held constant, so filling posts lowers the vacancy rate.
  function scenario() {
    const t = num($('#targetSlider').value) / 100, y = year();
    const regions = wfRows(y).map((r) => {
      const s = systemMap.get(String(r.system_id));
      if (!s) return null;
      const filled = (num(r.doctors_per_1000) + num(r.nurses_per_1000)) * num(s.population_thousands);
      const v = num(r.vacancy_rate_pct) / 100;
      if (!(v < 1)) return null;
      const funded = filled / (1 - v);
      return { name: s.system_name, country: countryName(r.country_id), v, funded, open: funded * v, fill: Math.max(0, funded * (v - t)) };
    }).filter(Boolean);
    const funded = regions.reduce((a, r) => a + r.funded, 0);
    const open = regions.reduce((a, r) => a + r.open, 0);
    const fill = regions.reduce((a, r) => a + r.fill, 0);
    const atTarget = regions.filter((r) => r.fill === 0).length;

    $('#targetLabel').textContent = `${fmt(t * 100, 1)}%`;
    $('#scenarioYear').textContent = `${y}`;
    const plainMean = mean(regions.map((r) => r.v)) * 100;
    $('#baselineLabel').textContent = `${fmt((open / funded) * 100)}% weighted by funded posts (mean of regions ${fmt(plainMean)}%), ${int(open)} open posts`;
    $('#fillEstimate').textContent = int(fill);
    $('#fillNote').textContent = `posts to fill to bring every region in ${scopeName()} down to ${fmt(t * 100, 1)}% or lower. ${atTarget} of ${regions.length} regions are already at or below it.`;
    const top = regions.filter((r) => r.fill > 0).sort((a, b) => b.fill - a.fill).slice(0, 5);
    $('#regionTable').innerHTML = top.length
      ? top.map((r) => `<tr><td>${esc(r.name)}</td><td>${fmt(r.v * 100)}%</td><td><strong>${int(r.fill)}</strong></td></tr>`).join('')
      : '<tr><td colspan="3">Every region is already at or below this target.</td></tr>';
  }

  // ---------- recruitment ----------
  function renderRecruitment() {
    const y = year();
    // Official: share of practising doctors trained abroad (international_recruit_pct), country mean of regions.
    const byCountry = D.countries.map((c) => {
      const w = D.workforce.filter((r) => String(r.country_id) === String(c.country_id) && num(r.survey_year) === y);
      return { id: String(c.country_id), name: c.country_name, pct: mean(w.map((r) => num(r.international_recruit_pct))), doc: mean(w.map((r) => num(r.doctors_per_1000))) };
    }).sort((a, b) => b.pct - a.pct).map((r, i) => ({ ...r, rank: i + 1 }));
    let list = byCountry.slice(0, 8);
    const sel = byCountry.find((r) => r.id === String(selected()));
    if (sel && !list.includes(sel)) list = [...list, sel];
    const max = Math.max(...list.map((r) => r.pct));
    $('#officialRecruitSubtitle').textContent = `${y} · top 8 of 32 countries${sel && sel.rank > 8 ? `, plus ${sel.name}` : ''}`;
    $('#officialRecruit').innerHTML = list.map((r) =>
      `<div class="barrow${sel && r.id === sel.id ? ' is-selected' : ''}"><span>${String(r.rank).padStart(2, '0')} ${esc(r.name)}</span><div class="bartrack"><div class="barfill" style="width:${(100 * r.pct) / max}%"></div></div><strong>${fmt(r.pct)}%</strong></div>`).join('') +
      footer('Official column international_recruit_pct, mean of regions');
    $('#officialRecruitNote').textContent = sel
      ? `${sel.name}: ${fmt(sel.pct)}% of practising doctors trained abroad in ${y} (rank ${sel.rank} of 32), with ${fmt(sel.doc, 2)} doctors per 1,000 people.`
      : 'Pick a country to see its own share and rank.';

    // Simulated: modelled source-country mix.
    const dest = isAll() ? '1' : String(selected());
    const destName = isAll() ? 'United Kingdom (example)' : countryName(dest);
    const flows = D.recruitmentFlows.filter((r) => String(r.destination_country_id) === dest)
      .sort((a, b) => num(b.share_of_intl_trained_doctors_pct) - num(a.share_of_intl_trained_doctors_pct)).slice(0, 6);
    $('#recruitmentSubtitle').textContent = `Destination: ${destName}`;
    if (!flows.length) { $('#flowChart').innerHTML = '<div class="empty">No modelled source mix for this destination.</div>'; return; }
    const fmax = Math.max(...flows.map((f) => num(f.share_of_intl_trained_doctors_pct)));
    $('#flowChart').innerHTML = flows.map((f) =>
      `<div class="barrow sim"><span>${esc(f.source_country)}</span><div class="bartrack"><div class="barfill" style="width:${(100 * num(f.share_of_intl_trained_doctors_pct)) / fmax}%"></div></div><strong>${fmt(num(f.share_of_intl_trained_doctors_pct))}%</strong></div>`).join('') +
      '<div class="chartfoot sim-foot">SIMULATED_SUPPLEMENTARY: made by our team, not observed migration data. ' + SYNTH + '</div>';
  }

  // ---------- nav highlight ----------
  const links = [...document.querySelectorAll('.nav a')];
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) if (e.isIntersecting) links.forEach((a) => a.classList.toggle('active', a.getAttribute('href') === `#${e.target.id}`));
  }, { rootMargin: '-40% 0px -55% 0px' });
  links.forEach((a) => { const t = document.querySelector(a.getAttribute('href')); if (t) io.observe(t); });

  function render() { renderKpis(); renderPerf(); renderWorkforce(); renderTable(); scenario(); renderRecruitment(); }
  $('#country').addEventListener('change', render);
  $('#year').addEventListener('change', render);
  $('#targetSlider').addEventListener('input', scenario);
  render();
})();
