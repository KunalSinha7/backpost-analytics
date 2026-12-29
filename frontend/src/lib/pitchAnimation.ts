import type { EventPublic } from "@/client"

export type TrailStyle = "fading" | "full" | "active"

export const PITCH_LENGTH = 120
export const PITCH_WIDTH = 80

const SHOT_DURATION_MS = 720
const DEFAULT_EVENT_DURATION_SEC = 0.95
const DURATION_SCALE_MS = 680
const MIN_SEGMENT_DURATION_MS = 420
const MAX_SEGMENT_DURATION_MS = 1800
const MAX_CONTIGUOUS_INDEX_GAP = 2

export interface Frame360Snapshot {
  visible_area: number[]
  freeze_frame: Array<{
    location: [number, number]
    teammate: boolean
    actor: boolean
    keeper: boolean
  }>
}

export interface ShotFreezePlayer {
  player_id: string | null
  player_name: string | null
  jersey_number: number | null
  location_x: number
  location_y: number
  is_teammate: boolean
  is_keeper: boolean
}

export interface BallSegment {
  event: EventPublic
  eventIndex: number
  mirror: boolean
  startX: number
  startY: number
  endX: number
  endY: number
  hasTravel: boolean
  isCut: boolean
  startTimeMs: number
  endTimeMs: number
  durationMs: number
  frame360?: Frame360Snapshot | null
  shotFreezeFrame?: ShotFreezePlayer[] | null
}

export interface BallTimeline {
  segments: BallSegment[]
  totalDurationMs: number
  plottableCount: number
  skippedCount: number
}

export interface TimelineSample {
  segment: BallSegment
  segmentIndex: number
  rawProgress: number
  progress: number
  ballX: number
  ballY: number
}

export interface BuildBallTimelineOptions {
  framesByEventId?: Record<string, Frame360Snapshot>
  shotFramesByEventId?: Record<string, ShotFreezePlayer[]>
}

export function resolvePitchPoint(
  x: number,
  y: number,
  mirror: boolean,
): [number, number] {
  return mirror ? [PITCH_LENGTH - x, PITCH_WIDTH - y] : [x, y]
}

export function clampSegmentDurationMs(
  event: Pick<EventPublic, "type_name" | "duration">,
): number {
  if (event.type_name === "Shot") return SHOT_DURATION_MS
  const baseMs =
    (event.duration ?? DEFAULT_EVENT_DURATION_SEC) * DURATION_SCALE_MS
  return Math.max(
    MIN_SEGMENT_DURATION_MS,
    Math.min(MAX_SEGMENT_DURATION_MS, baseMs),
  )
}

export function buildBallTimeline(
  events: EventPublic[],
  mirroredTeam: string | null,
  options?: BuildBallTimelineOptions,
): BallTimeline {
  const segments: BallSegment[] = []
  let cursorMs = 0
  let skippedCount = 0
  let previousEvent: EventPublic | null = null

  for (const event of events) {
    const rawStartX = event.ball_location_x ?? event.location_x
    const rawStartY = event.ball_location_y ?? event.location_y
    if (rawStartX == null || rawStartY == null) {
      skippedCount += 1
      continue
    }

    const mirror = mirroredTeam != null && event.team === mirroredTeam
    const isCut =
      previousEvent != null &&
      (event.period !== previousEvent.period ||
        event.index - previousEvent.index > MAX_CONTIGUOUS_INDEX_GAP)

    const [startX, startY] = resolvePitchPoint(rawStartX, rawStartY, mirror)
    const hasTravel =
      event.end_location_x != null && event.end_location_y != null
    const [endX, endY] = hasTravel
      ? resolvePitchPoint(event.end_location_x!, event.end_location_y!, mirror)
      : [startX, startY]

    const durationMs = clampSegmentDurationMs(event)
    const frame360 =
      options?.framesByEventId?.[event.id] ??
      options?.framesByEventId?.[event.statsbomb_id] ??
      null
    const shotFreezeFrame =
      options?.shotFramesByEventId?.[event.id] ??
      options?.shotFramesByEventId?.[event.statsbomb_id] ??
      null

    segments.push({
      event,
      eventIndex: segments.length,
      mirror,
      startX,
      startY,
      endX,
      endY,
      hasTravel,
      isCut,
      startTimeMs: cursorMs,
      endTimeMs: cursorMs + durationMs,
      durationMs,
      frame360,
      shotFreezeFrame,
    })

    cursorMs += durationMs
    previousEvent = event
  }

  return {
    segments,
    totalDurationMs: cursorMs,
    plottableCount: segments.length,
    skippedCount,
  }
}

