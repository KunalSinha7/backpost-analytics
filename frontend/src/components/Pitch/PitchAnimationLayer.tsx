import type { EventPublic } from "@/client"
import {
  type BallTimeline,
  formatEventClock,
  formatEventOutcome,
  formatShortPlayerName,
  getCutWindowStart,
  isGoalEvent,
  PITCH_LENGTH,
  resolveActorTagAnchor,
  type TimelineSample,
  type TrailStyle,
} from "@/lib/pitchAnimation"

const FALLBACK_COLOR = "var(--muted-foreground)"
const GOAL_RING_COLOR = "#F5C542"
const FADING_TRAIL_LENGTH = 4
const SHOT_PULSE_THRESHOLD = 0.68
const RAIL_TEXT_COLOR = "rgba(247, 244, 236, 0.88)"
const BALL_FILL = "#FAF8F4"
const BALL_STROKE = "#141C1F"

interface PitchAnimationLayerProps {
  timeline: BallTimeline
  sample: TimelineSample
  colorByTeam: Record<string, string>
  trailStyle: TrailStyle
  actorPosition?: { x: number; y: number; opacity?: number } | null
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
}

export function PitchAnimationLayer({
  timeline,
  sample,
  colorByTeam,
  trailStyle,
  actorPosition = null,
  displayNameByPlayerId,
  displayNameByPlayerName,
}: PitchAnimationLayerProps) {
  const currentIndex = sample.segmentIndex
  const currentSegment = sample.segment
  const windowStart = getCutWindowStart(timeline, currentIndex)
  const trailLimit =
    trailStyle === "active"
      ? 0
      : trailStyle === "fading"
        ? FADING_TRAIL_LENGTH
        : Number.POSITIVE_INFINITY

  const visibleSegments = timeline.segments.slice(windowStart, currentIndex + 1)
  const actorTag = formatShortPlayerName(
    currentSegment.event.player,
    currentSegment.event.player_id,
    displayNameByPlayerId,
    displayNameByPlayerName,
  )
  const anchor = resolveActorTagAnchor(sample, actorPosition)
  const tagY =
    anchor.y < 7.5
      ? anchor.y + (anchor.hasPlayerDot ? 4.3 : 3.4)
      : anchor.y - (anchor.hasPlayerDot ? 3.5 : 2.6)
  const tagAnchor =
    anchor.x < 10 ? "start" : anchor.x > PITCH_LENGTH - 10 ? "end" : "middle"
  const tagX =
    tagAnchor === "start"
      ? Math.max(1.2, anchor.x - 1.5)
      : tagAnchor === "end"
        ? Math.min(PITCH_LENGTH - 1.2, anchor.x + 1.5)
        : anchor.x

  return (
    <g>
      {visibleSegments.map((segment) => {
        const age = currentIndex - segment.eventIndex
        if (age > trailLimit && segment.eventIndex !== currentIndex) return null

        const isCurrent = segment.eventIndex === currentIndex
        const color = colorByTeam[segment.event.team] ?? FALLBACK_COLOR
        const opacity =
          trailStyle === "full"
            ? isCurrent
              ? 1
              : 0.6
            : isCurrent
              ? 1
              : Math.max(0.18, 0.72 - age * 0.16)
        const endX = isCurrent ? sample.ballX : segment.endX
        const endY = isCurrent ? sample.ballY : segment.endY

        return (
          <g key={segment.event.id} opacity={opacity}>
            {segment.hasTravel && (
              <line
                x1={segment.startX}
                y1={segment.startY}
                x2={endX}
                y2={endY}
                stroke={color}
                strokeWidth={isCurrent ? 2.4 : 1.45}
                strokeDasharray={
                  segment.event.type_name === "Carry" ? "2.4 1.4" : undefined
                }
                strokeLinecap="round"
                vectorEffect="non-scaling-stroke"
              />
            )}
            <circle
              cx={segment.startX}
              cy={segment.startY}
              r={isCurrent ? 1.05 : 0.65}
              fill={color}
              stroke="#FAF8F4"
              strokeWidth={0.55}
              vectorEffect="non-scaling-stroke"
            />
          </g>
        )
      })}

      {currentSegment.event.type_name === "Shot" &&
        sample.rawProgress > SHOT_PULSE_THRESHOLD && (
          <circle
            cx={currentSegment.endX}
            cy={currentSegment.endY}
            r={2.3 + (sample.rawProgress - SHOT_PULSE_THRESHOLD) * 10}
            fill="none"
            stroke={
              isGoalEvent(currentSegment.event)
                ? GOAL_RING_COLOR
                : (colorByTeam[currentSegment.event.team] ?? FALLBACK_COLOR)
            }
            strokeWidth={isGoalEvent(currentSegment.event) ? 2.2 : 1.6}
            opacity={Math.max(
              0,
              1 - (sample.rawProgress - SHOT_PULSE_THRESHOLD) / 0.32,
            )}
            vectorEffect="non-scaling-stroke"
          />
        )}

      <circle
        cx={sample.ballX}
        cy={sample.ballY}
        r={1.55}
        fill="rgba(0, 0, 0, 0.34)"
      />
      <circle
        cx={sample.ballX}
        cy={sample.ballY}
        r={1.08}
        fill={BALL_FILL}
        stroke={BALL_STROKE}
        strokeWidth={0.9}
        vectorEffect="non-scaling-stroke"
      />

      {actorTag && anchor.opacity > 0.05 && (
        <text
          data-actor-tag="true"
          pointerEvents="none"
          opacity={anchor.opacity}
          x={tagX}
          y={tagY}
          textAnchor={tagAnchor}
          dominantBaseline="central"
          fill="#FAF8F4"
          stroke="#111C18"
          strokeWidth={0.95}
          strokeLinejoin="round"
          paintOrder="stroke"
          fontSize={2.25}
          fontWeight={700}
          letterSpacing="0.01em"
        >
          {actorTag}
        </text>
      )}
    </g>
  )
}

