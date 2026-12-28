# The Backpost — Almanac Redesign Specification

- **Date:** 2026-12-27
- **Status:** Draft (pending user approval)
- **Scope:** Frontend design system, navigation shell, and every authenticated/unauthenticated route (`frontend/`)

---

## 1. Intent & Why

**The Backpost** is a soccer analytics web app backed by StatsBomb open data (FastAPI + SQLModel/PostgreSQL + Procrastinate workers; React 19 + TanStack Router/Query/Table + Tailwind v4 + Radix/shadcn UI). Its backend data pipeline and 120×80 pitch geometry are solid, yet the UI still wears the default FastAPI starter template: a `220px` left admin sidebar, sterile `#fff` / `#141414` surfaces, an empty `"Welcome back"` dashboard, and generic SaaS layout patterns.

This redesign establishes a single, unmistakable design language — **The Almanac (Grotesk Display)** — rooted directly in the app's existing brand crest (`frontend/public/assets/images/backpost-logo-tile.png`: warm archival paper `#F3EFE6`, charcoal ink `#141C1F`, bold condensed athletic wordmark) and proven football analytics ergonomics (full-width layouts for dense stat tables and spatial pitch graphics).

At the same time, it fixes concrete UI/UX bugs observed on the running local app (`http://localhost:5173/`):

- **Widespread horizontal table overflow at `1440×900`** across Competitions, Matches, Lineups, Events, Team Stats, Player Stats, Player Matches, and Player Match pages (missing `min-w-0` / bounded `overflow-x-auto` containers, clipping right-side columns, pagination, and top-right navigation links).
- **Empty starter Dashboard (`/`)** displaying `"Hi, admin@example.com 👋 / Welcome back, nice to see you again!!!"`.
- **Inverted Lineups ordering** on Match Overview (`Augsburg` left, `Bayer Leverkusen` right on a `Bayer Leverkusen 2 – 1 Augsburg` fixture because teams sort alphabetically instead of Home → Away).
- **Unfiltered Pitch Visualizer hairball** rendering all ~4,133 events simultaneously on initial load, with low-contrast `#2563eb` markers against the dark emerald pitch, no attacking-direction arrows, no shown-event count, no synced event log, clipped goal boxes (`viewBox="0 0 120 80"` clips the exterior goals), and non-inherited `vectorEffect="non-scaling-stroke"` on the `<g>` wrapper.
- **Filter-bar flash on refetch** (toggling `Events only` on Matches replaces the entire page, including filters, with a skeleton).
- **Double-stacked pill tabs** on Player and Team pages (`Stats / Matches / Events by type` stacked directly over `Totals / Per 90 / Per match`).
- **Dark-mode Appearance popover contrast bug** where menu text blends into the near-black popover surface.
- **Underlined self-links on `<h1>` titles** on Player and Team pages.
- **Inconsistent Ingest button sizing** (`Ingest All` stretches full card width while `Ingest` / `Refresh catalog` are compact).
- **Nested `<main>` landmarks** in the layout shell.
- **Zero-event season dilution** on Team stats (seasons without event data sum `0` event metrics into `All time` without calling out which seasons lack event coverage).

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
1. **One cohesive design language** ("The Almanac — Grotesk Display") driven by centralized theme tokens, CVA-variant `ui/` primitives, and reusable layout components — pages compose primitives instead of duplicating CSS overrides.
2. **Reclaim horizontal space** by replacing the `16rem` (`256px`) left sidebar with a slim `56px` sticky top masthead and using a `max-w-7xl` (`1280px`) container (`1232px` usable inside `px-6`, up from `1120px` inside the sidebar + `p-8`), letting wide stat tables and the 120×80 pitch breathe cleanly.
3. **Zero viewport overflow** at `1440×900` and clean mobile usability at `375×812` via bounded `min-w-0 overflow-x-auto` table wrappers.
4. **Purposeful Matchday Home** at `/` powered purely by existing API endpoints.
5. **Analyst-ready Pitch Visualizer** with heritage turf framing, unclipped goal boxes, high-contrast team markers, attacking-direction indicators, smart `Shot` default on unfiltered arrival, and a bidirectionally synced Event Log.
6. **Zero broken Playwright E2E tests** (only `frontend/tests/login.spec.ts` updates its `/` welcome-text assertion).

