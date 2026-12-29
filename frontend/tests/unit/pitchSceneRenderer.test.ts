import { afterEach, describe, expect, test } from "bun:test"
import type { EventPublic } from "../../src/client"
import {
  buildBallTimeline,
  PITCH_LENGTH,
  PITCH_WIDTH,
  resolvePitchPoint,
  sampleTimelineAt,
} from "../../src/lib/pitchAnimation"
import { DARK_PALETTE, PAPER_PALETTE } from "../../src/lib/pitchPalette"
import {
  buildPlayerTimelineModel,
  DEFAULT_PLAYER_360_OPTIONS,
} from "../../src/lib/pitchPlayers360"
import {
  type Canvas2DContext,
  computePitchViewport,
  createPitchBackdropCache,
  createPitchSpatialIndex,
  drawAnimatedScene,
  drawPitchBackdrop,
  drawStaticScene,
  PITCH_STAGE_HEIGHT,
  PITCH_STAGE_PAD_X,
  PITCH_STAGE_PAD_Y,
  PITCH_STAGE_WIDTH,
  queryNearestEvent,
} from "../../src/lib/pitchSceneRenderer"

function makeEvent(overrides: Partial<EventPublic> = {}): EventPublic {
  return {
    id: overrides.id ?? "ev-1",
    statsbomb_id: overrides.statsbomb_id ?? "sb-1",
    match_id: overrides.match_id ?? "match-1",
    index: overrides.index ?? 1,
    period: overrides.period ?? 1,
    timestamp: overrides.timestamp ?? "00:12:00.000",
    minute: overrides.minute ?? 12,
    second: overrides.second ?? 0,
    type_name: overrides.type_name ?? "Pass",
    possession: overrides.possession ?? 10,
    play_pattern_name: overrides.play_pattern_name ?? "Regular Play",
    location_x: "location_x" in overrides ? overrides.location_x : 40,
    location_y: "location_y" in overrides ? overrides.location_y : 30,
    end_location_x:
      "end_location_x" in overrides ? overrides.end_location_x : 60,
    end_location_y:
      "end_location_y" in overrides ? overrides.end_location_y : 35,
    duration: "duration" in overrides ? overrides.duration : 1.0,
    under_pressure: overrides.under_pressure ?? null,
    off_camera: overrides.off_camera ?? null,
    out: overrides.out ?? null,
    team: overrides.team ?? "Home FC",
    player: overrides.player ?? "Granit Xhaka",
    player_id: overrides.player_id ?? "p-xhaka",
    pass_recipient: overrides.pass_recipient ?? null,
    possession_team_name: overrides.possession_team_name ?? "Home FC",
    shot_outcome: overrides.shot_outcome ?? null,
    shot_statsbomb_xg: overrides.shot_statsbomb_xg ?? null,
  }
}

interface MockCallRecord {
  op: string
  args: unknown[]
}

function createMockCtx() {
  const calls: MockCallRecord[] = []
  const record =
    (op: string) =>
    (...args: unknown[]) => {
      calls.push({ op, args })
    }

  const ctx = {
    fillStyle: "",
    strokeStyle: "",
    lineWidth: 1,
    lineCap: "butt",
    lineJoin: "miter",
    globalAlpha: 1,
    font: "",
    textAlign: "left",
    textBaseline: "alphabetic",
    save: record("save"),
    restore: record("restore"),
    translate: record("translate"),
    rotate: record("rotate"),
    beginPath: record("beginPath"),
    closePath: record("closePath"),
    moveTo: record("moveTo"),
    lineTo: record("lineTo"),
    quadraticCurveTo: record("quadraticCurveTo"),
    arc: record("arc"),
    rect: record("rect"),
    fillRect: record("fillRect"),
    strokeRect: record("strokeRect"),
    fill: record("fill"),
    stroke: record("stroke"),
    setLineDash: record("setLineDash"),
    fillText: record("fillText"),
    strokeText: record("strokeText"),
    drawImage: record("drawImage"),
    clearRect: record("clearRect"),
  }

  return { ctx: ctx as unknown as Canvas2DContext, calls }
}

function bruteForceNearest(
  events: EventPublic[],
  mirroredTeam: string | null,
  pitchX: number,
  pitchY: number,
  maxDistYds = 3.2,
): EventPublic | null {
  let closest: EventPublic | null = null
  let closestDistSq = maxDistYds * maxDistYds

  for (let i = events.length - 1; i >= 0; i -= 1) {
    const event = events[i]
    if (event.location_x == null || event.location_y == null) continue
    const [x, y] = resolvePitchPoint(
      event.location_x,
      event.location_y,
      mirroredTeam != null && event.team === mirroredTeam,
    )
    const dx = x - pitchX
    const dy = y - pitchY
    const distSq = dx * dx + dy * dy
    if (
      distSq <= closestDistSq &&
      (closest === null || distSq < closestDistSq)
    ) {
      closestDistSq = distSq
      closest = event
    }
  }

  return closest
}

