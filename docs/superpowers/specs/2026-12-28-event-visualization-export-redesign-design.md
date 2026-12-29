# Event Visualization & Multi-Format Export Redesign — Design Spec

- **Date:** 2026-12-28
- **Status:** Draft — ready for implementation planning
- **Selected Architecture:** **Option E anchored on Option C** — Phase 1 ships a client-first Hybrid Layered Canvas Engine + thin DOM chrome + streaming `OffscreenCanvas` multi-format export worker; Phase 2 (deferred) reserves a lightweight backend static card endpoint boundary.
- **Baseline:** Pitch Visualizer (`#183`), Ball Animation, 360 Players & GIF Export (`#186` / `#188`–`#194`)
- **Scope:** Phase 1 is `frontend/` only (zero backend schema/route changes; reuses existing `GET /api/v1/soccer/matches/{match_id}/clip`)

---

## 1. Intent & Why

Backpost Analytics currently visualizes match events and exports animated GIFs using the pipeline introduced in `#186` (`#188`–`#194`). While the core timeline math (`pitchAnimation.ts`), Hungarian-matched 360° player tracking (`pitchPlayers360.ts`), Almanac `Solid vs Ringed` visual grammar, and server-side smart clip windowing (`backend/app/api/services/clip.py`) are solid, a holistic review uncovered four systemic issues:

1. **Three fragmented pitch renderers:** the same 120×80 pitch is drawn independently by live SVG components (`PitchSvg` + `PitchEventLayer` / `PitchAnimationLayer` / `PitchPlayers360Layer`), a high-volume static `<canvas>` overlay (`PitchStaticCanvas` when `filteredEvents.length > 250`), and a 712-line standalone GIF renderer (`pitchCanvasRenderer.ts`) using hardcoded hex approximations (`PAPER_PALETTE`, `DARK_PALETTE`) that drift from the OKLCH CSS tokens in `frontend/src/index.css`.
2. **60 fps React re-render storm during live playback:** `visualize.tsx` calls `setCurrentTimeMs` inside `requestAnimationFrame` at the top of the 1,258-line route component, reconciling unmemoized `EventFilterPanel`, up to 200 scrubber tick `<span>` elements, and all SVG layers every frame.
3. **Synchronous, memory-explosive, unoptimized GIF pipeline:** `gifExport.ts` renders every frame synchronously on the main UI thread into an unbounded `frameBuffers[]` array (up to ~2.8 GB at `800×580` / 1,500 frames and ~4.3 GB at `1000×724` / 1,500 frames inside the current 150-event cap) before spawning the worker. Inside `gifEncoder.worker.ts`, every frame runs full 256-color `quantize()`, full-frame LZW encoding, and zero pitch caching or delta compression.
4. **End-user delivery gaps:** no static image export (PNG download or Copy to Clipboard) despite `Static` being the default arrival view; GIF-only animated export despite lightweight native WebCodecs MP4 (`VideoEncoder` + `mp4-muxer`); and clicking `Export GIF` in Static mode silently exports an animation scope instead of the static plot on screen.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
1. **One pure-TS Canvas 2D pitch/data renderer** shared 1:1 between live viewing (`Static` and `Animate`) and the `OffscreenCanvas` export worker.
2. **Thin HTML/DOM chrome layer** for live top team rails, mixed-weight bottom event caption bar, hover tooltip, and accessibility.
3. **Zero-re-render 60 fps live playback loop** driven by a ref and imperative Canvas draws.
4. **Constant O(1) RAM streaming export worker** (`OffscreenCanvas`) with zero main-thread UI freeze and instant cancellation.
5. **Phase 1 end-user output formats:**
   - **PNG Image** — 2× Retina download + 1-click Copy to Clipboard (works on both Static plots and paused Animate frames).
   - **Optimized GIF** — global Almanac palette + dirty-rect transparent delta encoding + duplicate-frame coalescing + centisecond delay accumulator.
   - **MP4 Video (H.264)** — WebCodecs `VideoEncoder` + `mp4-muxer` (~12 KB gzip) with graceful capability fallback.
6. **Unified `/clip` backend contract** for both non-sequence and `sequence=possession` playback/export.
7. **Clean extension boundary for Phase 2** (deferred lightweight backend static card endpoint if/when public share links or `og:image` previews are prioritized).