### Non-Goals
- No backend API schema changes, new endpoints, or database migrations. All views read existing `/api/v1/soccer/*` and `/api/v1/users/*` endpoints.
- No migration off React 19, Tailwind v4, TanStack Router, TanStack Table v9, TanStack Query, or Radix UI.
- No heavy third-party charting libraries; the Pitch stays pure SVG.
- No removal or modification of the backend stats/rollup logic (for Team zero-event seasons, we visibly annotate them in the UI rather than altering rollup math).

### Anti-Goals (Anti-Vibecoding Guardrails)
- **NO** floating rounded-card-with-drop-shadow wrappers around tables, filters, scoreboards, or stat sections.
- **NO** redundant 4–5 box KPI card rows repeating values directly above the table.
- **NO** code-editor monospace (`font-mono`) on general stat table numbers. Use proportional sans-serif with `font-variant-numeric: tabular-nums` (`tabular-nums`). Reserve monospace strictly for raw coordinates, timestamps (`12:18`), and technical IDs.
- **NO** shouty `10px UPPERCASE TRACKING-WIDEST` kickers or heavy `2px` pure-black bars over every block. Use calm **sentence case** and quiet `1px` warm-stone rules (`--border`).
- **NO** fake `⌘K` search pills, decorative monogram avatar circles (`#10`, `KS`), tinted pills wrapped around every score/count, or inline progress bars crammed inside table cells.
- **NO** literary `Georgia` / serif display headings (conflicts with the bold condensed grotesk brand wordmark).

---

## 3. Approaches Considered & Decision

Three structurally distinct architectures were prototyped and evaluated:

1. **The Almanac — Refined with Grotesk Display *(Selected)***
   - Slim top masthead (no sidebar), cardless warm archival paper (`#F3EFE6`) and charcoal ink (`#141C1F`) canvas, crisp pure-white `#FFFFFF` reserved strictly for interactive controls/popovers (FT.com pattern), deep heritage turf pitch plate (`#1F4B38`), modern FBref density with editorial calm.
   - *Why picked:* Matches the existing Backpost logo tokens directly, gives wide stat tables maximum horizontal width, removes SaaS-template clutter, and avoids the "AI beige + Georgia serif + monospace" cliché.

2. **Matchcenter *(FotMob Web × Apple Sports)***
   - Centered top navigation, monochrome neutral surfaces with soft cards, opposing horizontal split-bar match stats, single bright green accent.
   - *Why not picked:* Sacrifices The Backpost's distinctive warm brand identity and deep multi-column table ergonomics.

3. **Tactical Desk *(StatsBomb IQ × Understat)***
   - `56px` icon rail + edge-to-edge dark hairline split panes with docked 90-minute timeline scrubber.
   - *Why not picked:* Strong for pitch-only sessions, but adds heavier workstation chrome for general browsing/almanac tables and feels less connected to The Backpost's editorial roots.

---

## 4. Design System Tokens & Typography

Define tokens in `frontend/src/index.css` as OKLCH custom properties perceptually matching the calibrated hex references below, and expose pitch tokens via `@theme inline` so components use semantic classes rather than hardcoded hex values.

### Color Tokens

