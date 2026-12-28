# Visualizer Ball Animation, 360 Players & GIF Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add interactive ball-movement playback (`Static | Animate`), integrated top team rails & bottom event caption bar, client-side animated GIF export, and (Phase 2) StatsBomb 360 / shot-freeze-frame teammates, defenders & camera-cone overlays using the **`Solid vs Ringed`** encoding to the Almanac Pitch Visualizer (`/match/$matchId/visualize`).

**Architecture:** A single pure-TypeScript trajectory engine (`frontend/src/lib/pitchAnimation.ts`) converts any ordered `EventPublic[]` list into normalized pitch coordinates (respecting the existing 180° away-team mirror transform), segments with clamped durations, explicit non-contiguous `cut` markers, and reserved optional `frame360` / `shotFreezeFrame` hooks. Live SVG playback drives an integrated pitch plate (`viewBox="-3.5 -4.2 127 92"`) with top team rails and a bottom event caption bar (zero floating dark pills over the turf), synced with the Almanac Event Log. GIF export reuses the exact same timeline inside a Canvas 2D renderer (`frontend/src/lib/pitchCanvasRenderer.ts`) and encodes frames off the main thread in a Web Worker using `gifenc`. Phase 2 adds event/possession filtering to `/api/v1/soccer/frames/` plus a `/frames/shots` endpoint and layers `Solid vs Ringed` 360 players, Hungarian bipartite matching, bidirectional jersey-number propagation, camera cone masking, and motion tails cleanly onto both SVG playback and Canvas 2D GIF export.

**Tech Stack:** React 19, TypeScript, Tailwind CSS v4 (Almanac tokens), SVG, HTML5 Canvas 2D, Web Worker, `gifenc`, FastAPI / SQLModel (Phase 2 only), Bun unit tests, Pytest (Phase 2), Playwright E2E

**Spec:** `docs/superpowers/specs/2026-12-28-visualizer-ball-gif-design.md`

**Depends On:** Almanac Pitch Visualizer (`#183`, merged via `PR #187`)

---

## Global Constraints

- **Phase 1:** Build exclusively on existing `EventPublic` and `LineupPublic` fields — zero backend schema or API changes.
- **Phase 2:** Expose only already-ingested `Frame360` and `ShotFreezeFrame` tables with `Lineup.jersey_number` — zero new ingestion or DB migrations; keep `backend/tests/test_architecture.py` (`api` imports only `core`) and `backend/tests/test_api_snapshots.py` passing.
- Consume Almanac semantic CSS tokens (`--pitch-bg`, `--pitch-band`, `--pitch-frame`, `--pitch-line`, `--team-home`, `--team-away`, `--background`, `--foreground`, `--muted-foreground`, `--border`, `--primary`); Canvas resolves calibrated Paper / Ink Dark palettes matching `frontend/src/index.css`.
- Default Visualize view mode remains `Static` with `#183`'s smart `Shot` default intact so existing Playwright specs (`frontend/tests/match.spec.ts`) remain 100% green.
- Unit tests live under `frontend/tests/unit/*.test.ts` (excluded by `frontend/tsconfig.build.json`) and run via `cd frontend && bun test tests/unit`.
- **Toolchain notes:** `gifenc@1.0.3` ships without bundled `.d.ts` files, so provide `frontend/src/types/gifenc.d.ts`. `frontend/tsconfig.json` uses `"lib": ["ES2020", "DOM", "DOM.Iterable"]` (no `WebWorker` lib), so type worker scope via a `globalThis` interface cast rather than `DedicatedWorkerGlobalScope`.
- GIF export guardrails: soft warning above `60` plottable events; hard cap at `150` plottable events.

## Review Focus

1. **Cross-team turnovers under 180° away mirroring:** Team B's `[120 - x, 80 - y]` must align continuously with Team A's `[x, y]` for ball and (Phase 2) 360 player coordinates. Pinned by `pitchAnimation.test.ts` and `pitchPlayers360.test.ts`.
2. **Non-spatial events in a sequence:** Events with `location_x == null || location_y == null` are skipped without stalling playback or crashing the timeline. Pinned by `pitchAnimation.test.ts`.
3. **Non-contiguous filtered sets (`All Shots`, gaps, period breaks):** `index` gap `> 2` or `period` change sets `isCut: true`, resets trails, and bounds bidirectional jersey propagation windows. Pinned by `pitchAnimation.test.ts` and `pitchPlayers360.test.ts`.
4. **Large unfiltered match selections (~4,000 events):** Live `Animate` mode stays bounded (`fading`/`active` trail windows); `Export GIF` enforces `60` warn / `150` cap thresholds cleanly. Pinned by `gifExport.test.ts`.
5. **Cancellation, filter change, and unmount cleanup:** Canceling an export, closing the dialog, or changing `matchId`/filters terminates the Web Worker and revokes object URLs (`URL.revokeObjectURL`). Pinned by `gifExport.test.ts`.

---

