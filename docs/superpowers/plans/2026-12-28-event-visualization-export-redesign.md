# Event Visualization & Multi-Format Export Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the three fragmented pitch renderers and synchronous multi-GB GIF pipeline on `/match/$matchId/visualize` with a single Canvas 2D scene engine inside a hybrid DOM-chrome plate (`Option E anchored on Option C`), decoupled 60 fps playback, unified `/clip` fetching, and a streaming `OffscreenCanvas` worker exporting 2× PNG (Download + Copy to Clipboard), Optimized GIF, and WebCodecs MP4.

**Architecture:** One pure-TypeScript Canvas 2D engine (`pitchSceneRenderer.ts`) with a cached static pitch backdrop bitmap and uniform spatial hit-test grid drives both live viewing (`Static` and `Animate`) and exports. Live viewing wraps the canvas in a thin HTML/DOM chrome plate (`PitchPlate.tsx`) for crisp top team rails, mixed-weight bottom captions, tooltips, and accessibility while an imperative `requestAnimationFrame` ref loop renders at 60 fps with zero per-frame React re-renders. Exports run off the main thread in a streaming `OffscreenCanvas` worker (`mediaExport.worker.ts`) using `pitchExportChrome.ts` for baked rails/captions/Social Card headers, `gifenc` with a global Almanac palette + transparent delta frames + delay coalescing, and WebCodecs `VideoEncoder` + `mp4-muxer` for H.264 MP4 (with graceful fallback).

**Tech Stack:** React 19, TypeScript, Tailwind CSS v4 (Almanac OKLCH tokens), HTML5 Canvas 2D, `OffscreenCanvas`, Web Workers, `gifenc`, WebCodecs `VideoEncoder` + `mp4-muxer`, Bun unit tests (`bun test tests/unit`), Biome, Playwright E2E.

**Spec:** `docs/superpowers/specs/2026-12-28-event-visualization-export-redesign-design.md`

---

## Global Constraints

- **Phase 1 is `frontend/` only:** zero backend code, route, or DB migration changes; reuse existing `GET /api/v1/soccer/matches/{match_id}/clip` (`mode: "event" | "clip" | "possession"`). Keep `backend/tests/test_architecture.py` and `backend/tests/test_api_snapshots.py` untouched and passing.
- **No editable SVG export** and **no public share links / `og:image` server rendering** in Phase 1 (Phase 2 extension boundary stays clean).
- **Preserve existing domain logic & visual grammar:** keep `frontend/src/lib/pitchAnimation.ts` and `frontend/src/lib/pitchPlayers360.ts` behavior intact (180° away mirroring, contiguity cuts, Hungarian 360 matching, bidirectional jersey propagation, `Solid vs Ringed` encoding).
- **Single token source:** derive live Canvas colors from Almanac CSS variables in `frontend/src/index.css` via `pitchPalette.ts`; no duplicate hardcoded hex palettes in renderers.
- **Toolchain constraints:** `frontend/tsconfig.json` has `"lib": ["ES2020", "DOM", "DOM.Iterable"]` (no `WebWorker` lib) — type worker `globalThis` explicitly via an interface cast. `gifenc@1.0.3` uses `frontend/src/types/gifenc.d.ts` and its `writeFrame` does NOT accept `left`/`top` sub-rect offsets — use global color table (frame 0 only) + full-frame transparent delta (`transparent: true, transparentIndex: 0, dispose: 1`) + duplicate-frame coalescing.
- **MP4 muxing constraints:** install `mp4-muxer`; always configure `fastStart: "in-memory"`, enforce even `width`/`height`, and pass both `(chunk, meta)` to `muxer.addVideoChunk(chunk, meta)` so `avcC` decoder config is written.
- **Export guardrails (frame-budget based):** GIF warns `> 250` frames, blocks `> 500` frames; MP4 warns `> 900` frames, blocks `> 1800` frames.
- **Code style:** minimize comments; prefer clearly named functions and variables.
- **Verification commands:** `cd frontend && bun test tests/unit`, `cd frontend && bun run lint`, `cd frontend && bun run build`, and Playwright E2E (`match.spec.ts` unchanged + updated `visualize-gif.spec.ts`).

## Review Focus

1. **Missing DOM / CSS custom properties in worker or headless tests:** `resolveDocumentPitchPalette` and `resolveExportPalette` must fall back cleanly to calibrated Almanac palettes when `getComputedStyle` is unavailable or returns empty strings, and read live CSS vars when present. *(Pinned in Task 1)*
2. **Out-of-bounds / mirrored / null-location coordinates on dense matches (4,000+ events):** `PitchSpatialIndex` must clamp coordinates outside `[0, 120] × [0, 80]` (e.g., throw-ins at `y = -0.5` or goals at `x = 121`) without indexing errors, mirror away-team points accurately, and skip `null` locations. *(Pinned in Task 2)*
3. **Long player/recipient names and empty static captions in exported chrome:** `drawExportBottomCaption` must truncate long combined strings with `…` before colliding with right-aligned coordinates, and render a clean fallback summary when `event` is `null`. *(Pinned in Task 3)*
4. **GIF 15 fps centisecond rounding drift & zero-change hold frames:** `computeCentisecondDelays(15, 15)` must sum to exactly `1000 ms`, and identical consecutive frames must coalesce their delay into one emitted frame rather than inflating GIF size. *(Pinned in Task 4)*
5. **Unsupported WebCodecs / Clipboard APIs, odd export dimensions, and mid-export cancellation:** `detectMp4EncodeSupport` must return `{ supported: false }` without throwing when `VideoEncoder` is absent or H.264 is unsupported; odd video dimensions snap to even; cancelling mid-export terminates the worker and rejects with `AbortError` without leaking object URLs. *(Pinned in Task 5)*

---

## Tasks

### Task 1: Single Palette Token Source (`pitchPalette.ts`)

