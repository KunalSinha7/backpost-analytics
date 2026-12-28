import { describe, expect, test } from "bun:test"
import type { EventPublic } from "../../src/client"
import { findNearestPitchEvent } from "../../src/components/Pitch/PitchStaticCanvas"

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

describe("findNearestPitchEvent", () => {
  const events = [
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
  ]

  test("hits home event within radius and ignores null-location events", () => {
    expect(findNearestPitchEvent(events, "Away FC", 31, 24.5)?.id).toBe(
      "home-pass",
    )
  })

  test("hits mirrored away event at resolved coordinates", () => {
    expect(findNearestPitchEvent(events, "Away FC", 100, 70)?.id).toBe(
      "away-pass",
    )
  })

  test("returns null when cursor is outside hit radius", () => {
    expect(findNearestPitchEvent(events, "Away FC", 60, 40)).toBeNull()
  })
})
