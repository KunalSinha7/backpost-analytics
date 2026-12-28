# Pitch Visualizer Ball Animation, 360 Players & GIF Export — Design Spec

**Date:** 2026-12-28  
**Issue:** `#186` (sub-issues `#188`–`#194`)  
**Baseline:** The Almanac Redesign (`PR #187`, Pitch Visualizer `#183`)  
**Scope:** Phase 1 (`frontend/` only, zero backend changes) + Phase 2 (`backend/` frames query + `frontend/` 360 player layer)

---

## 1. Intent & Why

The Pitch Visualizer (`/match/$matchId/visualize`) plots events statically on the 120×80 heritage turf plate (`PitchSvg` + `PitchEventLayer`). When studying a possession buildup, counterattack, or shot sequence, static overlays obscure chronological flow and are awkward to share outside the app.

This feature adds:
1. **Interactive `Animate` mode** beside the existing `Static` pitch view — play, pause, scrub, step, adjust speed/trails, and stay bidirectionally synced with the Almanac Event Log.
2. **Client-side `Export GIF` workflow** — render Almanac-styled frames (Paper or Ink Dark) off the main thread in a Web Worker and download a looping `GIF89a` with smart filenames and large-selection guardrails.
3. **Phase 2 StatsBomb 360 & shot-freeze-frame overlays** — teammates, defenders, goalkeepers, panning camera coverage (`visible_area`), and directional motion tails using the finalized **`Solid vs Ringed`** encoding.

---

## 2. Finalized Design Decisions

### Integrated Pitch Plate (Option B — zero floating dark pills)
- Expanded SVG & Canvas frame: `viewBox="-3.5 -4.2 127 92"` (`FRAME_PAD_X = 3.5`, `FRAME_PAD_TOP = 4.2`, `FRAME_PAD_BOT = 7.8`).
- **Top team rails:** `{homeTeam} →` (vermilion dot, left) and `← {awayTeam}` (gold-ringed disc, right) rendered directly inside the top pitch frame band.
- **Bottom integrated caption bar:** Subtle hairline divider at `y = 82.4`, active team indicator dot, monospace clock (`mm:ss`), bold `#jersey Player` (when lineup jersey number is available), action (`· Pass → #jersey Recipient`), and right-aligned monospace coordinates (`x, y`).
- **1:1 Parity:** Top team rails and the bottom integrated caption bar render identically in live SVG playback and bake directly into every exported GIF frame.
- **No floating dark callout boxes** over the turf.

### Single Player Encoding Style — `Solid vs Ringed` (Phase 2)
- No multi-style switcher. One cohesive Almanac visual grammar:
  - **Home (`→`):** Solid `--team-home` vermilion disc with warm-white stroke (`#FAF8F4`).
  - **Away (`←`):** Light/card-centered disc with thick `--team-away` gold ring (`stroke-width: 2.1–2.4`).
  - **Possession emphasis:** Possessing team at `opacity: 1.0`, defending team subtly stepped down (`0.84`), flipping automatically on turnover.
  - **Goalkeepers:** Rounded-square badge with `GK` inside.
  - **Active ball carrier:** Crisp outer white halo; **in-flight pass recipient:** dashed white target ring.

### Honest 360 Identity & Motion Rules (Phase 2)
- **StatsBomb 360 matches:** Min-cost bipartite matching (Hungarian algorithm) grouped by `(teammate, keeper)` with max speed cap (`12 yd/s × Δt`). Entering/exiting players fade smoothly in/out. Broadcast `visible_area` polygon interpolates smoothly with softly shaded off-camera turf. Short directional motion tails trail gliding dots.
- **Bidirectional jersey-number propagation:** Within each contiguous cut window, any actor or pass recipient carries their real `lineup.jersey_number` both **before and after** their touch while continuously tracked in frame. Non-participating off-ball 360 players remain unnumbered.
- **Non-360 matches (`shot_freeze_frame` fallback):** Every visible player on a `Shot` displays their real jersey number (since `ShotFreezeFrame` stores `player_id`).