**Files:**
- Create: `frontend/src/lib/pitchPalette.ts`
- Test: `frontend/tests/unit/pitchPalette.test.ts`

**Interfaces:**
- Consumes: CSS custom properties defined in `frontend/src/index.css`
- Produces:
  - `export type ExportThemeMode = "match" | "paper" | "dark"`
  - `export interface ResolvedPitchPalette { bg: string; ink: string; mutedFg: string; border: string; primary: string; pitchBg: string; pitchBand: string; pitchFrame: string; pitchLine: string; railText: string; offCam: string; frustum: string; home: string; away: string; awayCenter: string; awayInk: string; alt1: string; alt2: string }`
  - `export const PAPER_PALETTE: ResolvedPitchPalette`
  - `export const DARK_PALETTE: ResolvedPitchPalette`
  - `export function resolveDocumentPitchPalette(element?: Element | null): ResolvedPitchPalette`
  - `export function resolveExportPalette(mode: ExportThemeMode, isDocumentDark: boolean, element?: Element | null): ResolvedPitchPalette`
  - `export function buildExportFilename(homeTeam: string, awayTeam: string, sequenceLabel: string, ext: "png" | "gif" | "mp4"): string`

- [ ] **Step 1: Write failing unit tests in `frontend/tests/unit/pitchPalette.test.ts`**

Assert:
- `resolveExportPalette("paper", true)` returns `PAPER_PALETTE` (`bg: "#F3EFE6"`, `pitchBg: "#1F4B38"`, `home: "#DC4C38"`, `away: "#EBB63B"`, `awayCenter: "#FAF8F4"`).
- `resolveExportPalette("dark", false)` returns `DARK_PALETTE` (`bg: "#161817"`, `pitchBg: "#193B2C"`, `home: "#E8624D"`, `away: "#F0C04E"`, `awayCenter: "#193B2C"`).
- `resolveDocumentPitchPalette(mockEl)` reads CSS custom properties from `getComputedStyle` when available and falls back to `PAPER_PALETTE` / `DARK_PALETTE` when `getComputedStyle` is undefined or returns empty strings.
- `buildExportFilename("Bayer Leverkusen", "Augsburg", "Possession #24", "mp4")` returns `"bayer-leverkusen-vs-augsburg-possession-24.mp4"`.
- `buildExportFilename("Atlético Madrid", "FC Köln", "Index 410–421", "png")` returns `"atletico-madrid-vs-fc-koln-index-410-421.png"`.
- `buildExportFilename("Atlético Madrid", "FC Köln", "Clip", "gif")` ends with `".gif"`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && bun test tests/unit/pitchPalette.test.ts`
Expected: FAIL (cannot resolve `../../src/lib/pitchPalette`).

- [ ] **Step 3: Implement `frontend/src/lib/pitchPalette.ts`**

Read `--background`, `--foreground`, `--muted-foreground`, `--border`, `--primary`, `--pitch-bg`, `--pitch-band`, `--pitch-frame`, `--pitch-line`, `--pitch-off-cam`, `--pitch-frustum`, `--pitch-away-center`, `--pitch-away-ink`, `--team-home`, `--team-away`, `--team-alt-1`, and `--team-alt-2` when `mode === "match"` and `getComputedStyle` is available; fall back cleanly to calibrated `PAPER_PALETTE` / `DARK_PALETTE`. Export `buildExportFilename` normalizing diacritics via NFD and lowercasing into a slug with `.${ext}`.

- [ ] **Step 4: Run test and lint**

Run: `cd frontend && bun test tests/unit/pitchPalette.test.ts && bun run lint`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/pitchPalette.ts frontend/tests/unit/pitchPalette.test.ts
git commit -m "feat: add unified pitch palette token resolver"
```

---

### Task 2: Unified Canvas 2D Pitch Scene Renderer & Spatial Index (`pitchSceneRenderer.ts`)

**Files:**
- Create: `frontend/src/lib/pitchSceneRenderer.ts`
- Test: `frontend/tests/unit/pitchSceneRenderer.test.ts`

**Interfaces:**
- Consumes: `EventPublic` from `@/client`; `BallTimeline`, `TimelineSample`, `TrailStyle`, `PITCH_LENGTH`, `PITCH_WIDTH`, `resolvePitchPoint`, `getCutWindowStart`, `isGoalEvent`, `shotMarkerRadius`, `formatShortPlayerName`, `resolveActorTagAnchor` from `@/lib/pitchAnimation`; `Player360Options`, `PlayerTimelineModel`, `samplePlayersAt` from `@/lib/pitchPlayers360`; `ResolvedPitchPalette` from `@/lib/pitchPalette`.
- Produces:
  - `export const PITCH_STAGE_PAD_X = 3.5`
  - `export const PITCH_STAGE_PAD_Y = 2.5`
  - `export const PITCH_STAGE_WIDTH = 127`
  - `export const PITCH_STAGE_HEIGHT = 85`
  - `export type Canvas2DContext = CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D`
  - `export interface PitchViewport { scale: number; originX: number; originY: number; width: number; height: number; px: (x: number) => number; py: (y: number) => number }`
  - `export function computePitchViewport(width: number, height: number, offsetX?: number, offsetY?: number): PitchViewport`
  - `export interface PitchSpatialIndex`
  - `export function createPitchSpatialIndex(events: EventPublic[], mirroredTeam: string | null): PitchSpatialIndex`
  - `export function queryNearestEvent(index: PitchSpatialIndex, pitchX: number, pitchY: number, maxDistYds?: number): EventPublic | null`
  - `export interface PitchBackdropCache`
  - `export function createPitchBackdropCache(): PitchBackdropCache`
  - `export function drawPitchBackdrop(ctx: Canvas2DContext, viewport: PitchViewport, palette: ResolvedPitchPalette, cache?: PitchBackdropCache): void`
  - `export interface StaticSceneOptions { palette: ResolvedPitchPalette; homeTeam: string; awayTeam: string; teamColors?: Record<string, string>; mirroredTeam: string | null; selectedEventId?: string | null; hoveredEventId?: string | null; backdropCache?: PitchBackdropCache }`
  - `export function drawStaticScene(ctx: Canvas2DContext, viewport: PitchViewport, events: EventPublic[], options: StaticSceneOptions): void`
  - `export interface AnimatedSceneOptions { palette: ResolvedPitchPalette; homeTeam: string; trailStyle: TrailStyle; displayNameByPlayerId?: Record<string, string>; displayNameByPlayerName?: Record<string, string>; playerModel?: PlayerTimelineModel | null; playerOptions?: Player360Options; backdropCache?: PitchBackdropCache }`
  - `export function drawAnimatedScene(ctx: Canvas2DContext, viewport: PitchViewport, timeline: BallTimeline, sample: TimelineSample, options: AnimatedSceneOptions): void`