export interface AnimationScopeFilters {
  sequence?: "off" | "possession"
  possession?: number
}

export interface AnimationScope {
  events: EventPublic[]
  possession: number | null
  label: string
  triggerEventId: string | null
  mode: "event" | "possession"
}

export interface ResolveAnimationScopeOptions {
  includeFullPossession?: boolean
}

function isPlottable(event: EventPublic): boolean {
  return event.location_x != null && event.location_y != null
}

export function resolveAnimationScope(
  allMatchEvents: EventPublic[],
  filteredEvents: EventPublic[],
  filters: AnimationScopeFilters,
  selectedEvent: EventPublic | null,
  options?: ResolveAnimationScopeOptions,
): AnimationScope {
  if (filters.sequence === "possession" && filters.possession != null) {
    return {
      events: filteredEvents,
      possession: filters.possession,
      label: `Possession #${filters.possession}`,
      triggerEventId: selectedEvent?.id ?? null,
      mode: "possession",
    }
  }

  if (filters.sequence === "possession") {
    let targetPossession = selectedEvent?.possession ?? null
    if (targetPossession == null) {
      const plottableCountByPossession = new Map<number, number>()
      for (const event of allMatchEvents) {
        if (event.possession == null || !isPlottable(event)) continue
        plottableCountByPossession.set(
          event.possession,
          (plottableCountByPossession.get(event.possession) ?? 0) + 1,
        )
      }

      let fallbackPossession: number | null = null
      for (const event of filteredEvents) {
        if (event.possession == null || !isPlottable(event)) continue
        if (fallbackPossession == null) {
          fallbackPossession = event.possession
        }
        if ((plottableCountByPossession.get(event.possession) ?? 0) >= 2) {
          targetPossession = event.possession
          break
        }
      }
      if (targetPossession == null) {
        targetPossession = fallbackPossession
      }
    }

    const events =
      targetPossession != null
        ? allMatchEvents.filter(
            (event) => event.possession === targetPossession,
          )
        : []

    return {
      events,
      possession: targetPossession,
      label:
        targetPossession != null
          ? `Possession #${targetPossession}`
          : "Filtered events",
      triggerEventId:
        selectedEvent != null && selectedEvent.possession === targetPossession
          ? selectedEvent.id
          : null,
      mode: "possession",
    }
  }

  const targetEvent = selectedEvent ?? filteredEvents.find(isPlottable) ?? null
  if (options?.includeFullPossession && targetEvent?.possession != null) {
    const events = allMatchEvents.filter(
      (event) => event.possession === targetEvent.possession,
    )
    return {
      events,
      possession: targetEvent.possession,
      label: `Possession #${targetEvent.possession}`,
      triggerEventId: targetEvent.id,
      mode: "possession",
    }
  }

  return {
    events: targetEvent ? [targetEvent] : [],
    possession: null,
    label: targetEvent
      ? `${targetEvent.type_name} ${formatEventClock(targetEvent)}`
      : "Filtered events",
    triggerEventId: targetEvent?.id ?? null,
    mode: "event",
  }
}

export function sampleTimelineAt(
  timeline: BallTimeline,
  timeMs: number,
): TimelineSample | null {
  const { segments } = timeline
  if (segments.length === 0) return null

  const clampedMs = Math.max(0, Math.min(timeline.totalDurationMs, timeMs))
  let lo = 0
  let hi = segments.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (segments[mid].endTimeMs < clampedMs) {
      lo = mid + 1
    } else {
      hi = mid
    }
  }
  const segment = segments[lo]

  const rawProgress =
    segment.durationMs > 0
      ? Math.max(
          0,
          Math.min(1, (clampedMs - segment.startTimeMs) / segment.durationMs),
        )
      : 1
  const progress =
    segment.event.type_name === "Shot"
      ? rawProgress
      : 1 - (1 - rawProgress) * (1 - rawProgress)

  const ballX = segment.startX + (segment.endX - segment.startX) * progress
  const ballY = segment.startY + (segment.endY - segment.startY) * progress

  return {
    segment,
    segmentIndex: segment.eventIndex,
    rawProgress,
    progress,
    ballX,
    ballY,
  }
}

