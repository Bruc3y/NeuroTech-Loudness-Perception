# DESIGN.md: NeuroNerds · Loudness Perception

<purpose>
Design system for the NeuroNerds EEG "Study station" and "EEG dashboard".
Follow this file when creating or editing any screen, component, chart, copy, or code for this product.
Audience of the product: researchers running EEG sessions and reviewing data. It is a lab instrument, not a marketing site.
</purpose>

<source_of_truth>
- Figma file key: `e02z4TJAZyaE7otJz3zBIR` (name: NeuroNerds)
- Pages: Foundations `0:1` · Components `5:2` · Screens `5:3`
- Figma variables and styles are canonical. If this file and Figma disagree, read Figma, then update this file.
- Every value in this file exists as a Figma variable or style. Never introduce a raw value that has no token.
</source_of_truth>

---

## 1. Hard rules

MUST
- MUST use only tokens from §3–§5 for colour, type, radius, elevation. Bind Figma properties to variables/styles; in code use the CSS variables in §12.
- MUST keep all spacing, padding, gaps, fixed heights and line-heights on a 4pt grid (multiples of 4).
- MUST keep page, navbar, sidebar and card backgrounds white (`bg/base`, `bg/surface`).
- MUST use sentence case for all UI text, except proper nouns (NeuroNerds, PsychoPy, Trigger Hub) and the brand subtitle `LOUDNESS PERCEPTION`.
- MUST title charts as `measure · channel · condition` (§8).
- MUST pair status colour with an icon or word (`✓ OK`, `✕ Failed`).
- MUST give each view at most one primary (cardinal) button.

NEVER
- NEVER use brand red or gold outside the brand moments listed in §3.2.
- NEVER use colour except for brand moments (§3.2), status (§3.4) or data (§3.3). Everything else is neutral.
- NEVER use font sizes outside the 7-step scale. There is no 14px and no 15px.
- NEVER use SF Pro, Inter, Geist, DM Sans, Manrope, JetBrains Mono, or Google blue `#1A73E8`.
- NEVER add solid grey borders to cards; cards use elevation + `border/card` hairline.
- NEVER tint the page background or the sidebar (both were tried and rejected).
- NEVER add eyebrow labels, footers, decorative copy, question-style headings, or descriptions that repeat a label.
- NEVER use gradients, glows, or blue-grey (Google-style) shadows.

---

## 2. Spacing

| Context | px |
|---|---|
| Icon ↔ text inside a tag | 4 |
| Tag / chip horizontal padding; label → field | 8 |
| Control padding; menu icon ↔ label; list row padding-x | 12 |
| Small card padding; button padding-x | 16 |
| Dashboard card padding | 20 |
| Large panel padding | 28 |
| Page padding (x) · page heading → content | 40 |
| Between dashboard sections | 48 |

Fixed heights: buttons / inputs / menu items / sidebar steps = 40 · tags / badges / chips / step badges = 24 · navbar = 56.
Icon sizes: 16 (chevrons, inline) · 24 (menu icons).
Exempt from the grid: 1–3px hairlines, indicator bars, chart geometry.

Figma: set `strokesIncludedInLayout = false` on frames (borders never count as spacing). Exception: the navbar keeps `true` so its 3px underline reserves space.

---

## 3. Colour (Figma collection: `Color`)

### 3.1 Neutrals

| Token | Value | Use for |
|---|---|---|
| `bg/base` | #FFFFFF | Page, navbar, sidebar, controls inside cards (inputs, chips, secondary buttons) |
| `bg/surface` | #FFFFFF | Cards, panels, popovers (separate token so cards can be retinted in one place) |
| `bg/subtle` | #F3F3F3 | Info tags, loading placeholder, selected row in a list |
| `bg/selected` | #EBEBEB | Selected sidebar menu item, current session step |
| `fg/primary` | #000000 | Main text, icons, active tab underline, checked checkbox |
| `fg/secondary` | #404040 | Descriptions, unselected nav labels |
| `fg/tertiary` | #6B6B6B | Hints, captions, placeholders, axis text, table headers |
| `fg/on-accent` | #FFFFFF | Text/icons on cardinal or cobalt fills |
| `border/default` | #E5E5E5 | Dividers, navbar/sidebar edges, table rows |
| `border/strong` | #D4D4D4 | Inputs, secondary buttons, unselected chips, empty-state dashes |
| `border/card` | #2A0A0A @ 6% | 1px hairline on every card and popover (always with an Elevation style) |