- [ ] **Step 1: Write failing unit tests in `frontend/tests/unit/pitchSceneRenderer.test.ts`**

Assert:
- `computePitchViewport(1270, 850)` produces `scale === 10`, maps `(0, 0)` to `(35, 25)`, and `(120, 80)` to `(1235, 825)`.
- `createPitchSpatialIndex` + `queryNearestEvent`:
  - Hits home event within `3.2` yards and ignores `location_x: null` / `location_y: null` events.
  - Hits mirrored away event at resolved `[120 - x, 80 - y]` coordinates.
  - Returns `null` when query point is outside `maxDistYds`.
  - Clamps out-of-bounds coordinates `(-1, 81)` and `(121, 40)` without throwing.
  - Matches a linear brute-force nearest-event search across 2,000 synthetic events and 50 random query points.
- `drawPitchBackdrop` reuses the cached offscreen bitmap on repeated calls with identical dimensions/palette (`drawImage` called instead of redrawing turf rects) and rebuilds when dimensions or palette change.
- `drawStaticScene` and `drawAnimatedScene` execute without error against a mock `Canvas2DContext` covering shots, goals, carries, selection/hover rings, 360 camera cones, motion tails, `GK` badges, trails, shot pulses, ball, and actor tags.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && bun test tests/unit/pitchSceneRenderer.test.ts`
Expected: FAIL (cannot resolve `../../src/lib/pitchSceneRenderer`).

- [ ] **Step 3: Implement `frontend/src/lib/pitchSceneRenderer.ts`**

- `PitchSpatialIndex`: `12 × 8` uniform grid (`10 × 10` yard cells) with cell indices clamped to `[0..11] × [0..7]`; store resolved `[x, y]` and original array order so ties favor later (top-drawn) events.
- `drawPitchBackdrop`: when `cache` is passed, render pitch frame, 12 mowed turf bands, touchlines, halfway line, center circle/spot, penalty boxes, six-yard boxes, penalty spots/arcs, goal boxes, and corner arcs onto an `OffscreenCanvas` (or `document.createElement("canvas")`) keyed by `(width, height, scale, originX, originY, palette.pitchBg, palette.pitchBand, palette.pitchFrame, palette.pitchLine)`; fall back to direct drawing when neither API is available (e.g., Bun mock test context).
- `drawStaticScene`: call `drawPitchBackdrop`, then draw arrows/dashed carries/arrowheads, circles/xG-scaled shot diamonds, gold goal rings, and selected/hovered white highlight rings (rendering non-highlighted base, then goals, then selected/hovered on top).
- `drawAnimatedScene`: call `drawPitchBackdrop`, then render 360 `visible_area` camera cone mask + dashed frustum, directional motion tails, `Solid vs Ringed` 360 / shot-freeze player dots (halos, dashed pass-recipient ring, `GK` rounded-square badges, possession opacity dimming), ball trail (`fading` / `full` / `active`), shot impact pulse, ball + shadow, and actor short-name tag.

- [ ] **Step 4: Run test and lint**

Run: `cd frontend && bun test tests/unit/pitchSceneRenderer.test.ts && bun run lint`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/pitchSceneRenderer.ts frontend/tests/unit/pitchSceneRenderer.test.ts
git commit -m "feat: add unified Canvas 2D pitch scene renderer and spatial index"
```

---

### Task 3: Export-Only Chrome Helper (`pitchExportChrome.ts`)

**Files:**
- Create: `frontend/src/lib/pitchExportChrome.ts`
- Test: `frontend/tests/unit/pitchExportChrome.test.ts`

**Interfaces:**
- Consumes: `EventPublic` from `@/client`; `formatEventClock`, `formatEventOutcome` from `@/lib/pitchAnimation`; `ResolvedPitchPalette` from `@/lib/pitchPalette`; `Canvas2DContext`, `PitchViewport`, `computePitchViewport` from `@/lib/pitchSceneRenderer`.
- Produces:
  - `export type ExportFramingPreset = "plate" | "social"`
  - `export interface ExportChromeLayout { width: number; height: number; headerHeight: number; railHeight: number; captionHeight: number; pitchRect: { x: number; y: number; width: number; height: number }; pitchViewport: PitchViewport }`
  - `export interface ExportChromeOptions { preset: ExportFramingPreset; palette: ResolvedPitchPalette; title: string; sequenceLabel: string; homeTeam: string; awayTeam: string; showRails: boolean; showCaptionBar: boolean; jerseyByPlayerId?: Record<string, number>; jerseyByPlayerName?: Record<string, number>; displayNameByPlayerId?: Record<string, string>; displayNameByPlayerName?: Record<string, string> }`
  - `export function computeExportLayout(width: number, height: number, options: Pick<ExportChromeOptions, "preset" | "showRails" | "showCaptionBar">): ExportChromeLayout`
  - `export function drawExportBackdropChrome(ctx: Canvas2DContext, layout: ExportChromeLayout, options: ExportChromeOptions): void`
  - `export function drawExportBottomCaption(ctx: Canvas2DContext, layout: ExportChromeLayout, event: EventPublic | null, options: ExportChromeOptions, fallbackText?: string): void`
  - `export function fitCanvasText(ctx: Canvas2DContext, text: string, maxWidth: number): string`