## Phase 1: Core Ball Animation, Integrated Pitch Plate & GIF Export

### Task 1 (`#188`): Ball Trajectory & Timeline Interpolation Engine

**Files:**
- Create: `frontend/src/lib/pitchAnimation.ts`
- Test: `frontend/tests/unit/pitchAnimation.test.ts`

**Interfaces:**
- Consumes: `EventPublic` from `@/client`
- Produces:
  - `export type TrailStyle = "fading" | "full" | "active"`
  - `export const PITCH_LENGTH = 120` / `export const PITCH_WIDTH = 80`
  - `export interface Frame360Snapshot { visible_area: number[]; freeze_frame: Array<{ location: [number, number]; teammate: boolean; actor: boolean; keeper: boolean }> }`
  - `export interface ShotFreezePlayer { player_id: string | null; player_name: string | null; jersey_number: number | null; location_x: number; location_y: number; is_teammate: boolean; is_keeper: boolean }`
  - `export interface BallSegment { event: EventPublic; eventIndex: number; mirror: boolean; startX: number; startY: number; endX: number; endY: number; hasTravel: boolean; isCut: boolean; startTimeMs: number; endTimeMs: number; durationMs: number; frame360?: Frame360Snapshot | null; shotFreezeFrame?: ShotFreezePlayer[] | null }`
  - `export interface BallTimeline { segments: BallSegment[]; totalDurationMs: number; plottableCount: number; skippedCount: number }`
  - `export interface TimelineSample { segment: BallSegment; segmentIndex: number; progress: number; rawProgress: number; ballX: number; ballY: number }`
  - `export function resolvePitchPoint(x: number, y: number, mirror: boolean): [number, number]`
  - `export function clampSegmentDurationMs(event: Pick<EventPublic, "type_name" | "duration">): number`
  - `export function buildBallTimeline(events: EventPublic[], mirroredTeam: string | null, options?: { framesByEventId?: Record<string, Frame360Snapshot>; shotFramesByEventId?: Record<string, ShotFreezePlayer[]> }): BallTimeline`
  - `export function sampleTimelineAt(timeline: BallTimeline, timeMs: number): TimelineSample | null`
  - `export function getCutWindowStart(timeline: BallTimeline, segmentIndex: number): number`

- [ ] **Step 1: Write failing unit tests in `frontend/tests/unit/pitchAnimation.test.ts`**
- [ ] **Step 2: Run `cd frontend && bun test tests/unit/pitchAnimation.test.ts` (expect FAIL)**
- [ ] **Step 3: Implement `frontend/src/lib/pitchAnimation.ts`**
- [ ] **Step 4: Run `cd frontend && bun test tests/unit/pitchAnimation.test.ts && bun run lint` (expect PASS)**
- [ ] **Step 5: Commit**

---

### Task 2 (`#189`): Interactive Playback Layer, Integrated Pitch Plate & Transport Bar

**Files:**
- Modify: `frontend/src/components/Pitch/PitchSvg.tsx`
- Create: `frontend/src/components/Pitch/PitchAnimationLayer.tsx`
- Create: `frontend/src/components/Pitch/PitchPlaybackBar.tsx`
- Modify: `frontend/src/routes/_layout/match/$matchId/visualize.tsx`

- [ ] **Step 1: Extend `PitchSvg.tsx` with optional `topRail` and `bottomCaption` SVG slots (`viewBox="-3.5 -4.2 127 92"` when provided; unchanged default `viewBox="-3.5 -2.5 127 85"` otherwise)**
- [ ] **Step 2: Create `PitchAnimationLayer.tsx` exporting `PitchAnimationLayer`, `PitchTopRails`, and `PitchBottomCaption`**
- [ ] **Step 3: Create `PitchPlaybackBar.tsx`**
- [ ] **Step 4: Wire `Static | Animate`, `readLineups` jersey lookup, integrated pitch plate, `requestAnimationFrame` loop, and bidirectional Event Log seek/highlight into `visualize.tsx`**
- [ ] **Step 5: Run `cd frontend && bun run lint && bun run build` (expect exit 0)**
- [ ] **Step 6: Commit**

---

### Task 3 (`#190`): Almanac Canvas 2D Integrated Pitch Plate Renderer

**Files:**
- Create: `frontend/src/lib/pitchCanvasRenderer.ts`
- Test: `frontend/tests/unit/pitchCanvasRenderer.test.ts`

- [ ] **Step 1: Write failing unit tests in `frontend/tests/unit/pitchCanvasRenderer.test.ts`**
- [ ] **Step 2: Run `cd frontend && bun test tests/unit/pitchCanvasRenderer.test.ts` (expect FAIL)**
- [ ] **Step 3: Implement `frontend/src/lib/pitchCanvasRenderer.ts` matching `PitchSvg.tsx` geometry 1:1 (`FRAME_PAD_X = 3.5`, `FRAME_PAD_TOP = 4.2`, `FRAME_PAD_BOT = 7.8`, top team rails, bottom caption bar, optional header)**
- [ ] **Step 4: Run `cd frontend && bun test tests/unit/pitchCanvasRenderer.test.ts && bun run lint && bun run build` (expect PASS)**
- [ ] **Step 5: Commit**