interface PitchTopRailsProps {
  homeTeam: string
  awayTeam: string
}

export function PitchTopRails({ homeTeam, awayTeam }: PitchTopRailsProps) {
  return (
    <g>
      <circle
        cx={1.6}
        cy={-2.8}
        r={1.05}
        fill="var(--team-home)"
        stroke="#FAF8F4"
        strokeWidth={0.45}
      />
      <text
        x={3.6}
        y={-1.95}
        fill={RAIL_TEXT_COLOR}
        fontSize={2.4}
        fontWeight={700}
        letterSpacing="0.04em"
      >
        {`${homeTeam.toUpperCase()} →`}
      </text>

      <circle
        cx={118.4}
        cy={-2.8}
        r={1.05}
        fill="var(--pitch-bg)"
        stroke="var(--team-away)"
        strokeWidth={0.7}
      />
      <text
        x={116.4}
        y={-1.95}
        textAnchor="end"
        fill={RAIL_TEXT_COLOR}
        fontSize={2.4}
        fontWeight={700}
        letterSpacing="0.04em"
      >
        {`← ${awayTeam.toUpperCase()}`}
      </text>
    </g>
  )
}

function formatLabeledPlayer(
  name: string | null | undefined,
  jerseyByPlayerId?: Record<string, number>,
  jerseyByPlayerName?: Record<string, number>,
  playerId?: string | null,
  displayNameByPlayerId?: Record<string, string>,
  displayNameByPlayerName?: Record<string, string>,
): string {
  if (!name) return "—"
  const shortName =
    (playerId ? displayNameByPlayerId?.[playerId] : undefined) ??
    displayNameByPlayerName?.[name] ??
    name
  const jersey =
    (playerId ? jerseyByPlayerId?.[playerId] : undefined) ??
    jerseyByPlayerName?.[name]
  return jersey != null ? `#${jersey} ${shortName}` : shortName
}

function truncateText(value: string, maxChars: number): string {
  if (value.length <= maxChars) return value
  return `${value.slice(0, maxChars - 1).trimEnd()}…`
}

interface PitchBottomCaptionProps {
  event: EventPublic | null
  colorByTeam: Record<string, string>
  emptyText?: string
  jerseyByPlayerId?: Record<string, number>
  jerseyByPlayerName?: Record<string, number>
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
}

export function PitchBottomCaption({
  event,
  colorByTeam,
  emptyText = "No plottable events in selection",
  jerseyByPlayerId,
  jerseyByPlayerName,
  displayNameByPlayerId,
  displayNameByPlayerName,
}: PitchBottomCaptionProps) {
  const coords =
    event && event.location_x != null && event.location_y != null
      ? `${event.location_x.toFixed(1)}, ${event.location_y.toFixed(1)}`
      : null
  const clock = event ? formatEventClock(event) : ""
  const actor = event
    ? formatLabeledPlayer(
        event.player,
        jerseyByPlayerId,
        jerseyByPlayerName,
        event.player_id,
        displayNameByPlayerId,
        displayNameByPlayerName,
      )
    : ""
  const outcome = event ? formatEventOutcome(event) : null
  const actionBase = event
    ? ` · ${event.type_name}${outcome ? ` (${outcome})` : ""}`
    : ""
  const recipientPart = event?.pass_recipient
    ? ` → ${formatLabeledPlayer(
        event.pass_recipient,
        jerseyByPlayerId,
        jerseyByPlayerName,
        null,
        displayNameByPlayerId,
        displayNameByPlayerName,
      )}`
    : ""
  const maxTotalChars = coords ? 62 : 76
  const usedByPrefix = clock.length + 3 + actor.length
  const actionText = truncateText(
    `${actionBase}${recipientPart}`,
    Math.max(12, maxTotalChars - usedByPrefix),
  )

  return (
    <g>
      <line
        x1={0}
        y1={82.4}
        x2={120}
        y2={82.4}
        stroke="var(--pitch-line)"
        strokeOpacity={0.35}
        strokeWidth={0.6}
        vectorEffect="non-scaling-stroke"
      />
      {event ? (
        <>
          <circle
            cx={1.2}
            cy={85.25}
            r={0.95}
            fill={colorByTeam[event.team] ?? FALLBACK_COLOR}
            stroke="#FAF8F4"
            strokeWidth={0.35}
          />
          <text x={3.2} y={86.05} fill={RAIL_TEXT_COLOR} fontSize={2.35}>
            <tspan
              fontFamily="ui-monospace, 'SF Mono', Menlo, monospace"
              fill="var(--pitch-line)"
            >
              {clock}
            </tspan>
            <tspan fill="var(--pitch-line)">{" · "}</tspan>
            <tspan fontWeight={700} fill={RAIL_TEXT_COLOR}>
              {truncateText(actor, 34)}
            </tspan>
            <tspan fill={RAIL_TEXT_COLOR} fillOpacity={0.9}>
              {actionText}
            </tspan>
          </text>
          {coords && (
            <text
              x={119.5}
              y={86.05}
              textAnchor="end"
              fill="var(--pitch-line)"
              fontSize={2.15}
              fontFamily="ui-monospace, 'SF Mono', Menlo, monospace"
            >
              {coords}
            </text>
          )}
        </>
      ) : (
        <text x={1.2} y={86.05} fill="var(--pitch-line)" fontSize={2.25}>
          {emptyText}
        </text>
      )}
    </g>
  )
}