- [ ] **Step 1: Write failing unit tests in `frontend/tests/unit/pitchExportChrome.test.ts`**

Assert:
- `computeExportLayout(800, 580, { preset: "plate", showRails: true, showCaptionBar: true })` yields `headerHeight === 0`, `railHeight > 0`, `captionHeight > 0`, and positive `pitchViewport.scale`.
- `computeExportLayout(800, 630, { preset: "social", showRails: true, showCaptionBar: true })` yields `headerHeight > 0`.
- `fitCanvasText(ctx, "A".repeat(90), 120)` truncates with trailing `"…"` and fits within `120` px using a deterministic `measureText` mock.
- `drawExportBottomCaption` draws distinct font spans (monospace clock, bold `#jersey Player`, regular action/outcome/recipient, right-aligned coords) without colliding with coords on long names, and renders `fallbackText` when `event === null`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && bun test tests/unit/pitchExportChrome.test.ts`
Expected: FAIL (cannot resolve `../../src/lib/pitchExportChrome`).

- [ ] **Step 3: Implement `frontend/src/lib/pitchExportChrome.ts`**

- `computeExportLayout`: zero outer margin and `headerHeight = 0` for `"plate"`; Almanac outer padding + top match header band (`~8.5%` height) for `"social"`.
- `drawExportBackdropChrome`: fills canvas background (`palette.bg`), draws `"social"` title/scoreline header and right-aligned monospace `sequenceLabel`, fills `pitchFrame` behind rails + pitch + caption bands, and draws top team rails (home vermilion dot + `{HOME} →`; `← {AWAY}` + gold-ringed dot).
- `drawExportBottomCaption`: clears only the caption band with `palette.pitchFrame` (so static backdrop remains untouched), draws the hairline divider, team dot, right-aligned monospace coords, and left-to-right measured spans (`clock` → ` · ` → bold `actor` → truncated `action + outcome + recipient`). When `event === null`, renders `fallbackText ?? "No plottable events in selection"`.

- [ ] **Step 4: Run test and lint**

Run: `cd frontend && bun test tests/unit/pitchExportChrome.test.ts && bun run lint`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/pitchExportChrome.ts frontend/tests/unit/pitchExportChrome.test.ts
git commit -m "feat: add export chrome helper for Pitch Plate and Social Card framing"
```

---

### Task 4: Streaming GIF Delta Encoder & Frame-Budget Guardrails (`gifDeltaEncoder.ts`)

**Files:**
- Create: `frontend/src/lib/gifDeltaEncoder.ts`
- Test: `frontend/tests/unit/gifDeltaEncoder.test.ts`

**Interfaces:**
- Consumes: `applyPalette`, `GIFEncoder`, `PaletteColor`, `quantize` from `gifenc`.
- Produces:
  - `export type ExportFormat = "mp4" | "gif" | "png"`
  - `export type ExportGuardrailStatus = "ok" | "warn" | "blocked"`
  - `export const GIF_WARN_FRAMES = 250`
  - `export const GIF_MAX_FRAMES = 500`
  - `export const MP4_WARN_FRAMES = 900`
  - `export const MP4_MAX_FRAMES = 1800`
  - `export function estimateExportFrameCount(totalDurationMs: number, speed: number, fps: number): number`
  - `export function getExportGuardrailStatus(format: ExportFormat, estimatedFrames: number): ExportGuardrailStatus`
  - `export function computeCentisecondDelays(frameCount: number, fps: number): number[]`
  - `export function buildGlobalPalette(sampleFrames: Uint8ClampedArray[], maxColors?: number): PaletteColor[]`
  - `export interface StreamingGifSession { pushFrame(rgba: Uint8ClampedArray, delayMs: number): void; finish(): Uint8Array; readonly emittedFrameCount: number }`
  - `export function createStreamingGifSession(width: number, height: number, globalPalette: PaletteColor[]): StreamingGifSession`

- [ ] **Step 1: Write failing unit tests in `frontend/tests/unit/gifDeltaEncoder.test.ts`**

Assert:
- `getExportGuardrailStatus`:
  - `"gif"`: `0 -> "ok"`, `250 -> "ok"`, `251 -> "warn"`, `500 -> "warn"`, `501 -> "blocked"`.
  - `"mp4"`: `900 -> "ok"`, `901 -> "warn"`, `1800 -> "warn"`, `1801 -> "blocked"`.
  - `"png"`: `5000 -> "ok"`.
