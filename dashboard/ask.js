/* Ask CareForce: a floating iPhone-style chat docked top right of the dashboard.
 * Drag it by the top of the phone; "‹ Dashboard" hides it to a pill launcher; the sidebar link and the
 * gold "Ask CareForce" button reopen it.
 * Live mode: POST /api/ask on the CareForce server (python agent/server.py); the API key stays there.
 * Offline mode: precomputed answers from ask_offline.js (works from file:// and static hosting).
 * Answers are rendered as text, never innerHTML; links come from a fixed allow-list. */
(function () {
  "use strict";

  var OFFLINE = window.CF_ASK_OFFLINE || { questions: [] };
  var FOOTER = OFFLINE.footer || "Synthetic data. Associations, not proven causes.";
  var LINK_OK = /^(#(overview|countries|regions|simulator|recruitment|brief|model|limits|ask)|index\.html\?(country=[A-Z]{3}|region=\d{1,3})(#[a-z]+)?)$/;
  var MAX_CHARS = 500;
  var HISTORY_MESSAGES = 12;            // 6 turns
  var SLOW_MS = 10000;
  var TIMEOUT_MS = 90000;
  var CHIPS_SHOWN = 5;
  var STORE = "cfAskPhone";             // remembers open/closed and position for this browser tab
  var SVG = "http://www.w3.org/2000/svg";

  var state = { mode: "offline", busy: false, history: [], view: "open" };
  var ui = {};

  function h(tag, props, children) {
    var node = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      if (k === "text") node.textContent = props[k];
      else if (k === "className") node.className = props[k];
      else if (k.slice(0, 2) === "on") node.addEventListener(k.slice(2), props[k]);
      else node.setAttribute(k, props[k]);
    });
    (children || []).forEach(function (c) {
      if (c) node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return node;
  }

  function icon(className, viewBox, paths) {
    var s = document.createElementNS(SVG, "svg");
    s.setAttribute("class", className); s.setAttribute("viewBox", viewBox); s.setAttribute("aria-hidden", "true");
    paths.forEach(function (p) {
      var el = document.createElementNS(SVG, p[0]);
      Object.keys(p[1]).forEach(function (k) { el.setAttribute(k, p[1][k]); });
      s.appendChild(el);
    });
    return s;
  }

  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

  function load() { try { return JSON.parse(sessionStorage.getItem(STORE)) || {}; } catch (e) { return {}; } }
  function save(patch) {
    try { var s = load(); Object.keys(patch).forEach(function (k) { s[k] = patch[k]; }); sessionStorage.setItem(STORE, JSON.stringify(s)); } catch (e) { /* private mode */ }
  }

  /* ---------- context from the dashboard selection ---------- */

  function data() { return window.CF || {}; }

  function find(list, key, id) {
    list = list || [];
    for (var i = 0; i < list.length; i++) if (String(list[i][key]) === String(id)) return list[i];
    return null;
  }

  function getContext() {
    var s = window.CF_STATE || {};
    var c = s.country && s.country !== "all" ? find(data().countries, "country_id", s.country) : null;
    var r = s.region ? find(data().regions, "system_id", s.region) : null;
    var slider = document.getElementById("dSlider");
    var value = slider ? Number(slider.value) : null;
    return {
      country: c ? c.iso3 : null, countryName: c ? c.name : null,
      region: r ? r.code : null, regionName: r ? r.name : null,
      year: Number(s.year) || (data().meta && data().meta.latest_year) || 2024,
      slider: value !== null && isFinite(value) ? value : null
    };
  }

  function updateContext() {
    var c = getContext();
    var parts = [c.regionName || c.countryName || "All countries", String(c.year)];
    if (c.slider !== null) parts.push("slider " + c.slider.toFixed(1));
    ui.context.textContent = parts.join(" · ");
  }

  function watchContext() {
    ["country", "year"].forEach(function (id) {
      var node = document.getElementById(id);
      if (node) node.addEventListener("change", function () { setTimeout(updateContext, 0); });
    });
    var slider = document.getElementById("dSlider");
    if (slider) slider.addEventListener("input", updateContext);
    document.addEventListener("cf:state", updateContext);   // dashboard.js dispatches this on every render
  }

  /* ---------- mode ---------- */

  function setMode(mode) {
    state.mode = mode;
    ui.presence.className = "cfp-presence " + mode;
    ui.presenceText.textContent = mode === "live" ? "Live AI" : "Preset answers";
    ui.input.placeholder = mode === "live" ? "Ask CareForce…" : "Search preset answers…";
  }

  function checkHealth(done) {
    done = done || function () {};
    if (!/^https?:$/.test(location.protocol) || !window.fetch) { setMode("offline"); done(); return; }
    var ctrl = window.AbortController ? new AbortController() : null;
    var timer = setTimeout(function () { if (ctrl) ctrl.abort(); }, 2500);
    fetch("/api/health", { signal: ctrl ? ctrl.signal : undefined, cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { setMode(d && d.ok && d.live ? "live" : "offline"); })
      .catch(function () { setMode("offline"); })
      .then(function () { clearTimeout(timer); done(); });
  }

  /* ---------- phone: open / hide / drag / clock ---------- */

  function setView(view) {
    state.view = view;
    ui.phone.hidden = view !== "open";
    ui.launcher.hidden = view === "open";
    if (view === "open") ui.launcher.classList.remove("has-new");
    save({ view: view });
    if (view === "open") { keepInView(); setTimeout(function () { ui.input.focus({ preventScroll: true }); }, 60); }
  }

  function open() {
    setView("open");
    ui.phone.classList.remove("cfp-pop"); void ui.phone.offsetWidth; ui.phone.classList.add("cfp-pop");
  }

  function keepInView() {
    if (!ui.phone.style.left) return;
    var r = ui.phone.getBoundingClientRect();
    ui.phone.style.left = Math.min(Math.max(0, r.left), window.innerWidth - r.width) + "px";
    ui.phone.style.top = Math.min(Math.max(0, r.top), window.innerHeight - 80) + "px";
  }

  function makeDraggable(handle) {
    var start = null;
    handle.addEventListener("pointerdown", function (e) {
      if (e.button !== 0 || e.target.closest("button") || window.innerWidth < 700) return;
      var r = ui.phone.getBoundingClientRect();
      start = { x: e.clientX, y: e.clientY, left: r.left, top: r.top };
      handle.setPointerCapture(e.pointerId);
      ui.phone.classList.add("is-dragging");
    });
    handle.addEventListener("pointermove", function (e) {
      if (!start) return;
      var w = ui.phone.offsetWidth;
      ui.phone.style.left = Math.min(Math.max(0, start.left + e.clientX - start.x), window.innerWidth - w) + "px";
      ui.phone.style.top = Math.min(Math.max(0, start.top + e.clientY - start.y), window.innerHeight - 80) + "px";
      ui.phone.style.right = "auto";
    });
    function end() {
      if (!start) return;
      start = null; ui.phone.classList.remove("is-dragging");
      save({ left: ui.phone.style.left, top: ui.phone.style.top });
    }
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
    window.addEventListener("resize", keepInView);
  }

  function tick() {
    var d = new Date();
    ui.clock.textContent = d.getHours() + ":" + String(d.getMinutes()).padStart(2, "0");
  }

  /* ---------- asking ---------- */

  function setBusy(busy) {
    state.busy = busy;
    ui.input.disabled = busy;
    ui.send.disabled = busy;
    Array.prototype.forEach.call(ui.phone.querySelectorAll(".cfp-chip"), function (b) { b.disabled = busy; });
    ui.typing.hidden = !busy;
    if (busy) ui.thread.appendChild(ui.typing);
    ui.typingNote.textContent = "";
  }

  function scrollDown() { ui.thread.scrollTop = ui.thread.scrollHeight; }

  function newTurn(q) {
    ui.welcome.hidden = true;
    ui.clear.hidden = false;
    ui.thread.appendChild(h("div", { className: "cfp-row you" }, [h("div", { className: "cfp-bubble you", text: q })]));
    var box = h("div", { className: "cfp-bubble bot" });
    var row = h("div", { className: "cfp-row bot" }, [box]);
    row.hidden = true;
    ui.thread.appendChild(row);
    scrollDown();
    return { row: row, box: box };
  }

  function submit(text) {
    var q = (text || "").trim();
    if (!q || state.busy) return;
    if (q.length > MAX_CHARS) { ui.note.textContent = "Please keep questions under " + MAX_CHARS + " characters."; return; }
    ui.note.textContent = "";
    if (state.view !== "open") open();
    ui.input.value = "";
    var t = newTurn(q);
    if (state.mode === "live") askLive(q, t);
    else { t.row.hidden = false; answerOffline(q, t.box, false); scrollDown(); }
  }

  function askLive(q, t) {
    setBusy(true);
    scrollDown();
    var slow = setTimeout(function () { ui.typingNote.textContent = "Still checking…"; }, SLOW_MS);
    var ctrl = window.AbortController ? new AbortController() : null;
    var timeout = setTimeout(function () { if (ctrl) ctrl.abort(); }, TIMEOUT_MS);
    var ctx = getContext();
    fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: q,
        history: state.history.slice(-HISTORY_MESSAGES),
        context: { country: ctx.country, region: ctx.region, year: ctx.year, slider: ctx.slider }
      }),
      signal: ctrl ? ctrl.signal : undefined
    })
      .then(function (r) { if (!r.ok) throw new Error("status " + r.status); return r.json(); })
      .then(function (d) {
        render(t.box, d, { offline: false });
        if (!d.blocked) {
          state.history.push({ role: "user", content: q }, { role: "assistant", content: d.answer });
          state.history = state.history.slice(-HISTORY_MESSAGES);
        }
      })
      .catch(function () { setMode("offline"); answerOffline(q, t.box, true); })
      .then(function () {
        clearTimeout(slow); clearTimeout(timeout);
        setBusy(false);
        t.row.hidden = false;
        scrollDown();
        if (state.view !== "open") ui.launcher.classList.add("has-new");
        else ui.input.focus({ preventScroll: true });
      });
  }

  function norm(s) { return (s || "").toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim(); }

  var STOP = { the: 1, and: 1, what: 1, which: 1, how: 1, does: 1, are: 1, was: 1, for: 1, this: 1, that: 1, with: 1 };

  function closestPresets(q) {
    var words = norm(q).split(" ").filter(function (w) { return w.length > 2 && !STOP[w]; });
    return OFFLINE.questions.map(function (p) {
      var text = norm(p.question + " " + p.answer);
      return { p: p, score: words.filter(function (w) { return text.indexOf(w) >= 0; }).length };
    }).filter(function (x) { return x.score > 0; })
      .sort(function (a, b) { return b.score - a.score; }).slice(0, 3).map(function (x) { return x.p; });
  }

  function chip(p) {
    return h("button", { type: "button", className: "cfp-chip", text: p.question, onclick: function () { submit(p.question); } });
  }

  function answerOffline(q, box, fellBack) {
    var preset = null;
    OFFLINE.questions.forEach(function (p) { if (norm(p.question) === norm(q)) preset = p; });
    if (preset) {
      render(box, preset, { offline: true, note: fellBack ? "Live AI is unavailable right now, so this is the precomputed answer." : "" });
      return;
    }
    clear(box);
    box.appendChild(h("p", { className: "cfp-text", text: fellBack
      ? "Live AI is unavailable right now, so I can only give precomputed answers."
      : "Live AI isn't running on this copy of the dashboard, so I can only give precomputed answers." }));
    var close = closestPresets(q);
    if (close.length) {
      box.appendChild(h("p", { className: "cfp-note", text: "Closest questions I can answer:" }));
      box.appendChild(h("div", { className: "cfp-chips" }, close.map(chip)));
    }
    box.appendChild(h("p", { className: "cfp-foot", text: FOOTER }));
  }

  /* ---------- rendering ---------- */

  function argText(args) {
    if (!args || typeof args !== "object") return String(args || "");
    return Object.keys(args).map(function (k) { return k + "=" + JSON.stringify(args[k]); }).join(", ");
  }

  function render(box, d, opts) {
    clear(box);
    if (opts.note) box.appendChild(h("p", { className: "cfp-note", text: opts.note }));
    box.appendChild(h("p", { className: "cfp-text", text: d.answer || "I couldn't answer that." }));

    if (d.blocked && d.table && d.table.length) {
      box.appendChild(h("div", { className: "cfp-tablewrap" }, [
        h("table", { className: "cfp-table" }, [
          h("tbody", {}, d.table.map(function (r) {
            return h("tr", { title: r.source }, [h("td", { text: r.field }), h("td", { text: String(r.value) })]);
          }))
        ])
      ]));
    }

    var links = (d.links || []).filter(function (l) { return l && LINK_OK.test(l.href); }).slice(0, 2);
    if (links.length) {
      box.appendChild(h("p", { className: "cfp-links" }, links.map(function (l) {
        return h("a", { href: l.href, text: l.label + " ›" });
      })));
    }

    var badges = [];
    if (d.simulated) badges.push(h("span", { className: "cfp-badge sim", text: "Simulated assumption" }));
    if (opts.offline) badges.push(h("span", { className: "cfp-badge", text: "Precomputed" }));
    box.appendChild(h("p", { className: "cfp-foot" }, [d.footer || FOOTER].concat(badges)));

    var trace = d.trace || [];
    box.appendChild(h("details", { className: "cfp-trace" }, [
      h("summary", { text: "How I got this · " + trace.length + " lookup" + (trace.length === 1 ? "" : "s") }),
      trace.length
        ? h("ol", {}, trace.map(function (t) {
          return h("li", {}, [h("code", { text: t.tool + "(" + argText(t.args) + ")" }), " → " + (t.summary || "")]);
        }))
        : h("p", { text: "No lookups were needed." })
    ]));
  }

  /* ---------- build ---------- */

  function statusIcons() {
    return h("span", { className: "cfp-sysicons" }, [
      icon("cfp-signal", "0 0 18 12", [["rect", { x: 0, y: 8, width: 3, height: 4, rx: 1 }], ["rect", { x: 5, y: 5.5, width: 3, height: 6.5, rx: 1 }],
        ["rect", { x: 10, y: 3, width: 3, height: 9, rx: 1 }], ["rect", { x: 15, y: 0, width: 3, height: 12, rx: 1 }]]),
      icon("cfp-wifi", "0 0 16 12", [["path", { d: "M8 11.5 5.6 9a3.4 3.4 0 0 1 4.8 0Z" }],
        ["path", { d: "M2.9 6.3a7.2 7.2 0 0 1 10.2 0l-1.4 1.4a5.2 5.2 0 0 0-7.4 0Z" }],
        ["path", { d: "M.2 3.6a11 11 0 0 1 15.6 0l-1.4 1.4a9 9 0 0 0-12.8 0Z" }]]),
      icon("cfp-battery", "0 0 27 12", [["rect", { x: .5, y: .5, width: 23, height: 11, rx: 3, fill: "none", stroke: "currentColor", opacity: ".45" }],
        ["rect", { x: 2, y: 2, width: 17, height: 8, rx: 1.6 }], ["rect", { x: 24.6, y: 4, width: 1.8, height: 4, rx: .9, opacity: ".45" }]])
    ]);
  }

  function init() {
    if (document.getElementById("cfAskPhone")) return;

    ui.clock = h("span", { className: "cfp-clock" });
    var statusbar = h("div", { className: "cfp-statusbar" }, [ui.clock, h("span", { className: "cfp-island", "aria-hidden": "true" }), statusIcons()]);

    ui.presence = h("span", { className: "cfp-presence offline", "aria-hidden": "true" });
    ui.presenceText = h("span", {});
    var back = h("button", { type: "button", className: "cfp-back", "aria-label": "Hide Ask CareForce", title: "Hide",
      onclick: function () { setView("closed"); } }, [h("span", { "aria-hidden": "true", text: "‹" }), "Dashboard"]);
    ui.clear = h("button", { type: "button", className: "cfp-clear", text: "Clear", onclick: function () {
      clear(ui.thread); ui.thread.appendChild(ui.welcome); ui.welcome.hidden = false; ui.clear.hidden = true; state.history = [];
    } });
    ui.clear.hidden = true;
    var header = h("div", { className: "cfp-header" }, [
      back,
      h("div", { className: "cfp-contact" }, [
        h("span", { className: "cfp-avatar" }, [h("img", { src: "logo.svg", alt: "" })]),
        h("strong", { id: "cfAskTitle", text: "Ask CareForce" }),
        h("small", {}, [ui.presence, ui.presenceText])
      ]),
      ui.clear
    ]);

    ui.chips = h("div", { className: "cfp-chips" }, OFFLINE.questions.slice(0, CHIPS_SHOWN).map(chip));
    ui.welcome = h("div", { className: "cfp-welcome" }, [
      h("div", { className: "cfp-row bot" }, [h("div", { className: "cfp-bubble bot" }, [
        h("p", { className: "cfp-text", text: "Hi 👋 I'm CareForce. Ask me about any country, region, year or measure. Every number I give is looked up in the data and checked." })
      ])]),
      h("p", { className: "cfp-note center", text: "Try asking" }),
      ui.chips
    ]);
    ui.typingNote = h("span", { className: "cfp-typing-note" });
    ui.typing = h("div", { className: "cfp-row bot cfp-typing", role: "status", "aria-label": "CareForce is checking the data" },
      [h("div", { className: "cfp-bubble bot dots" }, [h("i"), h("i"), h("i")]), ui.typingNote]);
    ui.typing.hidden = true;
    ui.thread = h("div", { className: "cfp-thread", "aria-live": "polite" }, [ui.welcome]);

    ui.context = h("span", {});
    ui.input = h("textarea", { id: "askInput", rows: "1", maxlength: String(MAX_CHARS), "aria-label": "Your question",
      onkeydown: function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(ui.input.value); } },
      oninput: function () { ui.input.style.height = "auto"; ui.input.style.height = Math.min(ui.input.scrollHeight, 88) + "px"; } });
    ui.send = h("button", { type: "submit", className: "cfp-send", "aria-label": "Send" },
      [icon("cfp-arrow", "0 0 24 24", [["path", { d: "M12 19V6M6.5 11 12 5.5 17.5 11", fill: "none", stroke: "currentColor", "stroke-width": "2.6", "stroke-linecap": "round", "stroke-linejoin": "round" }]])]);
    ui.note = h("p", { className: "cfp-note err", role: "status" });
    var form = h("form", { className: "cfp-compose", onsubmit: function (e) { e.preventDefault(); submit(ui.input.value); } },
      [h("div", { className: "cfp-field" }, [ui.input, ui.send])]);

    var screen = h("div", { className: "cfp-screen" }, [
      statusbar, header, ui.thread,
      h("div", { className: "cfp-dock" }, [
        h("p", { className: "cfp-context" }, [h("span", { text: "Asking about " }), ui.context]),
        form, ui.note, h("span", { className: "cfp-home", "aria-hidden": "true" })
      ])
    ]);
    ui.phone = h("section", { id: "cfAskPhone", className: "cfp", role: "dialog", "aria-labelledby": "cfAskTitle" }, [
      h("span", { className: "cfp-btn-side left1", "aria-hidden": "true" }), h("span", { className: "cfp-btn-side left2", "aria-hidden": "true" }),
      h("span", { className: "cfp-btn-side right", "aria-hidden": "true" }), screen
    ]);
    ui.launcher = h("button", { type: "button", className: "cfp-launcher", onclick: open, "aria-label": "Open Ask CareForce" },
      [h("span", { className: "cfp-avatar small" }, [h("img", { src: "logo.svg", alt: "" })]), "Ask CareForce", h("span", { className: "cfp-dot", "aria-hidden": "true" })]);

    document.body.appendChild(ui.phone);
    document.body.appendChild(ui.launcher);
    makeDraggable(statusbar);
    makeDraggable(header);
    tick(); setInterval(tick, 20000);

    // Any #ask link on the page opens the phone.
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest('a[href="#ask"]');
      if (a) { e.preventDefault(); open(); }
    });

    var saved = load();
    if (saved.left && saved.top && window.innerWidth >= 700) {
      ui.phone.style.left = saved.left; ui.phone.style.top = saved.top; ui.phone.style.right = "auto";
    }
    var preset = new URLSearchParams(location.search).get("ask");
    var startView = preset ? "open" : (saved.view === "closed" ? "closed" : (window.innerWidth < 700 ? "closed" : "open"));
    setMode("offline");
    setView(startView);
    if (startView === "open") ui.phone.classList.add("cfp-pop");
    updateContext();
    watchContext();
    // Shareable/demo links: index.html?ask=Which+countries+are+most+strained%3F asks once the mode is known.
    checkHealth(function () { if (preset) submit(preset.slice(0, MAX_CHARS)); });
  }

  window.CFAsk = { submit: function (q) { submit(q); }, open: open, mode: function () { return state.mode; } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
