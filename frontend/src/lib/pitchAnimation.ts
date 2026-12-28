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
    if (event.location_x == null || event.location_y == null) {
      skippedCount += 1
      continue
    }

    const mirror = mirroredTeam != null && event.team === mirroredTeam
    const [startX, startY] = resolvePitchPoint(
      event.location_x,
      event.location_y,
      mirror,
    )
    const hasTravel =
      event.end_location_x != null && event.end_location_y != null
    const [endX, endY] = hasTravel
      ? resolvePitchPoint(event.end_location_x!, event.end_location_y!, mirror)
      : [startX, startY]

    const isCut =
      previousEvent != null &&
      (event.period !== previousEvent.period ||
        event.index - previousEvent.index > MAX_CONTIGUOUS_INDEX_GAP)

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

export function sampleTimelineAt(
  timeline: BallTimeline,
  timeMs: number,
): TimelineSample | null {
  if (timeline.segments.length === 0) return null

  const clampedMs = Math.max(0, Math.min(timeline.totalDurationMs, timeMs))
  let segment = timeline.segments[0]
  for (const candidate of timeline.segments) {
    segment = candidate
    if (
      clampedMs >= candidate.startTimeMs &&
      clampedMs <= candidate.endTimeMs
    ) {
      break
    }
  }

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