| Token | Light ("Paper" — default) | Dark ("Ink Dark") | Usage |
| :--- | :--- | :--- | :--- |
| `--background` | `#F3EFE6` | `#161817` | Page ground (warm archival paper / ink dark) |
| `--foreground` | `#141C1F` | `#EDEAE2` | Primary text & ink rules |
| `--card` / `--popover` | `#FFFFFF` | `#1D201E` | Tactile controls ONLY (inputs, selects, popovers, dialogs, segmented controls) — never wrapping page sections |
| `--card-foreground` / `--popover-foreground` | `#141C1F` | `#EDEAE2` | High-contrast text inside controls/popovers (fixes dark Appearance menu contrast) |
| `--muted` | `#ECE7DC` | `#1A1D1B` | Summary rows (`Career` / `All time`), subtle hover fills |
| `--muted-foreground` | `#5D605D` | `#949188` | Secondary metadata, table column headers, breadcrumbs |
| `--border` | `#DCD6C9` | `#2B2E2B` | Quiet `1px` horizontal dividers & structural rules |
| `--input` | `#C4BDB0` | `#3A3E3A` | Tactile control borders (slightly stronger than `--border`) |
| `--primary` | `#1B5E42` | `#57B38B` | Heritage pitch green (scores, goals, active highlights, primary actions) |
| `--primary-foreground` | `#FAF8F4` | `#0D1411` | Text on `--primary` |
| `--pitch-bg` | `#1F4B38` | `#193B2C` | Primary mowed-turf band |
| `--pitch-band` | `#1C4432` | `#163527` | Alternating mowed-turf band |
| `--pitch-frame` | `#163628` | `#2A332E` | Subtle frame margin around 120×80 pitch |
| `--pitch-line` | `rgba(247,244,236,0.56)` | `rgba(237,234,226,0.48)` | Pitch chalk markings |
| `--team-home` | `#DC4C38` | `#E8624D` | Home team pitch markers (vermilion) |
| `--team-away` | `#EBB63B` | `#F0C04E` | Away team pitch markers (gold) |
| `--team-alt-1` / `--team-alt-2` | `#5CC8FF` / `#D4A5FF` | `#5CC8FF` / `#D4A5FF` | Fallback 3rd/4th colors |

### Typography
- **Display & UI Grotesk:** Self-hosted **Archivo** (weights `400`, `500`, `600`, `700`; no runtime external CDN dependency so offline/Docker E2E runs stay deterministic). Fallback stack: `'Helvetica Neue', -apple-system, BlinkMacSystemFont, 'SF Pro Text', sans-serif`.
- **Display tracking:** `-0.03em` on `h1` and major scorelines; `-0.015em` on `h2`.
- **Wordmark:** Match existing Backpost SVG logo mark + condensed bold display (`THE BACKPOST`).
- **Numeric data:** Proportional Archivo with `font-variant-numeric: tabular-nums` (`tabular-nums` utility) in tables, scorelines, and summary figures.
- **Monospace:** `ui-monospace, 'SF Mono', Menlo, monospace` reserved exclusively for raw pitch coordinates (`109.2, 37.4`), timestamps (`00:12:18`), and StatsBomb IDs.
- **Border radius:** `--radius: 0.25rem` (`4px`) for tactile inputs, selects, buttons, and segmented controls. Zero drop shadows on page content; subtle elevation reserved strictly for floating popovers, dropdown menus, sheets, and dialogs.

### 4.1 Theme-First & Reusable Component Architecture
To keep styling consistent and maintainable — rather than writing ad-hoc CSS classes on every page — the Almanac language is layered bottom-up:

1. **Single source of truth (`frontend/src/index.css`):**
   - All Paper / Ink Dark surfaces, ink tones, borders, pitch/team palette tokens, `--radius: 0.25rem`, and base typographic defaults (`h1`/`h2`/`h3` tracking & weight, table header sentence-case & `tabular-nums`, zero default card drop shadows) live in CSS custom properties, `@theme inline`, and `@layer base`.
   - **Rule:** Pages and feature components must consume semantic tokens (`bg-background`, `bg-card`, `border-border`, `border-input`, `text-primary`, etc.) — never hardcoded hex values or one-off color utilities.