function createSeededRandom(seed: number) {
  let state = seed >>> 0
  return () => {
    state = (1664525 * state + 1013904223) >>> 0
    return state / 0x100000000
  }
}

const originalOffscreenCanvas = globalThis.OffscreenCanvas

afterEach(() => {
  globalThis.OffscreenCanvas = originalOffscreenCanvas
})

describe("pitchSceneRenderer constants and viewport", () => {
  test("exports expected stage constants", () => {
    expect(PITCH_STAGE_PAD_X).toBe(3.5)
    expect(PITCH_STAGE_PAD_Y).toBe(2.5)
    expect(PITCH_STAGE_WIDTH).toBe(127)
    expect(PITCH_STAGE_HEIGHT).toBe(85)
  })

  test("computePitchViewport(1270, 850) produces scale 10 and maps pitch corners", () => {
    const viewport = computePitchViewport(1270, 850)
    expect(viewport.scale).toBe(10)
    expect(viewport.originX).toBe(0)
    expect(viewport.originY).toBe(0)
    expect(viewport.width).toBe(1270)
    expect(viewport.height).toBe(850)
    expect(viewport.px(0)).toBe(35)
    expect(viewport.py(0)).toBe(25)
    expect(viewport.px(PITCH_LENGTH)).toBe(1235)
    expect(viewport.py(PITCH_WIDTH)).toBe(825)
  })
})

describe("PitchSpatialIndex", () => {
  const sampleEvents = [
    makeEvent({
      id: "home-pass",
      team: "Home FC",
      location_x: 30,
      location_y: 25,
    }),
    makeEvent({
      id: "away-pass",
      team: "Away FC",
      location_x: 20,
      location_y: 10,
    }),
    makeEvent({
      id: "no-loc",
      team: "Home FC",
      location_x: null,
      location_y: null,
    }),
    makeEvent({
      id: "oob-1",
      team: "Home FC",
      location_x: -1,
      location_y: 81,
    }),
    makeEvent({
      id: "oob-2",
      team: "Home FC",
      location_x: 121,
      location_y: 40,
    }),
  ]

  test("hits home event within 3.2 yards and ignores null-location events", () => {
    const index = createPitchSpatialIndex(sampleEvents, "Away FC")
    expect(queryNearestEvent(index, 31, 24.5)?.id).toBe("home-pass")
    expect(queryNearestEvent(index, 30, 28.1)?.id).toBe("home-pass")
  })

  test("hits mirrored away event at resolved [120 - x, 80 - y] coordinates", () => {
    const index = createPitchSpatialIndex(sampleEvents, "Away FC")
    expect(queryNearestEvent(index, 100.5, 69.5)?.id).toBe("away-pass")
    expect(queryNearestEvent(index, 20, 10)).toBeNull()
  })

  test("returns null when query point is outside maxDistYds", () => {
    const index = createPitchSpatialIndex(sampleEvents, "Away FC")
    expect(queryNearestEvent(index, 60, 40, 3.2)).toBeNull()
    expect(queryNearestEvent(index, 34, 25, 3.2)).toBeNull()
  })

  test("clamps out-of-bounds coordinates (-1, 81) and (121, 40) without throwing", () => {
    const index = createPitchSpatialIndex(sampleEvents, "Away FC")
    expect(queryNearestEvent(index, -1, 81)?.id).toBe("oob-1")
    expect(queryNearestEvent(index, 121, 40)?.id).toBe("oob-2")
    expect(queryNearestEvent(index, -50, 150)).toBeNull()
  })

  test("matches brute-force nearest search across 2,000 events and 50 random queries", () => {
    const rand = createSeededRandom(42)
    const events: EventPublic[] = []
    for (let i = 0; i < 2000; i += 1) {
      const hasNull = i % 17 === 0
      events.push(
        makeEvent({
          id: `ev-${i}`,
          index: i,
          team: i % 2 === 0 ? "Home FC" : "Away FC",
          location_x: hasNull ? null : rand() * 124 - 2,
          location_y: hasNull ? null : rand() * 84 - 2,
        }),
      )
    }

    const index = createPitchSpatialIndex(events, "Away FC")
    for (let q = 0; q < 50; q += 1) {
      const qx = rand() * 126 - 3
      const qy = rand() * 86 - 3
      const actual = queryNearestEvent(index, qx, qy, 3.2)
      const expected = bruteForceNearest(events, "Away FC", qx, qy, 3.2)
      expect(actual?.id ?? null).toBe(expected?.id ?? null)
    }
  })

  test("favors later (top-drawn) event on exact distance ties", () => {
    const tiedEvents = [
      makeEvent({ id: "early", location_x: 50, location_y: 40 }),
      makeEvent({ id: "late", location_x: 50, location_y: 40 }),
    ]
    const index = createPitchSpatialIndex(tiedEvents, null)
    expect(queryNearestEvent(index, 50, 40)?.id).toBe("late")
  })
})

