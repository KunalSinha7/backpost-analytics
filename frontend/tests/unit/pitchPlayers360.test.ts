import { describe, expect, test } from "bun:test"
import type { EventPublic } from "@/client"
import {
  buildBallTimeline,
  type Frame360Snapshot,
  type ShotFreezePlayer,
  sampleTimelineAt,
} from "@/lib/pitchAnimation"
import {
  buildPlayerTimelineModel,
  DEFAULT_PLAYER_360_OPTIONS,
  resolveFrame360Mirror,
  samplePlayersAt,
  solveMinCostAssignment,
} from "@/lib/pitchPlayers360"

function makeEvent(
  overrides: Partial<EventPublic> & { id: string; index: number },
): EventPublic {
  return {
    statsbomb_id: overrides.id,
    match_id: "match-1",
    period: 1,
    timestamp: `00:00:0${overrides.index}.000`,
    minute: 0,
    second: overrides.index,
    type_name: "Pass",
    possession: 1,
    play_pattern_name: "Regular Play",
    team: "Home FC",
    possession_team_name: "Home FC",
    player: "Home Nine",
    player_id: "p-home-9",
    pass_recipient: null,
    location_x: 50,
    location_y: 40,
    end_location_x: 60,
    end_location_y: 40,
    duration: 1.0,
    under_pressure: false,
    off_camera: false,
    out: false,
    ...overrides,
  }
}

describe("solveMinCostAssignment", () => {
  test("finds optimal assignment on rectangular and square matrices", () => {
    const square = [
      [9, 2, 7, 8],
      [6, 4, 3, 7],
      [5, 8, 1, 8],
      [7, 6, 9, 4],
    ]
    const assignment = solveMinCostAssignment(square)
    expect(assignment).toEqual([1, 0, 2, 3])
    const total = assignment.reduce(
      (sum, col, row) => sum + square[row][col],
      0,
    )
    expect(total).toBe(13)

    const rect = [
      [1, 10, 10],
      [10, 2, 10],
    ]
    expect(solveMinCostAssignment(rect)).toEqual([0, 1])

    const tall = [
      [10, 1],
      [2, 10],
      [5, 5],
    ]
    const tallResult = solveMinCostAssignment(tall)
    expect(tallResult[0]).toBe(1)
    expect(tallResult[1]).toBe(0)
    expect(tallResult[2]).toBe(-1)
  })

  test("terminates cleanly on tall matrices with rows >= cols + 2 and all-zero costs", () => {
    const allZeroTall = [
      [0, 0],
      [0, 0],
      [0, 0],
      [0, 0],
    ]
    const zeroResult = solveMinCostAssignment(allZeroTall)
    expect(zeroResult).toHaveLength(4)
    expect(zeroResult.filter((col) => col !== -1)).toHaveLength(2)

    const dropMatrix = Array.from({ length: 15 }, (_, r) =>
      Array.from({ length: 13 }, (_, c) => (r === c ? 0 : 10)),
    )
    const dropResult = solveMinCostAssignment(dropMatrix)
    expect(dropResult).toHaveLength(15)
    for (let i = 0; i < 13; i += 1) {
      expect(dropResult[i]).toBe(i)
    }
    expect(dropResult[13]).toBe(-1)
    expect(dropResult[14]).toBe(-1)
  })
})

