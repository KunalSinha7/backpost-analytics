import type { EventPublic } from "@/client"
import {
  type BallTimeline,
  formatShortPlayerName,
  getCutWindowStart,
  isGoalEvent,
  PITCH_LENGTH,
  PITCH_WIDTH,
  resolveActorTagAnchor,
  resolvePitchPoint,
  shotMarkerRadius,
  type TimelineSample,
  type TrailStyle,
} from "@/lib/pitchAnimation"
import type { ResolvedPitchPalette } from "@/lib/pitchPalette"
import {
  type Player360Options,
  type PlayerTimelineModel,
  samplePlayersAt,
} from "@/lib/pitchPlayers360"

export const PITCH_STAGE_PAD_X = 3.5
export const PITCH_STAGE_PAD_Y = 2.5
export const PITCH_STAGE_WIDTH = 127
export const PITCH_STAGE_HEIGHT = 85

const SPATIAL_GRID_COLS = 12
const SPATIAL_GRID_ROWS = 8
const SPATIAL_CELL_SIZE = 10
const DEFAULT_HIT_RADIUS_YDS = 3.2

const BAND_WIDTH = 10
const PENALTY_AREA_LENGTH = 18
const PENALTY_AREA_WIDTH = 44
const SIX_YARD_LENGTH = 6
const SIX_YARD_WIDTH = 20
const CENTER_CIRCLE_RADIUS = 9.15
const PENALTY_SPOT_DISTANCE = 12
const GOAL_WIDTH = 8
const GOAL_DEPTH = 2
const CORNER_ARC_RADIUS = 1

const STATIC_DENSE_THRESHOLD = 250
const GOAL_RING_COLOR = "#F5C542"
const WHITE_INK = "#FAF8F4"
const BALL_STROKE = "#141C1F"
const TAG_STROKE = "#111C18"
const FADING_TRAIL_LENGTH = 4
const SHOT_PULSE_THRESHOLD = 0.68

export type Canvas2DContext =
  CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D

export interface PitchViewport {
  scale: number
  originX: number
  originY: number
  width: number
  height: number
  px: (x: number) => number
  py: (y: number) => number
}

export function computePitchViewport(
  width: number,
  height: number,
  offsetX = 0,
  offsetY = 0,
): PitchViewport {
  const scale = Math.min(width / PITCH_STAGE_WIDTH, height / PITCH_STAGE_HEIGHT)
  const originX = offsetX + (width - PITCH_STAGE_WIDTH * scale) / 2
  const originY = offsetY + (height - PITCH_STAGE_HEIGHT * scale) / 2
  return {
    scale,
    originX,
    originY,
    width,
    height,
    px: (x: number) => originX + (x + PITCH_STAGE_PAD_X) * scale,
    py: (y: number) => originY + (y + PITCH_STAGE_PAD_Y) * scale,
  }
}

interface SpatialEntry {
  event: EventPublic
  x: number
  y: number
  order: number
}

export interface PitchSpatialIndex {
  cells: SpatialEntry[][]
}

function clampCell(value: number, maxIndex: number): number {
  if (value < 0) return 0
  if (value > maxIndex) return maxIndex
  return value
}

export function createPitchSpatialIndex(
  events: EventPublic[],
  mirroredTeam: string | null,
): PitchSpatialIndex {
  const cells: SpatialEntry[][] = Array.from(
    { length: SPATIAL_GRID_COLS * SPATIAL_GRID_ROWS },
    () => [],
  )

  for (let i = 0; i < events.length; i += 1) {
    const event = events[i]
    if (event.location_x == null || event.location_y == null) continue
    const [x, y] = resolvePitchPoint(
      event.location_x,
      event.location_y,
      mirroredTeam != null && event.team === mirroredTeam,
    )
    const col = clampCell(
      Math.floor(x / SPATIAL_CELL_SIZE),
      SPATIAL_GRID_COLS - 1,
    )
    const row = clampCell(
      Math.floor(y / SPATIAL_CELL_SIZE),
      SPATIAL_GRID_ROWS - 1,
    )
    cells[row * SPATIAL_GRID_COLS + col].push({ event, x, y, order: i })
  }

  return { cells }
}

