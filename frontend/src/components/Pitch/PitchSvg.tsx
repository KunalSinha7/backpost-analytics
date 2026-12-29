import { type ReactNode, useId } from "react"
import { cn } from "@/lib/utils"

const LENGTH = 120
const WIDTH = 80
export const PITCH_FRAME_PAD_X = 3.5
const FRAME_PAD_Y = 2.5
export const PITCH_FRAME_PAD_TOP_EXPANDED = 5.5
export const PITCH_FRAME_PAD_BOT_EXPANDED = 7.8
const BAND_WIDTH = 10

const CENTER_X = LENGTH / 2
const CENTER_Y = WIDTH / 2
const CENTER_CIRCLE_RADIUS = 9.15
const CENTER_SPOT_RADIUS = 0.4

const PENALTY_AREA_LENGTH = 18
const PENALTY_AREA_WIDTH = 44
const PENALTY_AREA_Y = (WIDTH - PENALTY_AREA_WIDTH) / 2

const SIX_YARD_LENGTH = 6
const SIX_YARD_WIDTH = 20
const SIX_YARD_Y = (WIDTH - SIX_YARD_WIDTH) / 2

const PENALTY_SPOT_DISTANCE = 12
const PENALTY_SPOT_RADIUS = 0.4

const GOAL_WIDTH = 8
const GOAL_DEPTH = 2
const GOAL_Y = (WIDTH - GOAL_WIDTH) / 2

const CORNER_ARC_RADIUS = 1
const LINE_WIDTH = 0.9

interface PitchSvgProps {
  className?: string
  reserveChrome?: boolean
  topRail?: ReactNode
  bottomCaption?: ReactNode
  children?: ReactNode
}