- `estimateExportFrameCount(0, 1, 15) === 0`, `estimateExportFrameCount(4000, 1, 15) === 60`, `estimateExportFrameCount(4000, 2, 15) === 30`, `estimateExportFrameCount(4000, 1, 30) === 120`.
- `computeCentisecondDelays(15, 15)` returns 15 entries, each divisible by `10`, summing to exactly `1000`.
- `buildGlobalPalette` returns `<= 128` entries (default `maxColors = 128`) with index `0` reserved for `[0, 0, 0]`.
- `createStreamingGifSession` writes valid `GIF89a` bytes ending in `0x3B`, coalesces 4 identical consecutive frames into `emittedFrameCount === 1`, and produces smaller output bytes than per-frame 256-color full quantization on a 6-frame `64×64` mostly static animation with a small moving square.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && bun test tests/unit/gifDeltaEncoder.test.ts`
Expected: FAIL (cannot resolve `../../src/lib/gifDeltaEncoder`).

- [ ] **Step 3: Implement `frontend/src/lib/gifDeltaEncoder.ts`**

- `buildGlobalPalette`: stride-sample incoming RGBA frames down to at most `128_000` pixels total, call `quantize(merged, Math.max(2, maxColors - 1))`, and prepend `[0, 0, 0]` as index `0` (`transparentIndex`).
- `createStreamingGifSession`: keep `opaquePalette = globalPalette.slice(1)` and map each pushed RGBA frame via `applyPalette(rgba, opaquePalette)`, shifting each index by `+1` so index `0` is strictly reserved for transparency. Track `prevFullIndices: Uint8Array | null` and one pending frame `{ data: Uint8Array; delayMs: number; isFirst: boolean }`.
  - On frame 0: stage full `data` with `isFirst: true`.
  - On frame `i > 0`: diff `indices` vs `prevFullIndices`. If zero pixels differ, add `delayMs` to `pending.delayMs` and return (coalesced). Otherwise flush `pending` (`palette: globalPalette, repeat: 0, dispose: 1` for frame 0; omit `palette`, pass `transparent: true, transparentIndex: 0, dispose: 1` for subsequent frames), build delta array setting unchanged pixels to `0`, update `prevFullIndices = indices`, and stage `{ data: delta, delayMs, isFirst: false }`.
  - `finish()`: flush final pending frame, call `encoder.finish()`, return `encoder.bytes()`.
- Note: `gifenc@1.0.3` does not accept `left`/`top` offsets on `writeFrame`; full-frame transparent delta (`transparent: true, transparentIndex: 0, dispose: 1`) encodes runs of `0` compactly under LZW while keeping `gifenc`'s API exact.

- [ ] **Step 4: Run test and lint**

Run: `cd frontend && bun test tests/unit/gifDeltaEncoder.test.ts && bun run lint`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/gifDeltaEncoder.ts frontend/tests/unit/gifDeltaEncoder.test.ts
git commit -m "feat: add streaming global-palette GIF delta encoder and frame guardrails"
```

---

### Task 5: Streaming `OffscreenCanvas` Export Worker & Multi-Format Orchestrator (`mediaExport.worker.ts` + `mediaExport.ts`)

**Files:**
- Modify: `frontend/package.json` & `bun.lock` (add `mp4-muxer`)
- Create: `frontend/src/workers/mediaExport.worker.ts`
- Create: `frontend/src/lib/mediaExport.ts`
- Test: `frontend/tests/unit/mediaExport.test.ts`

**Interfaces:**
- Consumes: `BallTimeline`, `EventPublic`, `TrailStyle`, `sampleTimelineAt` from `@/lib/pitchAnimation`; `Player360Options`, `PlayerTimelineModel`, `buildPlayerTimelineModel` from `@/lib/pitchPlayers360`; `ExportThemeMode`, `ResolvedPitchPalette`, `buildExportFilename` from `@/lib/pitchPalette`; `createPitchBackdropCache`, `drawStaticScene`, `drawAnimatedScene` from `@/lib/pitchSceneRenderer`; `ExportFramingPreset`, `computeExportLayout`, `drawExportBackdropChrome`, `drawExportBottomCaption` from `@/lib/pitchExportChrome`; `ExportFormat`, `estimateExportFrameCount`, `computeCentisecondDelays`, `buildGlobalPalette`, `createStreamingGifSession` from `@/lib/gifDeltaEncoder`; `Muxer`, `ArrayBufferTarget` from `mp4-muxer`.
- Produces:
  - `export interface Mp4Capability { supported: boolean; codec: string | null; reason?: string }`
  - `export function snapEven(value: number): number`
  - `export function detectMp4EncodeSupport(width?: number, height?: number, fps?: number): Promise<Mp4Capability>`
  - `export interface MediaExportResult { blob: Blob; url: string; filename: string; format: ExportFormat; frameCount: number; byteLength: number }`
  - `export interface MediaExportHandle { promise: Promise<MediaExportResult>; cancel: () => void }`
  - `export interface StaticPngExportOptions { width: number; height: number; framing: ExportFramingPreset; palette: ResolvedPitchPalette; title: string; sequenceLabel: string; homeTeam: string; awayTeam: string; mirroredTeam: string | null; showRails: boolean; showCaptionBar: boolean; events?: EventPublic[]; selectedEventId?: string | null; timeline?: BallTimeline; sampleTimeMs?: number; trailStyle?: TrailStyle; playerModel?: PlayerTimelineModel | null; playerOptions?: Player360Options; jerseyByPlayerId?: Record<string, number>; jerseyByPlayerName?: Record<string, number>; displayNameByPlayerId?: Record<string, string>; displayNameByPlayerName?: Record<string, string>; captionFallbackText?: string }`
  - `export function exportStaticPng(options: StaticPngExportOptions): Promise<MediaExportResult>`
  - `export function canCopyImageToClipboard(): boolean`
  - `export function copyPngBlobToClipboard(blob: Blob): Promise<boolean>`
  - `export interface AnimatedExportSettings { format: "mp4" | "gif"; speed: 0.5 | 1 | 1.5 | 2; width: number; height: number; fps: 15 | 20 | 30; trailStyle: TrailStyle; theme: ExportThemeMode; framing: ExportFramingPreset; showRails: boolean; showCaptionBar: boolean }`
  - `export interface AnimatedExportContext { title: string; sequenceLabel: string; homeTeam: string; awayTeam: string; palette: ResolvedPitchPalette; jerseyByPlayerId?: Record<string, number>; jerseyByPlayerName?: Record<string, number>; displayNameByPlayerId?: Record<string, string>; displayNameByPlayerName?: Record<string, string>; playerOptions?: Player360Options }`
  - `export function startAnimatedExport(timeline: BallTimeline, settings: AnimatedExportSettings, context: AnimatedExportContext, onProgress: (done: number, total: number) => void): MediaExportHandle`

- [ ] **Step 1: Install `mp4-muxer`**