export function queryNearestEvent(
  index: PitchSpatialIndex,
  pitchX: number,
  pitchY: number,
  maxDistYds = DEFAULT_HIT_RADIUS_YDS,
): EventPublic | null {
  if (maxDistYds < 0) return null

  const minCol = clampCell(
    Math.floor((pitchX - maxDistYds) / SPATIAL_CELL_SIZE),
    SPATIAL_GRID_COLS - 1,
  )
  const maxCol = clampCell(
    Math.floor((pitchX + maxDistYds) / SPATIAL_CELL_SIZE),
    SPATIAL_GRID_COLS - 1,
  )
  const minRow = clampCell(
    Math.floor((pitchY - maxDistYds) / SPATIAL_CELL_SIZE),
    SPATIAL_GRID_ROWS - 1,
  )
  const maxRow = clampCell(
    Math.floor((pitchY + maxDistYds) / SPATIAL_CELL_SIZE),
    SPATIAL_GRID_ROWS - 1,
  )

  const maxDistSq = maxDistYds * maxDistYds
  let best: SpatialEntry | null = null
  let bestDistSq = maxDistSq

  for (let row = minRow; row <= maxRow; row += 1) {
    const rowOffset = row * SPATIAL_GRID_COLS
    for (let col = minCol; col <= maxCol; col += 1) {
      const bucket = index.cells[rowOffset + col]
      for (let i = 0; i < bucket.length; i += 1) {
        const entry = bucket[i]
        const dx = entry.x - pitchX
        const dy = entry.y - pitchY
        const distSq = dx * dx + dy * dy
        if (distSq > bestDistSq) continue
        if (best === null || distSq < bestDistSq || entry.order > best.order) {
          bestDistSq = distSq
          best = entry
        }
      }
    }
  }

  return best?.event ?? null
}

export interface PitchBackdropCache {
  key: string | null
  canvas: OffscreenCanvas | HTMLCanvasElement | null
}

export function createPitchBackdropCache(): PitchBackdropCache {
  return { key: null, canvas: null }
}

function buildBackdropCacheKey(
  viewport: PitchViewport,
  palette: ResolvedPitchPalette,
): string {
  return [
    viewport.width,
    viewport.height,
    viewport.scale,
    viewport.originX,
    viewport.originY,
    palette.pitchBg,
    palette.pitchBand,
    palette.pitchFrame,
    palette.pitchLine,
  ].join("|")
}

function createOffscreenBitmap(
  width: number,
  height: number,
): {
  canvas: OffscreenCanvas | HTMLCanvasElement
  ctx: Canvas2DContext
} | null {
  if (typeof OffscreenCanvas !== "undefined") {
    const canvas = new OffscreenCanvas(width, height)
    const ctx = canvas.getContext("2d")
    if (ctx) return { canvas, ctx }
  }
  if (
    typeof document !== "undefined" &&
    typeof document.createElement === "function"
  ) {
    const canvas = document.createElement("canvas")
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext("2d")
    if (ctx) return { canvas, ctx }
  }
  return null
}