### Non-Goals
- Editable vector **SVG** download (explicitly excluded).
- Public/unauthenticated share links, `og:image` social unfurls, or server-side email digests in Phase 1 (deferred to Phase 2).
- Database migrations, new backend endpoints, or new server infrastructure (`ffmpeg`, Chromium, object storage).
- Altering `pitchAnimation.ts` trajectory/contiguity rules or `pitchPlayers360.ts` Hungarian matching, bidirectional jersey propagation, or `Solid vs Ringed` encoding.

### Anti-Goals
- **No** buffering all raw RGBA frames simultaneously in RAM.
- **No** synchronous main-thread frame-capture loops that freeze the spinner, progress bar, or Cancel button.
- **No** per-frame `quantize(rgba, 256)` or uncached full-pitch redraws during GIF encoding.
- **No** `MediaRecorder` real-time screen capture or ~25 MB `ffmpeg.wasm` / COOP+COEP headers.
- **No** hardcoded duplicate hex palettes drifting from `frontend/src/index.css`.

---

## 3. Approaches Considered & Decision

| Approach | Summary | Live + Export Renderers | Trade-offs | Decision |
| :--- | :--- | :---: | :--- | :--- |
| **A — Surgical Export Fix** | Stream `gifenc` in worker + cache pitch; keep existing SVG & `PitchStaticCanvas` | 3 | Lowest short-term effort, but preserves 3-renderer drift, >250-event cliff, and 60 fps React churn | Rejected |
| **B — Pure Single Canvas** | Single Canvas 2D renderer draws pitch, data, rails, and caption live & in worker | 1 | Strictly zero chrome duplication, but trades away crisp mixed-weight live DOM typography, responsive wrapping, and direct DOM a11y/E2E assertions | Runner-up |
| **C — Hybrid Layered Canvas + Thin DOM Chrome** | Shared Canvas 2D engine draws pitch + all event/360/ball data; thin HTML chrome renders live rails, caption, tooltip, and a11y | 1 *(+ small export chrome helper)* | Eliminates data duplication and 60 fps re-render storm while keeping native DOM typography, accessibility, and clean E2E hooks | Core of Phase 1 |
| **D1 — Backend Python (`cairo`/`Pillow` + `ffmpeg`)** | Native Python renderer serves PNG/SVG and runs async GIF/MP4 jobs in `procrastinate` | 2–3 *(2 if live unified)* | Still needs a browser renderer for live 60 fps interaction; adds native libs, storage lifecycle, and a second styling codebase | Rejected |
| **D2 — Backend Headless Chromium (Playwright)** | Worker drives frontend route to capture screenshots/frames + `ffmpeg` | 1–2 *(1 if live unified)* | Can reach 1 renderer if live is unified, but adds +400 MB–1 GB Docker bloat, heavy RAM/CPU, async latency, and loses instant client clipboard copy | Rejected |
| **E — Client-First (C) + Deferred Static Card Endpoint** | Ship Option C now with zero backend bloat; reserve optional backend static card endpoint for future sharing | **1** *(Phase 1)* | Best immediate perf/UX/maintainability with a clean future path for `og:image` / email cards | **Selected** |

---

## 4. Phase 1 Architecture — Hybrid Layered Client-First Engine

```mermaid
flowchart LR
    subgraph Data["Unified Data Layer"]
        EV["EventFilterPanel (limit: 10,000, memoized)"]
        CL["GET /matches/{id}/clip (event / clip / possession)"]
    end

    subgraph Engine["Single Pure-TS Canvas 2D Engine"]
        PAL["pitchPalette.ts (CSS tokens / light & dark)"]
        BG["Cached Static Pitch Backdrop Bitmap"]
        REN["pitchSceneRenderer.ts (static + animated scenes)"]
        GRID["PitchSpatialIndex (uniform grid O(1) hit-test)"]
    end

    subgraph Live["Live Hybrid Plate (PitchPlate.tsx)"]
        DOM_TOP["DOM Top Team Rails"]
        CANVAS["DPR-Scaled Canvas (rAF ref loop, 0 re-renders/frame)"]
        DOM_TIP["HTML Hover Tooltip"]
        DOM_BOT["DOM Mixed-Weight Caption (aria-live)"]
    end

    subgraph Worker["Streaming OffscreenCanvas Worker"]
        CHR["pitchExportChrome.ts (Pitch Plate / Social Card)"]
        PNG["PNG 2x (Download & Clipboard)"]
        GIF["Optimized GIF (global palette + delta)"]
        MP4["MP4 H.264 (WebCodecs + mp4-muxer)"]
    end

    EV -->|"Static map"| REN
    CL -->|"Animate / Export"| REN
    PAL --> BG --> REN
    EV --> GRID --> CANVAS
    REN --> CANVAS
    REN --> CHR
    DOM_TOP --- CANVAS --- DOM_BOT
    CANVAS --- DOM_TIP
    CHR --> PNG
    CHR --> GIF
    CHR --> MP4
```

