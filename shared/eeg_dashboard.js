/* =====================================================================
   EEG dashboard: draws every chart and table from window.EEG_DATA
   (written by make_dashboard.py into shared/eeg_data.js). No libraries: charts are
   plain SVG. Colours come from the CSS variables in eeg_dashboard.css.

   Lives in shared/, so neither page depends on the other. Two pages load it:
     - preprocessing/dashboard/index.html (standalone, display only; its app.js calls mount)
     - the study station (web/index.html), which calls window.EEGDashboard.mount(...)
       inside its own layout.
   ===================================================================== 
*/

(function () {

let DATA = null;          // window.EEG_DATA at mount time
let ROOT_EL = document.documentElement;   // element carrying the .dash colour tokens
let PAGE_EL = null;       // where pages are drawn
let TABS_EL = null;       // where the tab links go
let PREFIX = "";          // hash prefix: "" standalone (#overview), "dashboard/" in the station
let ERP_BANDS = [];
let tooltip = null;

const SVG_NS = "http://www.w3.org/2000/svg";

// Make an HTML element
function h(tag, attrs = {}, ...children){
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)){
        if (k === "onclick") node.addEventListener("click", v);
        else if (v !== null && v !== undefined) node.setAttribute(k, v);
    }

    for (const c of children.flat()){
        if(c !== null && c !== undefined) node.append(c instanceof Node ? c: String(c));
    }
    return node;
}

// Make an SVG element and add it to a parent: s(parent, "line", {x1: 0, ...})
function s(parent, tag, attrs = {}){
    const node = document.createElementNS(SVG_NS, tag);

    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (parent) parent.append(node);
    return node;
}

// Read a colour defined in style.css
function cssColour(name){
    return getComputedStyle(ROOT_EL).getPropertyValue(name).trim();
}

// Drawing widths match the card's inner width at desktop size, so chart text is drawn ~1:1.
const FULL = 1080;   // full-width card: 1120 content - 2 × 20 padding
const HALF = 512;    // half-width card: (1120 - 16 gap) / 2 - 2 × 20 padding
const THIRD = 322;   // third-width card: (1120 - 2 × 16 gap) / 3 - 2 × 20 padding
const fmt = (v, digits = 1) => (v === null || v === undefined || Number.isNaN(v) ? "-": Number(v).toFixed(digits));
const toneVar = (i) => `--tone-${Math.min(i+1, 6)}`;
// Condition names from config.EVENT_ID: "70dB" -> "70 dB" (older data: "tone_3" -> "Tone 3").
const toneName = (t) => t === "all_tones" ? "All tone levels"
    : String(t).replace(/^(\d+)dB$/, "$1 dB").replace(/^tone_(\d+)$/, "Tone $1");
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const capital = (t) => String(t).charAt(0).toUpperCase() + String(t).slice(1);

// ---- Trigger codes: every chart that shows stimuli names the codes they came from ----
const CATEGORY_CODES = () => DATA.settings.CATEGORY_CODES || { pleasant: 1, neutral: 2, unpleasant: 3 };
const TONE_CODES = () => Object.values(DATA.settings.EVENT_ID || {});
const OTHER_CODES = () => Object.values(DATA.settings.ALL_EVENT_CODES || {})
    .filter((c) => !TONE_CODES().includes(c) && !Object.values(CATEGORY_CODES()).includes(c));

// The trigger code of a condition: "85dB" -> 7, "pleasant" -> 1 (undefined for pooled conditions)
const codeOf = (cond) => (DATA.settings.EVENT_ID || {})[cond] ?? CATEGORY_CODES()[cond];

// A set of codes, short: [4, 5, 6, 7, 8] -> "4–8"; [10, 11] -> "10, 11"
function codeList(codes) {
    const c = [...new Set(codes.filter((v) => v !== undefined && v !== null))].sort((a, b) => a - b);
    return c.length > 2 && c[c.length - 1] - c[0] === c.length - 1 ? `${c[0]}–${c[c.length - 1]}` : c.join(", ");
}
const codesWord = (codes) => `code${codes.length === 1 ? "" : "s"} ${codeList(codes)}`;
// Beside the onset line of tone-locked charts: which triggers time zero is
const toneOnsetLabel = () => capital(codesWord(TONE_CODES()));

// A condition's display name with its code: "85 dB · code 7"; pooled conditions get the code range
function withCode(name, conds) {
    const codes = [].concat(conds).map(codeOf);
    return codes.some((c) => c === undefined) || !codes.length ? name : `${name} · ${codesWord(codes)}`;
}

// What a trigger means, in words: "70 dB tone · pleasant picture", "Pleasant picture", "Loudness prompt"
function eventLabel(ev) {
    if (TONE_CODES().includes(ev.code)) return `${toneName(ev.name)} tone${ev.category ? ` · ${ev.category} picture` : ""}`;
    if (Object.values(CATEGORY_CODES()).includes(ev.code)) return `${capital(ev.name)} picture`;
    return capital(String(ev.name).replace(/_/g, " "));
}

// The same, as short as possible, for labels beside a stem: "85 dB", "Pleasant", "Loudness prompt"
function eventShort(ev) {
    if (TONE_CODES().includes(ev.code)) return toneName(ev.name);
    return capital(String(ev.name).replace(/_/g, " "));
}

function eventKind(ev) {
    if (TONE_CODES().includes(ev.code)) return "tone";
    if (Object.values(CATEGORY_CODES()).includes(ev.code)) return "picture";
    return "other";
}

// Legend for trigger kinds, each with its codes: "Tone · codes 4–8"
const triggerLegend = () => legend([
    { name: `Tone · ${codesWord(TONE_CODES())}`, color: "--c-mean" },
    { name: `Picture · ${codesWord(Object.values(CATEGORY_CODES()))}`, color: "--ink" },
    { name: `Other trigger${OTHER_CODES().length ? ` · ${codesWord(OTHER_CODES())}` : ""}`, color: "--c-before" },
]);

// The nearest event within `tol` pixels of px, or null
function nearestEvent(events, sx, px, tol = 6) {
    let near = null;
    for (const e of events) if (Math.abs(sx(e.t) - px) <= tol && (!near || Math.abs(sx(e.t) - px) < Math.abs(sx(near.t) - px))) near = e;
    return near;
}

/* Trigger lane: one stem per trigger, height = its code, drawn into an existing SVG so it shares the
   x scale of the EEG above it. Each stem is labelled with its code and, when there is room, a short name.
     svg, sx           : target SVG and the x scale of the chart it sits under
     events            : [{t, code, name}] already limited to the visible range
     left, right, top, bottom : the lane's box in SVG units; axis : <g> for ticks */
function drawTriggerLane(svg, sx, events, { left, right, top, bottom, axis }) {
    const codes = events.map((e) => e.code);
    const sy = linearScale([0, Math.max(15, ...codes)], [bottom, top + 12]);
    s(svg, "text", { class: "axis-title", transform: `translate(12 ${(top + bottom) / 2}) rotate(-90)`, "text-anchor": "middle" }).textContent = "Code";
    for (const v of [0, 5, 10, 15]) {
        s(axis, "line", { class: "grid-line", x1: left, x2: right, y1: sy(v), y2: sy(v) });
        s(axis, "text", { x: left - 6, y: sy(v) + 4, "text-anchor": "end" }).textContent = v;
    }
    // Labels never overlap: a code needs 12 px, "code · name" needs about 6 px per character
    let lastEnd = -Infinity;
    events.forEach((e, i) => {
        const x = sx(e.t);
        s(svg, "line", { class: `stem ${eventKind(e)}`, x1: x, x2: x, y1: sy(0), y2: sy(e.code) });
        const named = `${e.code} · ${eventShort(e)}`;
        const nextX = i + 1 < events.length ? sx(events[i + 1].t) : right;
        const room = Math.min(nextX, right) - x;
        if (room >= named.length * 6 + 8 && x - 4 >= lastEnd) {
            s(svg, "text", { class: "stem-label", x: x - 4, y: sy(e.code) - 4 }).textContent = named;
            lastEnd = x - 4 + named.length * 6;
        } else if (x - 6 >= lastEnd) {
            s(svg, "text", { class: "stem-label", x, y: sy(e.code) - 4, "text-anchor": "middle" }).textContent = e.code;
            lastEnd = x + 6;
        }
    });
    return sy;
}

/* A stand-alone trigger lane with the same margins as lineChart (no y label), to sit under small multiples.
     x0, x1 : the time range of the charts above; events : [{t, code, name}]; width, height; xLabel */
function triggerLaneChart({ x0, x1, events, width = FULL, height = 132, xLabel }) {
    const W = width, H = height, m = { top: 8, right: 16, bottom: xLabel ? 38 : 22, left: 40 };
    const box = h("div", { class: "chart recording" });
    const svg = s(null, "svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Trigger codes" });
    box.append(svg);
    const sx = linearScale([x0, x1], [m.left, W - m.right]);
    const axis = s(svg, "g", { class: "axis" });
    for (const v of niceTicks(x0, x1, 8)) s(axis, "text", { x: sx(v), y: H - m.bottom + 15, "text-anchor": "middle" }).textContent = v;
    if (xLabel) s(svg, "text", { class: "axis-title", x: (m.left + W - m.right) / 2, y: H - 4, "text-anchor": "middle" }).textContent = xLabel;
    const visible = events.filter((e) => e.t >= x0 && e.t <= x1);
    drawTriggerLane(svg, sx, visible, { left: m.left, right: W - m.right, top: m.top, bottom: H - m.bottom, axis });
    const cross = s(svg, "line", { class: "crosshair", y1: m.top, y2: H - m.bottom, visibility: "hidden" });
    const hit = s(svg, "rect", { x: m.left, y: m.top, width: W - m.left - m.right, height: H - m.top - m.bottom, fill: "transparent" });
    hit.addEventListener("mousemove", (event) => {
        const r = svg.getBoundingClientRect(), px = ((event.clientX - r.left) / r.width) * W;
        const near = nearestEvent(visible, sx, px);
        const cx = near ? sx(near.t) : px;
        cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("visibility", "visible");
        showTooltip(event, near ? `Code ${near.code} · ${eventLabel(near)}` : `${fmt(sx.invert(px), 2)} s`,
            near ? [{ label: "Time", value: `${fmt(near.t, 2)} s` }] : []);
    });
    hit.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); hideTooltip(); });
    return box;
}