If `bg/surface` is ever tinted, verify `bg/subtle` is still visibly darker than it.

### 3.2 Brand: allowed ONLY on these elements

| Token | Value | Allowed on |
|---|---|---|
| `brand/cardinal` | #990000 | Logo square · primary button · navbar 3px underline · selected sidebar menu item (icon, label, left bar) |
| `brand/cardinal-deep` | #7A0000 | Primary button hover |
| `brand/gold` | #FFCC00 | Logo glyph · current session-step badge fill (with black number) |
| `brand/gold-ink` | #6B5200 | Session step numbers (sidebar badges, protocol list) |

Legacy, do not use: `brand/cardinal-tint`, `brand/cardinal-line`, `brand/gold-tint`, `brand/gold-line`, `brand/gold-accent`.
Do not use brand tokens for tags, chips, tabs, links, checkboxes, tables, status or charts. Bright gold text on white fails contrast; use `brand/gold-ink` for text.

### 3.3 Accent (data)

| Token | Value | Use for |
|---|---|---|
| `accent/blue` | #2F54D6 (cobalt) | Selected channel chip · ERP grand-average line · legend swatch · N1/P2 window shading at ~7% opacity |

`chart/c-mean`, `chart/c-after`, `chart/c-kept`, `chart/band` are aliases of `accent/blue`. Change the accent only via `accent/blue`.

### 3.4 Status

| Meaning | Background | Text/ink | Border |
|---|---|---|---|
| OK | `status/ok-tint` #EEF4EA | `status/ok` #3F6B37 | none |
| Warning | `status/warn-tint` #FDF6DC | `status/warn-ink` #6B5200 | `status/warn-line` #EFE0A8 |
| Error | `status/error-tint` #FDF1EE | `status/error-ink` #8A2A1F | `status/error-line` #ECC3B9 |

Status dots (8px): `status/ok` or `status/error-ink`.

### 3.5 Chart

| Token | Value | Use for |
|---|---|---|
| `chart/grid` | #E5E5E5 | Grid lines |
| `chart/axis` | #6B6B6B | Zero line, onset line, tick text |
| `chart/c-person` | #D4D4D4 | Individual participant lines (1px) |
| `chart/c-before` | #A3A3A3 | Data before a cleaning step |
| `chart/c-dropped` | #DC3C3D | Dropped epochs |
| `chart/ch-1…7` | #257DE0 · #F47230 · #00B894 · #F2A600 · #EE7FAC · #008A17 · #6A4CE2 | One colour per channel in the whole-recording view, fixed per channel: F4 · C4 · P4 · P3 · C3 · F3 · Pz. Validated on white (adjacent rows CVD ΔE ≥ 11.8); four are under 3:1 contrast, so every row keeps its channel name and a swatch. |

Not approved, do not use: `chart/tone-1…6`, `chart/c-quieter`, `chart/c-louder`, `chart/div-*`. If per-tone-level colours are needed, propose a new ramp derived from `accent/blue` (light = quiet → dark = loud) and ask the user first.

---

## 4. Typography (Figma collection: `Typography`)

Fonts: IBM Plex Sans (UI) · IBM Plex Mono (IDs, tags, step numbers, table headers, input values, brand subtitle).
Figma style names: `Regular`, `Medium`, `SemiBold` (capital B), `Bold`.

| Token | font-size / line-height | Use for |
|---|---|---|
| `xs` | 11 / 16 | Mono tags, step numbers, chart tick labels |
| `sm` | 12 / 16 | Captions, hints, meta lines, stat labels |
| `md` | 13 / 20 | Body, buttons, nav, tabs, table cells |
| `lg` | 16 / 24 | Card/panel titles, page intro line, wordmark |
| `xl` | 20 / 28 | Section headings |
| `2xl` | 24 / 32 | Stat values |
| `3xl` | 32 / 40 | Page title |