function renderBackdropGeometry(
  ctx: Canvas2DContext,
  viewport: PitchViewport,
  palette: ResolvedPitchPalette,
): void {
  const { scale, originX, originY, px, py } = viewport

  ctx.save()
  ctx.fillStyle = palette.pitchFrame
  ctx.fillRect(
    originX,
    originY,
    PITCH_STAGE_WIDTH * scale,
    PITCH_STAGE_HEIGHT * scale,
  )

  const bandCount = PITCH_LENGTH / BAND_WIDTH
  for (let i = 0; i < bandCount; i += 1) {
    ctx.fillStyle = i % 2 === 0 ? palette.pitchBg : palette.pitchBand
    ctx.fillRect(
      px(i * BAND_WIDTH),
      py(0),
      BAND_WIDTH * scale,
      PITCH_WIDTH * scale,
    )
  }

  ctx.strokeStyle = palette.pitchLine
  ctx.lineWidth = Math.max(1, scale * 0.22)
  ctx.strokeRect(px(0), py(0), PITCH_LENGTH * scale, PITCH_WIDTH * scale)

  ctx.beginPath()
  ctx.moveTo(px(PITCH_LENGTH / 2), py(0))
  ctx.lineTo(px(PITCH_LENGTH / 2), py(PITCH_WIDTH))
  ctx.stroke()

  ctx.beginPath()
  ctx.arc(
    px(PITCH_LENGTH / 2),
    py(PITCH_WIDTH / 2),
    CENTER_CIRCLE_RADIUS * scale,
    0,
    Math.PI * 2,
  )
  ctx.stroke()

  ctx.fillStyle = palette.pitchLine
  for (const [sx, sy] of [
    [PITCH_LENGTH / 2, PITCH_WIDTH / 2],
    [PENALTY_SPOT_DISTANCE, PITCH_WIDTH / 2],
    [PITCH_LENGTH - PENALTY_SPOT_DISTANCE, PITCH_WIDTH / 2],
  ]) {
    ctx.beginPath()
    ctx.arc(px(sx), py(sy), Math.max(1.2, 0.4 * scale), 0, Math.PI * 2)
    ctx.fill()
  }

  const penaltyY = (PITCH_WIDTH - PENALTY_AREA_WIDTH) / 2
  const sixYardY = (PITCH_WIDTH - SIX_YARD_WIDTH) / 2
  const goalY = (PITCH_WIDTH - GOAL_WIDTH) / 2

  ctx.strokeRect(
    px(0),
    py(penaltyY),
    PENALTY_AREA_LENGTH * scale,
    PENALTY_AREA_WIDTH * scale,
  )
  ctx.strokeRect(
    px(PITCH_LENGTH - PENALTY_AREA_LENGTH),
    py(penaltyY),
    PENALTY_AREA_LENGTH * scale,
    PENALTY_AREA_WIDTH * scale,
  )
  ctx.strokeRect(
    px(0),
    py(sixYardY),
    SIX_YARD_LENGTH * scale,
    SIX_YARD_WIDTH * scale,
  )
  ctx.strokeRect(
    px(PITCH_LENGTH - SIX_YARD_LENGTH),
    py(sixYardY),
    SIX_YARD_LENGTH * scale,
    SIX_YARD_WIDTH * scale,
  )

  const arcHalfAngle = Math.acos(
    (PENALTY_AREA_LENGTH - PENALTY_SPOT_DISTANCE) / CENTER_CIRCLE_RADIUS,
  )
  ctx.beginPath()
  ctx.arc(
    px(PENALTY_SPOT_DISTANCE),
    py(PITCH_WIDTH / 2),
    CENTER_CIRCLE_RADIUS * scale,
    -arcHalfAngle,
    arcHalfAngle,
  )
  ctx.stroke()
  ctx.beginPath()
  ctx.arc(
    px(PITCH_LENGTH - PENALTY_SPOT_DISTANCE),
    py(PITCH_WIDTH / 2),
    CENTER_CIRCLE_RADIUS * scale,
    Math.PI - arcHalfAngle,
    Math.PI + arcHalfAngle,
  )
  ctx.stroke()

  ctx.strokeRect(
    px(-GOAL_DEPTH),
    py(goalY),
    GOAL_DEPTH * scale,
    GOAL_WIDTH * scale,
  )
  ctx.strokeRect(
    px(PITCH_LENGTH),
    py(goalY),
    GOAL_DEPTH * scale,
    GOAL_WIDTH * scale,
  )

  const cornerRadius = CORNER_ARC_RADIUS * scale
  for (const [cx, cy, startAngle, endAngle] of [
    [0, 0, 0, Math.PI / 2],
    [PITCH_LENGTH, 0, Math.PI / 2, Math.PI],
    [PITCH_LENGTH, PITCH_WIDTH, Math.PI, Math.PI * 1.5],
    [0, PITCH_WIDTH, Math.PI * 1.5, Math.PI * 2],
  ]) {
    ctx.beginPath()
    ctx.arc(px(cx), py(cy), cornerRadius, startAngle, endAngle)
    ctx.stroke()
  }
  ctx.restore()
}