### Contiguity & Guardrails
- Events without pitch coordinates (`location_x == null || location_y == null`) are skipped cleanly (`skippedCount`) without stalling playback.
- `period` changes and `index` gaps `> 2` set `isCut: true`, resetting the trail and bounding bidirectional jersey propagation instead of drawing misleading cross-pitch lines.
- Cross-team turnovers respect the existing 180° away-team mirror transform (`[120 - x, 80 - y]`) so coordinates align continuously across team switches.
- **GIF export guardrails:**
  - `<= 60` plottable events: `"ok"`
  - `61–150` plottable events: `"warn"` (advises smaller fps/resolution)
  - `> 150` plottable events: `"blocked"` (disables Generate, directs user to narrow via Possession chain or Index range)

---

## 3. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
| :--- | :--- | :--- | :--- |
| **Client-side Canvas 2D + Web Worker `gifenc` (Phased)** | Pure-TS timeline + integrated SVG/Canvas plate + ~8 KB gzip `gifenc` worker; Phase 1 backend-free, Phase 2 adds frames query + 360 layer | Zero backend CPU/storage load, instant preview, exact Almanac Paper/Ink Dark token parity, zero rework via reserved `frame360` hooks | **Selected** |
| **Backend Matplotlib / Pillow + Procrastinate** | Render frames server-side and serve downloadable artifact | Heavy backend CPU/memory, duplicates pitch styling outside CSS tokens, requires blob storage/cleanup | Rejected |
| **Browser `MediaRecorder` + `ffmpeg.wasm`** | Record WebM stream and transcode via WASM | ~25 MB WASM bundle, COOP/COEP headers, fragile browser codecs | Rejected |

---

## 4. Phased Delivery & Sub-Issues

### Phase 1 — Core Ball Animation, Integrated Pitch Plate & GIF Export *(zero backend changes)*
- **`#188`** — Ball trajectory & timeline interpolation engine (`pitchAnimation.ts`), reserving optional `frame360` / `shotFreezeFrame` hooks.
- **`#189`** — Interactive `Animate` playback mode, integrated `PitchSvg` plate (top rails + bottom caption), `PitchPlaybackBar`, and Event Log sync.
- **`#190`** — Almanac Canvas 2D integrated pitch plate renderer (`pitchCanvasRenderer.ts`).
- **`#191`** — Web Worker `gifenc` encoder (`gifEncoder.worker.ts`), `gifExport.ts`, and `ExportGifDialog.tsx`.
- **`#192`** — Playwright E2E coverage (`visualize-gif.spec.ts`) and verification.

### Phase 2 — StatsBomb 360 Players, Bidirectional Jersey Numbers & Camera Cone
- **`#193`** — Backend event/possession filtering on `GET /api/v1/soccer/frames/` (`limit <= 5000`) and new `GET /api/v1/soccer/frames/shots` endpoint joining `ShotFreezeFrame`, `Lineup.jersey_number`, and `Player.name`.
- **`#194`** — `Solid vs Ringed` 360 player layer (`pitchPlayers360.ts`, `PitchPlayers360Layer.tsx`), Canvas 2D mirror, toolbar & export toggles, and E2E coverage.

---

## 5. E2E Compatibility & Constraints
- Default arrival on `/match/$matchId/visualize` stays on **`Static`** mode with `#183`'s smart `Shot` default intact, keeping `frontend/tests/match.spec.ts` unchanged and passing.
- `PitchSvg` keeps its existing `viewBox="-3.5 -2.5 127 85"` when `topRail` and `bottomCaption` slots are omitted, expanding to `viewBox="-3.5 -4.2 127 92"` in `Animate` mode.
- Phase 2 must keep `backend/tests/test_architecture.py` (`api` imports only `core`) and `backend/tests/test_api_snapshots.py` passing.
- No new ingestion or database migrations are required for either phase.