2. **Themed `frontend/src/components/ui/*` primitives (CVA variants):**
   - **`Tabs` (`tabs.tsx`):** Add `variant?: "underline" | "segmented"` via `class-variance-authority` (`"underline"` for primary route/section tabs; `"segmented"` for crisp white-on-paper rate/sequence controls) so `Match`, `Player`, `Team`, `Visualize`, and `Settings` reuse one primitive instead of hand-coding tab classes.
   - **`Input`, `Select`, `Button`, `DropdownMenu`, `Badge`, `Table`:** Bake the white-on-paper tactile surface (`bg-card border-input`), `4px` radius, dark-mode popover contrast, and quiet hairline table styling directly into the base shadcn/ui components.
   - **`DataTable`:** Centralizes `w-full min-w-0 overflow-x-auto`, sentence-case headers, `tabular-nums`, summary-row highlighting, and responsive pagination across every table in the app.
3. **Reusable Almanac layout primitives (`frontend/src/components/Common/`):**
   - **`PageHeader`:** Quiet breadcrumb slot + `<h1>` + muted subtitle + optional right-aligned action/summary slot + bottom `1px` rule. Reused on Home, Competitions, Matches, Players, Match, Player, Team, Ingest, Settings, and Admin.
   - **`FilterBar`:** Consistent horizontal wrap toolbar for selects, `SearchInput`, checkboxes, clear button, and right-aligned item count. Reused on Competitions, Matches, Players, Match Events, and Match Visualize.
   - **`SectionBlock`:** Rule-separated cardless section wrapper (`border-t` / heading + optional right-aligned meta or control slot). Reused on `StatSections`, `Matchday Home`, `LineupTable`, and `Ingest`.
   - **`MetricStrip`:** Inline proportional `tabular-nums` label/value strip (zero floating cards) for Match scoreline metadata, Match Overview details, and Player/Team index dossier figures.
4. **Escape hatch:** Custom per-page styling is permitted only where layout geometry is genuinely bespoke (e.g., `PitchSvg` 120×80 canvas, `AuthLayout` split panel, asymmetric 7/5 Pitch + Event Log grid).

---

## 5. Layout Architecture & Per-Page Specification

Every route below composes the centralized theme tokens, `ui/` primitives, and `Common/` layout components from Section 4.1 rather than defining one-off styles.

### 5.1 App Shell (`_layout.tsx` + Top Masthead)
- **Remove** the `16rem` (`256px`) `SidebarProvider` / `AppSidebar` shell.
- **Add** a sticky `h-14` (`56px`) top masthead (`border-b border-border bg-background/95 backdrop-blur-sm`) with inner container `max-w-7xl mx-auto px-4 sm:px-6`.
  - **Left:** Backpost logo mark + wordmark (`<Link to="/">`) and inline primary links: `Competitions` (`/soccer`), `Matches` (`/soccer/matches`), `Players` (`/soccer/players`), plus superuser-only `Ingest` (`/soccer/ingest`) and `Admin` (`/admin`). Active link uses `text-foreground font-semibold`; inactive uses `text-muted-foreground hover:text-foreground`.
  - **Mobile (`< md`):** Collapse nav links into a slide-over `Sheet` drawer triggered by a compact menu icon button.
  - **Right:** Theme toggle (`Appearance` dropdown **preserving** `data-testid="theme-button"`, `data-testid="light-mode"`, `data-testid="dark-mode"`) and user menu dropdown (**preserving** `data-testid="user-menu"` with `Settings` and `Log out` as `role="menuitem"`).
- **Single `<main>` landmark:** Ensure the shell renders exactly one `<main className="flex-1 min-w-0">` wrapping `<div className="mx-auto w-full max-w-7xl px-4 sm:px-6 py-7 md:py-9"><Outlet /></div>`. *(Designer call: `max-w-7xl` / `1280px` yields `1232px` usable width at `1440px`, genuinely reclaiming `+112px` over the old `1120px` sidebar shell.)*
- **Footer:** Compact single-line footer with `border-t border-border`, subtle muted text and social icons, plus sufficient bottom padding so TanStack Devtools in dev mode do not overlap links.