Variables: `font-size/{token}` and `line-height/{token}`. Always bind both.

| Text style | Font | Token |
|---|---|---|
| `Heading/Page title` | Plex Sans Bold | 3xl |
| `Heading/Section` | Plex Sans SemiBold | xl |
| `Heading/Panel`, `Heading/Card` | Plex Sans SemiBold | lg |
| `Data/Stat value` | Plex Sans SemiBold | 2xl |
| `Body/Intro` | Plex Sans Regular | lg |
| `Body/Default`, `Body/Small` | Plex Sans Regular | md |
| `Body/Caption` | Plex Sans Regular | sm |
| `UI/Button`, `UI/Tab` | Plex Sans Medium | md |
| `UI/Nav` / `UI/Nav active` | Plex Sans Regular / SemiBold | md |
| `Mono/Label` | Plex Mono Regular | sm |
| `Mono/Tag`, `Mono/Step number` | Plex Mono Regular | xs |

Note: most text layers in the file are NOT linked to text styles; their size/line-height are bound to the Typography variables directly. When editing fonts, update both the styles and the text layers.

---

## 5. Shape and elevation

### 5.1 Radius (Figma collection: `Shape`)

| Token | px | Use for |
|---|---|---|
| `radius/xs` | 2 | Indicator bars, legend swatches |
| `radius/tag` | 4 | Tags, status badges, step-number badges, checkbox, count badge |
| `radius/sm` | 8 | Buttons, inputs, menu items, sidebar steps, logo square, popovers, loading placeholder |
| `radius/default` | 12 | Cards, panels, empty states |
| `radius/full` | 999 | Clickable chips only |

Shape rule: radius 4 = non-interactive label; radius 999 = clickable chip.

### 5.2 Elevation (effect styles)

| Style | Shadows | Also apply | Use on |
|---|---|---|---|
| `Elevation/1 · Card` | `0 1 2 0 #2A0A0A/12%` + `0 4 12 0 #2A0A0A/7%` | 1px stroke `border/card` | Cards, panels, table and chart containers, stat cards |
| `Elevation/2 · Popover` | `0 1 3 0 #2A0A0A/14%` + `0 8 24 0 #2A0A0A/10%` | 1px stroke `border/card` | Dropdowns, menus |

- Shadow tint is warm dark cardinal `#2A0A0A`. Never neutral blue-grey.
- Every ancestor frame of a card MUST have `clipsContent = false`, or the shadow is cut off. Keep clipping only on scroll containers (e.g. participant list) and chart plot frames.
- Empty states: dashed `border/strong`, radius 12, no shadow.

---

## 6. App shell

```
┌ Navbar 1440×56, bg/base ─────────────────────────────────────────────────┐
│ [Brand area 240px | divider] [Breadcrumb at x=280]        [● Status]     │
╞═ 3px brand/cardinal underline, full width ═══════════════════════════════╡
│ Sidebar 240px, bg/base, right edge border/default │ Main, padding 40     │
│   Session ⌄  (selected: cardinal on bg/selected)  │  Page title (3xl)    │
│     │ 01 Check-in (current: gold badge)           │  Intro line (lg)     │
│     │ 02 Station check …                          │  ↓ 40                │
│   Dashboard                                       │  Cards / sections    │
└───────────────────────────────────────────────────┴──────────────────────┘
```

Screen frame: vertical auto layout → `Top bar` (fill width) → `Body` (horizontal: `Sidebar` fixed 240 + `Workspace` fill).

### Navbar: component `Top bar` `8:87`
- Brand area exactly 240 wide (matches sidebar), padding-left 16, right divider 1px `border/default`, divider stops at the red underline.
- Breadcrumb `Root / Current`: root `fg/tertiary`, separator `border/strong`, current `fg/primary`, md. Starts 40 after the divider (aligned with page content).
- Properties: `Show status#54:0` (bool), `Status text#54:1` (text), `Show mode tag#50:0` (bool, shows `SIMULATION`, demo mode only).
- Status text patterns: idle `Station ready · headset connected` (green dot) · live `Recording · P007 · 12:34` (red dot) · dashboard: off.

