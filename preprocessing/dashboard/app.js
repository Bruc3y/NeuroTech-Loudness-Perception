/* =====================================================================
   EEG dashboard: draws every chart and table from window.EEG_DATA
   (written by make_dashboard.py into data.js). No libraries: charts are
   plain SVG. Colours come from the CSS variables in style.css.
   ===================================================================== */

const DATA = window.EEG_DATA;
const SVG_NS = 'https://www/w3/org/2000/svg'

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
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

const HALF = 540;
const fmt = (v, digits = 1) => (v === null || v === undefined || Number.isNaN(v) ? "-": Number(v).toFixed(digits));
const toneVar = (i) => `--tone-${Math.min(i+1, 6)}`;

// A scale turns a data value into a pixel position
function linearScale([d0, d1], [r0, r1]){
    const f = (v) => r0 + ((v-d0) / (d1-d0 || 1) * (r1-r0));
    f.invert = (p) => d0 + ((p - r0) / (r1 - r0)) * (d1 - d0); 
    return f;
}

function logScale([d0, d1], [r0, r1]){
    const lin = linearScale([Math.log10(d0), Math.log10(d0)], [r0, r1]);
    const f = (v) => lin(Math.log10(v));
    f.invert = (p) => 10 ** lin.invert(p);
    return f;
}

// About `count` round-numbered ticks between lo and hi (e.g. -10, -5, 0, 5, 10)
function niceTicks(lo, hi, count=5){
    const raw = (hi - lo) / count;
    const msg = 10 ** Math.floor(Math.log10(raw || 1));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((st) => raw <= st) || raw;
    const ticks = []

    for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e9; v += step) ticks.push(+v.toFixed(10));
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

// Tooltip
const tooltip = document.getElementById("tooltip");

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

function hideToolTip(){tooltip.hidden = true;}

//Legent: items: [{name, color: "--css-var", box: true/ false}]
function legend(items){
    return h("div", {class: legend},
        items.map((it) => h("span", {},
            h("span", {class: `swatch${it.box ? " box" : ""}`, style: `background: var(${it.color})`}), it.name)));
}

//Drawing linecharts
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
     note     : text shown instead of data (e.g. "dropped (bad channel)")      */