describe("pitchPlayers360", () => {
  test("handles dropping player counts across frames without hanging", () => {
    const counts = [15, 13, 11]
    const framesByEventId: Record<string, Frame360Snapshot> = {}
    const events = counts.map((count, idx) => {
      const id = `drop-${idx}`
      framesByEventId[id] = {
        visible_area: [20, 80, 35, 10, 100, 10, 115, 80, 20, 80],
        freeze_frame: Array.from({ length: count }, (_, p) => ({
          location: [40 + (p % 5) * 6, 20 + Math.floor(p / 5) * 10] as [
            number,
            number,
          ],
          teammate: p < 8,
          actor: p === 0,
          keeper: false,
        })),
      }
      return makeEvent({ id, index: idx + 1, possession: 22 })
    })

    const timeline = buildBallTimeline(events, "Away FC", { framesByEventId })
    const model = buildPlayerTimelineModel(timeline, "Home FC")
    expect(model.frames).toHaveLength(3)
    expect(model.frames[0].nextMatchesByCurr.size).toBe(13)
    expect(model.frames[1].nextMatchesByCurr.size).toBe(11)
  })
  test("mirrors away coordinates and preserves isHome across turnover", () => {
    const events = [
      makeEvent({
        id: "e1",
        index: 1,
        team: "Home FC",
        possession_team_name: "Home FC",
        player: "Home Nine",
        player_id: "p-home-9",
        location_x: 60,
        location_y: 40,
        end_location_x: 70,
        end_location_y: 40,
      }),
      makeEvent({
        id: "e2",
        index: 2,
        team: "Away FC",
        possession_team_name: "Away FC",
        player: "Away Four",
        player_id: "p-away-4",
        location_x: 50,
        location_y: 40,
        end_location_x: 45,
        end_location_y: 35,
      }),
    ]

    const framesByEventId: Record<string, Frame360Snapshot> = {
      e1: {
        visible_area: [20, 10, 100, 10, 100, 70, 20, 70],
        freeze_frame: [
          { location: [60, 40], teammate: true, actor: true, keeper: false },
          { location: [70, 40], teammate: false, actor: false, keeper: false },
        ],
      },
      e2: {
        visible_area: [20, 10, 100, 10, 100, 70, 20, 70],
        freeze_frame: [
          { location: [50, 40], teammate: true, actor: true, keeper: false },
          { location: [60, 40], teammate: false, actor: false, keeper: false },
        ],
      },
    }

    const timeline = buildBallTimeline(events, "Away FC", { framesByEventId })
    const model = buildPlayerTimelineModel(timeline, "Home FC", {
      "p-home-9": 9,
      "p-away-4": 4,
    })

    const s1 = sampleTimelineAt(timeline, 10)!
    const p1 = samplePlayersAt(model, s1, {
      ...DEFAULT_PLAYER_360_OPTIONS,
      interpolateMotion: false,
    })
    expect(p1.source).toBe("360")
    expect(p1.players.find((p) => p.isActor)?.isHome).toBe(true)
    expect(p1.players.find((p) => p.isActor)?.opacity).toBe(1)
    expect(p1.players.find((p) => !p.isActor)?.isHome).toBe(false)
    expect(p1.players.find((p) => !p.isActor)?.opacity).toBeLessThan(1)

    const s2 = sampleTimelineAt(
      timeline,
      timeline.segments[1].startTimeMs + 10,
    )!
    const p2 = samplePlayersAt(model, s2, {
      ...DEFAULT_PLAYER_360_OPTIONS,
      interpolateMotion: false,
    })
    const awayActor = p2.players.find((p) => p.isActor)!
    expect(awayActor.isHome).toBe(false)
    expect(awayActor.x).toBeCloseTo(70, 4)
    expect(awayActor.y).toBeCloseTo(40, 4)
    expect(awayActor.opacity).toBe(1)
    const homeDefender = p2.players.find((p) => !p.isActor)!
    expect(homeDefender.isHome).toBe(true)
    expect(homeDefender.x).toBeCloseTo(60, 4)
    expect(homeDefender.y).toBeCloseTo(40, 4)
  })

  test("groups matching by team and keeper role and caps speed at 12 yd/s", () => {
    const events = [
      makeEvent({
        id: "e1",
        index: 1,
        duration: 0.5,
        player_id: "h9",
      }),
      makeEvent({
        id: "e2",
        index: 2,
        duration: 0.5,
        player_id: "h9",
      }),
    ]
    const framesByEventId: Record<string, Frame360Snapshot> = {
      e1: {
        visible_area: [],
        freeze_frame: [
          { location: [10, 40], teammate: true, actor: false, keeper: true },
          { location: [12, 40], teammate: true, actor: false, keeper: false },
          { location: [50, 20], teammate: false, actor: false, keeper: false },
        ],
      },
      e2: {
        visible_area: [],
        freeze_frame: [
          { location: [11, 40], teammate: true, actor: false, keeper: true },
          { location: [12, 40], teammate: true, actor: false, keeper: false },
          { location: [85, 20], teammate: false, actor: false, keeper: false },
        ],
      },
    }

    const timeline = buildBallTimeline(events, "Away FC", { framesByEventId })
    const model = buildPlayerTimelineModel(timeline, "Home FC")

    const mid = sampleTimelineAt(
      timeline,
      timeline.segments[0].durationMs * 0.5,
    )!
    const frame = samplePlayersAt(model, mid, DEFAULT_PLAYER_360_OPTIONS)
    const keepers = frame.players.filter((p) => p.isKeeper)
    expect(keepers).toHaveLength(1)
    expect(keepers[0].x).toBeCloseTo(10.5, 2)
    expect(keepers[0].opacity).toBe(1)

    const awayDots = frame.players.filter((p) => !p.isHome)
    expect(awayDots).toHaveLength(2)
    for (const dot of awayDots) {
      expect(dot.opacity).toBeLessThan(0.8)
    }
  })

  test("propagates actor and recipient jerseys bidirectionally within a cut window only", () => {
    const events = [
      makeEvent({
        id: "e1",
        index: 1,
        type_name: "Carry",
        player: "Home Eight",
        player_id: "h8",
        pass_recipient: null,
        location_x: 40,
        location_y: 40,
        end_location_x: 41,
        end_location_y: 40,
      }),
      makeEvent({
        id: "e2",
        index: 2,
        type_name: "Pass",
        player: "Home Eight",
        player_id: "h8",
        pass_recipient: "Home Eleven",
        location_x: 41,
        location_y: 40,
        end_location_x: 55,
        end_location_y: 30,
      }),
      makeEvent({
        id: "e3",
        index: 10,
        type_name: "Carry",
        player: "Home Ten",
        player_id: "h10",
        location_x: 41,
        location_y: 40,
        end_location_x: 42,
        end_location_y: 40,
      }),
    ]

    const framesByEventId: Record<string, Frame360Snapshot> = {
      e1: {
        visible_area: [],
        freeze_frame: [
          { location: [40, 40], teammate: true, actor: true, keeper: false },
          { location: [55, 30], teammate: true, actor: false, keeper: false },
          { location: [70, 60], teammate: true, actor: false, keeper: false },
        ],
      },
      e2: {
        visible_area: [],
        freeze_frame: [
          { location: [41, 40], teammate: true, actor: true, keeper: false },
          { location: [55, 30], teammate: true, actor: false, keeper: false },
          { location: [70, 60], teammate: true, actor: false, keeper: false },
        ],
      },
      e3: {
        visible_area: [],
        freeze_frame: [
          { location: [41, 40], teammate: true, actor: true, keeper: false },
        ],
      },
    }

    const timeline = buildBallTimeline(events, "Away FC", { framesByEventId })
    const model = buildPlayerTimelineModel(
      timeline,
      "Home FC",
      { h8: 8, h10: 10 },
      { "Home Eleven": 11 },
    )

    const s1 = sampleTimelineAt(timeline, 10)!
    const p1 = samplePlayersAt(model, s1, {
      ...DEFAULT_PLAYER_360_OPTIONS,
      interpolateMotion: false,
    })
    const numbers1 = p1.players
      .map((p) => p.jerseyNumber)
      .sort((a, b) => (a ?? 999) - (b ?? 999))
    expect(numbers1).toEqual([8, 11, null])

    const s2 = sampleTimelineAt(
      timeline,
      timeline.segments[1].startTimeMs + 10,
    )!
    const p2 = samplePlayersAt(model, s2, {
      ...DEFAULT_PLAYER_360_OPTIONS,
      interpolateMotion: false,
    })
    expect(p2.players.find((p) => p.jerseyNumber === 11)?.isRecipient).toBe(
      true,
    )

    const s3 = sampleTimelineAt(
      timeline,
      timeline.segments[2].startTimeMs + 10,
    )!
    const p3 = samplePlayersAt(model, s3, {
      ...DEFAULT_PLAYER_360_OPTIONS,
      interpolateMotion: false,
    })
    expect(p3.players).toHaveLength(1)
    expect(p3.players[0].jerseyNumber).toBe(10)
  })

  test("interpolates visible_area polygons with differing vertex counts", () => {
    const events = [
      makeEvent({ id: "e1", index: 1, duration: 1.0 }),
      makeEvent({ id: "e2", index: 2, duration: 1.0 }),
    ]
    const framesByEventId: Record<string, Frame360Snapshot> = {
      e1: {
        visible_area: [10, 10, 70, 10, 70, 70, 10, 70],
        freeze_frame: [],
      },
      e2: {
        visible_area: [20, 10, 50, 5, 80, 10, 80, 70, 50, 75, 20, 70],
        freeze_frame: [],
      },
    }

    const timeline = buildBallTimeline(events, "Away FC", { framesByEventId })
    const model = buildPlayerTimelineModel(timeline, "Home FC")
    const mid = sampleTimelineAt(
      timeline,
      timeline.segments[0].durationMs * 0.5,
    )!
    const sample = samplePlayersAt(model, mid, DEFAULT_PLAYER_360_OPTIONS)
    expect(sample.visibleArea).not.toBeNull()
    expect(sample.visibleArea!.length).toBe(48)

    const hidden = samplePlayersAt(model, mid, {
      ...DEFAULT_PLAYER_360_OPTIONS,
      showCameraCone: false,
    })
    expect(hidden.visibleArea).toBeNull()
  })

  test("falls back to shot_freeze_frame with full jersey numbers and no duplicate shooter", () => {
    const shotEvent = makeEvent({
      id: "shot-1",
      index: 10,
      type_name: "Shot",
      player: "Home Nine",
      player_id: "h9",
      location_x: 106,
      location_y: 40,
      end_location_x: 120,
      end_location_y: 38,
    })
    const shotFramesByEventId: Record<string, ShotFreezePlayer[]> = {
      "shot-1": [
        {
          player_id: "h9",
          player_name: "Home Nine",
          jersey_number: 9,
          location_x: 106,
          location_y: 40,
          is_teammate: true,
          is_keeper: false,
        },
        {
          player_id: "h7",
          player_name: "Home Seven",
          jersey_number: 7,
          location_x: 100,
          location_y: 28,
          is_teammate: true,
          is_keeper: false,
        },
        {
          player_id: "a1",
          player_name: "Away One",
          jersey_number: 1,
          location_x: 118,
          location_y: 40,
          is_teammate: false,
          is_keeper: true,
        },
      ],
    }

    const timeline = buildBallTimeline([shotEvent], "Away FC", {
      shotFramesByEventId,
    })
    const model = buildPlayerTimelineModel(timeline, "Home FC", { h9: 9 })
    const sample = samplePlayersAt(
      model,
      sampleTimelineAt(timeline, 100)!,
      DEFAULT_PLAYER_360_OPTIONS,
    )

    expect(sample.source).toBe("shot_freeze_frame")
    expect(sample.players).toHaveLength(3)
    expect(sample.players.find((p) => p.jerseyNumber === 9)?.isActor).toBe(true)
    expect(sample.players.find((p) => p.jerseyNumber === 7)?.isHome).toBe(true)
    expect(sample.players.find((p) => p.jerseyNumber === 1)?.isKeeper).toBe(
      true,
    )
    expect(sample.players.find((p) => p.jerseyNumber === 1)?.isHome).toBe(false)
  })

  test("unflips 180-degree inverted StatsBomb 360 frames while preserving teammate teams", () => {
    const events = [
      makeEvent({
        id: "carry",
        index: 277,
        team: "Away FC",
        possession_team_name: "Away FC",
        type_name: "Carry",
        location_x: 93.6,
        location_y: 76.4,
        end_location_x: 97.1,
        end_location_y: 77.7,
        duration: 1.05,
      }),
      makeEvent({
        id: "dribble",
        index: 278,
        team: "Away FC",
        possession_team_name: "Away FC",
        type_name: "Dribble",
        location_x: 97.1,
        location_y: 77.7,
        end_location_x: null,
        end_location_y: null,
        duration: 0,
      }),
    ]

    const framesByEventId: Record<string, Frame360Snapshot> = {
      carry: {
        visible_area: [68.6, 80, 64, 27.4, 85.1, 21.5, 113, 80, 68.6, 80],
        freeze_frame: [
          {
            location: [93.6, 76.4],
            teammate: true,
            actor: true,
            keeper: false,
          },
          {
            location: [95.0, 74.0],
            teammate: false,
            actor: false,
            keeper: false,
          },
        ],
      },
      dribble: {
        visible_area: [30.7, 55.7, 0.1, 0, 43.4, 0, 51.9, 48.5, 30.7, 55.7],
        freeze_frame: [
          {
            location: [23.4, 0.8],
            teammate: true,
            actor: true,
            keeper: false,
          },
          {
            location: [24.2, 4.1],
            teammate: false,
            actor: false,
            keeper: false,
          },
        ],
      },
    }

    const timeline = buildBallTimeline(events, "Away FC", { framesByEventId })
    expect(resolveFrame360Mirror(timeline.segments[0])).toBe(true)
    expect(resolveFrame360Mirror(timeline.segments[1])).toBe(false)

    const model = buildPlayerTimelineModel(timeline, "Home FC")
    const dribbleFrame = model.frames[1]
    const actor = dribbleFrame.players.find((p) => p.isActor)!
    const defender = dribbleFrame.players.find((p) => !p.isActor)!

    expect(actor.x).toBeLessThan(60)
    expect(actor.isHome).toBe(false)
    expect(defender.x).toBeLessThan(60)
    expect(defender.isHome).toBe(true)
    expect(dribbleFrame.visibleArea).not.toBeNull()
    for (let i = 0; i < dribbleFrame.visibleArea!.length; i += 2) {
      expect(dribbleFrame.visibleArea![i]).toBeLessThan(60)
    }
    expect(model.frames[0].nextMatchesByCurr.size).toBe(2)
  })
})
