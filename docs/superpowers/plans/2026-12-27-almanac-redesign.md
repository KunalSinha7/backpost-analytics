# The Almanac Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign **The Backpost** frontend into **The Almanac (Grotesk Display)** design system using centralized theme tokens, CVA-variant `ui/` primitives, reusable `Common/` layout components, a slim top masthead, and fixes for every live-audited UX bug — zero backend changes, zero broken Playwright E2E tests.

**Architecture:** Layer tokens in `frontend/src/index.css` (OKLCH Paper / Ink Dark + pitch/team variables + self-hosted Archivo), bake Almanac defaults into `components/ui/*` (including `Tabs` `underline | segmented`), expose 4 reusable layout primitives in `components/Common/` (`PageHeader`, `FilterBar`, `SectionBlock`, `MetricStrip`), replace the `16rem` sidebar with a `56px` sticky `TopMasthead`, and build feature pages by composing those primitives across parallel git worktrees merged `--no-ff` into `feat/almanac-redesign`.

**Tech Stack:** React 19, TypeScript, Vite, Tailwind CSS v4, Radix UI / shadcn/ui, CVA, `@fontsource/archivo`, TanStack Router / Query / Table v9, Biome, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-27-almanac-redesign-design.md`

## Global Constraints
- Minimize AI-generated comments; use clearly named variables and functions.
- No backend API schema changes, new endpoints, or database migrations.
- No hardcoded hex values in feature/page components — use semantic tokens (`bg-background`, `bg-card`, `border-border`, `border-input`, `text-primary`, `var(--pitch-*)`, `var(--team-*)`).
- No floating rounded-card-with-drop-shadow wrappers around tables/sections, no redundant KPI card rows, no code-editor monospace on general stat table numbers (use `tabular-nums`; reserve `font-mono` for raw coordinates, timestamps, and IDs), calm sentence case, `1px` rules.
- Preserve every existing auth guard (`_layout.tsx` `beforeLoad`, `admin.tsx` superuser guard) and all Playwright E2E contracts (only `login.spec.ts` updates its `/` welcome-text assertion).
- Work happens in isolated git worktrees under `.worktrees/` branched from `feat/almanac-redesign`. Do NOT commit directly to `master`.

## Review Focus
1. Dark-mode Appearance/Select/Dropdown contrast: `--popover` (`#1D201E`) and `--popover-foreground` (`#EDEAE2`) remain clearly readable against Ink Dark (`#161817`).
2. `Tabs` `variant="underline" | "segmented"` preserves Radix `role="tab"` and `data-state="active"` on both Match Visualize sequence tabs and Player/Team view + rate tabs.
3. Unfiltered Pitch Visualizer arrival defaults to `["Shot"]` without mutating URL; explicitly picking `"All types"`, unchecking `"Shot"`, `"Clear filters"`, or clicking `"Possession chain"` overrides cleanly without snapping back.
4. `LineupTable` places `homeTeamName` left and `awayTeamName` right even when the away team precedes the home team alphabetically (e.g., `Bayer Leverkusen` vs `Augsburg`).
5. Wide tables (`Competitions`, `Matches`, `Lineups`, `Events`, `Player`/`Team` stats, `PlayerMatch`) scroll internally inside `min-w-0 overflow-x-auto` without widening the `1440×900` or `375×812` viewport.

---

### Task 1 (#178): Almanac Foundations, Typography & Reusable Primitives
**Files:**
- Modify: `frontend/package.json`, `bun.lock`, `frontend/src/index.css`, `frontend/src/components/ui/table.tsx`, `frontend/src/components/ui/input.tsx`, `frontend/src/components/ui/select.tsx`, `frontend/src/components/ui/button.tsx`, `frontend/src/components/ui/badge.tsx`, `frontend/src/components/ui/dropdown-menu.tsx`, `frontend/src/components/ui/tabs.tsx`, `frontend/src/components/Common/DataTable.tsx`
- Create: `frontend/src/components/Common/PageHeader.tsx`, `frontend/src/components/Common/FilterBar.tsx`, `frontend/src/components/Common/SectionBlock.tsx`, `frontend/src/components/Common/MetricStrip.tsx`