// A scale turns a data value into a pixel position
function linearScale([d0, d1], [r0, r1]){
    const f = (v) => r0 + ((v-d0) / (d1-d0 || 1) * (r1-r0));
    f.invert = (p) => d0 + ((p - r0) / (r1 - r0)) * (d1 - d0); 
    return f;
}

function logScale([d0, d1], [r0, r1]){
    const lin = linearScale([Math.log10(d0), Math.log10(d1)], [r0, r1]);
    const f = (v) => lin(Math.log10(v));
    f.invert = (p) => 10 ** lin.invert(p);
    return f;
}

// About `count` round-numbered ticks between lo and hi (e.g. -10, -5, 0, 5, 10)
function niceTicks(lo, hi, count=5){
    const raw = (hi - lo) / count;
    const mag = 10 ** Math.floor(Math.log10(raw || 1));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((st) => raw <= st) || raw;
    const ticks = []

    for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) ticks.push(+v.toFixed(10));
    return ticks;
}

// Smallest and largest value across several arrays, ignoring missing values
function extent(arrays){
    let lo = Infinity, hi = -Infinity;
    for (const arr of arrays) for (const v of arr || []){
        if (v !== null && !Number.isNaN(v)) {
            lo = Math.min(lo, v);
            hi = Math.max(hi, v);
        }
    }

    return lo === Infinity ? [0, 1]: [lo, hi];
}

// Tooltip (the element is set by mount)

function showTooltip(event, title, rows){
    tooltip.replaceChildren(
        h("div", {class: "tt-title"}, title),
        ...rows.map((r) => h("div", {class: "tt-row"}, 
            r.color ? h("span", {class: "swatch", style: `background: var(${r.color})`}) : null,
            r.label, h("b", {}, r.value))),
    );

    tooltip.hidden = false;
    const pad = 14;
    const box = tooltip.getBoundingClientRect();

    let x = event.clientX + pad; 
    let y = event.clientY + pad;

    if (x + box.width > window.innerWidth) x = event.clientX - box.width - pad;
    if (y + box.height > window.innerHeight) y = event.clientY - box.height - pad;

    tooltip.style.left = `${x}px`;
    tooltip.style.top = `${y}px`;
}

function hideTooltip(){ if (tooltip) tooltip.hidden = true; }

// Legend: items: [{name, color: "--css-var", box: true/ false}]
function legend(items){
    return h("div", {class: "legend"},
        items.map((it) => h("span", {},
            h("span", {class: `swatch${it.box ? " box" : ""}`, style: `background: var(${it.color})`}), it.name)));
}

// Drawing linecharts
/* opts:
     x        : array of x values (e.g. times in ms), shared by every series
     series   : [{name, values, color: "--css-var", width, opacity, inLegend, inTooltip}]
     height   : drawing height; width : drawing width (default 760; use HALF in two-column cards).
                The SVG always stretches to fill its card, so text stays readable at ~1:1.
     xLabel, yLabel, xUnit, yUnit
     xLog     : true for a log x axis (spectra)
     xTicks   : optional [{x, label}] to replace the automatic x ticks
     bands    : [{from, to, label}] shaded windows (N1/P2)
     markers  : [{x, label}] dashed vertical lines (filter cut-offs)
     events   : [{t, code, name}] vertical lines for triggers (solid = tone, dashed = picture, dotted = other);
                hovering near one names it in the tooltip
     onset    : true to draw a solid line at x = 0
     onsetLabel : text beside the onset line, e.g. "Codes 4–8" (the triggers the chart is locked to)
     dots     : true to draw a dot at every point (for short series)
     note     : text shown instead of data (e.g. "dropped (bad channel)")      
*/

function lineChart(opts){
    const W = opts.width || FULL;
    const H = opts.height || 280;
    const m = {top: 14, right: 16, bottom: opts.xLabel ? 38 : 22, left: opts.yLabel ? 52 : 40};
    const box = h("div", {class: "chart"});
    const shown = opts.series.filter((sr) => sr.inLegend !== false);

    if (opts.legend !== false && shown.length > 0) box.append(legend(shown));

    const svg = s(null, "svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.title || "line chart" });
    box.append(svg);

    const x = opts.x;
    const[x0, x1] = [x[0], x[x.length - 1]];
    let [y0, y1] = opts.yDomain || extent(opts.series.map((sr) => sr.values));
    if(!opts.yDomain) {
        const padY = (y1 - y0) * 0.08 || 1;
        y0 -= padY;
        y1 += padY;
    }

    const sx = (opts.xLog ? logScale : linearScale)([x0, x1], [m.left, W - m.right]);
    const sy = linearScale([y0, y1], [H - m.bottom, m.top]);

    // Shaded windows, grid zero line
    for (const b of opts.bands || []) {
        s(svg, "rect", { class: "band", x: sx(b.from), y: m.top, width: sx(b.to) - sx(b.from), height: H - m.top - m.bottom });
        s(svg, "text", { class: "band-label", x: (sx(b.from) + sx(b.to)) / 2, y: m.top + 12, "text-anchor": "middle" }).textContent = b.label;
    }

    const g = s(svg, "g", {class: "axis"});

    for(const v of niceTicks(y0, y1, opts.yTickCount || 5)){
        s(g, "line", {class: "grid-line", x1: m.left, x2: W - m.right, y1: sy(v), y2: sy(v)});
        s(g, "text", {x: m.left - 6, y: sy(v) + 4, "text-anchor": "end"}).textContent = v;
    }

    if(y0 < 0 && y1 > 0) s(svg, "line", {class: "zero-line", x1: m.left, x2: W - m.right, y1: sy(0), y2: sy(0)});

    const xTicks = opts.xTicks || (opts.xLog
    ? [0.5, 1, 2, 5, 10, 20, 30, 60, 100].filter((v) => v >= x0 && v <= x1).map((v) => ({ x: v, label: v }))
    : niceTicks(x0, x1, 8).map((v) => ({ x: v, label: v })));

    for (const t of xTicks) s(g, "text", {x: sx(t.x), y: H - m.bottom + 15, "text-anchor": "middle"}).textContent = t.label;

    if (opts.xLabel) s(svg, "text", {class: "axis-title", x: (m.left + W - m.right) / 2, y: H - 4, "text-anchor": "middle"}).textContent = opts.xLabel;
    if (opts.yLabel) s(svg, "text", { class: "axis-title", transform: `translate(12 ${(m.top + H - m.bottom) / 2}) rotate(-90)`, "text-anchor": "middle" }).textContent = opts.yLabel;

    // Reference lines
    if (opts.onset && x0 < 0) {
        s(svg, "line", { class: "onset-line", x1: sx(0), x2: sx(0), y1: m.top, y2: H - m.bottom });
        // Left of the line, in the pre-stimulus part, so it never meets the N1/P2 labels
        if (opts.onsetLabel) s(svg, "text", { class: "marker-label", x: sx(0) - 4, y: m.top + 10, "text-anchor": "end" }).textContent = opts.onsetLabel;
    }
    for (const mk of opts.markers || []) {
        s(svg, "line", { class: "marker", x1: sx(mk.x), x2: sx(mk.x), y1: m.top, y2: H - m.bottom });
        s(svg, "text", { class: "marker-label", x: sx(mk.x) + 3, y: m.top + 10 }).textContent = mk.label;
    }
    const events = (opts.events || []).filter((ev) => ev.t >= x0 && ev.t <= x1);
    for (const ev of events) {
        s(svg, "line", { class: `event-line ${eventKind(ev)}`, x1: sx(ev.t), x2: sx(ev.t), y1: m.top, y2: H - m.bottom });
    }

    if (opts.note) {
        s(svg, "text", { class: "empty-note", x: (m.left + W - m.right) / 2, y: (m.top + H - m.bottom) / 2, "text-anchor": "middle" }).textContent = opts.note;
        return box;
    }

    // The lines themselves (a gap is left wherever a value is missing)
    for (const sr of opts.series) {
        let d = "", pen = false;
        sr.values.forEach((v, i) => {
        if (v === null || Number.isNaN(v)) { pen = false; return; }
        d += `${pen ? "L" : "M"}${sx(x[i]).toFixed(1)},${sy(v).toFixed(1)}`;
        pen = true;
        });
        s(svg, "path", { class: "series", d, style: `stroke: var(${sr.color}); stroke-width: ${sr.width || 2}; opacity: ${sr.opacity ?? 1}` });
        if (opts.dots) sr.values.forEach((v, i) => {
        if (v !== null) s(svg, "circle", { class: "dot", cx: sx(x[i]), cy: sy(v), r: sr.width > 2 ? 5 : 3.5, style: `fill: var(${sr.color})` });
        });
    }

    // Hover: crosshair + tooltip with every series' value at the nearest x
    const cross = s(svg, "line", { class: "crosshair", y1: m.top, y2: H - m.bottom, visibility: "hidden" });
    const hit = s(svg, "rect", { x: m.left, y: m.top, width: W - m.left - m.right, height: H - m.top - m.bottom, fill: "transparent" });
    hit.addEventListener("mousemove", (event) => {
        const r = svg.getBoundingClientRect();
        const px = ((event.clientX - r.left) / r.width) * W;
        const target = sx.invert(px);
        let i = 0;
        for (let k = 1; k < x.length; k++) if (Math.abs(x[k] - target) < Math.abs(x[i] - target)) i = k;
        cross.setAttribute("x1", sx(x[i])); cross.setAttribute("x2", sx(x[i])); cross.setAttribute("visibility", "visible");
        const rows = opts.series.filter((sr) => sr.inTooltip !== false)
        .map((sr) => ({ label: sr.name, color: sr.color, value: `${fmt(sr.values[i], opts.yDigits ?? 1)} ${opts.yUnit || ""}` }));
        const xText = opts.xTicks ? (opts.xTicks.find((t) => t.x === x[i]) || {}).label : `${fmt(x[i], opts.xDigits ?? 0)} ${opts.xUnit || ""}`;
        const near = nearestEvent(events, sx, px);
        if (near) rows.unshift({ label: `Code ${near.code}`, value: eventLabel(near) });
        showTooltip(event, xText, rows);
    });
    hit.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); hideTooltip(); });
    return box;
}