export function PitchSvg({
  className,
  reserveChrome = false,
  topRail,
  bottomCaption,
  children,
}: PitchSvgProps) {
  const turfPatternId = useId()
  const hasChrome = reserveChrome || topRail != null || bottomCaption != null
  const padTop = hasChrome ? PITCH_FRAME_PAD_TOP_EXPANDED : FRAME_PAD_Y
  const padBot = hasChrome ? PITCH_FRAME_PAD_BOT_EXPANDED : FRAME_PAD_Y
  const viewBoxWidth = LENGTH + PITCH_FRAME_PAD_X * 2
  const viewBoxHeight = WIDTH + padTop + padBot

  return (
    <svg
      viewBox={`${-PITCH_FRAME_PAD_X} ${-padTop} ${viewBoxWidth} ${viewBoxHeight}`}
      preserveAspectRatio="xMidYMid meet"
      width="100%"
      role="img"
      aria-label="Soccer pitch"
      className={cn("block h-auto w-full", className)}
    >
      <defs>
        <pattern
          id={turfPatternId}
          patternUnits="userSpaceOnUse"
          width={BAND_WIDTH * 2}
          height={WIDTH}
        >
          <rect
            x={0}
            y={0}
            width={BAND_WIDTH}
            height={WIDTH}
            fill="var(--pitch-bg)"
          />
          <rect
            x={BAND_WIDTH}
            y={0}
            width={BAND_WIDTH}
            height={WIDTH}
            fill="var(--pitch-band)"
          />
        </pattern>
      </defs>

      <rect
        x={-PITCH_FRAME_PAD_X}
        y={-padTop}
        width={viewBoxWidth}
        height={viewBoxHeight}
        fill="var(--pitch-frame)"
      />

      {topRail}

      <rect
        x={0}
        y={0}
        width={LENGTH}
        height={WIDTH}
        fill={`url(#${turfPatternId})`}
      />

      <g fill="none" stroke="var(--pitch-line)" strokeWidth={LINE_WIDTH}>
        <rect
          x={0}
          y={0}
          width={LENGTH}
          height={WIDTH}
          vectorEffect="non-scaling-stroke"
        />

        <line
          x1={CENTER_X}
          y1={0}
          x2={CENTER_X}
          y2={WIDTH}
          vectorEffect="non-scaling-stroke"
        />

        <circle
          cx={CENTER_X}
          cy={CENTER_Y}
          r={CENTER_CIRCLE_RADIUS}
          vectorEffect="non-scaling-stroke"
        />
        <circle
          cx={CENTER_X}
          cy={CENTER_Y}
          r={CENTER_SPOT_RADIUS}
          fill="var(--pitch-line)"
          stroke="none"
          vectorEffect="non-scaling-stroke"
        />

        <rect
          x={0}
          y={PENALTY_AREA_Y}
          width={PENALTY_AREA_LENGTH}
          height={PENALTY_AREA_WIDTH}
          vectorEffect="non-scaling-stroke"
        />
        <rect
          x={LENGTH - PENALTY_AREA_LENGTH}
          y={PENALTY_AREA_Y}
          width={PENALTY_AREA_LENGTH}
          height={PENALTY_AREA_WIDTH}
          vectorEffect="non-scaling-stroke"
        />

        <rect
          x={0}
          y={SIX_YARD_Y}
          width={SIX_YARD_LENGTH}
          height={SIX_YARD_WIDTH}
          vectorEffect="non-scaling-stroke"
        />
        <rect
          x={LENGTH - SIX_YARD_LENGTH}
          y={SIX_YARD_Y}
          width={SIX_YARD_LENGTH}
          height={SIX_YARD_WIDTH}
          vectorEffect="non-scaling-stroke"
        />

        <circle
          cx={PENALTY_SPOT_DISTANCE}
          cy={CENTER_Y}
          r={PENALTY_SPOT_RADIUS}
          fill="var(--pitch-line)"
          stroke="none"
          vectorEffect="non-scaling-stroke"
        />
        <circle
          cx={LENGTH - PENALTY_SPOT_DISTANCE}
          cy={CENTER_Y}
          r={PENALTY_SPOT_RADIUS}
          fill="var(--pitch-line)"
          stroke="none"
          vectorEffect="non-scaling-stroke"
        />

        <path
          d={`M ${PENALTY_AREA_LENGTH} ${CENTER_Y - 7.9} A ${CENTER_CIRCLE_RADIUS} ${CENTER_CIRCLE_RADIUS} 0 0 1 ${PENALTY_AREA_LENGTH} ${CENTER_Y + 7.9}`}
          vectorEffect="non-scaling-stroke"
        />
        <path
          d={`M ${LENGTH - PENALTY_AREA_LENGTH} ${CENTER_Y - 7.9} A ${CENTER_CIRCLE_RADIUS} ${CENTER_CIRCLE_RADIUS} 0 0 0 ${LENGTH - PENALTY_AREA_LENGTH} ${CENTER_Y + 7.9}`}
          vectorEffect="non-scaling-stroke"
        />

        <rect
          x={-GOAL_DEPTH}
          y={GOAL_Y}
          width={GOAL_DEPTH}
          height={GOAL_WIDTH}
          vectorEffect="non-scaling-stroke"
        />
        <rect
          x={LENGTH}
          y={GOAL_Y}
          width={GOAL_DEPTH}
          height={GOAL_WIDTH}
          vectorEffect="non-scaling-stroke"
        />

        <path
          d={`M 0 ${CORNER_ARC_RADIUS} A ${CORNER_ARC_RADIUS} ${CORNER_ARC_RADIUS} 0 0 0 ${CORNER_ARC_RADIUS} 0`}
          vectorEffect="non-scaling-stroke"
        />
        <path
          d={`M ${LENGTH - CORNER_ARC_RADIUS} 0 A ${CORNER_ARC_RADIUS} ${CORNER_ARC_RADIUS} 0 0 0 ${LENGTH} ${CORNER_ARC_RADIUS}`}
          vectorEffect="non-scaling-stroke"
        />
        <path
          d={`M ${LENGTH} ${WIDTH - CORNER_ARC_RADIUS} A ${CORNER_ARC_RADIUS} ${CORNER_ARC_RADIUS} 0 0 0 ${LENGTH - CORNER_ARC_RADIUS} ${WIDTH}`}
          vectorEffect="non-scaling-stroke"
        />
        <path
          d={`M ${CORNER_ARC_RADIUS} ${WIDTH} A ${CORNER_ARC_RADIUS} ${CORNER_ARC_RADIUS} 0 0 0 0 ${WIDTH - CORNER_ARC_RADIUS}`}
          vectorEffect="non-scaling-stroke"
        />
      </g>

      {children}

      {bottomCaption}
    </svg>
  )
}