### Sidebar: component `Sidebar` `8:7`
- Navigation only. No logo, no "Menu" label.
- Property `Session running#32:0` (bool): shows the nested session steps.
- Menu item: component set `Menu item` `6:92`, variant props `State` = Default | Active, `Dropdown` = None | Open | Closed.
  - Active: `bg/selected` fill; icon, label, 3px left indicator = `brand/cardinal`.
  - Session item: `Dropdown = Open` when `Session running = true`; `Closed` when false. Always set both together.
- Session steps: component set `Sidebar step` `6:78`, `State` = Upcoming | Current | Done. Nested under Session with a 1px `border/default` tree line at x=20, steps indented 8.
  - Upcoming: white badge, `border/strong`, number `brand/gold-ink`.
  - Current: badge `brand/gold` + black number, row `bg/selected`, label SemiBold.
  - Done: ✓ in `bg/subtle` badge.
- Step names (sentence case): Check-in · Station check · Screening · Sound discrimination · Loudness ranking · Researcher review · PsychoPy task · Session summary.

### Page
- Page heading component `7:7`: title (3xl Bold) + one intro line (lg). Eyebrow row stays hidden.
- No footer (component `Footer` `8:94` is hidden on screens).

---

## 7. Components

| Component (Figma id) | Spec |
|---|---|
| Brand `6:24` | Logo: cardinal square (radius 8) + gold glyph; wordmark lg SemiBold + mono subtitle `LOUDNESS PERCEPTION`. |
| Button `6:46` (`Style` Primary/Secondary × `State` Default/Hover) | 40 tall, radius 8, padding 16/12, label UI/Button. Primary: cardinal fill, white label + `→`, hover cardinal-deep. Secondary: `bg/base` + `border/strong`. |
| Text field `7:14` | Label md → 8 → input 40 (`bg/base`, `border/strong`, radius 8, Plex Mono value) → 8 → hint sm `fg/tertiary`. Placeholder = real example, no "e.g." (`DEMO014`). |
| Checkbox row `7:28` | 16px box, radius 4; checked fill `fg/primary`. |
| Protocol row `7:30` | Index (mono, `brand/gold-ink`) · title md SemiBold + detail sm · info tag right. Row hugs height, padding 8, bottom border `border/default`. |
| Pill `6:57` (`Tone` = Cardinal/OK/Amber/Mode) | Tags. Cardinal & Mode render neutral (`bg/subtle`), OK = status ok, Amber = status warn. Radius 4, Plex Mono xs. |
| Dashboard/Stat `7:50` | Card (Elevation/1 + `border/card`), padding 16, value 2xl over label sm `fg/tertiary`. Row of 4, gap 16. |
| Dashboard/Badge `7:58` (`Status` OK/Failed) | Status badge, radius 4, `✓ OK` / `✕ Failed`. |
| Dashboard/Channel chip `7:48` (`State` Default/Active) | Radius 999, 24 tall, Plex Mono. Default `bg/base` + `border/strong`; Active `accent/blue` fill + white text. Prototype: click toggles. |
| Dashboard/Tab `7:42` (`State` Default/Active) | Props: `Label#7:14`, `Count#35:0`, `Show count#35:3`, `Show chevron#35:6`, `Show status#37:0`. Active = `fg/primary` + 3px `fg/primary` underline. |
| Dashboard/Participant menu `35:87` | Popover 320 wide, radius 8, Elevation/2 + `border/card`. Header `N participants` → search (`Search by ID or filename`) → list, 6 rows visible (336px), scrolls. |
| Dashboard/Participant row `35:81` | Props `Name#35:9`, `Meta#35:10`. ID md Medium, meta sm (`71/72 epochs kept · bad channel P4`), status badge right. Selected row `bg/subtle`. |