// Drawing bar chart
/* opts:
     categories : labels along the x axis
     stacks     : [{name, values, color: "--css-var"}] drawn bottom to top
     labels     : optional function(i) -> text shown above each bar
     yLabel, height, width    
*/
function barChart(opts) {
    const W = opts.width || FULL, H = opts.height || 240, m = { top: 22, right: 12, bottom: 28, left: 48 };
    const box = h("div", { class: "chart" });

    if (opts.stacks.length > 1) box.append(legend(opts.stacks.map((st) => ({ ...st, box: true }))));

    const svg = s(null, "svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.title || "bar chart" });
    box.append(svg);

    const n = opts.categories.length;
    const totals = opts.categories.map((_, i) => opts.stacks.reduce((sum, st) => sum + (st.values[i] || 0), 0));
    const sy = linearScale([0, Math.max(...totals, 1) * 1.1], [H - m.bottom, m.top]);
    const slot = (W - m.left - m.right) / n, bw = Math.min(56, slot * 0.6);
    const g = s(svg, "g", { class: "axis" });
    
    for (const v of niceTicks(0, Math.max(...totals, 1) * 1.1, 4)) {
        s(g, "line", { class: "grid-line", x1: m.left, x2: W - m.right, y1: sy(v), y2: sy(v) });
        s(g, "text", { x: m.left - 6, y: sy(v) + 4, "text-anchor": "end" }).textContent = v;
    }

    if (opts.yLabel) s(svg, "text", { class: "axis-title", transform: `translate(12 ${(m.top + H - m.bottom) / 2}) rotate(-90)`, "text-anchor": "middle" }).textContent = opts.yLabel;

    opts.categories.forEach((cat, i) => {
        const cx = m.left + slot * i + slot / 2;
        let base = 0;

        opts.stacks.forEach((st) => {
            const v = st.values[i] || 0;
            if (v > 0) {
                const top = sy(base + v), bottom = sy(base);
                const rect = s(svg, "rect", { x: cx - bw / 2, y: top, width: bw, height: Math.max(bottom - top - 2, 1), rx: 3,
                    style: `fill: var(${st.color})` });                       // the -2 leaves a small gap between stacked parts
                rect.addEventListener("mousemove", (event) => showTooltip(event, cat, opts.stacks.map((t) => ({ label: t.name, color: t.color, value: t.values[i] || 0 }))));
                rect.addEventListener("mouseleave", hideTooltip);
            }
            base += v;
        });

        s(svg, "text", { class: "tick-label", x: cx, y: H - m.bottom + 16, "text-anchor": "middle" }).textContent = cat;
        if (opts.labels) s(svg, "text", { class: "bar-label", x: cx, y: sy(totals[i]) - 6, "text-anchor": "middle" }).textContent = opts.labels(i);
    });

    return box;
}

/* Scatter chart: one dot per point (e.g. per trial) plus optional lines on top.
   opts: points [{x, y, label}], pointColor "--css-var", pointName, pointRadius, jitter (x units),
         lines [{name, x, values, color, width, dots}], xTicks [{x, label}], xLabel, yLabel, yUnit, width, height,
         yDomain [lo, hi] (optional; used as is, so several charts can share one y axis) */
function scatterChart(opts) {
  const W = opts.width || FULL, H = opts.height || 280;
  const m = { top: 14, right: 16, bottom: opts.xLabel ? 38 : 24, left: opts.yLabel ? 52 : 40 };
  const box = h("div", { class: "chart" });
  const items = [...(opts.points.length ? [{ name: opts.pointName || "Each point", color: opts.pointColor, box: true }] : []),
                 ...(opts.lines || []).map((l) => ({ name: l.name, color: l.color }))];
  if (items.length > 1) box.append(legend(items));
  const svg = s(null, "svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.title || "scatter chart" });
  box.append(svg);

  const xs = opts.xTicks.map((t) => t.x);
  const gap = xs.length > 1 ? Math.min(...xs.slice(1).map((v, i) => v - xs[i])) : 1;
  const [x0, x1] = [Math.min(...xs) - gap / 2, Math.max(...xs) + gap / 2];
  let [y0, y1] = opts.yDomain || extent([opts.points.map((p) => p.y), ...(opts.lines || []).map((l) => l.values)]);
  if (!opts.yDomain) { const padY = (y1 - y0) * 0.08 || 1; y0 -= padY; y1 += padY; }
  const sx = linearScale([x0, x1], [m.left, W - m.right]);
  const sy = linearScale([y0, y1], [H - m.bottom, m.top]);

  const g = s(svg, "g", { class: "axis" });
  for (const v of niceTicks(y0, y1, 5)) {
    s(g, "line", { class: "grid-line", x1: m.left, x2: W - m.right, y1: sy(v), y2: sy(v) });
    s(g, "text", { x: m.left - 6, y: sy(v) + 4, "text-anchor": "end" }).textContent = v;
  }
  if (y0 < 0 && y1 > 0) s(svg, "line", { class: "zero-line", x1: m.left, x2: W - m.right, y1: sy(0), y2: sy(0) });
  for (const t of opts.xTicks) s(g, "text", { x: sx(t.x), y: H - m.bottom + 15, "text-anchor": "middle" }).textContent = t.label;
  if (opts.xLabel) s(svg, "text", { class: "axis-title", x: (m.left + W - m.right) / 2, y: H - 4, "text-anchor": "middle" }).textContent = opts.xLabel;
  if (opts.yLabel) s(svg, "text", { class: "axis-title", transform: `translate(12 ${(m.top + H - m.bottom) / 2}) rotate(-90)`, "text-anchor": "middle" }).textContent = opts.yLabel;

  // Dots: spread sideways a little (jitter) so trials at the same level don't hide each other.
  // The spread is the same every time the chart is drawn (it depends only on the point's position).
  const jitter = opts.jitter ?? gap * 0.18;
  opts.points.forEach((p, i) => {
    const off = ((((i * 2654435761) >>> 0) % 1000) / 1000 - 0.5) * 2 * jitter;
    const dot = s(svg, "circle", { class: opts.pointRadius ? "dot" : "scatter-dot", cx: sx(p.x + off), cy: sy(p.y), r: opts.pointRadius || 3.2, style: `fill: var(${opts.pointColor})` });
    dot.addEventListener("mousemove", (event) => showTooltip(event, p.label || "", [{ label: opts.yName || "Value", value: `${fmt(p.y, 2)} ${opts.yUnit || ""}` }]));
    dot.addEventListener("mouseleave", hideTooltip);
  });
  for (const l of opts.lines || []) {
    let d = "", pen = false;
    l.values.forEach((v, i) => {
      if (v === null || Number.isNaN(v)) { pen = false; return; }
      d += `${pen ? "L" : "M"}${sx(l.x[i]).toFixed(1)},${sy(v).toFixed(1)}`; pen = true;
    });
    s(svg, "path", { class: "series", d, style: `stroke: var(${l.color}); stroke-width: ${l.width || 2}` });
    if (l.dots !== false) l.values.forEach((v, i) => {
      if (v === null) return;
      const dot = s(svg, "circle", { class: "dot", cx: sx(l.x[i]), cy: sy(v), r: 5, style: `fill: var(${l.color})` });
      dot.addEventListener("mousemove", (event) => showTooltip(event, (opts.xTicks.find((t) => t.x === l.x[i]) || {}).label || "", [{ label: l.name, color: l.color, value: `${fmt(v, 2)} ${opts.yUnit || ""}` }]));
      dot.addEventListener("mouseleave", hideTooltip);
    });
  }
  return box;
}

// Draws the head from above (nose at the top) with one coloured dot per sensor. 
// values: {channel: uV}. Blue = negative, grey = 0, red = positive. 
function mixColor(a, b, t) {
    const hex = (c) => c.replace("#", "").match(/.{2}/g).map((v) => parseInt(v, 16));
    const [ca, cb] = [hex(a), hex(b)];
    return `rgb(${ca.map((v, i) => Math.round(v + (cb[i] - v) * t)).join(",")})`;
}

function headMap(positions, values, title, limit) {
    const S = 220, R = 82, c = S / 2;
    const box = h("div", { class: "chart head" }, h("div", { class: "card-desc" }, title));
    const svg = s(null, "svg", { viewBox: `0 0 ${S} ${S + 6}`, role: "img", "aria-label": title, style: "max-width: 260px; margin: 0 auto" });
    
    box.append(svg);
    
    s(svg, "circle", { class: "outline", cx: c, cy: c + 6, r: R });
    s(svg, "path", { class: "outline", d: `M${c - 10},${c + 6 - R + 1} L${c},${c + 6 - R - 12} L${c + 10},${c + 6 - R + 1}` });
    s(svg, "path", { class: "outline", d: `M${c - R},${c - 6} q-9,12 0,24 M${c + R},${c - 6} q9,12 0,24` });

    const lim = limit || Math.max(...Object.values(values).map(Math.abs), 1);
    const [neg, mid, pos] = ["--div-neg", "--div-mid", "--div-pos"].map(cssColour);

    for (const [ch, [px, py]] of Object.entries(positions)) {
        const v = values[ch];
        const x = c + px * R, y = c + 6 - py * R;
        const t = v === undefined || v === null ? 0 : Math.max(-1, Math.min(1, v / lim));
        const fill = v === undefined || v === null ? "transparent" : t < 0 ? mixColor(mid, neg, -t) : mixColor(mid, pos, t);
        const dot = s(svg, "circle", { class: "sensor", cx: x, cy: y, r: 15, style: `fill: ${fill}; ${v == null ? "stroke: var(--axis); stroke-dasharray: 3 2" : ""}` });
        
        s(svg, "text", { class: "sensor-label", x, y: y - 1, "text-anchor": "middle" }).textContent = ch;
        s(svg, "text", { class: "sensor-value", x, y: y + 10, "text-anchor": "middle" }).textContent = v == null ? "-" : fmt(v);
        
        dot.addEventListener("mousemove", (event) => showTooltip(event, ch, [{ label: "Mean amplitude", value: v == null ? "dropped" : `${fmt(v, 2)} µV` }]));
        dot.addEventListener("mouseleave", hideTooltip);
    }

    box.append(h("div", { class: "colorbar-labels" }, h("span", {}, `−${fmt(lim)} µV`), h("span", {}, "0"), h("span", {}, `+${fmt(lim)} µV`)));

    return box;
}

// Mean of each channel's ERP inside a time window -> {channel: µV}
function windowMeans(erpData, times, [from, to]) {
    const idx = times.map((t, i) => (t >= from && t <= to ? i : -1)).filter((i) => i >= 0);
    const out = {};
    for (const [ch, vals] of Object.entries(erpData)) out[ch] = idx.reduce((a, i) => a + vals[i], 0) / idx.length;
    return out;
}

// Drawing tables and page parts
// columns: [{key, label, num: true/ false, digits, render: (row) => node}]
function table(columns, rows) {
    return h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, columns.map((col) => h("th", { class: col.num ? "num" : null }, col.label)))),
        h("tbody", {}, rows.map((row) => h("tr", {}, columns.map((col) =>
            h("td", { class: col.num ? "num" : null },
                col.render ? col.render(row) : col.num ? fmt(row[col.key], col.digits ?? 1) : row[col.key]))))),
    ));
}