export function drawPitchBackdrop(
  ctx: Canvas2DContext,
  viewport: PitchViewport,
  palette: ResolvedPitchPalette,
  cache?: PitchBackdropCache,
): void {
  if (!cache || viewport.scale <= 0) {
    renderBackdropGeometry(ctx, viewport, palette)
    return
  }

  const key = buildBackdropCacheKey(viewport, palette)
  if (cache.key !== key || !cache.canvas) {
    const stageWidth = Math.max(
      1,
      Math.ceil(PITCH_STAGE_WIDTH * viewport.scale),
    )
    const stageHeight = Math.max(
      1,
      Math.ceil(PITCH_STAGE_HEIGHT * viewport.scale),
    )
    const bitmap = createOffscreenBitmap(stageWidth, stageHeight)
    if (!bitmap) {
      renderBackdropGeometry(ctx, viewport, palette)
      return
    }
    const localViewport: PitchViewport = {
      scale: viewport.scale,
      originX: 0,
      originY: 0,
      width: stageWidth,
      height: stageHeight,
      px: (x: number) => (x + PITCH_STAGE_PAD_X) * viewport.scale,
      py: (y: number) => (y + PITCH_STAGE_PAD_Y) * viewport.scale,
    }
    renderBackdropGeometry(bitmap.ctx, localViewport, palette)
    cache.key = key
    cache.canvas = bitmap.canvas
  }

  ctx.drawImage(cache.canvas, viewport.originX, viewport.originY)
}

export interface StaticSceneOptions {
  palette: ResolvedPitchPalette
  homeTeam: string
  awayTeam: string
  teamColors?: Record<string, string>
  mirroredTeam: string | null
  selectedEventId?: string | null
  hoveredEventId?: string | null
  backdropCache?: PitchBackdropCache
}

function createTeamColorResolver(options: StaticSceneOptions) {
  const extras = new Map<string, string>()
  const altPalette = [options.palette.alt1, options.palette.alt2]

  return (team: string): string => {
    const override = options.teamColors?.[team]
    if (override) return override
    if (team === options.homeTeam) return options.palette.home
    if (team === options.awayTeam) return options.palette.away
    const existing = extras.get(team)
    if (existing) return existing
    const assigned = altPalette[extras.size % altPalette.length]
    extras.set(team, assigned)
    return assigned
  }
}

function drawArrowhead(
  ctx: Canvas2DContext,
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  sizePx: number,
): void {
  const angle = Math.atan2(y2 - y1, x2 - x1)
  const spread = Math.PI / 6
  ctx.beginPath()
  ctx.moveTo(x2, y2)
  ctx.lineTo(
    x2 - sizePx * Math.cos(angle - spread),
    y2 - sizePx * Math.sin(angle - spread),
  )
  ctx.lineTo(
    x2 - sizePx * Math.cos(angle + spread),
    y2 - sizePx * Math.sin(angle + spread),
  )
  ctx.closePath()
  ctx.fill()
}