### 5.2 Shared `DataTable` (`frontend/src/components/Common/DataTable.tsx`)
- Wrap `<Table>` in `<div className="w-full min-w-0 overflow-x-auto">` so wide tables scroll internally without ever overflowing the viewport or clipping headers/pagination.
- Calm sentence-case column headers (`text-xs font-medium text-muted-foreground`), `1px` `border-border` bottom dividers, zero outer rounded card box, subtle `bg-muted/70` + `font-semibold` for summary rows (`Career`, `All time`), `tabular-nums` on numeric cells.
- Clean inline pagination bar (`border-t border-border bg-transparent`) using `flex-wrap` so entry counts and page controls stay crisp at both `1440px` and `375px` without awkward line breaks.

### 5.3 Matchday Home (`frontend/src/routes/_layout/index.tsx`)
- Replaces the starter `"Hi, ... 👋 / Welcome back, nice to see you again!!!"` page.
- Powered solely by existing endpoints:
  - `SoccerService.readMatches({ skip: 0, limit: 8, hasEvents: true })`
  - `SoccerService.readCompetitions({ skip: 0, limit: 500 })`
  - `SoccerService.readPlayers({ skip: 0, limit: 1 })` (for total indexed player count via `data.count`)
- **Layout:**
  - Header: `<h1>Matchday overview</h1>` + quiet single-line summary (`{eventSeasonCount} event-ready seasons · {eventMatchCount} analyzed matches · {playerCount} players`, computed live from API responses).
  - Asymmetric 2-column cardless split (`lg:grid-cols-12 gap-8`):
    - **8 cols — Recent analyzed matches:** Rule-only table (Date, Fixture, Score, subtle `Events` link), clicking a row or link opens `/match/$matchId`.
    - **4 cols — Loaded competitions:** Event-ready competition-seasons sorted cleanly with `{event_match_count}/{match_count}` coverage fraction (tabular numerals, heritage green), clicking opens `/soccer/matches?competitionSeasonId=...`.
  - Graceful empty state when `eventMatchCount === 0` with direct link to `/soccer/ingest` (superusers) or `/soccer` (all users).
- **E2E update:** Update `frontend/tests/login.spec.ts` assertions checking `"Welcome back, nice to see you again!"` to check the `Matchday overview` heading.

### 5.4 Competitions, Matches & Players (`/soccer`, `/soccer/matches`, `/soccer/players`)
- Compact page header: `<h1>` + 1-line muted subtitle + inline white-on-paper filter controls (aligned cleanly without wrapping chaos).
- **No full-page skeleton flash on filter changes:** Replace suspending refetches on filter/toggle changes with `placeholderData: keepPreviousData` (keeping the filter bar mounted and subtly dimming the table body while `isFetching` is true).
- **Matches (`/soccer/matches`):** Keep exact `SearchInput` placeholder `"Search team…"`, `"Press Enter to search"` hint, `Search` button, and `"Events only"` checkbox label (`match.spec.ts`, `search-hint.spec.ts`).
- **Players (`/soccer/players`):** Keep exact `SearchInput` placeholder `"Search player…"` and all sortable columns (`name`, `nationality`, `statsbomb_id`, `match_count`) required by `table-sort.spec.ts`. Visually demote `StatsBomb ID` (muted secondary monospace column right-aligned).
- **EventDataBadge:** Restyle subtly to fit Paper/Ink (quiet green text or hairline bordered indicator — no noisy filled pills on every row).

### 5.5 Match Layout, Overview & Lineups (`match/$matchId.tsx`, `match/$matchId/index.tsx`, `LineupTable.tsx`)
- **Header:** Quiet breadcrumb (`{competition_name} {season_name} / Matchweek {match_week} · {match_date}, {stadium}`) above a bold grotesk scoreline: `<Link to="/team/...">Home</Link>  2 – 1  <Link to="/team/...">Away</Link>`. Team links show clear hover underline affordance.
- **Navigation:** Clean underline `<nav aria-label="Match sections">` preserving exact link labels `Overview`, `Events`, `Visualize` and `aria-current="page"`.
- **Overview (`match/$matchId/index.tsx`):** Compact rule-separated horizontal metadata strip preserving exact `"Referee"` and `"Stadium"` labels (`match.spec.ts`).
- **Lineups ordering fix (`LineupTable.tsx`):** Accept `homeTeamName` and `awayTeamName` props so the **Home team always renders on the left and Away team on the right** (instead of alphabetical sort). Grid stacks cleanly on narrow viewports (`grid-cols-1 lg:grid-cols-2 gap-8`) with `min-w-0` on each panel so `Nickname` and `Nationality` columns never clip.