function section(title, desc, ...children) {
    return h("section", {}, h("h2", {}, title), desc ? h("p", { class: "section-desc" }, desc) : null, ...children);
}

function card(title, desc, ...children) {
    return h("div", { class: "card" }, title ? h("h3", {}, title) : null, desc ? h("p", { class: "card-desc" }, desc) : null, ...children);
}

// Status badge: icon + word, never colour alone
function badge(ok) {
    return h("span", { class: `badge ${ok ? "ok" : "fail"}` }, ok ? "✓ OK" : "✕ Failed");
}

function stat(value, label) {
    return h("div", { class: "stat" }, h("div", { class: "value" }, value), h("div", { class: "label" }, label));
}

// Row of buttons to choose a channel; calls onChange(channel) and re-highlights
function channelPicker(channels, current, onChange) {
    const wrap = h("div", { class: "picker" }, h("span", {}, "Channel"));

    for (const ch of channels) {
        const b = h("button", { class: ch === current ? "active" : null, type: "button" }, ch);
        
        b.addEventListener("click", () => {
            wrap.querySelectorAll("button").forEach((x) => x.classList.toggle("active", x === b));
            onChange(ch);
        });

        wrap.append(b);
    }

    return wrap;
}

// Default channel: the pre-chosen main measure (an average such as "C3/C4") when present, else C3
const preferredChannel = (channels) => channels.find((c) => c.includes("/")) || (channels.includes("C3") ? "C3" : channels[0]);
// Main measure first, then the single channels
const mainFirst = (channels) => { const m = preferredChannel(channels); return [m, ...channels.filter((c) => c !== m)]; };

// A card whose content is redrawn whenever the channel changes
// title may be a function of the channel, for titles like "Grand-average ERP · C3 · all tone levels"
function channelCard(title, desc, channels, draw) {
    const body = h("div", {});
    let current = preferredChannel(channels);
    const heading = h("h3", {});
    const redraw = () => {
        heading.textContent = typeof title === "function" ? title(current) : title;
        body.replaceChildren(draw(current));
    };
    const c = card(null, desc, channelPicker(channels, current, (ch) => { current = ch; redraw(); }), body);

    c.prepend(heading);
    redraw();

    return c;
}


// ---- N1–P2 amplitude blocks (data from amplitude.py, bundled by make_dashboard.py) ----
const fmtP = (p) => (p === null || p === undefined ? "–" : p < 0.001 ? "< 0.001" : fmt(p, 3));
const MEASURE_NAMES = { n1p2_mean_uv: "N1–P2 (P2 window mean − N1 window mean)", n1_mean_uv: "N1 window mean", p2_mean_uv: "P2 window mean" };
const perUnit = (unit) => (unit === "step" ? "per loudness step" : `per ${unit}`);
// Slopes per dB are small (hundredths of a µV), so they get 3 decimals.
const signed = (v) => (v === null || v === undefined ? "–" : `${v > 0 ? "+" : ""}${fmt(v, 3)}`);

// Each tone gets its own x position (so levels that repeat across conditions stay apart), labelled
// with its level. A name that already states the level ("75 dB") isn't repeated.
function toneTicks(conds, values, unit) {
  return conds.map((c, i) => {
    const level = `${values[i]}${unit === "step" ? "" : ` ${unit}`}`;
    return { x: i + 1, label: toneName(c) === level ? level : `${toneName(c)} · ${level}` };
  });
}

// Picture categories present in amplitude rows, in CATEGORY_CODES order
const categoryOrder = (rows) => { const have = new Set(rows.map((r) => r.category)); return Object.keys(CATEGORY_CODES()).filter((c) => have.has(c)); };
const MAIN_NOTE = (chans) => chans.some((c) => c.includes("/")) ? ` ${chans.find((c) => c.includes("/"))} (the mean of those channels) is the main measure, chosen in advance; single channels are secondary.` : "";

function amplitudeParticipant(P) {
  const A = P.amplitude;
  if (!A) return section("N1–P2 amplitude", "No amplitude data for this recording. Click Refresh in the study station.");
  const chans = mainFirst(Object.keys(A.trials));
  const conds = Object.keys(A.level_values);
  const xTicks = toneTicks(conds, conds.map((c) => A.level_values[c]), A.level_unit);
  const catLevels = A.category_levels || [];
  const cats = categoryOrder(catLevels);
  const counts = (P.by_category && P.by_category.counts) || {};

  return channelSection("N1–P2 amplitude",
    `N1–P2 is a difference of two means: the average voltage in the P2 window (${DATA.windows.P2.join("–")} ms) minus the average in the N1 window (${DATA.windows.N1.join("–")} ms), on every kept trial. It is not a comparison between loudness levels; that is the slope: change ${perUnit(A.level_unit)}, adjusted for tone order. Its permutation p-value applies to this participant only.${MAIN_NOTE(chans)}`,
    chans, (ch) => {
    const T = A.trials[ch];
    const main = A.slopes.find((r) => r.channel === ch && r.measure === "n1p2_mean_uv");
    const lv = A.levels.filter((r) => r.channel === ch);
    const pick = (k) => conds.map((c) => (lv.find((r) => r.condition === c) || {})[k] ?? null);
    const point = (i) => ({ x: conds.indexOf(T.condition[i]) + 1, y: T.n1p2_mean_uv[i], label: `${toneName(T.condition[i])} · tone #${T.tone_number[i]}${T.category && T.category[i] ? ` · ${T.category[i]}` : ""}` });
    const rows = [
      h("div", { class: "stats" },
        stat(main ? `${signed(main.slope_per_level)} µV` : "–", `N1–P2 slope · ${ch} (${perUnit(A.level_unit)})`),
        stat(main ? fmtP(main.p_perm) : "–", "Permutation p · this participant"),
        stat(main ? main.n_trials : "–", "Trials")),
      card(`N1–P2 · ${P.subject} · ${ch} · each trial`, "Each dot is one trial. The line averages them per tone.", scatterChart({
        xTicks, yLabel: "N1–P2 (µV)", yUnit: "µV", yName: "N1–P2",
        points: T.n1p2_mean_uv.map((_, i) => point(i)), pointColor: "--c-person", pointName: "Each trial",
        lines: [{ name: "Mean per tone", x: xTicks.map((t) => t.x), values: pick("n1p2_mean_uv"), color: "--c-mean" }],
      })),
    ];

    // The same measure split by picture category: three panels on one y axis, then a table
    if (cats.length && T.category) {
      const idx = (c) => T.n1p2_mean_uv.map((_, i) => i).filter((i) => T.category[i] === c);
      const means = (c) => conds.map((cond) => (catLevels.find((r) => r.category === c && r.channel === ch && r.condition === cond) || {}).n1p2_mean_uv ?? null);
      const domain = paddedExtent(cats.flatMap((c) => [idx(c).map((i) => T.n1p2_mean_uv[i]), means(c)]));
      const slopeOf = (c) => (A.category_slopes || []).find((r) => r.category === c && r.channel === ch && r.measure === "n1p2_mean_uv") || {};
      rows.push(
        h("div", { class: "grid-3" }, cats.map((c) => card(`N1–P2 · ${ch} · ${c} · each trial`, null, scatterChart({
          width: THIRD, height: 220, xTicks, yDomain: domain, yLabel: "N1–P2 (µV)", yUnit: "µV", yName: "N1–P2",
          points: idx(c).map(point), pointColor: "--c-person", pointName: "Each trial",
          lines: [{ name: "Mean per tone", x: xTicks.map((t) => t.x), values: means(c), color: "--c-mean" }],
        })))),
        card(`N1–P2 · ${ch} · by picture category`, null, table([
          { label: "Category", render: (r) => capital(r.c) },
          { label: "Epochs kept", num: true, render: (r) => counts[r.c] ? `${counts[r.c].kept}/${counts[r.c].total}` : "–" },
          { label: "N1–P2, average of trials (µV)", num: true, render: (r) => fmt(meanOf(idx(r.c).map((i) => T.n1p2_mean_uv[i])), 2) },
          { label: `Slope (µV ${perUnit(A.level_unit)})`, num: true, render: (r) => signed(slopeOf(r.c).slope_per_level) },
          { label: "Permutation p", num: true, render: (r) => fmtP(slopeOf(r.c).p_perm) },
        ], cats.map((c) => ({ c })))));
    }

    rows.push(
      card(`N1–P2 per tone · ${ch}`, "Peak-to-peak: P2 peak minus N1 peak on the averaged ERP, the measure used in published loudness studies. Noise makes it larger than the mean, more so with few trials. A dash means no peak in the window.", table([
        { label: "Tone", render: (r) => toneName(r.condition) },
        // A separate Level column only when the tone's name doesn't already state it ("70 dB" does)
        ...(conds.every((c) => toneName(c) === `${A.level_values[c]} ${A.level_unit}`) ? [] :
          [{ label: "Level", num: true, render: (r) => `${r.level}${A.level_unit === "step" ? "" : ` ${A.level_unit}`}` }]),
        { key: "n_trials", label: "Trials", num: true, digits: 0 },
        { key: "n1p2_mean_uv", label: "N1–P2, average of trials (µV)", num: true, digits: 2 },
        { key: "n1p2_mean_sd_uv", label: "SD (µV)", num: true, digits: 2 },
        { key: "n1p2_peak_to_peak_uv", label: "Peak-to-peak (µV)", num: true, digits: 2 },
      ], conds.map((c) => lv.find((r) => r.condition === c)).filter(Boolean))),
      card(`Loudness slopes · ${ch}`, "Peak-to-peak slope is descriptive: fitted to the per-tone averages.", table([
        { label: "Measure", render: (r) => MEASURE_NAMES[r.measure] || r.measure },
        { label: `Slope (µV ${perUnit(A.level_unit)})`, num: true, render: (r) => signed(r.slope_per_level) },
        { label: "Permutation p", num: true, render: (r) => fmtP(r.p_perm) },
        { label: "Peak-to-peak slope", num: true, render: (r) => signed(r.slope_peak_to_peak) },
      ], A.slopes.filter((r) => r.channel === ch))));
    return rows;
  });
}