export function getCutWindowStart(
  timeline: BallTimeline,
  segmentIndex: number,
): number {
  let start = Math.max(0, Math.min(segmentIndex, timeline.segments.length - 1))
  while (start > 0 && !timeline.segments[start].isCut) {
    start -= 1
  }
  return start
}

export function formatEventClock(
  event: Pick<EventPublic, "minute" | "second">,
): string {
  return `${event.minute}:${String(event.second).padStart(2, "0")}`
}

export function isGoalEvent(
  event: Pick<EventPublic, "type_name" | "shot_outcome">,
): boolean {
  return event.type_name === "Shot" && event.shot_outcome === "Goal"
}

export function shotMarkerRadius(
  event: Pick<EventPublic, "type_name" | "shot_statsbomb_xg">,
): number {
  switch (event.type_name) {
    case "Shot":
      return event.shot_statsbomb_xg != null
        ? 1.05 +
            Math.min(
              1.15,
              Math.sqrt(Math.max(0, event.shot_statsbomb_xg)) * 1.45,
            )
        : 1.3
    case "Pass":
      return 1.0
    default:
      return 0.7
  }
}

export function formatEventOutcome(
  event: Pick<
    EventPublic,
    | "type_name"
    | "shot_outcome"
    | "shot_statsbomb_xg"
    | "goalkeeper_type"
    | "pass_outcome"
    | "duel_outcome"
    | "dribble_outcome"
  >,
): string | null {
  switch (event.type_name) {
    case "Shot": {
      const parts: string[] = []
      if (event.shot_outcome) parts.push(event.shot_outcome)
      if (event.shot_statsbomb_xg != null) {
        parts.push(`${event.shot_statsbomb_xg.toFixed(2)} xG`)
      }
      return parts.length > 0 ? parts.join(" · ") : null
    }
    case "Goal Keeper":
      return event.goalkeeper_type ?? null
    case "Pass":
      return event.pass_outcome ?? null
    case "Duel":
      return event.duel_outcome ?? null
    case "Dribble":
      return event.dribble_outcome ?? null
    default:
      return null
  }
}

const SURNAME_PARTICLES = new Set([
  "da",
  "de",
  "del",
  "della",
  "di",
  "do",
  "dos",
  "du",
  "el",
  "al",
  "la",
  "le",
  "san",
  "st",
  "van",
  "von",
])

export function formatShortPlayerName(
  name: string | null | undefined,
  playerId?: string | null,
  displayNameByPlayerId?: Record<string, string>,
  displayNameByPlayerName?: Record<string, string>,
): string | null {
  if (!name) return null
  const display =
    (playerId ? displayNameByPlayerId?.[playerId] : undefined) ??
    displayNameByPlayerName?.[name] ??
    name
  const parts = display.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return null
  let short = parts[parts.length - 1]
  if (
    parts.length >= 2 &&
    SURNAME_PARTICLES.has(parts[parts.length - 2].toLowerCase())
  ) {
    short = `${parts[parts.length - 2]} ${short}`
  }
  return short.length > 16 ? `${short.slice(0, 15).trimEnd()}…` : short
}

const PLAYER_MOVES_WITH_BALL_TYPES = new Set(["Carry", "Dribble"])

export interface ActorTagAnchor {
  x: number
  y: number
  hasPlayerDot: boolean
  opacity: number
}

export function resolveActorTagAnchor(
  sample: TimelineSample,
  actorDot: { x: number; y: number; opacity?: number } | null,
): ActorTagAnchor {
  if (actorDot) {
    return {
      x: actorDot.x,
      y: actorDot.y,
      hasPlayerDot: true,
      opacity: actorDot.opacity ?? 1,
    }
  }
  const { segment } = sample
  if (
    segment.hasTravel &&
    !PLAYER_MOVES_WITH_BALL_TYPES.has(segment.event.type_name)
  ) {
    return {
      x: segment.startX,
      y: segment.startY,
      hasPlayerDot: false,
      opacity: 1,
    }
  }
  return {
    x: sample.ballX,
    y: sample.ballY,
    hasPlayerDot: false,
    opacity: 1,
  }
}