describe("drawPitchBackdrop caching", () => {
  test("reuses cached OffscreenCanvas bitmap for identical viewport/palette and rebuilds on change", () => {
    const createdCanvases: Array<{ width: number; height: number }> = []
    const offscreenCalls: MockCallRecord[][] = []

    globalThis.OffscreenCanvas = class MockOffscreenCanvas {
      width: number
      height: number
      private mock: ReturnType<typeof createMockCtx>

      constructor(width: number, height: number) {
        this.width = width
        this.height = height
        this.mock = createMockCtx()
        createdCanvases.push({ width, height })
        offscreenCalls.push(this.mock.calls)
      }

      getContext() {
        return this.mock.ctx
      }
    } as unknown as typeof OffscreenCanvas

    const cache = createPitchBackdropCache()
    const viewport = computePitchViewport(1270, 850)
    const { ctx, calls } = createMockCtx()

    drawPitchBackdrop(ctx, viewport, PAPER_PALETTE, cache)
    expect(createdCanvases.length).toBe(1)
    expect(calls.filter((c) => c.op === "drawImage").length).toBe(1)
    expect(calls.filter((c) => c.op === "fillRect").length).toBe(0)
    expect(offscreenCalls[0].filter((c) => c.op === "fillRect").length).toBe(13)

    drawPitchBackdrop(ctx, viewport, PAPER_PALETTE, cache)
    expect(createdCanvases.length).toBe(1)
    expect(calls.filter((c) => c.op === "drawImage").length).toBe(2)

    drawPitchBackdrop(ctx, viewport, DARK_PALETTE, cache)
    expect(createdCanvases.length).toBe(2)
    expect(calls.filter((c) => c.op === "drawImage").length).toBe(3)

    const resizedViewport = computePitchViewport(635, 425)
    drawPitchBackdrop(ctx, resizedViewport, DARK_PALETTE, cache)
    expect(createdCanvases.length).toBe(3)
    expect(calls.filter((c) => c.op === "drawImage").length).toBe(4)
  })

  test("falls back to direct drawing when OffscreenCanvas and document are unavailable", () => {
    // @ts-expect-error simulating Bun environment without OffscreenCanvas
    globalThis.OffscreenCanvas = undefined

    const cache = createPitchBackdropCache()
    const viewport = computePitchViewport(1270, 850)
    const { ctx, calls } = createMockCtx()

    drawPitchBackdrop(ctx, viewport, PAPER_PALETTE, cache)
    expect(calls.filter((c) => c.op === "drawImage").length).toBe(0)
    expect(calls.filter((c) => c.op === "fillRect").length).toBe(13)
  })
})