function amplitudeOverview(AO) {
  if (!AO) return section("N1–P2 amplitude across participants", "No amplitude data yet. Click Refresh in the study station.");
  const chans = mainFirst(Object.keys(AO.levels_by_participant));
  const participants = [...new Set(AO.slopes.map((r) => r.participant))];
  const xTicks = toneTicks(AO.conditions, AO.level_values, AO.level_unit);
  const AC = AO.categories;

  return channelSection("N1–P2 amplitude across participants",
    `N1–P2 = P2 window mean − N1 window mean, on every trial. Each participant's p-value applies to that participant only. Group tests need 3 or more participants.${MAIN_NOTE(chans)}`,
    chans, (ch) => {
    const byP = AO.levels_by_participant[ch] || {};
    const rows = [h("div", { class: "grid-2" },
      card(`N1–P2 · ${ch} · by tone`, "Grey = each participant, blue = mean.", lineChart({
        width: HALF, height: 248, x: xTicks.map((t) => t.x), xTicks, dots: true, yLabel: "N1–P2 (µV)", yUnit: "µV", yDigits: 2, legend: false,
        series: [...Object.entries(byP).map(([p, d]) => ({ name: p, values: d.n1p2_mean_uv, color: "--c-person", width: 1 })),
                 { name: "Mean", values: AO.conditions.map((_, i) => meanOf(Object.values(byP).map((d) => d.n1p2_mean_uv[i]))), color: "--c-mean", width: 2 }],
      })),
      card(`N1–P2 slope · ${ch} · per participant`, null, (() => {
        const sl = AO.slopes.filter((r) => r.channel === ch && r.measure === "n1p2_mean_uv");
        const grp = AO.group.find((r) => r.channel === ch && r.measure === "n1p2_mean_uv") || {};
        return scatterChart({
          width: HALF, height: 248, xTicks: participants.map((p, i) => ({ x: i + 1, label: p })), jitter: 0, yLabel: `Slope (µV ${perUnit(AO.level_unit)})`, yUnit: "µV", yName: "Slope",
          points: sl.map((r) => ({ x: participants.indexOf(r.participant) + 1, y: r.slope_per_level, label: `${r.participant} · p = ${fmtP(r.p_perm)}` })),
          pointColor: "--c-mean", pointName: "Participant", pointRadius: 6,
          lines: grp.mean_slope != null ? [{ name: "Group mean", x: [0.6, participants.length + 0.4], values: [grp.mean_slope, grp.mean_slope], color: "--ink", width: 2, dots: false }] : [],
        });
      })()))];

    // The same measure split by picture category
    if (AC) {
      const lines = (c) => Object.entries((AC.levels_by_participant[c] || {})[ch] || {});
      const domain = paddedExtent(AC.categories.flatMap((c) => lines(c).map(([, v]) => v)));
      rows.push(
        h("div", { class: "grid-3" }, AC.categories.map((c) => card(`N1–P2 · ${ch} · ${c} · by tone`, null, lineChart({
          width: THIRD, height: 220, x: xTicks.map((t) => t.x), xTicks, dots: true, yDomain: domain, legend: false,
          yLabel: "N1–P2 (µV)", yUnit: "µV", yDigits: 2,
          series: [...lines(c).map(([p, v]) => ({ name: p, values: v, color: "--c-person", width: 1 })),
                   { name: "Mean", values: AO.conditions.map((_, i) => meanOf(lines(c).map(([, v]) => v[i]))), color: "--c-mean", width: 2 }],
        })))),
        card(`Group test · N1–P2 slope · ${ch} · by picture category`, null, table([
          { label: "Category", render: (r) => capital(r.category) },
          { key: "n_participants", label: "Participants", num: true, digits: 0 },
          { key: "mean_n1p2_uv", label: "Mean N1–P2 (µV)", num: true, digits: 2 },
          { label: `Mean slope (µV ${perUnit(AO.level_unit)})`, num: true, render: (r) => signed(r.mean_slope) },
          { key: "sd_slope", label: "SD", num: true, digits: 3 },
          { key: "t", label: "t", num: true, digits: 2 }, { label: "p", num: true, render: (r) => fmtP(r.p) },
        ], AC.categories.map((c) => AC.group.find((r) => r.category === c && r.channel === ch)).filter(Boolean))));
    }

    rows.push(card("Group test · N1–P2 slope · all channels", null, table([
      { key: "channel", label: "Channel" }, { key: "n_participants", label: "Participants", num: true, digits: 0 },
      { label: `Mean slope (µV ${perUnit(AO.level_unit)})`, num: true, render: (r) => signed(r.mean_slope) },
      { key: "sd_slope", label: "SD", num: true, digits: 2 },
      { key: "t", label: "t", num: true, digits: 2 }, { label: "p", num: true, render: (r) => fmtP(r.p) },
      { key: "n_significant_individually", label: "Individually p < .05", num: true, digits: 0 },
    ], chans.map((c) => AO.group.find((r) => r.channel === c && r.measure === "n1p2_mean_uv")).filter(Boolean))));
    return rows;
  });
}


// ---- Whole recording: every channel plus the trigger codes, with drag-to-zoom ----
// Row spacing for stacked channels: about 6 SD of a typical channel, rounded to a readable step
function channelSpacing(R) {
    const sds = Object.entries(R.data).filter(([ch]) => !R.bad.includes(ch)).map(([, v]) => {
        const m = v.reduce((a, b) => a + b, 0) / v.length;
        return Math.sqrt(v.reduce((a, b) => a + (b - m) ** 2, 0) / v.length);
    }).sort((a, b) => a - b);
    const sd = sds.length ? sds[Math.floor(sds.length / 2)] : 10;
    return [10, 20, 25, 50, 75, 100, 150, 200, 250, 500, 1000].find((st) => st >= sd * 6) || 1000;
}

// Fixed colour per channel (follows the channel, not its row), tokens --ch-1…7 in eeg_dashboard.css.
// Unknown channels fall back to --c-trace; bad channels are always grey.
const CHANNEL_COLOURS = { F4: "--ch-1", C4: "--ch-2", P4: "--ch-3", P3: "--ch-4", C3: "--ch-5", F3: "--ch-6", Pz: "--ch-7" };
const channelColour = (ch) => CHANNEL_COLOURS[ch] || "--c-trace";

