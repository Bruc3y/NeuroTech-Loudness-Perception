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
const fmt = (v, digits = 1) => (v === null || v === undefined || Number.isNaN(v) ? "-": Number(v).toFixed(digits));
const toneVar = (i) => `--tone-${Math.min(i+1, 6)}`;
// Condition names from config.EVENT_ID: "70dB" -> "70 dB" (older data: "tone_3" -> "Tone 3").
const toneName = (t) => t === "all_tones" ? "All tone levels"
    : String(t).replace(/^(\d+)dB$/, "$1 dB").replace(/^tone_(\d+)$/, "Tone $1");
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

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
     events   : [{t, name, tone}] vertical lines for triggers
     onset    : true to draw a solid line at x = 0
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
    if (opts.onset && x0 < 0) s(svg, "line", { class: "onset-line", x1: sx(0), x2: sx(0), y1: m.top, y2: H - m.bottom });
    for (const mk of opts.markers || []) {
        s(svg, "line", { class: "marker", x1: sx(mk.x), x2: sx(mk.x), y1: m.top, y2: H - m.bottom });
        s(svg, "text", { class: "marker-label", x: sx(mk.x) + 3, y: m.top + 10 }).textContent = mk.label;
    }
    for (const ev of opts.events || []) {
        s(svg, "line", { class: `event-line${ev.tone ? "" : " other"}`, x1: sx(ev.t), x2: sx(ev.t), y1: m.top, y2: H - m.bottom });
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
         lines [{name, x, values, color, width, dots}], xTicks [{x, label}], xLabel, yLabel, yUnit, width, height */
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
  let [y0, y1] = extent([opts.points.map((p) => p.y), ...(opts.lines || []).map((l) => l.values)]);
  const padY = (y1 - y0) * 0.08 || 1; y0 -= padY; y1 += padY;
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

// A card whose content is redrawn whenever the channel changes
// title may be a function of the channel, for titles like "Grand-average ERP · C3 · all tone levels"
function channelCard(title, desc, channels, draw) {
    const body = h("div", {});
    let current = channels.includes("C3") ? "C3" : channels[0];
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

function amplitudeParticipant(P) {
  const A = P.amplitude;
  if (!A) return section("N1–P2 amplitude", "No amplitude data for this recording. Click Refresh in the study station.");
  const chans = Object.keys(A.trials);
  const conds = Object.keys(A.level_values);
  const xTicks = toneTicks(conds, conds.map((c) => A.level_values[c]), A.level_unit);
  const mainCh = chans.includes("C3") ? "C3" : chans[0];
  const main = A.slopes.find((r) => r.channel === mainCh && r.measure === "n1p2_mean_uv");

  return section("N1–P2 amplitude",
    `N1–P2 is a difference of two means: the average voltage in the P2 window (${DATA.windows.P2.join("–")} ms) minus the average in the N1 window (${DATA.windows.N1.join("–")} ms), on every kept trial. It is not a comparison between loudness levels; that is the slope: change ${perUnit(A.level_unit)}, adjusted for tone order. Its permutation p-value applies to this participant only.`,
    h("div", { class: "stats" },
      stat(main ? `${signed(main.slope_per_level)} µV` : "–", `N1–P2 slope · ${mainCh} (${perUnit(A.level_unit)})`),
      stat(main ? fmtP(main.p_perm) : "–", "Permutation p · this participant"),
      stat(main ? main.n_trials : "–", "Trials")),
    channelCard((ch) => `N1–P2 · ${P.subject} · ${ch} · each trial`,
      "Each dot is one trial: mean voltage in the P2 window minus the N1 window. The line averages them per tone.", chans, (ch) => {
      const T = A.trials[ch];
      const lv = A.levels.filter((r) => r.channel === ch);
      const pick = (k) => conds.map((c) => (lv.find((r) => r.condition === c) || {})[k] ?? null);
      return scatterChart({
        xTicks, yLabel: "N1–P2 (µV)", yUnit: "µV", yName: "N1–P2",
        points: T.n1p2_mean_uv.map((y, i) => ({ x: conds.indexOf(T.condition[i]) + 1, y, label: `${toneName(T.condition[i])} · tone #${T.tone_number[i]}` })),
        pointColor: "--c-person", pointName: "Each trial",
        lines: [{ name: "Mean per tone", x: xTicks.map((t) => t.x), values: pick("n1p2_mean_uv"), color: "--c-mean" }],
      });
    }),
    channelCard((ch) => `N1–P2 per tone · ${ch}`,
      "Peak-to-peak: P2 peak minus N1 peak on the averaged ERP, the measure used in published loudness studies. Noise makes it larger than the mean, more so with few trials. A dash means no peak in the window.", chans, (ch) => table([
        { label: "Tone", render: (r) => toneName(r.condition) },
        // A separate Level column only when the tone's name doesn't already state it ("70 dB" does)
        ...(conds.every((c) => toneName(c) === `${A.level_values[c]} ${A.level_unit}`) ? [] :
          [{ label: "Level", num: true, render: (r) => `${r.level}${A.level_unit === "step" ? "" : ` ${A.level_unit}`}` }]),
        { key: "n_trials", label: "Trials", num: true, digits: 0 },
        { key: "n1p2_mean_uv", label: "N1–P2, average of trials (µV)", num: true, digits: 2 },
        { key: "n1p2_mean_sd_uv", label: "SD (µV)", num: true, digits: 2 },
        { key: "n1p2_peak_to_peak_uv", label: "Peak-to-peak (µV)", num: true, digits: 2 },
      ], conds.map((c) => A.levels.find((r) => r.channel === ch && r.condition === c)).filter(Boolean))),
      channelCard((ch) => `Loudness slopes · ${ch}`, "Peak-to-peak slope is descriptive: fitted to the per-tone averages.", chans, (ch) => table([
        { label: "Measure", render: (r) => MEASURE_NAMES[r.measure] || r.measure },
        { label: `Slope (µV ${perUnit(A.level_unit)})`, num: true, render: (r) => signed(r.slope_per_level) },
        { label: "Permutation p", num: true, render: (r) => fmtP(r.p_perm) },
        { label: "Peak-to-peak slope", num: true, render: (r) => signed(r.slope_peak_to_peak) },
      ], A.slopes.filter((r) => r.channel === ch))));
}

function amplitudeOverview(AO) {
  if (!AO) return section("N1–P2 amplitude across participants", "No amplitude data yet. Click Refresh in the study station.");
  const chans = Object.keys(AO.levels_by_participant);
  const participants = [...new Set(AO.slopes.map((r) => r.participant))];
  const xTicks = toneTicks(AO.conditions, AO.level_values, AO.level_unit);
  const mean = (arr) => { const v = arr.filter((x) => x !== null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };

  return section("N1–P2 amplitude across participants",
    "Window means on every trial; each participant's p-value applies to that participant only; few trials per tone (published studies use about 70). The group test needs 3 or more participants.",
    h("div", { class: "grid-2" },
      channelCard((ch) => `N1–P2 · ${ch} · by tone`, "N1–P2 = P2 window mean − N1 window mean. Grey = each participant, blue = mean.", chans, (ch) => {
        const byP = AO.levels_by_participant[ch];
        return lineChart({
          width: HALF, height: 248, x: xTicks.map((t) => t.x), xTicks, dots: true, yLabel: "N1–P2 (µV)", yUnit: "µV", yDigits: 2, legend: false,
          series: [...Object.entries(byP).map(([p, d]) => ({ name: p, values: d.n1p2_mean_uv, color: "--c-person", width: 1 })),
                   { name: "Mean", values: AO.conditions.map((_, i) => mean(Object.values(byP).map((d) => d.n1p2_mean_uv[i]))), color: "--c-mean", width: 2 }],
        });
      }),
      channelCard((ch) => `N1–P2 slope · ${ch} · per participant`, null, chans, (ch) => {
        const rows = AO.slopes.filter((r) => r.channel === ch && r.measure === "n1p2_mean_uv");
        const grp = AO.group.find((r) => r.channel === ch && r.measure === "n1p2_mean_uv") || {};
        const ticks = participants.map((p, i) => ({ x: i + 1, label: p }));
        return scatterChart({
          width: HALF, height: 248, xTicks: ticks, jitter: 0, yLabel: `Slope (µV ${perUnit(AO.level_unit)})`, yUnit: "µV", yName: "Slope",
          points: rows.map((r) => ({ x: participants.indexOf(r.participant) + 1, y: r.slope_per_level, label: `${r.participant} · p = ${fmtP(r.p_perm)}` })),
          pointColor: "--c-mean", pointName: "Participant", pointRadius: 6,
          lines: grp.mean_slope != null ? [{ name: "Group mean", x: [0.6, participants.length + 0.4], values: [grp.mean_slope, grp.mean_slope], color: "--ink", width: 2, dots: false }] : [],
        });
      })),
    card("Group test · N1–P2 slope", null, table([
      { key: "channel", label: "Channel" }, { key: "n_participants", label: "Participants", num: true, digits: 0 },
      { label: `Mean slope (µV ${perUnit(AO.level_unit)})`, num: true, render: (r) => signed(r.mean_slope) },
      { key: "sd_slope", label: "SD", num: true, digits: 2 },
      { key: "t", label: "t", num: true, digits: 2 }, { label: "p", num: true, render: (r) => fmtP(r.p) },
      { key: "n_significant_individually", label: "Individually p < .05", num: true, digits: 0 },
    ], AO.group.filter((r) => r.measure === "n1p2_mean_uv"))));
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
            x: O.t, height: 280, onset: true, bands: ERP_BANDS, xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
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
                width: HALF, x: O.t, onset: true, bands: ERP_BANDS, xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
                series: Object.keys(O.groups).map((g, i, all) => ({ name: g, values: O.grand[g].data[ch], width: 2,
                color: all.length === 2 ? ["--c-quieter", "--c-louder"][i] : toneVar(Math.round((i * 5) / Math.max(all.length - 1, 1))) })),
            })),

            channelCard((ch) => `Grand-average ERP · ${ch} · each tone level`, null, chans, (ch) => lineChart({
                width: HALF, x: O.t, onset: true, bands: ERP_BANDS, xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
                series: O.tones.map((t, i) => ({ name: toneName(t), values: O.grand[t].data[ch], color: toneVar(i), width: 1.6 })),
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

    return h("div", { class: "page-body" },
    h("div", { class: "stats" },
        stat(`${Math.round((100 * kept) / total)}%`, `Epochs kept (${kept}/${total})`),
        stat(info.bad_channels.length ? info.bad_channels.join(", ") : "None", "Bad channels"),
        stat(`${info.ica_removed.length} of ${info.n_ica_components}`, "ICs removed"),
        stat(P.blinks.per_minute ?? "–", "Blinks per minute"),
        stat(`${Math.round(info.duration_s / 60)} min`, "Recording length")),

    section("EEG before and after cleaning",
        "After = filtered, ICA applied, bad channels dropped. Solid vertical lines: tones; dotted: other events.",
        card(`EEG · ${P.subject} · all channels · 10 s`, null, legend([{ name: "Before", color: "--c-before" }, { name: "After", color: "--c-after" }]), snippetRows)),

    section("Cleaning checks", null, h("div", { class: "grid-2" },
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
        x: P.erp.t, height: 280, onset: true, bands: ERP_BANDS, xLabel: "Time from tone onset (ms)", yLabel: "Amplitude (µV)", yUnit: "µV", xUnit: "ms",
        series: [
            ...tones.filter((t) => P.erp.conditions[t]).map((t, i) => ({ name: `${toneName(t)} (n = ${P.erp.conditions[t].nave})`, values: P.erp.conditions[t].data[ch], color: toneVar(i), width: 1.6 })),
            { name: `All tone levels (n = ${P.erp.conditions.all_tones.nave})`, values: P.erp.conditions.all_tones.data[ch], color: "--ink", width: 2 },
        ],
        })),
        h("div", { class: "grid-2" }, ["N1", "P2"].map((comp) => card(null, null,
        headMap(P.positions, windowMeans(P.erp.conditions.all_tones.data, P.erp.t, DATA.windows[comp]), `${comp} window, all tone levels`))))),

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