describe("drawStaticScene and drawAnimatedScene", () => {
  test("drawStaticScene renders shots, goals, carries, extra teams, selection, and hover rings", () => {
    // @ts-expect-error simulating environment without OffscreenCanvas
    globalThis.OffscreenCanvas = undefined

    const events: EventPublic[] = [
      makeEvent({
        id: "carry-1",
        type_name: "Carry",
        team: "Home FC",
        location_x: 30,
        location_y: 25,
        end_location_x: 50,
        end_location_y: 28,
      }),
      makeEvent({
        id: "shot-1",
        type_name: "Shot",
        team: "Away FC",
        location_x: 102,
        location_y: 40,
        end_location_x: 120,
        end_location_y: 38,
        shot_outcome: "Goal",
        shot_statsbomb_xg: 0.42,
      }),
      makeEvent({
        id: "pass-extra",
        type_name: "Pass",
        team: "Third FC",
        location_x: 60,
        location_y: 50,
        end_location_x: 75,
        end_location_y: 45,
      }),
    ]

    const { ctx, calls } = createMockCtx()
    const viewport = computePitchViewport(1270, 850)

    drawStaticScene(ctx, viewport, events, {
      palette: PAPER_PALETTE,
      homeTeam: "Home FC",
      awayTeam: "Away FC",
      mirroredTeam: "Away FC",
      selectedEventId: "shot-1",
      hoveredEventId: "carry-1",
    })

    expect(calls.some((c) => c.op === "setLineDash")).toBe(true)
    expect(calls.some((c) => c.op === "rotate")).toBe(true)
    expect(calls.filter((c) => c.op === "arc").length).toBeGreaterThan(4)
    expect(calls.filter((c) => c.op === "rect").length).toBeGreaterThanOrEqual(
      2,
    )
  })

  test("drawAnimatedScene renders camera cone, motion tails, GK badges, trails, shot pulse, ball, and actor tag", () => {
    // @ts-expect-error simulating environment without OffscreenCanvas
    globalThis.OffscreenCanvas = undefined

    const events: EventPublic[] = [
      makeEvent({
        id: "pass-1",
        index: 1,
        type_name: "Pass",
        team: "Home FC",
        player: "Granit Xhaka",
        player_id: "p-1",
        location_x: 60,
        location_y: 40,
        end_location_x: 92,
        end_location_y: 38,
        duration: 1.0,
      }),
      makeEvent({
        id: "carry-1",
        index: 2,
        type_name: "Carry",
        team: "Home FC",
        player: "Florian Wirtz",
        player_id: "p-2",
        location_x: 92,
        location_y: 38,
        end_location_x: 102,
        end_location_y: 40,
        duration: 0.8,
      }),
      makeEvent({
        id: "shot-1",
        index: 3,
        type_name: "Shot",
        team: "Home FC",
        player: "Florian Wirtz",
        player_id: "p-2",
        location_x: 102,
        location_y: 40,
        end_location_x: 120,
        end_location_y: 39,
        shot_outcome: "Goal",
        shot_statsbomb_xg: 0.55,
      }),
    ]

    const framesByEventId = {
      "pass-1": {
        visible_area: [50, 10, 118, 10, 118, 70, 50, 70],
        freeze_frame: [
          {
            location: [60, 40] as [number, number],
            teammate: true,
            actor: true,
            keeper: false,
          },
          {
            location: [92, 38] as [number, number],
            teammate: true,
            actor: false,
            keeper: false,
          },
          {
            location: [116, 40] as [number, number],
            teammate: false,
            actor: false,
            keeper: true,
          },
        ],
      },
      "carry-1": {
        visible_area: [60, 10, 120, 10, 120, 70, 60, 70],
        freeze_frame: [
          {
            location: [92, 38] as [number, number],
            teammate: true,
            actor: true,
            keeper: false,
          },
          {
            location: [117, 40] as [number, number],
            teammate: false,
            actor: false,
            keeper: true,
          },
        ],
      },
      "shot-1": {
        visible_area: [70, 10, 120, 10, 120, 70, 70, 70],
        freeze_frame: [
          {
            location: [102, 40] as [number, number],
            teammate: true,
            actor: true,
            keeper: false,
          },
          {
            location: [117, 39] as [number, number],
            teammate: false,
            actor: false,
            keeper: true,
          },
        ],
      },
    }

    const timeline = buildBallTimeline(events, "Away FC", { framesByEventId })
    const playerModel = buildPlayerTimelineModel(timeline, "Home FC")
    const sample = sampleTimelineAt(timeline, timeline.totalDurationMs - 40)
    expect(sample).not.toBeNull()

    const { ctx, calls } = createMockCtx()
    const viewport = computePitchViewport(1270, 850)

    drawAnimatedScene(ctx, viewport, timeline, sample!, {
      palette: PAPER_PALETTE,
      homeTeam: "Home FC",
      trailStyle: "fading",
      playerModel,
      playerOptions: DEFAULT_PLAYER_360_OPTIONS,
    })

    expect(calls.some((c) => c.op === "fill" && c.args[0] === "evenodd")).toBe(
      true,
    )
    expect(calls.some((c) => c.op === "quadraticCurveTo")).toBe(true)
    expect(calls.some((c) => c.op === "fillText" && c.args[0] === "GK")).toBe(
      true,
    )
    expect(
      calls.some((c) => c.op === "fillText" && c.args[0] === "Wirtz"),
    ).toBe(true)
    expect(
      calls.some((c) => c.op === "strokeText" && c.args[0] === "Wirtz"),
    ).toBe(true)
    expect(calls.some((c) => c.op === "setLineDash")).toBe(true)
  })
})