Run: `cd frontend && bun add mp4-muxer`
Expected: `mp4-muxer` added to `frontend/package.json` and `bun.lock`.

- [ ] **Step 2: Write failing unit tests in `frontend/tests/unit/mediaExport.test.ts`**

Assert:
- `snapEven(801) === 800`, `snapEven(580) === 580`, `snapEven(1) === 2`.
- `detectMp4EncodeSupport()` returns `{ supported: false, codec: null }` when `globalThis.VideoEncoder` is undefined, returns `{ supported: false }` without throwing when `isConfigSupported` rejects or returns `{ supported: false }`, and returns `{ supported: true, codec: "avc1.42001f" }` when mocked as supported.
- `canCopyImageToClipboard()` returns `false` when `navigator.clipboard` or `ClipboardItem` is missing.
- `startAnimatedExport` posts a single `render-offscreen` message (never bulk `frameBuffers: ArrayBuffer[]`), terminates the worker on `cancel()`, and rejects with `DOMException` named `"AbortError"`.

- [ ] **Step 3: Run test to verify it fails**

Run: `cd frontend && bun test tests/unit/mediaExport.test.ts`
Expected: FAIL (cannot resolve `../../src/lib/mediaExport`).

- [ ] **Step 4: Implement `frontend/src/workers/mediaExport.worker.ts` and `frontend/src/lib/mediaExport.ts`**

- Type the worker `globalThis` via a local `WorkerScope` interface (no `WebWorker` lib in `tsconfig.json`).
- Rebuild `PlayerTimelineModel` inside the worker via `buildPlayerTimelineModel(timeline, context.homeTeam, context.jerseyByPlayerId, context.jerseyByPlayerName)` so structured clone sends only plain JSON-compatible objects (no `Map`/`Set` serialization quirks).
- Primary worker path (`type: "render-offscreen"`):
  - Allocates one reused `OffscreenCanvas(width, height)` plus one `PitchBackdropCache`.
  - Draws static chrome once onto a cached `OffscreenCanvas` via `drawExportBackdropChrome` and blits with `ctx.drawImage()` before each frame's `drawAnimatedScene` + `drawExportBottomCaption`.
  - `"gif"` mode: samples 3 keyframes (`t = 0`, `0.5`, `1.0`) to build the global palette via `buildGlobalPalette`, computes `computeCentisecondDelays(totalFrames, fps)`, streams each rendered frame into `createStreamingGifSession`, posts `{ type: "progress", done, total }`, and transfers the finished GIF `ArrayBuffer`.
  - `"mp4"` mode: creates `new Muxer({ target: new ArrayBufferTarget(), video: { codec: "avc", width: snapEven(width), height: snapEven(height), frameRate: fps }, fastStart: "in-memory" })` and `new VideoEncoder({ output: (chunk, meta) => muxer.addVideoChunk(chunk, meta), error })`, configures with the probed codec (`bitrate: 2_500_000`), encodes `new VideoFrame(canvas, { timestamp, duration })` (with `keyFrame: i % (fps * 2) === 0`), immediately calls `frame.close()`, awaits `encoder.flush()`, calls `muxer.finalize()`, and transfers `muxer.target.buffer`.
- Fallback path when `typeof OffscreenCanvas === "undefined"`: `type: "init-stream"` / `"push-frame"` / `"finish-stream"` allowing the main thread to stream one chunked `setTimeout(0)` frame at a time into the worker without freezing UI or buffering all frames.
- `exportStaticPng`: awaits `document.fonts?.ready` when present, draws chrome + static or paused animated scene + caption onto a 2× Retina `<canvas>`, converts via `canvas.toBlob(..., "image/png")`, returns `MediaExportResult`.
- `copyPngBlobToClipboard`: guards with `canCopyImageToClipboard()` and calls `navigator.clipboard.write([new ClipboardItem({ "image/png": blob })])`, returning `true`/`false`.

- [ ] **Step 5: Run test and lint**