function drawStaticEventMarker(
  ctx: Canvas2DContext,
  event: EventPublic,
  viewport: PitchViewport,
  color: string,
  frameStroke: string,
  mirroredTeam: string | null,
  highlight: "none" | "hover" | "select",
): void {
  if (event.location_x == null || event.location_y == null) return
  const mirror = mirroredTeam != null && event.team === mirroredTeam
  const [sx, sy] = resolvePitchPoint(event.location_x, event.location_y, mirror)
  const x = viewport.px(sx)
  const y = viewport.py(sy)
  const radius = shotMarkerRadius(event) * viewport.scale
  const isGoal = isGoalEvent(event)

  ctx.save()
  if (event.type_name === "Shot") {
    ctx.translate(x, y)
    ctx.rotate(Math.PI / 4)
    ctx.fillStyle = color
    ctx.strokeStyle = frameStroke
    ctx.lineWidth = 0.8
    ctx.globalAlpha = isGoal || highlight !== "none" ? 1 : 0.78
    ctx.beginPath()
    ctx.rect(-radius, -radius, radius * 2, radius * 2)
    ctx.fill()
    ctx.stroke()

    if (isGoal) {
      const ringRadius = radius + 0.5 * viewport.scale
      ctx.globalAlpha = 1
      ctx.strokeStyle = GOAL_RING_COLOR
      ctx.lineWidth = 1.6
      ctx.beginPath()
      ctx.rect(-ringRadius, -ringRadius, ringRadius * 2, ringRadius * 2)
      ctx.stroke()
    }

    if (highlight !== "none") {
      const pad = (highlight === "select" ? 0.9 : 0.65) * viewport.scale
      const ringRadius = radius + (isGoal ? pad + 0.4 * viewport.scale : pad)
      ctx.globalAlpha = highlight === "select" ? 1 : 0.85
      ctx.strokeStyle = WHITE_INK
      ctx.lineWidth = highlight === "select" ? 2.4 : 1.8
      ctx.beginPath()
      ctx.rect(-ringRadius, -ringRadius, ringRadius * 2, ringRadius * 2)
      ctx.stroke()
    }
  } else {
    ctx.fillStyle = color
    ctx.strokeStyle = frameStroke
    ctx.lineWidth = 0.8
    ctx.globalAlpha = 1
    ctx.beginPath()
    ctx.arc(x, y, radius, 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()

    if (highlight !== "none") {
      const ringRadius =
        radius + (highlight === "select" ? 0.85 : 0.6) * viewport.scale
      ctx.globalAlpha = highlight === "select" ? 1 : 0.85
      ctx.strokeStyle = WHITE_INK
      ctx.lineWidth = highlight === "select" ? 2.4 : 1.8
      ctx.beginPath()
      ctx.arc(x, y, ringRadius, 0, Math.PI * 2)
      ctx.stroke()
    }
  }
  ctx.restore()
}

export function drawStaticScene(
  ctx: Canvas2DContext,
  viewport: PitchViewport,
  events: EventPublic[],
  options: StaticSceneOptions,
): void {
  const { palette, mirroredTeam, selectedEventId, hoveredEventId } = options
  drawPitchBackdrop(ctx, viewport, palette, options.backdropCache)

  const resolveTeamColor = createTeamColorResolver(options)
  const lineAlpha = events.length > STATIC_DENSE_THRESHOLD ? 0.55 : 0.7
  const arrowSizePx = Math.max(4, viewport.scale * 1.15)
  const dashPattern = [2.4 * viewport.scale * 0.45, 1.4 * viewport.scale * 0.45]

  ctx.save()
  ctx.lineCap = "round"
  for (let i = 0; i < events.length; i += 1) {
    const event = events[i]
    if (
      event.location_x == null ||
      event.location_y == null ||
      event.end_location_x == null ||
      event.end_location_y == null
    ) {
      continue
    }
    const mirror = mirroredTeam != null && event.team === mirroredTeam
    const [sx, sy] = resolvePitchPoint(
      event.location_x,
      event.location_y,
      mirror,
    )
    const [ex, ey] = resolvePitchPoint(
      event.end_location_x,
      event.end_location_y,
      mirror,
    )
    const x1 = viewport.px(sx)
    const y1 = viewport.py(sy)
    const x2 = viewport.px(ex)
    const y2 = viewport.py(ey)
    const color = resolveTeamColor(event.team)

    ctx.globalAlpha = lineAlpha
    ctx.strokeStyle = color
    ctx.fillStyle = color
    ctx.lineWidth = 1.25
    ctx.setLineDash(event.type_name === "Carry" ? dashPattern : [])
    ctx.beginPath()
    ctx.moveTo(x1, y1)
    ctx.lineTo(x2, y2)
    ctx.stroke()

    if (Math.hypot(x2 - x1, y2 - y1) >= arrowSizePx * 0.9) {
      ctx.setLineDash([])
      drawArrowhead(ctx, x1, y1, x2, y2, arrowSizePx)
    }
  }
  ctx.setLineDash([])
  ctx.restore()

  const goalEvents: EventPublic[] = []
  let hoveredEvent: EventPublic | null = null
  let selectedEvent: EventPublic | null = null

  for (let i = 0; i < events.length; i += 1) {
    const event = events[i]
    if (event.location_x == null || event.location_y == null) continue
    if (selectedEventId != null && event.id === selectedEventId) {
      selectedEvent = event
      continue
    }
    if (hoveredEventId != null && event.id === hoveredEventId) {
      hoveredEvent = event
      continue
    }
    if (isGoalEvent(event)) {
      goalEvents.push(event)
      continue
    }
    drawStaticEventMarker(
      ctx,
      event,
      viewport,
      resolveTeamColor(event.team),
      palette.pitchFrame,
      mirroredTeam,
      "none",
    )
  }

  for (let i = 0; i < goalEvents.length; i += 1) {
    const event = goalEvents[i]
    drawStaticEventMarker(
      ctx,
      event,
      viewport,
      resolveTeamColor(event.team),
      palette.pitchFrame,
      mirroredTeam,
      "none",
    )
  }

  if (hoveredEvent) {
    drawStaticEventMarker(
      ctx,
      hoveredEvent,
      viewport,
      resolveTeamColor(hoveredEvent.team),
      palette.pitchFrame,
      mirroredTeam,
      "hover",
    )
  }

  if (selectedEvent) {
    drawStaticEventMarker(
      ctx,
      selectedEvent,
      viewport,
      resolveTeamColor(selectedEvent.team),
      palette.pitchFrame,
      mirroredTeam,
      "select",
    )
  }
}

export interface AnimatedSceneOptions {
  palette: ResolvedPitchPalette
  homeTeam: string
  trailStyle: TrailStyle
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
  playerModel?: PlayerTimelineModel | null
  playerOptions?: Player360Options
  backdropCache?: PitchBackdropCache
}

function drawRoundedRect(
  ctx: Canvas2DContext,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
): void {
  ctx.beginPath()
  ctx.moveTo(x + r, y)
  ctx.lineTo(x + w - r, y)
  ctx.quadraticCurveTo(x + w, y, x + w, y + r)
  ctx.lineTo(x + w, y + h - r)
  ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h)
  ctx.lineTo(x + r, y + h)
  ctx.quadraticCurveTo(x, y + h, x, y + h - r)
  ctx.lineTo(x, y + r)
  ctx.quadraticCurveTo(x, y, x + r, y)
  ctx.closePath()
}