### Patterns
- **Participant picker (dashboard tab row):** `Overview` · `Participants [count] ⌄`. When a participant is selected, that tab is Active and reads `Participant · P007 ⌄` with its status dot; it opens the Participant menu. Do not use per-participant tabs or a horizontal scrolling strip.
- **Whole recording (participant page, section `Recording`):** one card, all channels stacked (`--c-trace`, bad channels grey + `bad`), every trigger as a faint guide line running from the top of the EEG down to its stem (tones solid with `T1…` labels, pictures dashed, other dotted; only tones when there would be more than one line per 8 px), eyes-open baseline shaded like the N1/P2 windows, and a trigger-code lane underneath (stem height = code; tone = `accent/blue`, picture = `fg/primary`, other = `chart/c-before`). Drag to zoom, double-click or `Show whole recording` chip to reset. Hover snaps to the nearest trigger, draws its line in the trigger's colour from EEG to stem, and names it; zoomed in, stems are labelled `code · name` (`7 · 85 dB`).
- **Trigger codes on every chart that shows stimuli:** the legend of a chart with triggers gives each kind's codes (`Tone · codes 4–8`). The 10 s before/after snippet has a `Trigger` lane under its channel rows on the same time axis. Tone-locked ERPs label the onset line with the codes time zero is locked to (`Codes 4–8`, left of the line) and give each level's code in the legend (`85 dB · code 7 (n = 3)`); picture-category cards give the picture code in the description (`Picture · code 1 · 3 epochs`).
- **Comparing picture categories (sections `Picture category` for ERPs and `N1–P2 amplitude` for N1–P2):** one channel picker for the whole section, then three cards side by side (pleasant · neutral · unpleasant) that share one y axis, then a table. N1–P2 pickers list the main measure `C3/C4` first and select it by default. No new colours: the category in view is `accent/blue`, the others or participants are `chart/c-person`.
- **Card:** `bg/surface`, radius 12, Elevation/1, `border/card`, padding 20 (dashboard) or 28 (large panels). Title Heading/Card.
- **Table:** inside a card. Header Plex Mono xs `fg/tertiary` with 1px `border/default` underline. Cells md; numeric columns right-aligned; filename links underlined `fg/primary`.
- **Loading:** keep card and title; replace the chart with a `bg/subtle` block, radius 8, same height as the chart (280), text `Loading P007…`; set controls that can't act yet to 40% opacity.
- **Empty state:** dashed `border/strong`, radius 12, no shadow, one sentence stating what's missing (e.g. `No saved sessions. Incomplete sessions can be resumed here.`).

---

## 8. Charts

Title format: `measure · channel · condition`.
- ✅ `Grand-average ERP · C3 · all tone levels`
- ✅ `ERP · P007 · C3 · all tone levels`
- ❌ `All tones pooled` · ❌ `Is there an auditory response?`

Section heading = the measure (`Auditory ERP`). Section description = only what the chart, legend and labels don't already show; no interpretation, no expected results. Omit it if there is nothing to add:
`Grey lines are individual participants.`

ERP chart anatomy (inside a card):
1. Title (Heading/Card)
2. `Channel` + channel chips
3. Legend: `Grand average (n = 1)`, using statistical notation
4. Plot 280 tall
   - x-axis title below: `Time from tone onset (ms)`
   - y-axis title rotated 90° on the left: `Amplitude (µV)`; units always in parentheses
   - grand average 2px `accent/blue`; participants 1px `chart/c-person`
   - zero and onset lines `chart/axis`; grid `chart/grid`
   - N1/P2 windows `accent/blue` at ~7%, labels `N1` / `P2` xs `fg/tertiary` at top

Data loading: load the participant list (ID, status, epochs kept) up front; fetch a participant's epochs/ERP only on selection; cache; show the loading pattern at full chart height.

---

## 9. Writing