Run: `cd frontend && bun test tests/unit/mediaExport.test.ts && bun run lint`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add frontend/package.json bun.lock frontend/src/workers/mediaExport.worker.ts frontend/src/lib/mediaExport.ts frontend/tests/unit/mediaExport.test.ts
git commit -m "feat: add streaming OffscreenCanvas export worker with GIF, WebCodecs MP4, and PNG"
```

---

### Task 6: Hybrid Layered `PitchPlate`, Multi-Format `ExportDialog`, and Memoized `EventFilterPanel`

**Files:**
- Create: `frontend/src/components/Pitch/PitchPlate.tsx`
- Create: `frontend/src/components/Pitch/ExportDialog.tsx`
- Modify: `frontend/src/components/Events/EventFilterPanel.tsx`

**Interfaces:**
- Consumes: `pitchPalette.ts`, `pitchSceneRenderer.ts`, `pitchAnimation.ts`, `pitchPlayers360.ts`, `mediaExport.ts`, `gifDeltaEncoder.ts`.
- Produces:
  - `export interface PitchPlateHandle { renderAnimatedAt(timeMs: number): void }`
  - `export interface PitchPlateProps { mode: "static" | "animate"; homeTeam: string; awayTeam: string; mirroredTeam: string | null; teamColors: Record<string, string>; events: EventPublic[]; selectedEventId: string | null; hoveredEvent: EventPublic | null; onHoverEvent: (event: EventPublic | null) => void; onSelectEvent: (event: EventPublic) => void; timeline: BallTimeline; trailStyle: TrailStyle; playerModel: PlayerTimelineModel | null; playerOptions: Player360Options; initialTimeMs: number; captionEvent: EventPublic | null; captionEmptyText?: string; jerseyByPlayerId?: Record<string, number>; jerseyByPlayerName?: Record<string, number>; displayNameByPlayerId?: Record<string, string>; displayNameByPlayerName?: Record<string, string>; has360Frames?: boolean; hasShotFreezeFrames?: boolean; overlay?: ReactNode; ref?: Ref<PitchPlateHandle> }`
  - `export function PitchPlate(props: PitchPlateProps)`
  - `export interface ExportDialogProps { open: boolean; onOpenChange: (open: boolean) => void; mode: "static" | "animate"; events: EventPublic[]; selectedEventId: string | null; mirroredTeam: string | null; timeline: BallTimeline; currentTimeMs: number; defaultSpeed: 0.5 | 1 | 1.5 | 2; defaultTrailStyle: TrailStyle; matchTitle: string; homeTeam: string; awayTeam: string; sequenceLabel: string; jerseyByPlayerId?: Record<string, number>; jerseyByPlayerName?: Record<string, number>; displayNameByPlayerId?: Record<string, string>; displayNameByPlayerName?: Record<string, string>; playerModel?: PlayerTimelineModel | null; defaultPlayerOptions?: Player360Options; has360Frames?: boolean; hasShotFreezeFrames?: boolean }`
  - `export function ExportDialog(props: ExportDialogProps)`

- [ ] **Step 1: Wrap `EventFilterPanel` in `React.memo` in `frontend/src/components/Events/EventFilterPanel.tsx`**

Export `export const EventFilterPanel = memo(function EventFilterPanel(...) { ... })` so live playback or dialog state never reconciles the filter bar.

- [ ] **Step 2: Implement `frontend/src/components/Pitch/PitchPlate.tsx`**

- Outer container: `role="region"`, `aria-label="Soccer pitch"`, `data-pitch-mode={mode}`, `data-player-source={playerSource}`, `data-has-camera-cone={hasCameraCone ? "true" : undefined}`, `data-goal-count={String(goalCount)}`, `data-actor-tag={activeActorTag ?? undefined}`, styled with `relative overflow-hidden rounded-sm border border-input bg-pitch-frame`.
- Top DOM band (`PitchTopRails`): flexbox bar with vermilion dot + `{homeTeam.toUpperCase()} →` on left and `← {awayTeam.toUpperCase()}` + gold-ringed dot on right. Identical height across `Static` and `Animate` modes.
- Center `<canvas>` (`aspect-[127/85]`): DPR-scaled via `ResizeObserver`; watches `.dark` class via `MutationObserver` to refresh palette from `resolveDocumentPitchPalette`; caches pitch backdrop via `createPitchBackdropCache()`; exposes `renderAnimatedAt(timeMs)` via `useImperativeHandle` calling `sampleTimelineAt` + `drawAnimatedScene` imperatively with zero React state updates.
- Static hit-testing: builds `PitchSpatialIndex` via `useMemo([events, mirroredTeam])`, handles `pointermove` / `pointerleave` / `click` in Static mode, and renders the positioned HTML hover tooltip `<div>` over the canvas.
- Bottom DOM band (`PitchBottomCaption`): `aria-live="polite"`, subtle hairline top border, active team dot, monospace muted clock (`mm:ss`), bold `#jersey Player`, regular action + outcome + recipient with CSS `truncate`, and right-aligned monospace coords. Updates only on discrete prop changes (`captionEvent`).

- [ ] **Step 3: Implement `frontend/src/components/Pitch/ExportDialog.tsx`**

- Probes `detectMp4EncodeSupport()` once when dialog opens.
- When `mode === "static"`, defaults format to `"png"` (exports the actual filtered static plot). When `mode === "animate"`, shows segmented tabs: **MP4 Video** (default when supported; disabled with inline reason note when unsupported), **GIF**, and **Still PNG** (current paused frame).
- Initializes `speed`, `trailStyle`, and `playerOptions` from `defaultSpeed`, `defaultTrailStyle`, and `defaultPlayerOptions` each time the dialog opens.
- Framing selector: `Pitch Plate` vs `Social Card`, plus `theme` (`match` / `paper` / `dark`), `showRails`, `showCaptionBar`, resolution presets (all even pixel dimensions for MP4), fps (`15` / `20` for GIF; `20` / `30` for MP4), and 360 layer toggles when frames exist.
- Frame-budget guardrail banners using `getExportGuardrailStatus(format, estFrames)` (`GIF_WARN_FRAMES = 250`, `GIF_MAX_FRAMES = 500`, `MP4_WARN_FRAMES = 900`, `MP4_MAX_FRAMES = 1800`).
- Preview pane renders `<img>` for PNG/GIF and `<video controls loop autoPlay muted playsInline>` for MP4, with Download button and Copy Image button for PNG.
- Cancels active export handle and calls `URL.revokeObjectURL` on dialog close, format change, or unmount.

- [ ] **Step 4: Run lint and build**