let clipCount = 0;
// rowH: pixels between channel rows (taller = bigger traces, same µV spacing)
function recordingChart(R, view, spacing, onZoom, rowH = 40) {
    const chans = Object.keys(R.data);
    const sf = R.sfreq, n = R.data[chans[0]].length;
    const laneH = 96;
    const m = { top: 24, right: 16, left: 60 };   // top leaves room for the baseline label; left for label + swatch
    const eegBottom = m.top + chans.length * rowH;
    const laneTop = eegBottom + 28, laneBottom = laneTop + laneH;
    const W = FULL, H = laneBottom + 38;
    const [a, b] = view;
    const sx = linearScale([a, b], [m.left, W - m.right]);

    const box = h("div", { class: "chart recording" });
    const svg = s(null, "svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Whole recording with trigger codes" });
    box.append(svg);
    const clipId = `rec-clip-${++clipCount}`;
    s(s(svg, "clipPath", { id: clipId }), "rect", { x: m.left, y: m.top, width: W - m.left - m.right, height: eegBottom - m.top });

    // Eyes-open baseline, shaded
    if (R.baseline && R.baseline[1] > a && R.baseline[0] < b) {
        const x0 = sx(Math.max(a, R.baseline[0])), x1 = sx(Math.min(b, R.baseline[1]));
        s(svg, "rect", { class: "band", x: x0, y: m.top, width: x1 - x0, height: eegBottom - m.top });
        if (x1 - x0 > 120) s(svg, "text", { class: "band-label", x: (x0 + x1) / 2, y: m.top - 8, "text-anchor": "middle" }).textContent = `${fmt(R.baseline[1] - R.baseline[0], 0)} s eyes-open baseline`;
    }

    // x axis
    const g = s(svg, "g", { class: "axis" });
    for (const v of niceTicks(a, b, 10)) {
        s(g, "line", { class: "grid-line", x1: sx(v), x2: sx(v), y1: laneTop, y2: laneBottom });
        s(g, "text", { x: sx(v), y: laneBottom + 15, "text-anchor": "middle" }).textContent = v;
    }
    s(svg, "text", { class: "axis-title", x: (m.left + W - m.right) / 2, y: H - 4, "text-anchor": "middle" }).textContent = "Time from recording start (s)";

    // Every trigger: one guide line from the top of the EEG down to its code stem, so each code
    // lines up with the EEG it marks. When they would merge into a wash (over one per 8 px), only tones get one.
    // Trial labels sit in the gap under the tones (thinned when crowded); the line breaks around them.
    const visible = R.events.filter((e) => e.t >= a && e.t <= b);
    const crowded = visible.length > (W - m.left - m.right) / 8;
    let lastLabel = -Infinity;
    for (const e of visible) {
        const kind = eventKind(e), x = sx(e.t);
        if (crowded && kind !== "tone") continue;
        const labelled = kind === "tone" && x - lastLabel >= 28;
        const line = (y1, y2) => s(svg, "line", { class: `event-line ${kind}`, x1: x, x2: x, y1, y2 });
        if (labelled) {
            line(m.top, eegBottom + 2);
            line(eegBottom + 18, laneBottom);
            s(svg, "text", { class: "trial-label", x, y: eegBottom + 14, "text-anchor": "middle" }).textContent = `T${e.trial}`;
            lastLabel = x;
        } else line(m.top, laneBottom);
    }

    // Channels: one row each. When there are more samples than pixels, each pixel column draws its min-max range.
    const k = rowH / spacing;
    const i0 = Math.max(0, Math.floor((a - R.t0) * sf)), i1 = Math.min(n - 1, Math.ceil((b - R.t0) * sf));
    const cols = Math.round(W - m.left - m.right);
    const traces = s(svg, "g", { "clip-path": `url(#${clipId})` });
    chans.forEach((ch, r) => {
        const v = R.data[ch], mid = m.top + rowH * (r + 0.5);
        const y = (val) => (mid - val * k).toFixed(1);
        let d = "";
        if (i1 - i0 + 1 <= cols * 2) {
            for (let i = i0; i <= i1; i++) d += `${i === i0 ? "M" : "L"}${sx(R.t0 + i / sf).toFixed(1)},${y(v[i])}`;
        } else {
            const count = i1 - i0 + 1;
            for (let c = 0; c < cols; c++) {
                const from = i0 + Math.floor((c * count) / cols), to = Math.max(from, i0 + Math.floor(((c + 1) * count) / cols) - 1);
                let lo = Infinity, hi = -Infinity;
                for (let i = from; i <= to; i++) { if (v[i] < lo) lo = v[i]; if (v[i] > hi) hi = v[i]; }
                d += `${c ? "L" : "M"}${(m.left + c + 0.5).toFixed(1)},${y(hi)}L${(m.left + c + 0.5).toFixed(1)},${y(lo)}`;
            }
        }
        const bad = R.bad.includes(ch);
        const colour = bad ? "--c-before" : channelColour(ch);
        s(traces, "path", { class: "series", d, style: `stroke: var(${colour}); stroke-width: 1` });
        s(svg, "rect", { x: m.left - 10, y: mid - 6, width: 4, height: 12, rx: 2, style: `fill: var(${colour})` });
        s(svg, "text", { class: "ch-label", x: m.left - 14, y: mid + (bad ? 0 : 4), "text-anchor": "end" }).textContent = ch;
        if (bad) s(svg, "text", { class: "ch-bad", x: m.left - 14, y: mid + 12, "text-anchor": "end" }).textContent = "bad";
    });

    // Trigger lane: one stem per code, height = code; named when zoomed in far enough
    drawTriggerLane(svg, sx, visible, { left: m.left, right: W - m.right, top: laneTop, bottom: laneBottom, axis: g });

    // Hover: time + the nearest trigger, whose line is highlighted from EEG to stem.
    // Drag: zoom to the dragged span. Double-click: whole recording.
    const cross = s(svg, "line", { class: "crosshair", y1: m.top, y2: laneBottom, visibility: "hidden" });
    const sel = s(svg, "rect", { class: "selection", y: m.top, height: laneBottom - m.top, width: 0, visibility: "hidden" });
    const hit = s(svg, "rect", { x: m.left, y: m.top, width: W - m.left - m.right, height: laneBottom - m.top, fill: "transparent", class: "zoom-area" });
    const toX = (event) => { const r = svg.getBoundingClientRect(); return Math.max(m.left, Math.min(W - m.right, ((event.clientX - r.left) / r.width) * W)); };
    let dragFrom = null;
    hit.addEventListener("mousedown", (event) => { dragFrom = toX(event); event.preventDefault(); });
    hit.addEventListener("mousemove", (event) => {
        const px = toX(event), t = sx.invert(px);
        if (dragFrom !== null) {
            sel.setAttribute("x", Math.min(dragFrom, px)); sel.setAttribute("width", Math.abs(px - dragFrom)); sel.setAttribute("visibility", "visible");
        }
        const near = dragFrom === null ? nearestEvent(visible, sx, px) : null;
        const cx = near ? sx(near.t) : px;
        cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("visibility", "visible");
        cross.setAttribute("class", near ? `crosshair snapped ${eventKind(near)}` : "crosshair");
        showTooltip(event, near ? `Code ${near.code} · ${eventLabel(near)}` : `${fmt(t, 1)} s`,
            near ? [{ label: "Time", value: `${fmt(near.t, 2)} s` }, ...(near.trial ? [{ label: "Trial", value: near.trial }] : [])] : []);
    });
    const endDrag = (event) => {
        if (dragFrom === null) return;
        const px = toX(event), from = dragFrom;
        dragFrom = null;
        sel.setAttribute("visibility", "hidden");
        if (Math.abs(px - from) < 6) return;
        let [t0, t1] = [sx.invert(Math.min(from, px)), sx.invert(Math.max(from, px))];
        if (t1 - t0 < 1) { const c = (t0 + t1) / 2; t0 = c - 0.5; t1 = c + 0.5; }
        hideTooltip();
        onZoom([t0, t1]);
    };
    hit.addEventListener("mouseup", endDrag);
    hit.addEventListener("mouseleave", (event) => { endDrag(event); cross.setAttribute("visibility", "hidden"); hideTooltip(); });
    hit.addEventListener("dblclick", () => { hideTooltip(); onZoom(null); });
    return box;
}

// One zoomable card over a span of the recording: home = [from, to] s shown at rest; drag zooms in,
// double-click or the reset chip goes back to home.
function recordingSpanCard(R, title, home, spacing, rowH, resetLabel) {
    const body = h("div", {});
    const reset = h("button", { type: "button", class: "chip-button", hidden: "" }, resetLabel);
    const range = h("span", { class: "rec-range" });
    const draw = (view) => {
        const v = view || home;
        reset.hidden = !view;
        range.textContent = view ? `${fmt(v[0], 1)}–${fmt(v[1], 1)} s` : "";
        body.replaceChildren(recordingChart(R, v, spacing, draw, rowH));
    };
    reset.addEventListener("click", () => draw(null));
    draw(null);
    return card(title,
        `Filtered ${DATA.settings.L_FREQ}–${DATA.settings.H_FREQ} Hz, before ICA; rows are ${spacing} µV apart. Drag across the chart to zoom; double-click to zoom out.`,
        h("div", { class: "rec-toolbar" },
            triggerLegend(),
            h("div", { class: "rec-zoom" }, range, reset)),
        body);
}

// Trials come in blocks with a break between them (station_common.BREAK_EVERY_TRIALS = 25).
const BLOCK_TRIALS = 25;
const BLOCK_PAD_S = 2;   // seconds shown before a block's first trigger and after its last

// [{first, last, span: [from, to]}] for each block of trials in the recording, in time order
function trialBlocks(R, whole) {
    const blocks = new Map();
    for (const e of R.events) {
        if (!e.trial) continue;
        const i = Math.floor((e.trial - 1) / BLOCK_TRIALS);
        const b = blocks.get(i) || { first: Infinity, last: -Infinity, t0: Infinity, t1: -Infinity };
        b.first = Math.min(b.first, e.trial); b.last = Math.max(b.last, e.trial);
        b.t0 = Math.min(b.t0, e.t); b.t1 = Math.max(b.t1, e.t);
        blocks.set(i, b);
    }
    return [...blocks.values()].sort((x, y) => x.t0 - y.t0).map((b) => ({
        first: b.first, last: b.last,
        span: [Math.max(whole[0], b.t0 - BLOCK_PAD_S), Math.min(whole[1], b.t1 + BLOCK_PAD_S)],
    }));
}

// The whole recording, then one bigger view per block of trials (T1–25, T26–50, T51–75)
function recordingCards(P) {
    const R = P.recording;
    const title = `EEG · ${P.subject} · all channels · whole recording`;
    if (!R) return [card(title, "No whole-recording data for this recording. Click Refresh in the study station.")];
    const n = R.data[Object.keys(R.data)[0]].length;
    const whole = [R.t0, R.t0 + (n - 1) / R.sfreq];
    const spacing = channelSpacing(R);
    const blocks = trialBlocks(R, whole);
    return [
        recordingSpanCard(R, title, whole, spacing, 40, "Show whole recording"),
        ...blocks.map((b, i) => recordingSpanCard(R,
            `EEG · ${P.subject} · all channels · block ${i + 1} of ${blocks.length} · trials ${b.first}–${b.last}`,
            b.span, spacing, 64, `Show block ${i + 1}`)),
    ];
}

