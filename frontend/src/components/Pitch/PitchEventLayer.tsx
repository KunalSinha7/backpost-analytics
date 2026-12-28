import type { KeyboardEvent } from "react"
import type { EventPublic } from "@/client"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"

interface PitchEventLayerProps {
  events: EventPublic[]
  colorByTeam: Record<string, string>
  selectedEventId?: string | null
  onSelectEvent?: (event: EventPublic) => void
}

const FALLBACK_COLOR = "var(--muted-foreground)"
const PITCH_LENGTH = 120
const PITCH_WIDTH = 80
const SELECTION_RING_PAD = 0.85

function markerIdForTeam(team: string): string {
  return `pitch-arrow-${team.replace(/[^a-zA-Z0-9]/g, "-")}`
}

function resolvePoint(x: number, y: number, mirror: boolean): [number, number] {
  return mirror ? [PITCH_LENGTH - x, PITCH_WIDTH - y] : [x, y]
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
  onSelect?: (event: EventPublic) => void
}

function EventMarker({
  event,
  color,
  mirror,
  isSelected,
  onSelect,
}: EventMarkerProps) {
  if (event.location_x == null || event.location_y == null) return null

  const [x, y] = resolvePoint(event.location_x, event.location_y, mirror)

  const radius = radiusForType(event.type_name)
  const ringRadius = radius + SELECTION_RING_PAD
  const isShot = event.type_name === "Shot"
  const rawEndLocation = hasEndLocation(event) ? event : null
  const endPoint = rawEndLocation
    ? resolvePoint(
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

  return (
    <g>
      {endPoint && (
        <line
          x1={x}
          y1={y}
          x2={endPoint[0]}
          y2={endPoint[1]}
          stroke={color}
          strokeWidth={isSelected ? 2 : 1.4}
          strokeDasharray={dashArrayForType(event.type_name)}
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
          markerEnd={`url(#${markerIdForTeam(event.team)})`}
          opacity={isSelected ? 1 : 0.7}
        />
      )}
      <Tooltip>
        <TooltipTrigger asChild>
          {/* biome-ignore lint/a11y/useSemanticElements: SVG <g> cannot use HTML <button> */}
          <g
            role="button"
            tabIndex={0}
            aria-label={`${event.type_name} by ${event.player ?? "unknown player"} at ${formatMinute(event)}`}
            aria-pressed={isSelected}
            onClick={() => onSelect?.(event)}
            onKeyDown={handleKeyDown}
            className="cursor-pointer outline-none"
          >
            {isSelected &&
              (isShot ? (
                <rect
                  x={x - ringRadius}
                  y={y - ringRadius}
                  width={ringRadius * 2}
                  height={ringRadius * 2}
                  transform={`rotate(45 ${x} ${y})`}
                  fill="none"
                  stroke="white"
                  strokeWidth={2.2}
                  vectorEffect="non-scaling-stroke"
                />
              ) : (
                <circle
                  cx={x}
                  cy={y}
                  r={ringRadius}
                  fill="none"
                  stroke="white"
                  strokeWidth={2.2}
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
                stroke={isSelected ? "white" : "var(--pitch-frame)"}
                strokeWidth={isSelected ? 1.6 : 0.8}
                vectorEffect="non-scaling-stroke"
              />
            ) : (
              <circle
                cx={x}
                cy={y}
                r={radius}
                fill={color}
                stroke={isSelected ? "white" : "var(--pitch-frame)"}
                strokeWidth={isSelected ? 1.6 : 0.8}
                vectorEffect="non-scaling-stroke"
              />
            )}
          </g>
        </TooltipTrigger>
        <TooltipContent>
          <div className="flex flex-col gap-0.5">
            <span className="font-medium">
              {event.player ?? "Unknown player"}
            </span>
            <span className="text-muted-foreground">
              {event.type_name} · {formatMinute(event)}
            </span>
          </div>
        </TooltipContent>
      </Tooltip>
    </g>
  )
}

export function PitchEventLayer({
  events,
  colorByTeam,
  selectedEventId = null,
  onSelectEvent,
}: PitchEventLayerProps) {
  const teams = Object.keys(colorByTeam)
  const mirroredTeam = teams.length >= 2 ? teams[1] : null

  const orderedEvents = selectedEventId
    ? [
        ...events.filter((e) => e.id !== selectedEventId),
        ...events.filter((e) => e.id === selectedEventId),
      ]
    : events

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
      {orderedEvents.map((event) => (
        <EventMarker
          key={event.id}
          event={event}
          color={colorByTeam[event.team] ?? FALLBACK_COLOR}
          mirror={event.team === mirroredTeam}
          isSelected={event.id === selectedEventId}
          onSelect={onSelectEvent}
        />
      ))}
    </g>
  )
}