**Interfaces Produced:**
- CSS tokens: `--background`, `--foreground`, `--card`, `--popover`, `--muted`, `--muted-foreground`, `--border`, `--input`, `--primary`, `--primary-foreground`, `--pitch-bg`, `--pitch-band`, `--pitch-frame`, `--pitch-line`, `--team-home`, `--team-away`, `--team-alt-1`, `--team-alt-2`, `--radius: 0.25rem`, `--font-sans` (Archivo).
- `Tabs`: `variant?: "underline" | "segmented"` via CVA + context (default `"underline"`).
- `PageHeader`: `{ breadcrumb?: ReactNode; title: ReactNode; subtitle?: ReactNode; right?: ReactNode; className?: string }`.
- `FilterBar`: `{ children: ReactNode; count?: ReactNode; className?: string }`.
- `SectionBlock`: `{ title: ReactNode; subtitle?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; headingLevel?: "h2" | "h3" }`.
- `MetricStrip`: `{ items: { label: string; value: ReactNode; accent?: boolean }[]; className?: string }`.
- `DataTable`: adds `getRowClassName?: (row: TData) => string`, bounded `min-w-0` container, `tabular-nums`, quiet pagination.

- [ ] Install `@fontsource/archivo` in `frontend/`.
- [ ] Configure tokens, font imports, `@theme inline`, and `@layer base` in `frontend/src/index.css`.
- [ ] Restyle `components/ui/*` primitives and add CVA variants on `tabs.tsx`.
- [ ] Update `DataTable.tsx` and create `PageHeader.tsx`, `FilterBar.tsx`, `SectionBlock.tsx`, `MetricStrip.tsx`.
- [ ] Verify `bun run lint && bun run build`, review diff, commit.

### Task 2 (#179): Top Masthead Shell & Auth Pages
**Files:**
- Create: `frontend/src/components/Common/TopMasthead.tsx`
- Modify: `frontend/src/routes/_layout.tsx`, `frontend/src/components/Common/Logo.tsx`, `frontend/src/components/Common/Appearance.tsx`, `frontend/src/components/Common/Footer.tsx`, `frontend/src/components/Common/AuthLayout.tsx`

**Interfaces Consumed:** `PageHeader`, tokens, `Button`, `DropdownMenu`, `Sheet`.
- [ ] Build `TopMasthead.tsx` (`h-14`, `max-w-7xl`, inline nav links + superuser-gated `Ingest`/`Admin`, mobile `Sheet`, `<Appearance />` with `data-testid="theme-button"`, user menu with `data-testid="user-menu"` and `Log out` menuitem).
- [ ] Replace `SidebarProvider`/`AppSidebar` in `_layout.tsx` with single `<main className="flex-1 min-w-0">` layout keeping `beforeLoad` auth guard untouched.
- [ ] Update `Logo.tsx`, `Appearance.tsx`, `Footer.tsx`, and `AuthLayout.tsx` (warm paper left panel replacing `bg-zinc-900` in light mode).
- [ ] Verify `bun run lint && bun run build`, review diff, commit.

### Task 3 (#180): Matchday Home & Catalog Tables (Parallel Wave 3)
**Files:**
- Modify: `frontend/src/routes/_layout/index.tsx`, `frontend/src/routes/_layout/soccer/index.tsx`, `frontend/src/routes/_layout/soccer/matches.tsx`, `frontend/src/routes/_layout/soccer/players.tsx`, `frontend/src/components/Competitions/CompetitionTable.tsx`, `frontend/src/components/Matches/MatchTable.tsx`, `frontend/src/components/Players/PlayerTable.tsx`, `frontend/src/components/Common/EventDataBadge.tsx`, `frontend/tests/login.spec.ts`

- [ ] Build Matchday Home at `/` using `PageHeader`, `SectionBlock` (8/4 split), live counts from existing APIs, graceful empty state.
- [ ] Update `login.spec.ts` home assertions from `"Welcome back, nice to see you again!"` to `"Matchday overview"`.
- [ ] Compose `PageHeader`, `FilterBar`, `DataTable` on Competitions/Matches/Players; use `keepPreviousData` to keep filter bars mounted during refetches; restyle `EventDataBadge`; demote `StatsBomb ID` while keeping all sortable columns & `SearchInput` hints.
- [ ] Verify `bun run lint && bun run build`, review diff, commit.

