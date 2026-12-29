import { describe, expect, test } from "bun:test"
import type { EventPublic } from "../../src/client"
import {
  buildBallTimeline,
  clampSegmentDurationMs,
  formatEventOutcome,
  formatShortPlayerName,
  getCutWindowStart,
  isGoalEvent,
  resolveActorTagAnchor,
  resolveAnimationScope,
  resolvePitchPoint,
  sampleTimelineAt,
  shotMarkerRadius,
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
    ball_location_x:
      "ball_location_x" in overrides ? overrides.ball_location_x : null,
    ball_location_y:
      "ball_location_y" in overrides ? overrides.ball_location_y : null,
    shot_statsbomb_xg:
      "shot_statsbomb_xg" in overrides ? overrides.shot_statsbomb_xg : null,
    shot_outcome: "shot_outcome" in overrides ? overrides.shot_outcome : null,
    pass_outcome: "pass_outcome" in overrides ? overrides.pass_outcome : null,
    goalkeeper_type:
      "goalkeeper_type" in overrides ? overrides.goalkeeper_type : null,
    duel_outcome: "duel_outcome" in overrides ? overrides.duel_outcome : null,
    dribble_outcome:
      "dribble_outcome" in overrides ? overrides.dribble_outcome : null,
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

  test("sampleTimelineAt binary search handles boundaries, single segment, and 2000 segments", () => {
    const single = buildBallTimeline(
      [makeEvent({ id: "only", index: 1 })],
      null,
    )
    expect(sampleTimelineAt(single, -50)?.segmentIndex).toBe(0)
    expect(sampleTimelineAt(single, 0)?.segmentIndex).toBe(0)
    expect(sampleTimelineAt(single, single.totalDurationMs)?.segmentIndex).toBe(
      0,
    )
    expect(
      sampleTimelineAt(single, single.totalDurationMs + 500)?.segmentIndex,
    ).toBe(0)

    const manyEvents = Array.from({ length: 2000 }, (_, i) =>
      makeEvent({ id: `ev-${i}`, index: i + 1, duration: 1.0 }),
    )
    const timeline = buildBallTimeline(manyEvents, null)
    expect(sampleTimelineAt(timeline, 0)?.segmentIndex).toBe(0)
    const seg123 = timeline.segments[123]
    expect(sampleTimelineAt(timeline, seg123.startTimeMs)?.segmentIndex).toBe(
      122,
    )
    expect(
      sampleTimelineAt(timeline, seg123.startTimeMs + 1)?.segmentIndex,
    ).toBe(123)
    expect(sampleTimelineAt(timeline, seg123.endTimeMs)?.segmentIndex).toBe(123)
    expect(sampleTimelineAt(timeline, seg123.endTimeMs + 1)?.segmentIndex).toBe(
      124,
    )
    expect(
      sampleTimelineAt(timeline, timeline.totalDurationMs)?.segmentIndex,
    ).toBe(1999)
  })

  test("resolveAnimationScope defaults to single event and expands to full possession when requested", () => {
    const allEvents = [
      makeEvent({ id: "p1-1", index: 1, possession: 1, type_name: "Shot" }),
      makeEvent({ id: "p2-1", index: 2, possession: 2, type_name: "Pass" }),
      makeEvent({ id: "p2-2", index: 3, possession: 2, type_name: "Carry" }),
      makeEvent({ id: "p2-3", index: 4, possession: 2, type_name: "Shot" }),
      makeEvent({ id: "p3-1", index: 5, possession: 3, type_name: "Pass" }),
      makeEvent({ id: "p3-2", index: 6, possession: 3, type_name: "Shot" }),
    ]
    const shots = allEvents.filter((e) => e.type_name === "Shot")

    const defaultSingle = resolveAnimationScope(allEvents, shots, {}, shots[2])
    expect(defaultSingle.mode).toBe("event")
    expect(defaultSingle.possession).toBeNull()
    expect(defaultSingle.events.map((e) => e.id)).toEqual(["p3-2"])
    expect(defaultSingle.triggerEventId).toBe("p3-2")

    const expanded = resolveAnimationScope(allEvents, shots, {}, shots[2], {
      includeFullPossession: true,
    })
    expect(expanded.mode).toBe("possession")
    expect(expanded.possession).toBe(3)
    expect(expanded.events.map((e) => e.id)).toEqual(["p3-1", "p3-2"])
    expect(expanded.triggerEventId).toBe("p3-2")

    const tabFallback = resolveAnimationScope(
      allEvents,
      shots,
      { sequence: "possession" },
      null,
    )
    expect(tabFallback.mode).toBe("possession")
    expect(tabFallback.possession).toBe(2)
    expect(tabFallback.label).toBe("Possession #2")
    expect(tabFallback.events.map((e) => e.id)).toEqual([
      "p2-1",
      "p2-2",
      "p2-3",
    ])
    expect(tabFallback.triggerEventId).toBeNull()

    const explicitPoss = resolveAnimationScope(
      allEvents,
      allEvents.filter((e) => e.possession === 2),
      { sequence: "possession", possession: 2 },
      null,
    )
    expect(explicitPoss.mode).toBe("possession")
    expect(explicitPoss.possession).toBe(2)
    expect(explicitPoss.label).toBe("Possession #2")
    expect(explicitPoss.events).toHaveLength(3)
  })

  test("uses ball_location_x/y when provided and falls back to location_x/y", () => {
    const timeline = buildBallTimeline(
      [
        makeEvent({
          id: "press-with-ball-loc",
          index: 275,
          team: "Home FC",
          type_name: "Pressure",
          location_x: 24.8,
          location_y: 4.2,
          ball_location_x: 26.4,
          ball_location_y: 3.6,
          end_location_x: null,
          end_location_y: null,
        }),
        makeEvent({
          id: "fallback-loc",
          index: 276,
          team: "Home FC",
          type_name: "Pass",
          location_x: 50.0,
          location_y: 40.0,
          ball_location_x: null,
          ball_location_y: null,
          end_location_x: null,
          end_location_y: null,
        }),
      ],
      "Away FC",
    )

    expect(timeline.segments[0].startX).toBeCloseTo(26.4, 4)
    expect(timeline.segments[0].startY).toBeCloseTo(3.6, 4)
    expect(timeline.segments[1].startX).toBeCloseTo(50.0, 4)
    expect(timeline.segments[1].startY).toBeCloseTo(40.0, 4)
  })

  test("identifies goals, scales shot marker radius by xG, and formats event outcomes", () => {
    const goalShot = makeEvent({
      type_name: "Shot",
      shot_outcome: "Goal",
      shot_statsbomb_xg: 0.45,
    })
    const savedShot = makeEvent({
      type_name: "Shot",
      shot_outcome: "Saved",
      shot_statsbomb_xg: 0.08,
    })
    const noXgShot = makeEvent({
      type_name: "Shot",
      shot_outcome: null,
      shot_statsbomb_xg: null,
    })

    expect(isGoalEvent(goalShot)).toBe(true)
    expect(isGoalEvent(savedShot)).toBe(false)
    expect(isGoalEvent(makeEvent({ type_name: "Pass" }))).toBe(false)

    expect(shotMarkerRadius(goalShot)).toBeGreaterThan(
      shotMarkerRadius(savedShot),
    )
    expect(shotMarkerRadius(noXgShot)).toBeCloseTo(1.3, 4)
    expect(shotMarkerRadius(makeEvent({ type_name: "Pass" }))).toBe(1.0)
    expect(shotMarkerRadius(makeEvent({ type_name: "Carry" }))).toBe(0.7)

    expect(formatEventOutcome(goalShot)).toBe("Goal · 0.45 xG")
    expect(formatEventOutcome(savedShot)).toBe("Saved · 0.08 xG")
    expect(
      formatEventOutcome(
        makeEvent({ type_name: "Goal Keeper", goalkeeper_type: "Shot Saved" }),
      ),
    ).toBe("Shot Saved")
    expect(
      formatEventOutcome(
        makeEvent({ type_name: "Pass", pass_outcome: "Incomplete" }),
      ),
    ).toBe("Incomplete")
    expect(
      formatEventOutcome(
        makeEvent({ type_name: "Duel", duel_outcome: "Success In Play" }),
      ),
    ).toBe("Success In Play")
    expect(
      formatEventOutcome(
        makeEvent({ type_name: "Dribble", dribble_outcome: "Complete" }),
      ),
    ).toBe("Complete")
    expect(formatEventOutcome(makeEvent({ type_name: "Carry" }))).toBeNull()
  })

  test("formatShortPlayerName formats concise broadcast labels", () => {
    expect(formatShortPlayerName("Serhou Guirassy")).toBe("Guirassy")
    expect(
      formatShortPlayerName("Alejandro Grimaldo García", "p-1", {
        "p-1": "Álex Grimaldo",
      }),
    ).toBe("Grimaldo")
    expect(formatShortPlayerName("Virgil van Dijk")).toBe("van Dijk")
    expect(formatShortPlayerName("Pedri")).toBe("Pedri")
    expect(formatShortPlayerName(null)).toBeNull()
  })

  test("resolveActorTagAnchor keeps tag on passer origin during passes and shots", () => {
    const passTimeline = buildBallTimeline(
      [
        makeEvent({
          id: "pass-1",
          type_name: "Pass",
          location_x: 41.4,
          location_y: 55.3,
          end_location_x: 69.2,
          end_location_y: 1.1,
        }),
      ],
      null,
    )
    const midPass = sampleTimelineAt(
      passTimeline,
      passTimeline.totalDurationMs / 2,
    )!
    expect(
      resolveActorTagAnchor(midPass, { x: 42.0, y: 54.0, opacity: 0.4 }),
    ).toEqual({ x: 42.0, y: 54.0, hasPlayerDot: true, opacity: 0.4 })
    expect(resolveActorTagAnchor(midPass, null)).toEqual({
      x: 41.4,
      y: 55.3,
      hasPlayerDot: false,
      opacity: 1,
    })

    const shotTimeline = buildBallTimeline(
      [
        makeEvent({
          id: "shot-1",
          type_name: "Shot",
          location_x: 93.0,
          location_y: 47.4,
          end_location_x: 120.0,
          end_location_y: 40.0,
        }),
      ],
      null,
    )
    const midShot = sampleTimelineAt(
      shotTimeline,
      shotTimeline.totalDurationMs / 2,
    )!
    expect(resolveActorTagAnchor(midShot, null)).toEqual({
      x: 93.0,
      y: 47.4,
      hasPlayerDot: false,
      opacity: 1,
    })

    const carryTimeline = buildBallTimeline(
      [
        makeEvent({
          id: "carry-1",
          type_name: "Carry",
          location_x: 40.0,
          location_y: 30.0,
          end_location_x: 55.0,
          end_location_y: 35.0,
        }),
      ],
      null,
    )
    const midCarry = sampleTimelineAt(
      carryTimeline,
      carryTimeline.totalDurationMs / 2,
    )!
    expect(resolveActorTagAnchor(midCarry, null)).toEqual({
      x: midCarry.ballX,
      y: midCarry.ballY,
      hasPlayerDot: false,
      opacity: 1,
    })
  })
})