### 5.6 Match Events (`match/$matchId/events.tsx`, `EventTable.tsx`)
- Maintain URL-synced filters (`type`, `team`, `period`, `sort`, `order`) and exact `"All periods"` / `"Period 2"` labels (`match.spec.ts`).
- Add accessible header tooltips for abbreviated columns (`P` → Period, `Poss` → Possession, `Dur` → Duration in seconds, `UP` / `OC` flags).
- Ensure row click navigates cleanly to `/match/$matchId/visualize?sequence=possession&possession=...` while player links stop propagation (`team.spec.ts`).

### 5.7 Match Pitch Visualizer (`match/$matchId/visualize.tsx`, `PitchSvg.tsx`, `PitchEventLayer.tsx`, `EventFilterPanel.tsx`)
- **Pitch SVG framing & stroke fix (`PitchSvg.tsx`):**
  - Expand `viewBox="-3.5 -2.5 127 85"` for a subtle outer frame margin (`--pitch-frame`) so exterior goal boxes (`x=-2` and `x=120`) and outer touchlines are never clipped.
  - Apply alternating mowed-grass bands (`--pitch-bg` / `--pitch-band`) and `--pitch-line` chalk markings.
  - Move `vectorEffect="non-scaling-stroke"` from `<g>` (where it does **not** inherit in SVG) onto individual stroke primitives so chalk markings render with consistent visual weight across breakpoints.
  - *Builder note:* The 4 corner arcs already use `A 1 1 0 0 0` (which curves inward correctly in SVG y-down coordinates) with `fill="none"` on `<g>`; do **not** flip sweep flags to `1` — inspect the rendered corners at `1440×900` once `viewBox` and `non-scaling-stroke` are updated to verify clean geometry.