### 4.1 Hybrid Layered Pitch Plate (`PitchPlate.tsx`)

The plate sits inside the existing `overflow-hidden rounded-sm border border-input bg-pitch-frame` frame and preserves identical height across `Static` and `Animate` modes (zero layout shift on tab switch).

- **Top DOM Rail (`PitchTopRails`):** HTML flexbox bar inside the pitch frame band:
  - Left: vermilion dot + `{HOME_TEAM} →`
  - Right: `← {AWAY_TEAM}` + gold-ringed dot
  - Uses CSS tokens directly (`--team-home`, `--team-away`, `--pitch-bg`, `--pitch-line`).
- **Center Canvas Stage (`PitchCanvas`):**
  - Responsive DPR-scaled `<canvas>` using the `120×80` coordinate space plus `FRAME_PAD_X = 3.5` and `FRAME_PAD_Y = 2.5`.
  - Backed by one pure-TS module, `frontend/src/lib/pitchSceneRenderer.ts`:
    - **Static pitch backdrop cache:** renders turf bands, touchlines, halfway line, center circle/spot, penalty boxes, six-yard boxes, penalty spots/arcs, goal boxes, and corner arcs once onto an offscreen canvas/bitmap whenever canvas pixel dimensions or theme change; stamps via `ctx.drawImage()` in `<0.1 ms` per frame.
    - **`drawStaticScene(...)`:** renders 1 to 10,000+ filtered events with no 250-event cliff — pass/carry/shot lines (dashed carries, arrowheads), xG-scaled shot diamonds, gold goal rings, and selected/hovered white highlight rings.
    - **`drawAnimatedScene(...)`:** renders 360 broadcast camera cone (`visible_area` polygon + dimmed off-camera turf), directional motion tails, `Solid vs Ringed` 360 / shot-freeze player dots (active halo, dashed pass-recipient ring, `GK` rounded-square badge, possession opacity dimming), ball trail (`fading` / `full` / `active`), shot impact pulse, ball + shadow, and actor short-name tag.
  - **Spatial hit-testing (`PitchSpatialIndex`):** lightweight uniform grid (e.g., `12×8` cells of `10×10` yards) built once when `filteredEvents` changes, replacing `findNearestPitchEvent`'s O(N) linear scan on every `pointermove`.
  - **Interactive hover tooltip:** positioned HTML `<div>` over the canvas stage (preserving the existing tooltip design and positioning math).
  - **Accessibility & test hooks:** container exposes `role="region"` and `aria-label="Soccer pitch"` alongside lightweight metadata attributes (`data-pitch-mode`, `data-player-source`, `data-has-camera-cone`, `data-goal-count`, `data-actor-tag`) plus keyboard focus and event-stepping support.
- **Bottom DOM Caption Bar (`PitchBottomCaption`):** HTML flexbox bar below the canvas separated by a subtle hairline divider:
  - Active team dot, monospace muted clock (`mm:ss`), bold `#jersey Player`, regular action + outcome + recipient, and right-aligned monospace coordinates (`x, y`).
  - Uses CSS truncation and responsive layout, exposes polite screen-reader updates (`aria-live="polite"`) on discrete event changes, and updates only when `segmentIndex`, hover, or selection changes — never at 60 fps.

### 4.2 Single Palette Token Source (`pitchPalette.ts`)

