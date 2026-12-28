import { PITCH_LENGTH, PITCH_WIDTH } from "@/lib/pitchAnimation"
import type { Player360Options, PlayerFrameSample } from "@/lib/pitchPlayers360"

const OUTFIELD_RADIUS = 1.65
const KEEPER_SIZE = 3.4
const KEEPER_RADIUS = 0.7
const HALO_RADIUS = 2.55

function buildPolygonPath(coords: number[]): string {
  if (coords.length < 6) return ""
  let path = `M ${coords[0]} ${coords[1]}`
  for (let i = 2; i + 1 < coords.length; i += 2) {
    path += ` L ${coords[i]} ${coords[i + 1]}`
  }
  return `${path} Z`
}

interface PitchPlayers360LayerProps {
  sample: PlayerFrameSample
  options: Player360Options
}

export function PitchPlayers360Layer({
  sample,
  options,
}: PitchPlayers360LayerProps) {
  if (!options.showPlayers || sample.source === "none") return null

  const conePath =
    options.showCameraCone && sample.visibleArea
      ? buildPolygonPath(sample.visibleArea)
      : ""

  return (
    <g data-layer="players-360" data-player-source={sample.source}>
      {conePath && (
        <g data-camera-cone="true">
          <path
            d={`M 0 0 H ${PITCH_LENGTH} V ${PITCH_WIDTH} H 0 Z ${conePath}`}
            fill="var(--pitch-off-cam)"
            fillRule="evenodd"
            pointerEvents="none"
          />
          <path
            d={conePath}
            fill="none"
            stroke="var(--pitch-frustum)"
            strokeWidth={0.85}
            strokeDasharray="1.8 1.4"
            vectorEffect="non-scaling-stroke"
            pointerEvents="none"
          />
        </g>
      )}

      {options.showMotionTails &&
        sample.players.map((dot) => {
          if (dot.tailX == null || dot.tailY == null) return null
          return (
            <line
              key={`tail-${dot.key}`}
              x1={dot.tailX}
              y1={dot.tailY}
              x2={dot.x}
              y2={dot.y}
              stroke={dot.isHome ? "var(--team-home)" : "var(--team-away)"}
              strokeWidth={1.6}
              strokeOpacity={dot.opacity * 0.45}
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
            />
          )
        })}

      {sample.players.map((dot) => {
        const label = dot.isKeeper
          ? "GK"
          : dot.jerseyNumber != null
            ? String(dot.jerseyNumber)
            : null
        const fill = dot.isHome
          ? "var(--team-home)"
          : "var(--pitch-away-center)"
        const stroke = dot.isHome ? "#FAF8F4" : "var(--team-away)"
        const strokeWidth = dot.isHome ? 0.38 : 0.65
        const textFill = dot.isHome ? "#FAF8F4" : "var(--pitch-away-ink)"
        const fontSize = dot.isKeeper ? 1.5 : 1.72

        return (
          <g
            key={dot.key}
            opacity={dot.opacity}
            data-player-team={dot.isHome ? "home" : "away"}
            data-player-keeper={dot.isKeeper ? "true" : undefined}
          >
            {dot.isActor && (
              <circle
                cx={dot.x}
                cy={dot.y}
                r={HALO_RADIUS}
                fill="none"
                stroke="#FAF8F4"
                strokeWidth={1.25}
                opacity={0.92}
                vectorEffect="non-scaling-stroke"
              />
            )}
            {!dot.isActor && dot.isRecipient && (
              <circle
                cx={dot.x}
                cy={dot.y}
                r={HALO_RADIUS}
                fill="none"
                stroke="#FAF8F4"
                strokeWidth={1.1}
                strokeDasharray="1.8 1.2"
                opacity={0.9}
                vectorEffect="non-scaling-stroke"
              />
            )}

            {dot.isKeeper ? (
              <rect
                x={dot.x - KEEPER_SIZE / 2}
                y={dot.y - KEEPER_SIZE / 2}
                width={KEEPER_SIZE}
                height={KEEPER_SIZE}
                rx={KEEPER_RADIUS}
                fill={fill}
                stroke={stroke}
                strokeWidth={strokeWidth}
              />
            ) : (
              <circle
                cx={dot.x}
                cy={dot.y}
                r={OUTFIELD_RADIUS}
                fill={fill}
                stroke={stroke}
                strokeWidth={strokeWidth}
              />
            )}

            {label && (
              <text
                x={dot.x}
                y={dot.y + 0.08}
                textAnchor="middle"
                dominantBaseline="central"
                fill={textFill}
                fontSize={fontSize}
                fontWeight={700}
                fontFamily="ui-monospace, 'SF Mono', Menlo, monospace"
              >
                {label}
              </text>
            )}
          </g>
        )
      })}
    </g>
  )
}