- **Smart default filter (with explicit override semantics):**
  - *(Designer call)* Maintain a local `useDefaultShotFilter` state (initialized to `true`, reset when `matchId` changes) — **no new URL sentinel param** is added, preserving the existing `validateSearch` contract.
  - On initial unfiltered arrival (`types`, `team`, `player`, `sequence`, `possession`, `from`, `to` all undefined) when `useDefaultShotFilter` is `true` and the match contains any `"Shot"` events, display `["Shot"]` as the effective type filter **without mutating the URL**.
  - Explicitly selecting `"All types"`, unchecking `"Shot"`, clicking `"Clear filters"`, or changing sequence mode (`Index range` / `Possession chain`) sets `useDefaultShotFilter = false` so `"All types"` works cleanly instead of snapping back to `"Shot"`, and clicking `"Possession chain"` displays **all** event types in that possession (matching `match.spec.ts`'s reload behavior).
- **High-contrast team palette & attacking direction:** Home = `--team-home` (vermilion), Away = `--team-away` (gold). Legend displays explicit directional arrows (`{homeTeam} →`, `← {awayTeam}`) matching `PitchEventLayer`'s mirroring order. Pass `homeTeamName` / `awayTeamName` from the match record so Home always stays on the left-to-right color consistently.
- **Consolidated tactile filter bar:** Single horizontal wrap row of crisp white-on-paper controls: Event Types multi-select (**with dropdown chevron icon** matching adjacent `Select` triggers and an explicit `"All types"` reset option), Team select, Player select, and Radix `Tabs` (`No sequence`, `Index range`, `Possession chain` — preserving exact tab labels and `data-state="active"` for `match.spec.ts`).
- **Asymmetric Pitch + Synced Event Log (`lg:grid-cols-12 gap-8`):**
  - Note: `EventPublic` (`frontend/src/client/types.gen.ts`) exposes `minute`, `second`, `timestamp`, `type_name`, `team`, `player`, `pass_recipient`, `play_pattern_name`, `location_x`/`location_y`, `end_location_x`/`end_location_y`, `duration`, `under_pressure`, `off_camera`, and `out`. It does **not** currently expose shot `xG` or event `outcome`. Do not add backend schema changes for this pass; build strictly on existing `EventPublic` fields.
  - **7 cols — Framed Pitch Plate:** Full-width `PitchSvg` + quiet 1-line figure caption below displaying the currently selected event's details (`minute:second · player · type_name · team · play_pattern_name` + `pass_recipient` for passes and coordinates in subtle monospace).
  - **5 cols — Event Log:** Rule-only table directly on paper using existing `EventPublic` fields (`Time`, `Player`, `Type` with muted `play_pattern_name` or `→ pass_recipient` detail, and `Loc / Flags` showing compact monospace coordinates or `UP`/`OC`/`Out`) with `max-h-[460px] overflow-y-auto`. Clicking a row selects & highlights that marker on the pitch; clicking a pitch marker selects & highlights the row (and scrolls it into view). *(Future follow-up: expose shot `xG` and shot/pass `outcome` on `EventPublic` if desired later.)*

### 5.8 Player & Team Dossiers (`player/$playerId/*`, `team/$teamId/*`, `StatTables.tsx`)
- **Header (`PlayerLayout` / `TeamLayout`):** Quiet breadcrumb above `<h1>` (`Players / ...` or `Competitions / ...`). Remove underlined self-links on `<h1>` while preserving exact `<h1>` text (`player.name` / `team.name`) for `player.spec.ts` and `team.spec.ts`.
- **Inline headline figures (index routes only):** *(Designer call)* Render right-aligned proportional `tabular-nums` career summary figures (no KPI card boxes) inside the **index dossier pages** (`player/$playerId/index.tsx` and `team/$teamId/index.tsx`) rather than hoisting the season-stats query into the shared layout routes. That keeps match sub-pages (`/player/$id/match/$matchId`, `/team/$id/match/$matchId`) focused cleanly on single-match data without layout-level suspense coupling.
  - Players: Goals, xG, Assists, Pass % (or Saves / Clean sheets / Minutes in goal for keepers).
  - Teams: Record (`W–D–L`), GF–GA, xG (when event data exists).
- **Single unified tab + rate bar:** Eliminate the double-stacked pill tabs by placing the primary view `TabsList` (`Stats`, `Matches`, `Events by type`, styled as underline tabs) on the left and the `StatSections` mode `TabsList` (`Totals`, `Per 90`, `Per match`, styled as a crisp white-on-paper segmented control) on the right of **one horizontal bar**. Note: because `Stats` / `Matches` / `Events by type` and `Totals` / `Per 90` / `Per match` are two separate Radix `Tabs` trees, lift `mode` state up to the index wrapper (recommended) or render via a slot while keeping every `role="tab"` and `data-state="active"` attribute intact.
- **Stat section tables (`StatTables.tsx`):** Keep per-section `section h3` headings (`Goalkeeping`, `Overview`, `Attacking`, `Midfield`, `Defense`) and exact column names/order verified by `player.spec.ts` (`Passes completed`, `Minutes in goal`, `Clean sheets`, `Saves %`, `cells.nth(...)` assertions for 0-minute players) and `team.spec.ts` (`Passes completed %`). Render directly on the paper canvas with `1px` rules and `tabular-nums`.
- **Team zero-event season clarity (`TeamSeasonStats.tsx`):** For any season row where event-derived totals (e.g., Passes, Shots, Pressures) are all `0` despite `matches_played > 0`, append a quiet muted inline annotation (`No event data`) next to the season label and add a 1-line footnote beneath the table explaining that `All time` sums all loaded seasons including matches without event streams.

### 5.9 Auth, Ingest, Settings & Admin
- **Auth (`AuthLayout.tsx`, `login.tsx`, `signup.tsx`, `recover-password.tsx`, `reset-password.tsx`):** Warm `#F3EFE6` paper left brand panel framing the Backpost logo cleanly (replacing the stark `bg-zinc-900` dark rectangle in light mode) separated by a crisp `1px` vertical rule; crisp white-on-paper inputs on the right; keep all `data-testid` attributes and copy intact for `login.spec.ts`, `sign-up.spec.ts`, `reset-password.spec.ts`.
- **Ingest (`soccer/ingest.tsx`):** Replace heavy rounded cards with clean rule-separated sections on paper; normalize button widths so `Ingest All` uses `w-fit` matching `Ingest` and `Refresh catalog`; show a subtle inline status line summarizing currently loaded catalog coverage (competitions, event-ready seasons, total matches).
- **Settings & Admin (`settings.tsx`, `admin.tsx`):** Align tabs (underline style), form controls (white-on-paper), and Users table (`DataTable` wrapper) to Almanac tokens while preserving all `user-settings.spec.ts` and `admin.spec.ts` selectors.

---

## 6. E2E Compatibility Matrix

| Spec File | Status | Notes |
| :--- | :--- | :--- |
| `login.spec.ts` | **Update assertion** | Replace `"Welcome back, nice to see you again!"` checks with `Matchday overview` heading check. `data-testid="user-menu"` and `"Log out"` menuitem stay unchanged. |
| `match.spec.ts` | Preserved | Keeps `"Events only"`, `"Referee"`, `"Stadium"`, `Match sections` nav links + `aria-current="page"`, `"All periods"` / `"Period 2"`, `"Possession chain"` tab + `data-state="active"`. |
| `player.spec.ts` | Preserved | Keeps `h1` = player name, `"Stats"` / `"Matches"` / `"Events by type"` / `"Per 90"` tabs, `section h3` headings, exact column headers & cell indices (`Overview` Career cells). |
| `team.spec.ts` | Preserved | Keeps `h1` = team name, `"All time"` cell, section headings, `"Passes completed %"` header, `"All stats"` link. |
| `table-sort.spec.ts` | Preserved | Keeps `Players` sortable columns including `Name`. |
| `search-hint.spec.ts` | Preserved | Keeps `"Search team…"`, `"Search player…"`, `"Press Enter to search"`, `"Search"` button. |
| `user-settings.spec.ts` | Preserved | Keeps `data-testid="theme-button"`, `"dark-mode"`, `"light-mode"`, all settings tabs & test IDs. |
| `admin.spec.ts` | Preserved | Keeps `"Users"` heading, `"Manage user accounts and permissions"`, `"Add User"`, dialog/form selectors. |
| `session.spec.ts` / `sign-up.spec.ts` / `reset-password.spec.ts` | Preserved | Auth routes retain all form labels, button names, and `data-testid` hooks. |

### Verification Commands (per implementation phase)
1. `cd frontend && bun run lint`
2. `cd frontend && bun run build`
3. `bash ./scripts/e2e.sh`
4. Live browser verification at `1440×900` and `375×812` in both Paper (light) and Ink Dark modes confirming zero horizontal overflow, clean dark-mode popover contrast, proper Home/Away lineup ordering, unclipped pitch goal frames & crisp chalk lines, and readable marker contrast.

---

## 7. Left to the Builder
- Self-hosted font delivery method (`@fontsource/archivo` package vs checked-in `.woff2` files under `frontend/public/fonts/` or `frontend/src/assets/fonts/`).
- Exact OKLCH decimal rounding when converting the hex tokens in Section 4.
- Row display cap (e.g., first `300` rows with a `"Showing 300 of N events"` note) for the synced Pitch Event Log when a user intentionally chooses `"All types"`.
- Mobile navigation `Sheet` animation and spacing tweaks.