---

### Task 4 (`#191`): Web Worker `gifenc` Encoder & Export GIF Dialog

**Files:**
- Modify: `frontend/package.json` & `bun.lock` (`gifenc` installed)
- Create: `frontend/src/types/gifenc.d.ts`
- Create: `frontend/src/workers/gifEncoder.worker.ts`
- Create: `frontend/src/lib/gifExport.ts`
- Create: `frontend/src/components/Pitch/ExportGifDialog.tsx`
- Modify: `frontend/src/routes/_layout/match/$matchId/visualize.tsx`
- Test: `frontend/tests/unit/gifExport.test.ts`

- [ ] **Step 1: Write failing unit tests in `frontend/tests/unit/gifExport.test.ts` (60/150 guardrails, `GIF89a` bytes + `0x3B` trailer, cancellation cleanup)**
- [ ] **Step 2: Run `cd frontend && bun test tests/unit/gifExport.test.ts` (expect FAIL)**
- [ ] **Step 3: Implement `gifenc.d.ts`, `gifEncoder.worker.ts`, `gifExport.ts`, `ExportGifDialog.tsx`, and wire into `visualize.tsx`**
- [ ] **Step 4: Run `cd frontend && bun test tests/unit && bun run lint && bun run build` (expect PASS)**
- [ ] **Step 5: Commit**

---

### Task 5 (`#192`): Phase 1 Playwright E2E Coverage & Full Verification

**Files:**
- Create: `frontend/tests/visualize-gif.spec.ts`

- [ ] **Step 1: Write `frontend/tests/visualize-gif.spec.ts` matching `match.spec.ts` skip/seed conventions**
- [ ] **Step 2: Run `cd frontend && bun test tests/unit && bun run lint && bun run build` (and `bash ./scripts/e2e.sh tests/match.spec.ts tests/visualize-gif.spec.ts` when Docker stack is available)**
- [ ] **Step 3: Commit**

---

## Phase 2: StatsBomb 360 Players, Bidirectional Jersey Numbers & Camera Cone (`Solid vs Ringed`)

### Task 6 (`#193`): Backend 360 Frame Filtering & Shot Freeze Frame Endpoint

**Files:**
- Modify: `backend/app/core/models/frame360.py`, `backend/app/api/repositories/frame360.py`, `backend/app/api/services/frame360.py`, `backend/app/api/routes/frame360.py`
- Modify: `backend/tests/api/routes/test_soccer.py`
- Update: `backend/tests/snapshots/frames.json` and `backend/tests/snapshots/openapi.json` (via `UPDATE_SNAPSHOTS=1` + `docker compose cp` per `test_api_snapshots.py`)
- Regenerate: `frontend/src/client/` via `bash ./scripts/generate-client.sh`

- [ ] **Step 1: Add failing API tests for `possession`, `event_ids`, `limit=5000`, and `GET /api/v1/soccer/frames/shots`**
- [ ] **Step 2: Implement schemas, repo queries, service methods, and routes (keeping `api` importing only `core`)**
- [ ] **Step 3: Update snapshots, run `test_soccer.py`, `test_architecture.py`, `test_api_snapshots.py`, regenerate frontend client**
- [ ] **Step 4: Commit**

---

### Task 7 (`#194`): `Solid vs Ringed` 360 Player Layer, Hungarian Matcher, Bidirectional Jersey Pinning & Camera Cone

**Files:**
- Create: `frontend/src/lib/pitchPlayers360.ts`
- Test: `frontend/tests/unit/pitchPlayers360.test.ts`
- Create: `frontend/src/components/Pitch/PitchPlayers360Layer.tsx`
- Modify: `frontend/src/lib/pitchCanvasRenderer.ts`, `frontend/src/routes/_layout/match/$matchId/visualize.tsx`, `frontend/src/components/Pitch/ExportGifDialog.tsx`, `frontend/tests/visualize-gif.spec.ts`

- [ ] **Step 1: Write failing unit tests for Hungarian matching, speed cap (`12 yd/s`), bidirectional jersey propagation, `isCut` boundaries, and 100% shot-freeze-frame ID labeling**
- [ ] **Step 2: Implement `frontend/src/lib/pitchPlayers360.ts`**
- [ ] **Step 3: Create `PitchPlayers360Layer.tsx` and mirror identical `Solid vs Ringed` drawing + camera cone + motion tails in `pitchCanvasRenderer.ts`**
- [ ] **Step 4: Wire `360 Players`, `Camera cone`, `Motion tails`, and `Interpolate motion` toggles into `visualize.tsx` & `ExportGifDialog.tsx` + extend `visualize-gif.spec.ts`**
- [ ] **Step 5: Run full unit, lint, build, and Playwright E2E checks**
- [ ] **Step 6: Commit**