// ---- Picture category (the independent variable): the same views, side by side per category ----
const meanOf = (arr) => { const v = arr.filter((x) => x !== null && x !== undefined && !Number.isNaN(x)); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
function paddedExtent(arrays) {
    const [lo, hi] = extent(arrays);
    const pad = (hi - lo) * 0.08 || 1;
    return [lo - pad, hi + pad];
}

// One channel picker for a whole section; draw(channel) returns the section's content
function channelSection(title, desc, channels, draw) {
    const body = h("div", { class: "section-stack" });
    let current = preferredChannel(channels);
    const redraw = () => { hideTooltip(); body.replaceChildren(...draw(current)); };
    const el = section(title, desc, channelPicker(channels, current, (ch) => { current = ch; redraw(); }), body);
    redraw();
    return el;
}

function categoryParticipant(P, erpChans) {
    const B = P.by_category;
    if (!B || !Object.keys(B.erp).length) return section("Picture category", "No category data for this recording. Click Refresh in the study station.");
    const cats = Object.keys(B.counts).filter((c) => B.erp[c]);
    return channelSection("Picture category",
        "Tones grouped by the picture shown before them, all tone levels pooled. Grey lines are the other two categories.",
        erpChans, (ch) => {
        const domain = paddedExtent(cats.map((c) => B.erp[c].data[ch]));
        return [h("div", { class: "grid-3" }, cats.map((c) => card(`ERP · ${ch} · ${c}`, `${withCode("Picture", c)} · ${plural(B.erp[c].nave, "epoch", "epochs")}`,
            lineChart({
                width: THIRD, height: 220, x: P.erp.t, onset: true, onsetLabel: toneOnsetLabel(), bands: ERP_BANDS, yDomain: domain, legend: false,
                xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
                series: [...cats.filter((o) => o !== c).map((o) => ({ name: capital(o), values: B.erp[o].data[ch], color: "--c-person", width: 1 })),
                         { name: capital(c), values: B.erp[c].data[ch], color: "--c-mean", width: 2 }],
            }))))];
    });
}

function categoryOverview(O, chans) {
    const cats = O.categories || [];
    if (!cats.length) return section("Picture category", "No category data yet. Click Refresh in the study station.");
    return channelSection("Picture category",
        "Tones grouped by the picture shown before them, all tone levels pooled. Grey lines are individual participants.",
        chans, (ch) => {
        const byP = (c) => Object.entries(O.category_by_participant[c] || {}).filter(([, d]) => d[ch]);
        const domain = paddedExtent(cats.flatMap((c) => [O.grand[c].data[ch], ...byP(c).map(([, d]) => d[ch])]));
        return [h("div", { class: "grid-3" }, cats.map((c) => card(`Grand-average ERP · ${ch} · ${c}`, `${withCode("Picture", c)} · n = ${O.grand[c].n_per_channel[ch]}`,
            lineChart({
                width: THIRD, height: 220, x: O.t, onset: true, onsetLabel: toneOnsetLabel(), bands: ERP_BANDS, yDomain: domain, legend: false,
                xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
                series: [...byP(c).map(([p, d]) => ({ name: p, values: d[ch], color: "--c-person", width: 1 })),
                         { name: "Grand average", values: O.grand[c].data[ch], color: "--c-mean", width: 2 }],
            }))))];
    });
}

//Overview tab
function renderOverview(){
    const O = DATA.overview;
    const ok = O.summary.filter((r) => r.status === "OK").length;
    const failed = O.summary.length - ok;
    const chans = Object.keys(O.grand.all_tones.data).filter((c) => DATA.erp_channels.includes(c));
    const trendChans = O.trend_channels.join("/");

    const summaryCols = [
        { label: "Recording", render: (r) => DATA.participants.some((p) => p.subject === r.file) ? h("a", { href: `#${PREFIX}p/${encodeURIComponent(r.file)}` }, r.file) : r.file },
        { label: "Status", render: (r) => r.status === "OK" ? badge(true)
            : h("div", {}, badge(false), h("div", { class: "fail-msg" }, r.status.replace("FAILED: ", ""))) },
        { key: "bad_channels", label: "Bad channels" },
        { key: "ica_removed", label: "ICs removed" },
        ...O.tones.map((t) => ({ key: t, label: toneName(t), num: true, render: (r) => r[t] })),
    ];

    return h("div", { class: "page-body" },
        h("div", { class: "stats" },
            stat(ok, "Recordings processed"),
            stat(failed, "Recordings failed"),
            stat(O.grand.all_tones.n, "Participants in grand average"),
            stat(O.tones.length, "Tone levels")),

        section("Recordings", "Epochs kept / total, per tone level.",
            card(null, null, table(summaryCols, O.summary))),

        section("Auditory ERP",
            "Grey lines are individual participants.",
            channelCard((ch) => `Grand-average ERP · ${ch} · all tone levels`, null, chans, (ch) => lineChart({
            x: O.t, height: 280, onset: true, onsetLabel: toneOnsetLabel(), bands: ERP_BANDS, xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
            series: [
                ...Object.entries(O.pooled_by_participant).filter(([, d]) => d[ch]).map(([p, d]) =>
                ({ name: p, values: d[ch], color: "--c-person", width: 1, inLegend: false })),
                { name: `Grand average (n = ${O.grand.all_tones.n_per_channel[ch]})`, values: O.grand.all_tones.data[ch], color: "--c-mean", width: 2 },
            ],
        }))),

        section("ERP by tone level",
            `Light = quietest, dark = loudest. Groups: ${Object.entries(O.groups).map(([g, m]) => `${g} = ${m.map(toneName).join(", ")}`).join("; ")}.`,
            h("div", { class: "grid-2" },
            channelCard((ch) => `Grand-average ERP · ${ch} · tone groups`, null, chans, (ch) => lineChart({
                width: HALF, x: O.t, onset: true, onsetLabel: toneOnsetLabel(), bands: ERP_BANDS, xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
                series: Object.keys(O.groups).map((g, i, all) => ({ name: withCode(g, O.groups[g]), values: O.grand[g].data[ch], width: 2,
                color: all.length === 2 ? ["--c-quieter", "--c-louder"][i] : toneVar(Math.round((i * 5) / Math.max(all.length - 1, 1))) })),
            })),

            channelCard((ch) => `Grand-average ERP · ${ch} · each tone level`, null, chans, (ch) => lineChart({
                width: HALF, x: O.t, onset: true, onsetLabel: toneOnsetLabel(), bands: ERP_BANDS, xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
                series: O.tones.map((t, i) => ({ name: withCode(toneName(t), t), values: O.grand[t].data[ch], color: toneVar(i), width: 1.6 })),
            }))),

            h("div", { class: "grid-2" }, ["N1", "P2"].map((comp) => card(`${comp} mean amplitude · ${trendChans} · by tone level`,
            `${comp} window: ${DATA.windows[comp].join("–")} ms. Grey = each participant, blue = mean.`,

            lineChart({
                width: HALF, x: O.tones.map((_, i) => i), xTicks: O.tones.map((t, i) => ({ x: i, label: toneName(t) })), dots: true, height: 232,
                yLabel: "Amplitude (µV)", yUnit: "µV", yDigits: 2,
                series: [
                ...Object.entries(O.trend[comp]).map(([p, v]) => ({ name: p, values: v, color: "--c-person", width: 1 })),
                { name: "Mean", values: O.tones.map((_, i) => {
                    const vals = Object.values(O.trend[comp]).map((v) => v[i]).filter((v) => v !== null);
                    return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
                }), color: "--c-mean", width: 2 },
                ],
                legend: false,
            }))))),

        categoryOverview(O, chans),

        amplitudeOverview(O.amplitude),

        section("Scalp distribution", "Mean amplitude per sensor in each window, grand average of all tone levels.",
            h("div", { class: "grid-2" }, ["N1", "P2"].map((comp) => card(null, null,
            headMap(DATA.participants[0].positions, windowMeans(O.grand.all_tones.data, O.t, DATA.windows[comp]), `${comp} window (${DATA.windows[comp].join("–")} ms)`))))),

        section("Grand-average peaks", null,
            channelCard((ch) => `N1/P2 peaks · ${ch} · grand average`, null, chans, (ch) => table([
                { key: "condition", label: "Level", render: (r) => toneName(r.condition) }, { key: "component", label: "Component" },
                { key: "peak_latency_ms", label: "Peak latency (ms)", num: true, digits: 0 },
                { key: "peak_uv", label: "Peak (µV)", num: true, digits: 2 }, { key: "mean_uv", label: "Mean (µV)", num: true, digits: 2 },
                { key: "n_participants", label: "Participants", num: true, digits: 0 },
            ], O.grand_peaks.filter((r) => r.channel === ch)))),

        settingsSection(),
        );
}

function settingsSection() {
    return section("Pipeline settings", null, card(null, null, h("details", {}, h("summary", {}, "config.py"),
        table([{ key: "k", label: "Setting" }, { key: "v", label: "Value" }],
            Object.entries(DATA.settings).map(([k, v]) => ({ k, v: typeof v === "object" ? JSON.stringify(v) : String(v) }))))));
}

//Participant tab
function renderParticipant(P) {
    const info = P.info, ep = P.epochs.counts;
    const tones = Object.keys(ep);
    const kept = tones.reduce((a, t) => a + ep[t].kept, 0), total = tones.reduce((a, t) => a + ep[t].total, 0);
    const erpChans = Object.keys(P.erp.conditions.all_tones.data).filter((c) => DATA.erp_channels.includes(c));

    const snippetRows = info.channels.map((ch) => h("div", { class: "small-multiple" },
    h("div", { class: "ch-name" }, ch),
    lineChart({
        x: P.snippet.t, height: 92, events: P.snippet.events, legend: false, yTickCount: 2, yUnit: "µV", xUnit: "s", xDigits: 2,
        note: P.snippet.after[ch] ? null : "dropped (bad channel)",
        series: [
        { name: "Before", values: P.snippet.before[ch], color: "--c-before", width: 1 },
        ...(P.snippet.after[ch] ? [{ name: "After", values: P.snippet.after[ch], color: "--c-after", width: 1.4 }] : []),
        ],
    })));
    // Under the channels, on the same time axis: the code of every trigger in the snippet
    snippetRows.push(h("div", { class: "small-multiple" }, h("div", { class: "ch-name" }, "Trigger"),
        triggerLaneChart({ x0: P.snippet.t[0], x1: P.snippet.t[P.snippet.t.length - 1], events: P.snippet.events, xLabel: "Time from recording start (s)" })));

    return h("div", { class: "page-body" },
    h("div", { class: "stats" },
        stat(`${Math.round((100 * kept) / total)}%`, `Epochs kept (${kept}/${total})`),
        stat(info.bad_channels.length ? info.bad_channels.join(", ") : "None", "Bad channels"),
        stat(`${info.ica_removed.length} of ${info.n_ica_components}`, "ICs removed"),
        stat(P.blinks.per_minute ?? "–", "Blinks per minute"),
        stat(`${Math.round(info.duration_s / 60)} min`, "Recording length")),

    section("Recording", null, ...recordingCards(P)),

    section("Cleaning checks", null,
        card(`EEG · ${P.subject} · all channels · 10 s · before/after cleaning`,
            "After = filtered, ICA applied, bad channels dropped. Vertical lines mark triggers (solid: tones; dashed: pictures; dotted: other); the bottom row gives their codes.",
            h("div", { class: "rec-toolbar" },
                legend([{ name: "Before", color: "--c-before" }, { name: "After", color: "--c-after" }]), triggerLegend()),
            snippetRows),
        h("div", { class: "grid-2" },
        card("Power spectrum · mean of channels · before/after cleaning", null,
        lineChart({
            width: HALF, x: P.spectrum.f, xLog: true, height: 250, xLabel: "Frequency (Hz, log scale)", yLabel: "Power (dB)", xUnit: "Hz", yUnit: "dB", xDigits: 1,
            markers: [{ x: DATA.settings.H_FREQ, label: "low-pass" }, { x: DATA.settings.NOTCH, label: "notch" }],
            series: [{ name: "Before", values: P.spectrum.before, color: "--c-before" }, { name: "After", values: P.spectrum.after, color: "--c-after" }],
        })),
        
        card("Blink ERP · F3 · before/after ICA", P.blinks.t ? `Average of ${P.blinks.n} blinks.` : "Too few blinks found to plot.",
        P.blinks.t ? lineChart({
            width: HALF, x: P.blinks.t, height: 250, onset: true, xLabel: "Time from blink (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
            series: [{ name: "Before ICA", values: P.blinks.before.F3 || Object.values(P.blinks.before)[0], color: "--c-before" },
                    { name: "After ICA", values: P.blinks.after.F3 || Object.values(P.blinks.after)[0], color: "--c-after" }],
        }) : null))),

    section("Epochs", `Rejected when any channel exceeds ${P.epochs.reject_uv} µV peak-to-peak.`,
        h("div", { class: "grid-2" },
        card("Epochs · kept vs dropped · by tone level", null, barChart({
            width: HALF, categories: tones.map(toneName), labels: (i) => `${ep[tones[i]].kept}/${ep[tones[i]].total}`, yLabel: "Epochs",
            stacks: [{ name: "Kept", values: tones.map((t) => ep[t].kept), color: "--c-kept" },
                    { name: "Dropped", values: tones.map((t) => ep[t].total - ep[t].kept), color: "--c-dropped" }],
        })),

        card("Dropped epochs · by channel", null,
            barChart({
            width: HALF, categories: Object.keys(P.epochs.drop_reasons), yLabel: "Epochs",
            labels: (i) => Object.values(P.epochs.drop_reasons)[i],
            stacks: [{ name: "Drops", values: Object.values(P.epochs.drop_reasons), color: "--c-dropped" }],
            })))),

    section("Auditory ERP", "Light = quietest, dark = loudest; black = all tone levels.",
        channelCard((ch) => `ERP · ${P.subject} · ${ch} · each tone level`, null, erpChans, (ch) => lineChart({
        x: P.erp.t, height: 280, onset: true, onsetLabel: toneOnsetLabel(), bands: ERP_BANDS, xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
        series: [
            ...tones.filter((t) => P.erp.conditions[t]).map((t, i) => ({ name: `${withCode(toneName(t), t)} (n = ${P.erp.conditions[t].nave})`, values: P.erp.conditions[t].data[ch], color: toneVar(i), width: 1.6 })),
            { name: `All tone levels (n = ${P.erp.conditions.all_tones.nave})`, values: P.erp.conditions.all_tones.data[ch], color: "--ink", width: 2 },
        ],
        })),
        h("div", { class: "grid-2" }, ["N1", "P2"].map((comp) => card(null, null,
        headMap(P.positions, windowMeans(P.erp.conditions.all_tones.data, P.erp.t, DATA.windows[comp]), `${comp} window, all tone levels`))))),

    categoryParticipant(P, erpChans),

    amplitudeParticipant(P),

    section("N1/P2 peaks", null, channelCard((ch) => `N1/P2 peaks · ${P.subject} · ${ch}`, null, erpChans, (ch) => table([
        { key: "condition", label: "Tone level", render: (r) => toneName(r.condition) }, { key: "component", label: "Component" },
        { key: "peak_latency_ms", label: "Peak latency (ms)", num: true, digits: 0 },
        { key: "peak_uv", label: "Peak (µV)", num: true, digits: 2 }, { key: "mean_uv", label: "Mean (µV)", num: true, digits: 2 },
        { key: "n_epochs", label: "Epochs", num: true, digits: 0 },
    ], P.peaks.filter((r) => r.channel === ch)))),
    );
}

// Participant picker: the tab row is "Overview" + "Participants [n] ⌄". The second tab opens a
// popover with a search box and one row per recording (ID, epochs kept, bad channels, status).
// Failed recordings are listed too, flagged, but have no page to open.
const CHEVRON_DOWN = '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m4 6 4 4 4-4"/></svg>';
const SEARCH_ICON = '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><circle cx="7" cy="7" r="4.5"/><path d="m10.5 10.5 3 3"/></svg>';
let picker = null;   // {button, label, count, dot, menu, search, list}

function iconSpan(svg, cls) {
    const span = h("span", { class: cls });
    span.innerHTML = svg;
    return span;
}

function participantMeta(P) {
    const counts = Object.values(P.epochs.counts);
    const kept = counts.reduce((a, c) => a + c.kept, 0), total = counts.reduce((a, c) => a + c.total, 0);
    const bad = P.info.bad_channels;
    const badText = bad.length === 1 ? ` · bad channel ${bad[0]}` : bad.length ? ` · ${bad.length} bad channels` : "";
    return `${kept}/${total} epochs kept${badText}`;
}

function participantRows() {
    const rows = DATA.participants.map((P) => ({ id: P.subject, meta: participantMeta(P), ok: true,
        href: `#${PREFIX}p/${encodeURIComponent(P.subject)}` }));
    for (const r of DATA.overview.summary) {
        if (r.status !== "OK" && !rows.some((row) => row.id === r.file)) rows.push({ id: r.file, meta: r.status.replace("FAILED: ", ""), ok: false });
    }
    return rows;
}

function openPicker(open) {
    if (!picker) return;
    picker.menu.hidden = !open;
    picker.button.setAttribute("aria-expanded", String(open));
    if (open) { picker.search.value = ""; filterPicker(); picker.search.focus(); }
}

function filterPicker() {
    const q = picker.search.value.trim().toLowerCase();
    let shown = 0;
    picker.list.querySelectorAll(".pm-row").forEach((row) => {
        const match = !q || row.dataset.id.toLowerCase().includes(q);
        row.hidden = !match;
        if (match) shown++;
    });
    picker.empty.hidden = shown > 0;
}

function buildTabs() {
    const rows = participantRows();
    const button = h("button", { type: "button", class: "tab", "aria-haspopup": "true", "aria-expanded": "false", "aria-controls": "participant-menu" });
    const dot = h("span", { class: "status-dot", hidden: "" });
    const label = h("span", {}, "Participants");
    const count = h("span", { class: "count" }, DATA.participants.length);
    button.append(dot, label, count, iconSpan(CHEVRON_DOWN, "chevron"));

    const search = h("input", { type: "search", placeholder: "Search by ID or filename", "aria-label": "Search participants", autocomplete: "off" });
    const list = h("div", { class: "pm-list", role: "list" },
        rows.map((r) => h(r.ok ? "a" : "div", { class: `pm-row${r.ok ? "" : " disabled"}`, role: "listitem", href: r.href || null, "data-id": r.id,
            "aria-disabled": r.ok ? null : "true", title: r.ok ? null : "Failed recordings have no page" },
            h("span", { class: "pm-text" }, h("span", { class: "pm-name" }, r.id), h("span", { class: "pm-meta" }, r.meta)),
            badge(r.ok))));
    const empty = h("p", { class: "pm-empty", hidden: "" }, "No match.");
    const menu = h("div", { class: "participant-menu", id: "participant-menu", hidden: "" },
        h("div", { class: "pm-header" }, plural(rows.length, "participant", "participants")),
        h("div", { class: "pm-search" }, iconSpan(SEARCH_ICON, "pm-search-icon"), search),
        list, empty);

    button.addEventListener("click", () => openPicker(menu.hidden));
    search.addEventListener("input", filterPicker);
    search.addEventListener("keydown", (event) => {
        if (event.key === "ArrowDown") { event.preventDefault(); list.querySelector("a.pm-row:not([hidden])")?.focus(); }
    });
    menu.addEventListener("keydown", (event) => {
        if (event.key === "Escape") { openPicker(false); button.focus(); }
    });
    list.addEventListener("click", (event) => { if (event.target.closest("a.pm-row")) openPicker(false); });

    picker = { button, label, count, dot, menu, search, list, empty };
    TABS_EL.replaceChildren(
        h("a", { class: "tab", href: `#${PREFIX}overview` }, "Overview"),
        h("div", { class: "tab-menu" }, button, menu),
    );
}

// One listener for the page's lifetime (mount can run many times in the station): close on outside click.
let outsideListener = false;
function listenOutside() {
    if (outsideListener) return;
    outsideListener = true;
    document.addEventListener("click", (event) => {
        if (picker && !picker.menu.hidden && !event.target.closest(".tab-menu")) openPicker(false);
    });
}

//Tabs and page switching: The address bar decides what page get displayed:
// #<PREFIX>overview, or #<PREFIX>p/<recording name>. A bare #<PREFIX> (or no hash) is the overview.
function route() {
    if (!DATA || !PAGE_EL) return;
    let hash = decodeURIComponent(location.hash.slice(1));
    if (PREFIX && hash.startsWith(PREFIX)) hash = hash.slice(PREFIX.length);
    else if (PREFIX && hash === PREFIX.replace(/\/$/, "")) hash = "";
    const P = DATA.participants.find((p) => `p/${p.subject}` === hash);

    const overview = TABS_EL.querySelector("a.tab");
    overview.classList.toggle("active", !P);
    if (!P) overview.setAttribute("aria-current", "page"); else overview.removeAttribute("aria-current");
    // The participant tab names who is being viewed: "● Participant · P007 ⌄"
    picker.button.classList.toggle("active", !!P);
    picker.label.textContent = P ? `Participant · ${P.subject}` : "Participants";
    picker.count.hidden = !!P;
    picker.dot.hidden = !P;
    picker.list.querySelectorAll(".pm-row").forEach((row) => {
        const selected = !!P && row.dataset.id === P.subject;
        row.classList.toggle("selected", selected);
        if (selected) row.setAttribute("aria-current", "page"); else row.removeAttribute("aria-current");
    });
    openPicker(false);

    hideTooltip();
    PAGE_EL.replaceChildren(P ? renderParticipant(P) : renderOverview());
}

/* Draw the dashboard.
   opts: { root, page, tabs, meta, tooltip, data, prefix }
     root    : element with the .dash class (colours are read from it)
     page    : element the pages are drawn into
     tabs    : element the Overview tab and the participant picker go into
     meta    : optional element for "N participants · processed ..."
     tooltip : the hover tooltip element
     data    : the EEG_DATA object (default window.EEG_DATA)
     prefix  : hash prefix for links (default "")
   Returns false when there is no data. The host calls route() on hashchange. */
function mount(opts) {
    DATA = opts.data || window.EEG_DATA || null;
    ROOT_EL = opts.root || document.documentElement;
    PAGE_EL = opts.page;
    TABS_EL = opts.tabs;
    PREFIX = opts.prefix || "";
    tooltip = opts.tooltip;

    if (!DATA) {
        PAGE_EL.replaceChildren(h("p", {}, "No data found. Run make_dashboard.py, then reload this page."));
        return false;
    }

    ERP_BANDS = [
        { from: DATA.windows.N1[0], to: DATA.windows.N1[1], label: "N1" },
        { from: DATA.windows.P2[0], to: DATA.windows.P2[1], label: "P2" },
    ];

    if (opts.meta) opts.meta.textContent = `${plural(DATA.participants.length, "participant", "participants")} · processed ${DATA.generated}`;

    buildTabs();
    listenOutside();
    route();
    return true;
}

window.EEGDashboard = { mount, route, hideTooltip };

})();