Run: `cd frontend && bun run lint && bun run build`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/Events/EventFilterPanel.tsx frontend/src/components/Pitch/PitchPlate.tsx frontend/src/components/Pitch/ExportDialog.tsx
git commit -m "feat: add hybrid PitchPlate, multi-format ExportDialog, and memoize EventFilterPanel"
```

---

### Task 7: Wire `visualize.tsx` & Remove Legacy Pitch Renderers

**Files:**
- Modify: `frontend/src/routes/_layout/match/$matchId/visualize.tsx`
- Delete:
  - `frontend/src/components/Pitch/PitchSvg.tsx`
  - `frontend/src/components/Pitch/PitchEventLayer.tsx`
  - `frontend/src/components/Pitch/PitchAnimationLayer.tsx`
  - `frontend/src/components/Pitch/PitchPlayers360Layer.tsx`
  - `frontend/src/components/Pitch/PitchStaticCanvas.tsx`
  - `frontend/src/lib/pitchCanvasRenderer.ts`
  - `frontend/src/lib/gifExport.ts`
  - `frontend/src/workers/gifEncoder.worker.ts`
  - `frontend/src/components/Pitch/ExportGifDialog.tsx`
  - `frontend/tests/unit/pitchStaticCanvas.test.ts`
  - `frontend/tests/unit/pitchCanvasRenderer.test.ts`
  - `frontend/tests/unit/gifExport.test.ts`

- [ ] **Step 1: Refactor `frontend/src/routes/_layout/match/$matchId/visualize.tsx`**

- Unify `sequence=possession` Animate/Export loading onto `SoccerService.readMatchClip({ matchId: match.id, mode: "possession", possession: targetPossession })`. Remove the separate `frames360Data` / `shotFreezeData` `useQuery` blocks and `readFrames` / `readShotFreezeFrames` calls.
- Replace `PitchSvg`, `PitchEventLayer`, `PitchAnimationLayer`, `PitchPlayers360Layer`, `PitchStaticCanvas`, and the inline tooltip with `<PitchPlate ref={pitchPlateRef} ... />`.
- Decouple the `requestAnimationFrame` playback loop:
  - Advance `currentTimeRef.current` and call `pitchPlateRef.current?.renderAnimatedAt(nextTimeMs)` directly every frame.
  - Only call React `setActiveSegmentIndex` when `sample.segmentIndex` changes (driving bottom caption, Event Log highlight/auto-scroll, and event counter).
  - Throttle `setScrubberTimeMs(nextTimeMs)` to ~10 Hz (every `>= 100 ms`), plus immediate sync on play, pause, seek, prev, next, and clip end.
- Stabilize `onFiltersChange` with `useCallback`.
- Context-aware toolbar:
  - In `Static` mode: show `Copy Image` button (1-click 2× PNG to clipboard via `exportStaticPng` + `copyPngBlobToClipboard` + toast when `canCopyImageToClipboard()`) and `Export` button.
  - In `Animate` mode: show `Export` button opening `ExportDialog` initialized with current `speed`, `trailStyle`, `player360Options`, and `currentTimeRef.current`.

- [ ] **Step 2: Delete obsolete renderer files and superseded unit tests**

```bash
rm -f frontend/src/components/Pitch/PitchSvg.tsx \
  frontend/src/components/Pitch/PitchEventLayer.tsx \
  frontend/src/components/Pitch/PitchAnimationLayer.tsx \
  frontend/src/components/Pitch/PitchPlayers360Layer.tsx \
  frontend/src/components/Pitch/PitchStaticCanvas.tsx \
  frontend/src/lib/pitchCanvasRenderer.ts \
  frontend/src/lib/gifExport.ts \
  frontend/src/workers/gifEncoder.worker.ts \
  frontend/src/components/Pitch/ExportGifDialog.tsx \
  frontend/tests/unit/pitchStaticCanvas.test.ts \
  frontend/tests/unit/pitchCanvasRenderer.test.ts \
  frontend/tests/unit/gifExport.test.ts
```

- [ ] **Step 3: Check for dangling imports**

Run: `grep -rn "PitchSvg\|PitchStaticCanvas\|pitchCanvasRenderer\|gifExport\|ExportGifDialog\|PitchEventLayer\|PitchAnimationLayer\|PitchPlayers360Layer" frontend/src frontend/tests/unit || true`
Expected: zero matches.

- [ ] **Step 4: Run unit tests, lint, and build**

Run: `cd frontend && bun test tests/unit && bun run lint && bun run build`
Expected: all unit tests PASS, lint clean, build exit 0.

- [ ] **Step 5: Commit**

```bash
git add -A frontend/
git commit -m "refactor: unify visualize route onto PitchPlate, /clip, and multi-format export"
```

---

### Task 8: Playwright E2E Coverage & Full Verification

**Files:**
- Modify: `frontend/tests/visualize-gif.spec.ts`
- Verify unchanged: `frontend/tests/match.spec.ts`

- [ ] **Step 1: Update `frontend/tests/visualize-gif.spec.ts`**

Update locators from legacy SVG selectors to `PitchPlate` (`[role="region"][aria-label="Soccer pitch"]`, DOM rails & bottom caption, `data-pitch-mode`, `data-player-source`, `data-has-camera-cone`, `data-goal-count`, `data-actor-tag`) and verify:
1. Default `Static` shot view, height parity across `Static` ↔ `Animate`, `Copy Image` button visibility in Static mode, and Static PNG export (`img[src^="blob:"]` preview + Download PNG).
2. Explicit `sequence=possession` fetches `/api/v1/soccer/matches/.../clip?mode=possession` (zero requests to `/api/v1/soccer/frames/`), mocks 360 frames on `/clip`, asserts `data-player-source="360"` and `data-has-camera-cone="true"`, toggles `Camera cone` off, and generates an Optimized GIF preview (`img[src^="blob:"]` + Download GIF).
3. Animate mode `Export` dialog inherits active playback speed (`2×`), shows MP4 preview (`video[src^="blob:"]`) when WebCodecs H.264 is available or a graceful fallback note when unsupported, and allows switching to Still PNG.
4. Narrow viewport (`768 × 700`) playback does not scroll the window down to the Event Log.
5. Dense `Pass` filter (>250 events) renders smoothly on the unified plate (`data-pitch-mode="static"`) with zero console/page errors.

- [ ] **Step 2: Run full frontend checks**

Run: `cd frontend && bun test tests/unit && bun run lint && bun run build`
Expected: PASS.

- [ ] **Step 3: Run Playwright E2E and backend sanity tests**

Run:
- `bash ./scripts/e2e.sh tests/match.spec.ts tests/visualize-gif.spec.ts` (or `cd frontend && bunx playwright test tests/match.spec.ts tests/visualize-gif.spec.ts` against the running stack)
- Backend sanity: `docker compose exec backend bash scripts/tests-start.sh tests/test_architecture.py tests/test_api_snapshots.py` (confirm zero backend regressions).
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add frontend/tests/visualize-gif.spec.ts
git commit -m "test: update visualizer E2E suite for PitchPlate and multi-format export"
```