- Reads Almanac OKLCH CSS custom properties from `frontend/src/index.css` via `getComputedStyle` once per theme change (triggered by a `MutationObserver` on `document.documentElement`'s `class` attribute).
- Provides explicit `"paper"` and `"dark"` resolved palettes for exports that override the active document theme, removing duplicated hardcoded palette constants from `pitchCanvasRenderer.ts`.
- All modern browsers accept OKLCH/resolved CSS color strings directly in Canvas 2D; normalize only if a runtime/test environment requires RGB fallback.

### 4.3 Decoupled 60 fps Playback Loop

- Store the live playback clock in a ref (`currentTimeRef`) inside the playback controller / `PitchCanvas`.
- `requestAnimationFrame` advances `currentTimeRef`, evaluates `sampleTimelineAt` + `samplePlayersAt`, and calls `drawAnimatedScene` imperatively on `<canvas>` — **zero React re-renders per frame**.
- React state updates only on:
  - **Discrete `segmentIndex` transitions** (updates bottom caption, Event Log active row + container-local scroll, and `Event k / N` counter).
  - **Throttled scrubber progress** (~10 Hz) plus immediate sync on play, pause, seek, prev/next, and clip end.
- Wrap `EventFilterPanel` in `React.memo` and stabilize its `onFiltersChange` handler so unrelated state changes never reconcile the filter bar.

### 4.4 Unified Data Fetching Contract (`/clip`)

- Route explicit `sequence=possession` Animate and Export playback through `GET /api/v1/soccer/matches/{match_id}/clip?mode=possession&possession={n}` instead of calling `readFrames(limit: 500)` and `readShotFreezeFrames` separately.
- **Backend compatibility (verified):** `backend/app/api/services/clip.py` already supports `mode="possession"` with `possession: int`, returning spatial events (up to 1,000) along with all matching `Frame360` and `ShotFreezeFrame` rows (removing the 500-frame truncation risk) with **zero backend changes**. `mode="clip"` continues collapsing redundant `Ball Receipt*` rows for compact highlights while `mode="possession"` keeps all spatial events.

---

## 5. Streaming Multi-Format Export Architecture

### 5.1 Export Chrome Helper (`pitchExportChrome.ts`)

A compact (~60–80 line) Canvas helper used *only* when generating exported files (PNG, GIF, MP4) to bake outer frame chrome around the shared `pitchSceneRenderer.ts` output:

- **Framing presets:**
  - **`Pitch Plate` *(default)*:** top team rails + pitch scene + bottom mixed-weight caption bar (matching live `PitchPlate` layout).
  - **`Social Card`:** adds Almanac Paper/Dark outer margin + top match title/scoreline header and sequence subtitle.
- Renders mixed-weight bottom captions (monospace clock + bold `#jersey Player` + regular action/recipient + right-aligned monospace coordinates) using `ctx.measureText()` cursor offsets for visual parity with the live DOM caption bar.

### 5.2 Instant Static Image Export (PNG Download & Copy to Clipboard)

- Available in **both** modes:
  - `Static` mode exports the **actual filtered static event plot** currently on screen.
  - `Animate` mode exports the **currently paused frame**.
- Renders at crisp **2× Retina** resolution (e.g., `1600×1160` default for Pitch Plate; `1600×1260` for Social Card) to an `image/png` `Blob`.
- **1-click Copy Image:** `navigator.clipboard.write([new ClipboardItem({ "image/png": blob })])` with toast confirmation; disables/hides gracefully if image clipboard write is unsupported.
- **Download PNG:** triggers download with slug filename `{home}-vs-{away}-{scope}.png`.

### 5.3 Streaming `OffscreenCanvas` Worker (`mediaExport.worker.ts`)

- The main thread posts serializable inputs once (`timeline`, `PlayerTimelineModel` / frames, resolved `ResolvedPitchPalette`, export settings, static events for PNG) — **never** an array of raw `ArrayBuffer`s.
- The worker owns one reused `OffscreenCanvas` (+ one cached static backdrop `OffscreenCanvas`) and streams frames `0..totalFrames - 1` sequentially into the active encoder (**constant O(1) RAM: ~15–30 MB peak** regardless of clip length).
- **Fallback when `OffscreenCanvas` is unavailable:** chunked main-thread async loop (`setTimeout(0)` per frame) transferring one RGBA `ArrayBuffer` at a time into the worker encoder, keeping the UI and Cancel button responsive.
- **Instant cancel:** `worker.terminate()`.

### 5.4 Optimized GIF Encoder (`gifenc`)

1. **Static backdrop caching:** render turf, markings, static rails, and optional Social Card header once; blit via `ctx.drawImage()` each frame.
2. **Global Almanac palette (64–128 colors):** sample 1–3 representative frames (start, mid, end) plus semantic Almanac colors once before frame 0; reserve index `0` as `transparentIndex`. Eliminates per-frame `quantize()`, cuts worker CPU ~60–70%, removes 768 B/frame local tables, and eliminates shimmer.
3. **Dirty-rect + transparent delta encoding:** compare each indexed frame against the previous full indexed buffer; compute the tight bounding box `(x, y, w, h)` of changed pixels; replace unchanged pixels inside that box with `transparentIndex`; emit the sub-rectangle with `{ left, top, width, height, transparent: true, transparentIndex: 0, dispose: 1 }`.
   - *Builder verification item:* confirm whether `gifenc`'s `writeFrame` accepts `left`/`top` sub-rect coordinates; if not, either emit full-size transparent delta frames (`transparent: true, dispose: 1`) or write a small local image descriptor offset patch (~10 lines).
4. **Duplicate-frame coalescing & centisecond delay accumulator:** track cumulative ideal floating-point time vs. emitted integer `10 ms` GIF centiseconds (fixing `15 fps` rounding drift) and merge identical consecutive frames by extending the previous frame's delay.
5. **GIF frame-budget guardrail:**
   - `<= 250` frames: `"ok"`
   - `251–500` frames: `"warn"` (recommends MP4, faster speed, or 15 fps)
   - `> 500` frames: `"blocked"` (directs user to switch to **MP4**, raise speed, or narrow to Clip/Possession)

### 5.5 Hardware-Accelerated MP4 (H.264) Encoder (WebCodecs + `mp4-muxer`)

- Add `mp4-muxer` (~12 KB gzip, zero WASM, zero COOP/COEP headers) to `frontend/package.json`.
- **Runtime capability probe:** check `typeof VideoEncoder !== "undefined"` and `VideoEncoder.isConfigSupported(...)` across candidate H.264 profiles (e.g., `avc1.42001f`, `avc1.42E01E`, `avc1.640028`) with guaranteed even pixel dimensions.
- Worker encodes each `OffscreenCanvas` frame via `new VideoFrame(canvas, { timestamp, duration })` → `encoder.encode(frame, { keyFrame })` → `frame.close()` → `mp4-muxer` `ArrayBufferTarget` → `Blob(type: "video/mp4")`.
- Defaults: **30 fps**, `800×580` (Standard) or `1200×870` (HD, even dimensions), ~2.5 Mbps H.264.
- MP4 frame-budget guardrail: warn `> 900` frames (30s), block `> 1,800` frames (60s).
- **Graceful fallback:** when WebCodecs H.264 encode is unavailable, disable the MP4 tab with a short inline note and default to Optimized GIF.

### 5.6 End-User "Share & Export" UX

- **Static mode toolbar:**
  - `Copy Image` button (1-click 2× PNG to clipboard)
  - `Export` button (opens dialog defaulted to **PNG Image** of the current static map, with `Pitch Plate` / `Social Card` preset, theme, and resolution)
- **Animate mode toolbar:**
  - `Export` button (opens unified dialog with format tabs: **MP4 Video** *(default when supported)* | **GIF** | **Still PNG** of the current paused frame)
- **State inheritance:** dialog initializes `speed`, `trailStyle`, and `playerOptions` from the active `PitchPlaybackBar` state instead of resetting to `1×`.
- **Smart filenames:** `{home}-vs-{away}-{scope}.{png|gif|mp4}`.

---

## 6. Phase 2 Extension Boundary (Deferred — Option E)

Phase 2 is **out of scope for Phase 1** and should only be built when public shareable links, OpenGraph (`og:image`) unfurls, or automated email digests become a roadmap priority:

- Add a lightweight backend **static card** endpoint (e.g., `GET /api/v1/soccer/matches/{match_id}/card.png` with a signed/public access policy) using pure-Python vector/raster rendering or cached static snapshots.
- Keep animated GIF/MP4 rendering client-side even in Phase 2 so backend Docker images and `procrastinate` workers stay lean, aligned with `docs/data-architecture.md` (one repo, one Docker image, one Postgres database).

---

## 7. Module Map, Compatibility & Verification Plan

### Kept Unchanged
- `frontend/src/lib/pitchAnimation.ts`
- `frontend/src/lib/pitchPlayers360.ts`
- `backend/app/api/services/clip.py`
- `backend/app/api/routes/match.py` (and all other backend code)

### Added / Refactored (`frontend/`)
- `frontend/src/lib/pitchPalette.ts` — CSS token resolver + explicit Paper/Dark palettes
- `frontend/src/lib/pitchSceneRenderer.ts` — unified static + animated Canvas 2D engine, static pitch backdrop cache, and `PitchSpatialIndex`
- `frontend/src/lib/pitchExportChrome.ts` — export-only top rails, mixed-weight caption, and Social Card header
- `frontend/src/lib/mediaExport.ts` — PNG/Clipboard, streaming GIF, WebCodecs MP4 orchestration, and frame guardrails
- `frontend/src/workers/mediaExport.worker.ts` — streaming `OffscreenCanvas` worker for GIF and MP4
- `frontend/src/components/Pitch/PitchPlate.tsx` — Hybrid Layered Plate (DOM top rails + Canvas stage + HTML tooltip + DOM bottom caption)
- `frontend/src/components/Pitch/ExportDialog.tsx` — context-aware PNG / MP4 / GIF export dialog (replaces `ExportGifDialog.tsx`)
- `frontend/src/routes/_layout/match/$matchId/visualize.tsx` — decoupled rAF loop, unified `/clip` possession fetch, `PitchPlate`, context-aware toolbar
- `frontend/src/components/Events/EventFilterPanel.tsx` — wrapped in `React.memo`

### Removed After Cutover
- `frontend/src/components/Pitch/PitchSvg.tsx` (used only by `visualize.tsx` and `PitchStaticCanvas.tsx`)
- `frontend/src/components/Pitch/PitchEventLayer.tsx`
- `frontend/src/components/Pitch/PitchAnimationLayer.tsx`
- `frontend/src/components/Pitch/PitchPlayers360Layer.tsx`
- `frontend/src/components/Pitch/PitchStaticCanvas.tsx`
- `frontend/src/lib/pitchCanvasRenderer.ts`
- `frontend/src/lib/gifExport.ts`
- `frontend/src/workers/gifEncoder.worker.ts`
- `frontend/src/components/Pitch/ExportGifDialog.tsx`

### Verification & Test Impact
- **`frontend/tests/match.spec.ts`:** unchanged and passing (relies only on URL/tab navigation, not SVG internals).
- **`frontend/tests/visualize-gif.spec.ts`:** update SVG-internal selectors (`svg[aria-label="Soccer pitch"]`, `[data-layer="players-360"]`, `[data-goal="true"]`, `[data-actor-tag="true"]`, `canvas[data-layer="pitch-static-canvas"]`) to target `PitchPlate`'s DOM rails/caption and `data-*` metadata attributes; add E2E coverage for Static PNG export/copy, Optimized GIF export, MP4 export (or fallback), and unified `/clip?mode=possession` requests.
- **Unit tests:** cover `pitchPalette`, `pitchSceneRenderer` (backdrop cache & spatial index), GIF global palette + transparent delta + centisecond delay accumulator, frame guardrails, and MP4 capability probe.
- **Backend tests:** zero changes; `backend/tests/test_architecture.py` and `backend/tests/test_api_snapshots.py` remain untouched and passing.

---

## 8. Decisions Locked In vs. Left to the Builder

### Locked In (User Decisions)
- **Architecture:** Option E anchored on Option C (client-first Hybrid Layered Canvas + thin DOM chrome now; deferred Phase 2 static card endpoint boundary).
- **Phase 1 export formats:** **PNG** (2× Download + 1-click Copy to Clipboard), **Optimized GIF**, and **WebCodecs MP4 (H.264)**.
- **Excluded:** editable vector **SVG** export; public share links / `og:image` unfurls / email digests in Phase 1.
- **Spec location:** committed under `docs/superpowers/specs/`.

### Left to the Builder
- Exact `PitchSpatialIndex` grid dimensions (e.g., `12×8` cells).
- Confirming `gifenc` `writeFrame` sub-rectangle (`left`/`top`) support vs. full-width transparent delta frames or a local image descriptor offset helper.
- `mp4-muxer` bitrate tuning and exact H.264 codec profile fallback order.
- Throttled scrubber React update cadence during live playback (e.g., ~10 Hz).
- Ensuring `"Archivo"` font availability inside the `OffscreenCanvas` worker (loading via `FontFace` or waiting for `document.fonts.ready`).