### Task 4 (#181): Match Overview, Home/Away Lineups & Events (Parallel Wave 3)
**Files:**
- Modify: `frontend/src/routes/_layout/match/$matchId.tsx`, `frontend/src/routes/_layout/match/$matchId/index.tsx`, `frontend/src/components/Lineups/LineupTable.tsx`, `frontend/src/components/Events/EventTable.tsx`

- [ ] Compose `PageHeader`, underline `Match sections` nav (`aria-current="page"`), `MetricStrip` metadata (preserving `"Referee"`, `"Stadium"`), and `SectionBlock` (`h2` `"Lineups"`).
- [ ] Fix `LineupTable` ordering to accept `homeTeamName` / `awayTeamName` (Home left, Away right) with `grid-cols-1 lg:grid-cols-2 min-w-0`.
- [ ] Compose `FilterBar` + `DataTable` in `EventTable` and add accessible `Tooltip`s on abbreviated headers (`P`, `Poss`, `Dur`, `Flags`).
- [ ] Verify `bun run lint && bun run build`, review diff, commit.

### Task 5 (#182): Player & Team Dossiers + Ingest, Settings & Admin (Parallel Wave 3)
**Files:**
- Modify: `frontend/src/routes/_layout/player/$playerId.tsx`, `player/$playerId/index.tsx`, `player/$playerId/match/$matchId.tsx`, `team/$teamId.tsx`, `team/$teamId/index.tsx`, `team/$teamId/match/$matchId.tsx`, `frontend/src/components/Stats/StatTables.tsx`, `frontend/src/components/Players/PlayerSeasonStats.tsx`, `frontend/src/components/Teams/TeamSeasonStats.tsx`, `frontend/src/routes/_layout/soccer/ingest.tsx`, `frontend/src/routes/_layout/settings.tsx`, `frontend/src/routes/_layout/admin.tsx`

- [ ] Remove `<h1>` self-links on Player & Team layouts (exact `<h1>` text preserved).
- [ ] On index routes only: render right-aligned `MetricStrip` career figures and one unified bar combining `Tabs` `variant="underline"` (`Stats`, `Matches`, `Events by type`) with `Tabs` `variant="segmented"` (`Totals`, `Per 90`, `Per match`).
- [ ] Render `StatSections` with `SectionBlock` (`headingLevel="h3"`) and `DataTable` preserving exact column order & headers; annotate zero-event Team seasons with `No event data` + footnote.
- [ ] Align `ingest.tsx` (`w-fit` buttons, rule-separated `SectionBlock`s, catalog summary), `settings.tsx`, and `admin.tsx` to Almanac primitives.
- [ ] Verify `bun run lint && bun run build`, review diff, commit.

### Task 6 (#183): Pitch Visualizer & Synced Event Log (Wave 4, depends on #181)
**Files:**
- Modify: `frontend/src/components/Pitch/PitchSvg.tsx`, `frontend/src/components/Pitch/PitchEventLayer.tsx`, `frontend/src/components/Events/EventFilterPanel.tsx`, `frontend/src/routes/_layout/match/$matchId/visualize.tsx`

- [ ] Expand `PitchSvg` `viewBox="-3.5 -2.5 127 85"`, add `--pitch-frame` and mowed-turf pattern, move `vectorEffect="non-scaling-stroke"` onto stroke primitives, keep inward corner arcs (`A 1 1 0 0 0`).
- [ ] Update `PitchEventLayer` with `selectedEventId`, `onSelectEvent`, token team colors, crisp selection ring.
- [ ] Update `EventFilterPanel` with `FilterBar`, `ChevronDown` on Event Types trigger + `"All types"` reset, `Tabs` `variant="segmented"` sequence modes, and `useDefaultShotFilter` override semantics (no URL mutation).
- [ ] Build 7/5 Pitch + scrollable rule-only Event Log (max 300 rows, existing `EventPublic` fields) with bidirectional marker/row sync, directional legend (`Home →` / `← Away`), and figure caption.
- [ ] Verify `bun run lint && bun run build`, review diff, commit.
