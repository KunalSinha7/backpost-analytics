import { type KeyboardEvent, memo, useMemo } from "react"
import type { EventPublic } from "@/client"
import { resolvePitchPoint } from "@/lib/pitchAnimation"

interface PitchEventLayerProps {
  events: EventPublic[]
  colorByTeam: Record<string, string>
  selectedEventId?: string | null
  hoveredEventId?: string | null
  canvasMode?: boolean
  onSelectEvent?: (event: EventPublic) => void
  onHoverEvent?: (event: EventPublic | null) => void
}

const FALLBACK_COLOR = "var(--muted-foreground)"
const SELECTION_RING_PAD = 0.85

function markerIdForTeam(team: string): string {
  return `pitch-arrow-${team.replace(/[^a-zA-Z0-9]/g, "-")}`
}

function hasEndLocation(
  event: EventPublic,
): event is EventPublic & { end_location_x: number; end_location_y: number } {
  return event.end_location_x != null && event.end_location_y != null
}

function radiusForType(typeName: string): number {
  switch (typeName) {
    case "Shot":
      return 1.3
    case "Pass":
      return 1.0
    default:
      return 0.7
  }
}

function dashArrayForType(typeName: string): string | undefined {
  return typeName === "Carry" ? "2.4 1.4" : undefined
}

function formatMinute(event: EventPublic): string {
  return `${event.minute}:${String(event.second).padStart(2, "0")}`
}

interface EventMarkerProps {
  event: EventPublic
  color: string
  mirror: boolean
  isSelected: boolean
  isHovered: boolean
  interactive: boolean
  onSelect?: (event: EventPublic) => void
  onHover?: (event: EventPublic | null) => void
}

const EventMarker = memo(function EventMarker({
  event,
  color,
  mirror,
  isSelected,
  isHovered,
  interactive,
  onSelect,
  onHover,
}: EventMarkerProps) {
  if (event.location_x == null || event.location_y == null) return null

  const [x, y] = resolvePitchPoint(event.location_x, event.location_y, mirror)

  const radius = radiusForType(event.type_name)
  const highlighted = isSelected || isHovered
  const ringRadius = radius + SELECTION_RING_PAD
  const isShot = event.type_name === "Shot"
  const rawEndLocation = hasEndLocation(event) ? event : null
  const endPoint = rawEndLocation
    ? resolvePitchPoint(
        rawEndLocation.end_location_x,
        rawEndLocation.end_location_y,
        mirror,
      )
    : null

  const handleKeyDown = (e: KeyboardEvent<SVGGElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault()
      onSelect?.(event)
    }
  }

  const shapes = (
    <>
      {highlighted &&
        (isShot ? (
          <rect
            x={x - ringRadius}
            y={y - ringRadius}
            width={ringRadius * 2}
            height={ringRadius * 2}
            transform={`rotate(45 ${x} ${y})`}
            fill="none"
            stroke="white"
            strokeWidth={isSelected ? 2.2 : 1.5}
            opacity={isSelected ? 1 : 0.85}
            vectorEffect="non-scaling-stroke"
          />
        ) : (
          <circle
            cx={x}
            cy={y}
            r={ringRadius}
            fill="none"
            stroke="white"
            strokeWidth={isSelected ? 2.2 : 1.5}
            opacity={isSelected ? 1 : 0.85}
            vectorEffect="non-scaling-stroke"
          />
        ))}
      {isShot ? (
        <rect
          x={x - radius}
          y={y - radius}
          width={radius * 2}
          height={radius * 2}
          transform={`rotate(45 ${x} ${y})`}
          fill={color}
          stroke={highlighted ? "white" : "var(--pitch-frame)"}
          strokeWidth={highlighted ? 1.6 : 0.8}
          vectorEffect="non-scaling-stroke"
        />
      ) : (
        <circle
          cx={x}
          cy={y}
          r={radius}
          fill={color}
          stroke={highlighted ? "white" : "var(--pitch-frame)"}
          strokeWidth={highlighted ? 1.6 : 0.8}
          vectorEffect="non-scaling-stroke"
        />
      )}
    </>
  )

  return (
    <g pointerEvents={interactive ? undefined : "none"}>
      {endPoint && (
        <line
          x1={x}
          y1={y}
          x2={endPoint[0]}
          y2={endPoint[1]}
          stroke={color}
          strokeWidth={highlighted ? 2 : 1.4}
          strokeDasharray={dashArrayForType(event.type_name)}
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
          markerEnd={`url(#${markerIdForTeam(event.team)})`}
          opacity={highlighted ? 1 : 0.7}
        />
      )}
      {interactive ? (
        /* biome-ignore lint/a11y/useSemanticElements: SVG <g> cannot use HTML <button> */
        <g
          role="button"
          tabIndex={0}
          aria-label={`${event.type_name} by ${event.player ?? "unknown player"} at ${formatMinute(event)}`}
          aria-pressed={isSelected}
          onClick={() => onSelect?.(event)}
          onKeyDown={handleKeyDown}
          onMouseEnter={() => onHover?.(event)}
          onMouseLeave={() => onHover?.(null)}
          onFocus={() => onHover?.(event)}
          onBlur={() => onHover?.(null)}
          className="cursor-pointer outline-none"
        >
          {shapes}
        </g>
      ) : (
        <g>{shapes}</g>
      )}
    </g>
  )
})

export const PitchEventLayer = memo(function PitchEventLayer({
  events,
  colorByTeam,
  selectedEventId = null,
  hoveredEventId = null,
  canvasMode = false,
  onSelectEvent,
  onHoverEvent,
}: PitchEventLayerProps) {
  const teams = useMemo(() => Object.keys(colorByTeam), [colorByTeam])
  const mirroredTeam = teams.length >= 2 ? teams[1] : null

  const renderedEvents = useMemo(() => {
    if (canvasMode) {
      const overlay: EventPublic[] = []
      if (selectedEventId) {
        const selected = events.find((e) => e.id === selectedEventId)
        if (selected) overlay.push(selected)
      }
      if (hoveredEventId && hoveredEventId !== selectedEventId) {
        const hovered = events.find((e) => e.id === hoveredEventId)
        if (hovered) overlay.push(hovered)
      }
      return overlay
    }
    if (!selectedEventId && !hoveredEventId) return events
    const base: EventPublic[] = []
    const top: EventPublic[] = []
    for (const event of events) {
      if (event.id === selectedEventId || event.id === hoveredEventId) {
        top.push(event)
      } else {
        base.push(event)
      }
    }
    return [...base, ...top]
  }, [events, selectedEventId, hoveredEventId, canvasMode])

  return (
    <g>
      <defs>
        {teams.map((team) => (
          <marker
            key={team}
            id={markerIdForTeam(team)}
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth={8}
            markerHeight={8}
            orient="auto-start-reverse"
          >
            <path d="M 0 0 L 10 5 L 0 10 z" fill={colorByTeam[team]} />
          </marker>
        ))}
      </defs>
      {renderedEvents.map((event) => (
        <EventMarker
          key={event.id}
          event={event}
          color={colorByTeam[event.team] ?? FALLBACK_COLOR}
          mirror={event.team === mirroredTeam}
          isSelected={event.id === selectedEventId}
          isHovered={event.id === hoveredEventId}
          interactive={!canvasMode}
          onSelect={onSelectEvent}
          onHover={onHoverEvent}
        />
      ))}
    </g>
  )
})