export function drawAnimatedScene(
  ctx: Canvas2DContext,
  viewport: PitchViewport,
  timeline: BallTimeline,
  sample: TimelineSample,
  options: AnimatedSceneOptions,
): void {
  const { palette } = options
  const { scale, px, py } = viewport
  const event = sample.segment.event

  drawPitchBackdrop(ctx, viewport, palette, options.backdropCache)

  let actorDot: { x: number; y: number; opacity: number } | null = null

  if (options.playerModel && options.playerOptions?.showPlayers) {
    const playerSample = samplePlayersAt(
      options.playerModel,
      sample,
      options.playerOptions,
    )

    if (
      options.playerOptions.showCameraCone &&
      playerSample.visibleArea &&
      playerSample.visibleArea.length >= 6
    ) {
      const va = playerSample.visibleArea
      ctx.save()
      ctx.fillStyle = palette.offCam
      ctx.beginPath()
      ctx.moveTo(px(0), py(0))
      ctx.lineTo(px(PITCH_LENGTH), py(0))
      ctx.lineTo(px(PITCH_LENGTH), py(PITCH_WIDTH))
      ctx.lineTo(px(0), py(PITCH_WIDTH))
      ctx.closePath()
      ctx.moveTo(px(va[0]), py(va[1]))
      for (let k = 2; k + 1 < va.length; k += 2) {
        ctx.lineTo(px(va[k]), py(va[k + 1]))
      }
      ctx.closePath()
      ctx.fill("evenodd")

      ctx.strokeStyle = palette.frustum
      ctx.lineWidth = Math.max(0.85, scale * 0.18)
      ctx.setLineDash([scale * 1.8, scale * 1.4])
      ctx.beginPath()
      ctx.moveTo(px(va[0]), py(va[1]))
      for (let k = 2; k + 1 < va.length; k += 2) {
        ctx.lineTo(px(va[k]), py(va[k + 1]))
      }
      ctx.closePath()
      ctx.stroke()
      ctx.setLineDash([])
      ctx.restore()
    }

    if (options.playerOptions.showMotionTails) {
      for (const dot of playerSample.players) {
        if (dot.tailX == null || dot.tailY == null) continue
        ctx.save()
        ctx.strokeStyle = dot.isHome ? palette.home : palette.away
        ctx.globalAlpha = dot.opacity * 0.45
        ctx.lineWidth = Math.max(1.2, scale * 0.34)
        ctx.lineCap = "round"
        ctx.beginPath()
        ctx.moveTo(px(dot.tailX), py(dot.tailY))
        ctx.lineTo(px(dot.x), py(dot.y))
        ctx.stroke()
        ctx.restore()
      }
    }

    for (const dot of playerSample.players) {
      if (dot.isActor) actorDot = { x: dot.x, y: dot.y, opacity: dot.opacity }
      const cx = px(dot.x)
      const cy = py(dot.y)
      const fill = dot.isHome ? palette.home : palette.awayCenter
      const stroke = dot.isHome ? WHITE_INK : palette.away
      const strokeWidth = Math.max(
        dot.isHome ? 0.9 : 1.5,
        scale * (dot.isHome ? 0.24 : 0.44),
      )

      ctx.save()
      ctx.globalAlpha = dot.opacity

      if (dot.isActor) {
        ctx.strokeStyle = WHITE_INK
        ctx.lineWidth = Math.max(1.1, scale * 0.28)
        ctx.globalAlpha = dot.opacity * 0.92
        ctx.beginPath()
        ctx.arc(cx, cy, Math.max(4.5, scale * 2.55), 0, Math.PI * 2)
        ctx.stroke()
        ctx.globalAlpha = dot.opacity
      } else if (dot.isRecipient) {
        ctx.strokeStyle = WHITE_INK
        ctx.lineWidth = Math.max(1.0, scale * 0.24)
        ctx.setLineDash([scale * 1.1, scale * 0.8])
        ctx.globalAlpha = dot.opacity * 0.9
        ctx.beginPath()
        ctx.arc(cx, cy, Math.max(4.5, scale * 2.55), 0, Math.PI * 2)
        ctx.stroke()
        ctx.setLineDash([])
        ctx.globalAlpha = dot.opacity
      }

      ctx.fillStyle = fill
      ctx.strokeStyle = stroke
      ctx.lineWidth = strokeWidth
      if (dot.isKeeper) {
        const size = Math.max(7, scale * 3.4)
        drawRoundedRect(
          ctx,
          cx - size / 2,
          cy - size / 2,
          size,
          size,
          scale * 0.7,
        )
        ctx.fill()
        ctx.stroke()
      } else {
        ctx.beginPath()
        ctx.arc(cx, cy, Math.max(3.2, scale * 1.65), 0, Math.PI * 2)
        ctx.fill()
        ctx.stroke()
      }

      const label = dot.isKeeper
        ? "GK"
        : dot.jerseyNumber != null
          ? String(dot.jerseyNumber)
          : null
      if (label) {
        ctx.fillStyle = dot.isHome ? WHITE_INK : palette.awayInk
        ctx.font = `700 ${Math.max(
          7,
          Math.round(scale * (dot.isKeeper ? 1.48 : 1.72)),
        )}px ui-monospace, "SF Mono", Menlo, monospace`
        ctx.textAlign = "center"
        ctx.textBaseline = "middle"
        ctx.fillText(label, cx, cy + 0.3)
        ctx.textAlign = "left"
      }

      ctx.restore()
    }
  }

  const windowStart = getCutWindowStart(timeline, sample.segmentIndex)
  const trailLimit =
    options.trailStyle === "active"
      ? 0
      : options.trailStyle === "fading"
        ? FADING_TRAIL_LENGTH
        : Number.POSITIVE_INFINITY

  for (let i = windowStart; i <= sample.segmentIndex; i += 1) {
    const segment = timeline.segments[i]
    const age = sample.segmentIndex - i
    if (age > trailLimit && i !== sample.segmentIndex) continue

    const isCurrent = i === sample.segmentIndex
    const color =
      segment.event.team === options.homeTeam ? palette.home : palette.away
    const alpha =
      options.trailStyle === "full"
        ? isCurrent
          ? 1
          : 0.6
        : isCurrent
          ? 1
          : Math.max(0.18, 0.72 - age * 0.16)
    const endX = isCurrent ? sample.ballX : segment.endX
    const endY = isCurrent ? sample.ballY : segment.endY

    ctx.save()
    ctx.globalAlpha = alpha
    if (segment.hasTravel) {
      ctx.strokeStyle = color
      ctx.lineWidth = Math.max(1.4, scale * (isCurrent ? 0.55 : 0.35))
      ctx.lineCap = "round"
      if (segment.event.type_name === "Carry") {
        ctx.setLineDash([scale * 2.2, scale * 1.4])
      }
      ctx.beginPath()
      ctx.moveTo(px(segment.startX), py(segment.startY))
      ctx.lineTo(px(endX), py(endY))
      ctx.stroke()
      ctx.setLineDash([])
    }
    ctx.fillStyle = color
    ctx.strokeStyle = WHITE_INK
    ctx.lineWidth = Math.max(0.6, scale * 0.12)
    ctx.beginPath()
    ctx.arc(
      px(segment.startX),
      py(segment.startY),
      Math.max(1.6, scale * (isCurrent ? 1.0 : 0.65)),
      0,
      Math.PI * 2,
    )
    ctx.fill()
    ctx.stroke()
    ctx.restore()
  }

  if (event.type_name === "Shot" && sample.rawProgress > SHOT_PULSE_THRESHOLD) {
    const pulseProgress = (sample.rawProgress - SHOT_PULSE_THRESHOLD) / 0.32
    ctx.save()
    ctx.strokeStyle = isGoalEvent(event)
      ? GOAL_RING_COLOR
      : event.team === options.homeTeam
        ? palette.home
        : palette.away
    ctx.lineWidth = Math.max(1.2, scale * (isGoalEvent(event) ? 0.5 : 0.35))
    ctx.globalAlpha = Math.max(0, 1 - pulseProgress)
    ctx.beginPath()
    ctx.arc(
      px(sample.segment.endX),
      py(sample.segment.endY),
      (2.3 + pulseProgress * 3.2) * scale,
      0,
      Math.PI * 2,
    )
    ctx.stroke()
    ctx.restore()
  }

  ctx.save()
  ctx.fillStyle = BALL_STROKE
  ctx.globalAlpha = 0.34
  ctx.beginPath()
  ctx.arc(
    px(sample.ballX),
    py(sample.ballY) + Math.max(1, scale * 0.25),
    Math.max(2.6, scale * 1.3),
    0,
    Math.PI * 2,
  )
  ctx.fill()
  ctx.restore()

  ctx.save()
  ctx.fillStyle = WHITE_INK
  ctx.strokeStyle = BALL_STROKE
  ctx.lineWidth = Math.max(1.2, scale * 0.22)
  ctx.beginPath()
  ctx.arc(
    px(sample.ballX),
    py(sample.ballY),
    Math.max(2.4, scale * 1.08),
    0,
    Math.PI * 2,
  )
  ctx.fill()
  ctx.stroke()
  ctx.restore()

  const actorTag = formatShortPlayerName(
    event.player,
    event.player_id,
    options.displayNameByPlayerId,
    options.displayNameByPlayerName,
  )
  if (actorTag) {
    const anchor = resolveActorTagAnchor(sample, actorDot)
    if (anchor.opacity > 0.05) {
      const tagY =
        anchor.y < 7.5
          ? anchor.y + (anchor.hasPlayerDot ? 4.3 : 3.4)
          : anchor.y - (anchor.hasPlayerDot ? 3.5 : 2.6)
      const align: CanvasTextAlign =
        anchor.x < 10
          ? "start"
          : anchor.x > PITCH_LENGTH - 10
            ? "end"
            : "center"
      const tagX =
        align === "start"
          ? Math.max(1.2, anchor.x - 1.5)
          : align === "end"
            ? Math.min(PITCH_LENGTH - 1.2, anchor.x + 1.5)
            : anchor.x

      ctx.save()
      ctx.globalAlpha = anchor.opacity
      ctx.font = `700 ${Math.max(9, Math.round(scale * 2.25))}px "Archivo", "Helvetica Neue", sans-serif`
      ctx.textAlign = align
      ctx.textBaseline = "middle"
      ctx.lineJoin = "round"
      ctx.strokeStyle = TAG_STROKE
      ctx.lineWidth = Math.max(2.6, scale * 0.95)
      ctx.strokeText(actorTag, px(tagX), py(tagY))
      ctx.fillStyle = WHITE_INK
      ctx.fillText(actorTag, px(tagX), py(tagY))
      ctx.restore()
    }
  }
}
