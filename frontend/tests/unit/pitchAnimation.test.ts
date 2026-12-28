import { describe, expect, test } from "bun:test"
import type { EventPublic } from "../../src/client"
import {
  buildBallTimeline,
  clampSegmentDurationMs,
  getCutWindowStart,
  resolvePitchPoint,
  sampleTimelineAt,
} from "../../src/lib/pitchAnimation"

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
    team: overrides.team ?? "Bayer Leverkusen",
    player: overrides.player ?? "Granit Xhaka",
    player_id: overrides.player_id ?? "p-xhaka",
    pass_recipient: overrides.pass_recipient ?? null,
    possession_team_name: overrides.possession_team_name ?? "Bayer Leverkusen",
  }
}

describe("pitchAnimation", () => {
  test("resolves mirrored away coordinates continuously across turnover", () => {
    expect(resolvePitchPoint(88, 44, false)).toEqual([88, 44])
    expect(resolvePitchPoint(32, 36, true)).toEqual([88, 44])
  })

  test("skips non-spatial events without breaking timeline", () => {
    const timeline = buildBallTimeline(
      [
        makeEvent({ id: "1", index: 1, location_x: null, location_y: null }),
        makeEvent({
          id: "2",
          index: 2,
          location_x: 60,
          location_y: 40,
          end_location_x: null,
          end_location_y: null,
        }),
      ],
      "Augsburg",
    )

    expect(timeline.plottableCount).toBe(1)
    expect(timeline.skippedCount).toBe(1)
    const sample = sampleTimelineAt(timeline, 0)
    expect(sample?.ballX).toBe(60)
    expect(sample?.ballY).toBe(40)
    expect(sample?.segment.hasTravel).toBe(false)
  })

  test("marks period changes and index gaps greater than 2 as cuts", () => {
    const timeline = buildBallTimeline(
      [
        makeEvent({
          id: "1",
          index: 10,
          period: 1,
          location_x: 30,
          location_y: 20,
        }),
        makeEvent({
          id: "2",
          index: 12,
          period: 1,
          location_x: 40,
          location_y: 25,
        }),
        makeEvent({
          id: "3",
          index: 25,
          period: 1,
          location_x: 100,
          location_y: 50,
        }),
        makeEvent({
          id: "4",
          index: 26,
          period: 2,
          location_x: 60,
          location_y: 40,
        }),
      ],
      null,
    )

    expect(timeline.segments.map((s) => s.isCut)).toEqual([
      false,
      false,
      true,
      true,
    ])
    expect(getCutWindowStart(timeline, 1)).toBe(0)
    expect(getCutWindowStart(timeline, 2)).toBe(2)
    expect(getCutWindowStart(timeline, 3)).toBe(3)
  })

  test("clamps durations and returns null on empty timeline", () => {
    expect(clampSegmentDurationMs({ type_name: "Shot", duration: 0.1 })).toBe(
      720,
    )
    expect(clampSegmentDurationMs({ type_name: "Carry", duration: 0.05 })).toBe(
      420,
    )
    expect(clampSegmentDurationMs({ type_name: "Carry", duration: 99 })).toBe(
      1800,
    )
    expect(sampleTimelineAt(buildBallTimeline([], null), 0)).toBeNull()
  })

  test("uses linear easing for shots and quadratic ease-out for non-shots", () => {
    const timeline = buildBallTimeline(
      [
        makeEvent({
          id: "pass-1",
          index: 1,
          type_name: "Pass",
          location_x: 0,
          location_y: 0,
          end_location_x: 100,
          end_location_y: 0,
          duration: 1.0,
        }),
        makeEvent({
          id: "shot-1",
          index: 2,
          type_name: "Shot",
          location_x: 0,
          location_y: 0,
          end_location_x: 100,
          end_location_y: 0,
          duration: 0.5,
        }),
      ],
      null,
    )

    const midPass = sampleTimelineAt(timeline, 340)
    expect(midPass?.rawProgress).toBeCloseTo(0.5, 4)
    expect(midPass?.progress).toBeCloseTo(0.75, 4)
    expect(midPass?.ballX).toBeCloseTo(75, 3)

    const midShot = sampleTimelineAt(timeline, 680 + 360)
    expect(midShot?.rawProgress).toBeCloseTo(0.5, 4)
    expect(midShot?.progress).toBeCloseTo(0.5, 4)
    expect(midShot?.ballX).toBeCloseTo(50, 3)
  })

  test("passes through optional frame360 and shotFreezeFrame snapshots", () => {
    const frame360 = {
      visible_area: [10, 0, 90, 0, 90, 80, 10, 80],
      freeze_frame: [
        {
          location: [50, 40] as [number, number],
          teammate: true,
          actor: true,
          keeper: false,
        },
      ],
    }
    const shotFreezeFrame = [
      {
        player_id: "p-1",
        player_name: "Victor Boniface",
        jersey_number: 22,
        location_x: 108,
        location_y: 36,
        is_teammate: true,
        is_keeper: false,
      },
    ]

    const timeline = buildBallTimeline(
      [
        makeEvent({ id: "ev-a", statsbomb_id: "sb-a", index: 1 }),
        makeEvent({
          id: "ev-b",
          statsbomb_id: "sb-b",
          index: 2,
          type_name: "Shot",
        }),
      ],
      null,
      {
        framesByEventId: { "sb-a": frame360 },
        shotFramesByEventId: { "ev-b": shotFreezeFrame },
      },
    )

    expect(timeline.segments[0].frame360).toEqual(frame360)
    expect(timeline.segments[1].shotFreezeFrame).toEqual(shotFreezeFrame)
  })
})