- Sentence case everywhere (see §1).
- One statement per fact. Do not describe what a label already says.
- Use field terms: epochs, ICs (not "ICA removed"), 2IFC, grand average, n = 1, stimuli, N1/P2.
- Buttons: verb first (`Start session`, `View stimuli`).
- Labels and headings: no terminal period. Descriptions and empty states: end with a period.
- Banned: questions as headings, "simply", "just", "seamless", exclamation marks, "please", "e.g." in placeholders.

Approved current copy (reuse; don't reinvent):
| Location | Text |
|---|---|
| Study station intro | `Start a new session or resume a saved one.` |
| Demo checkbox | `Use simulated data (demo mode)` |
| Primary CTA | `Start session` |
| Storage note | `Data is saved to DATA_DIR, one folder per session.` |
| Dashboard meta | `1 participant · processed 2026-11-29 15:56` |
| Stat labels | `Recordings processed` · `Recordings failed` · `Participants in grand average` · `Tone levels` |
| Recordings description | `Epochs kept / total, per tone level.` |
| Table headers | `Recording` · `Status` · `Bad channels` · `ICs removed` · `Tone 1` … `Tone 6` |
| Settings | Section `Pipeline settings`, row `config.py` |

---

## 10. Do not reintroduce (rejected decisions)

| Rejected | Use instead |
|---|---|
| Google blue `#1A73E8`, blue-grey Google shadows | Cobalt `accent/blue`; warm Elevation styles |
| Tinted page or tinted sidebar | White everywhere; hairlines + elevation for structure |
| Solid cardinal navbar; red stripe at the top of the screen | White navbar with 3px cardinal underline |
| Grey borders on cards; tonal (filled) cards | Elevation/1 + `border/card` |
| Red as the general "selected" colour | Sidebar = cardinal; data controls = cobalt; tabs = black underline |
| Per-participant tabs; horizontal scrolling participant strip | Participant dropdown with search |
| Separate "Session" block at the bottom of the sidebar | Steps nested under Session, hidden when no session runs |
| SF Pro / JetBrains Mono / Inter | IBM Plex Sans + IBM Plex Mono |
| Eyebrow labels, footer repeating the brand, "Menu" label | Remove |

---

## 11. Working in Figma (for Claude)

Procedure:
1. `create_session` with file key `e02z4TJAZyaE7otJz3zBIR`, then load the `figma-use` (+ `figma-generate-design` for visible changes) skill before any `use_figma` call.
2. Edit **main components on page `5:2`** whenever a change should apply everywhere; edit instances on `5:3` only for screen-specific content.
3. Bind every colour, radius, font size and line height to a variable; apply effect styles by name. No raw values.
4. After restructuring, check screen frames for collapsed sizing (screens are 1440 wide; Study station is fixed 960 tall, EEG dashboard hugs height).
5. Screenshot the affected screen(s) once after the change and inspect for clipping, overlap and cut-off shadows.

Gotchas seen in this file:
- Instance fill overrides created by copying a paint can resolve to the paint's raw colour instead of the variable. Copy the paint object from the main component, then re-check.
- Swapping or recolouring nested icons inside instances creates overrides that later main-component changes won't reach. Check instances on both screens.
- Text bound to component properties must be changed with `setProperties`, not `characters`.
- `layoutSizingHorizontal/Vertical` FILL only works on children of auto-layout frames; set it after `appendChild`.

Key node IDs:
| Item | ID |
|---|---|
| Screen: Study station | `9:2` |
| Screen: EEG dashboard | `10:181` |
| Sample frame (20 participants, loading, open menu) | `36:254` |
| Dashboard tab row | `10:274` |
| ERP chart (dashboard) | `10:364` |

Prototype: flow start `NeuroNerds · Study station` (`9:2`). Wired: sidebar Dashboard ↔ Session, logo and breadcrumb root → Study station, chip toggle, button hover. Not wired yet: `Start session`, participant dropdown overlay, Session open/close toggle.

---

## 12. Code tokens

**Two dashboard pages, one design.** The EEG dashboard appears in two places:
- `web/index.html` (the station's Dashboard menu) is the live page. It is served by `server.py` and connected to the backend, and it loads fresh data and runs **Refresh**.
- `preprocessing/dashboard/index.html` is for display only: a static page, opened from disk, showing the last `shared/eeg_data.js` that was built. It has no backend.

Keep their design in sync:
- Both pages read only from `shared/`: `eeg_data.js` (data), `eeg_dashboard.js` + `eeg_dashboard.css` (the dashboard, rules scoped under `.dash`) and `tokens.css`. Neither page loads anything from the other's folder.
- Host-specific markup (top bar, brand, page heading) is mirrored by hand in the other page.
- Live and backend features (Refresh, progress, anything calling `/api/...`) belong to the station only. Don't add them to the standalone page.


Code tokens live in `shared/tokens.css` (loaded by the study station and by the standalone dashboard). Variable names are the WEB code syntax set on each Figma variable, so Figma Dev Mode and the CSS agree. Chart colours (`--grid`, `--axis`, `--band`, `--c-*`, `--tone-*`, `--div-*`) are defined on `.dash` in `shared/eeg_dashboard.css`.

| Figma token | CSS variable |
|---|---|
| `bg/base` · `bg/surface` · `bg/subtle` · `bg/selected` | `--paper` · `--surface` · `--sunken` · `--bg-selected` |
| `fg/primary` · `fg/secondary` · `fg/tertiary` · `fg/on-accent` | `--ink` · `--ink-soft` · `--muted` · `--on-accent` |
| `border/default` · `border/strong` · `border/card` | `--line` · `--line-strong` · `--border-card` |
| `brand/cardinal` · `cardinal-deep` · `gold` · `gold-ink` | `--cardinal` · `--cardinal-deep` · `--gold` · `--gold-ink` |
| `accent/blue` | `--accent-blue` |
| `status/*` | `--ok` `--ok-tint` · `--warn-ink` `--warn-tint` `--warn-line` · `--error-ink` `--error-tint` `--error-line` |
| `font-size/{t}` · `line-height/{t}` | `--fs-{t}` · `--lh-{t}` (xs, sm, md, lg, xl, 2xl, 3xl) |
| `radius/xs` · `tag` · `sm` · `default` · `full` | `--radius-xs` · `--radius-tag` · `--radius-sm` · `--radius` · `--radius-full` |
| `Elevation/1 · Card` · `Elevation/2 · Popover` | `--elevation-1` · `--elevation-2` |
| Layout | `--sidebar-w` 240 · `--navbar-h` 56 · `--page-pad` 40 · `--control-h` 40 |

Fonts: both HTML pages link IBM Plex Sans (400–700) and IBM Plex Mono (400, 500) from Google Fonts; `--sans` / `--mono` fall back to `system-ui` / `ui-monospace`.

---

## 13. Open items (ask the user before deciding)

1. Is "2IFC" the correct term for the sound discrimination task?
2. Real dB values to replace `Tone 1–6`.
3. Real data path to replace `DATA_DIR` in copy.
4. Session-in-progress screen (target of `Start session`).
5. Per-tone-level colour ramp derived from cobalt; then retire `chart/tone-*` and `chart/div-*`.
6. Move warning status from yellow to orange (`#FFEDD5` / `#9A3412`) to separate it from brand gold.
7. Merge or differentiate duplicate styles (`Body/Default` = `Body/Small`, `Heading/Panel` = `Heading/Card`).
8. Stale descriptions on legacy `brand/*` variables in Figma.

---

## 14. Pre-flight checklist (run before finishing any design or UI change)

- [ ] Every colour, size, radius and shadow maps to a token in §3–§5.
- [ ] Spacing and heights are multiples of 4.
- [ ] Red/gold appear only on §3.2 elements; other colour is status or data only.
- [ ] Fonts are IBM Plex Sans / Mono; sizes are from the 7-step scale.
- [ ] Cards: white, radius 12, Elevation/1 + `border/card`, shadows not clipped.
- [ ] Copy is sentence case, non-redundant, uses field terms; charts titled `measure · channel · condition`, axes with units.
- [ ] Navbar and sidebar edges align (240px brand area, content at x=280).
- [ ] Both screens screenshotted and checked after the change.