import {
  type BallTimeline,
  formatEventClock,
  getCutWindowStart,
  PITCH_LENGTH,
  PITCH_WIDTH,
  type TimelineSample,
  type TrailStyle,
} from "@/lib/pitchAnimation"

export type ExportThemeMode = "match" | "paper" | "dark"

export interface ResolvedPitchPalette {
  bg: string
  ink: string
  mutedFg: string
  border: string
  primary: string
  pitchBg: string
  pitchBand: string
  pitchFrame: string
  pitchLine: string
  railText: string
  offCam: string
  frustum: string
  home: string
  away: string
  awayCenter: string
  awayInk: string
}

export interface GifFrameOptions {
  width: number
  height: number
  trailStyle: TrailStyle
  showHeader: boolean
  showRails: boolean
  showCaptionBar: boolean
  title: string
  sequenceLabel: string
  homeTeam: string
  awayTeam: string
  palette: ResolvedPitchPalette
  jerseyByPlayerId?: Record<string, number>
  jerseyByPlayerName?: Record<string, number>
}

const FRAME_PAD_X = 3.5
const FRAME_PAD_TOP = 4.2
const FRAME_PAD_BOT = 7.8
const VIEWBOX_WIDTH = PITCH_LENGTH + FRAME_PAD_X * 2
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
const FADING_TRAIL_LENGTH = 4
const SHOT_PULSE_THRESHOLD = 0.68

const PAPER_PALETTE: ResolvedPitchPalette = {
  bg: "#F3EFE6",
  ink: "#141C1F",
  mutedFg: "#5D605D",
  border: "#DCD6C9",
  primary: "#1B5E42",
  pitchBg: "#1F4B38",
  pitchBand: "#1C4432",
  pitchFrame: "#163628",
  pitchLine: "rgba(247, 244, 236, 0.56)",
  railText: "rgba(247, 244, 236, 0.88)",
  offCam: "rgba(13, 28, 21, 0.54)",
  frustum: "rgba(247, 244, 236, 0.42)",
  home: "#DC4C38",
  away: "#EBB63B",
  awayCenter: "#FAF8F4",
  awayInk: "#141C1F",
}

const DARK_PALETTE: ResolvedPitchPalette = {
  bg: "#161817",
  ink: "#EDEAE2",
  mutedFg: "#949188",
  border: "#2B2E2B",
  primary: "#57B38B",
  pitchBg: "#193B2C",
  pitchBand: "#163527",
  pitchFrame: "#2A332E",
  pitchLine: "rgba(237, 234, 226, 0.48)",
  railText: "rgba(237, 234, 226, 0.86)",
  offCam: "rgba(7, 13, 10, 0.62)",
  frustum: "rgba(237, 234, 226, 0.36)",
  home: "#E8624D",
  away: "#F0C04E",
  awayCenter: "#193B2C",
  awayInk: "#EDEAE2",
}

export function resolveExportPalette(
  mode: ExportThemeMode,
  isDocumentDark: boolean,
): ResolvedPitchPalette {
  const useDark = mode === "dark" || (mode === "match" && isDocumentDark)
  return useDark ? DARK_PALETTE : PAPER_PALETTE
}

function slugifyPart(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
}

export function buildExportFilename(
  homeTeam: string,
  awayTeam: string,
  sequenceLabel: string,
): string {
  const home = slugifyPart(homeTeam) || "home"
  const away = slugifyPart(awayTeam) || "away"
  const seq = slugifyPart(sequenceLabel) || "sequence"
  return `${home}-vs-${away}-${seq}.gif`
}

function formatCaptionPlayer(
  name: string | null | undefined,
  options: GifFrameOptions,
  playerId?: string | null,
): string {
  if (!name) return "—"
  const jersey =
    (playerId ? options.jerseyByPlayerId?.[playerId] : undefined) ??
    options.jerseyByPlayerName?.[name]
  return jersey != null ? `#${jersey} ${name}` : name
}

export function renderTimelineFrameToCanvas(
  ctx: CanvasRenderingContext2D,
  timeline: BallTimeline,
  sample: TimelineSample,
  options: GifFrameOptions,
): void {
  const { width, height, palette } = options
  const event = sample.segment.event

  ctx.fillStyle = palette.bg
  ctx.fillRect(0, 0, width, height)

  const headerHeight = options.showHeader ? Math.round(height * 0.085) : 0
  const pad = Math.round(width * 0.025)
  const availWidth = width - pad * 2
  const availHeight = height - headerHeight - pad * 2
  const activePadTop = options.showRails ? FRAME_PAD_TOP : 2.5
  const activePadBot = options.showCaptionBar ? FRAME_PAD_BOT : 2.5
  const viewBoxWidth = VIEWBOX_WIDTH
  const viewBoxHeight = PITCH_WIDTH + activePadTop + activePadBot

  const scale = Math.min(availWidth / viewBoxWidth, availHeight / viewBoxHeight)
  const originX = pad + (availWidth - viewBoxWidth * scale) / 2
  const originY = headerHeight + pad + (availHeight - viewBoxHeight * scale) / 2

  const px = (x: number) => originX + (x + FRAME_PAD_X) * scale
  const py = (y: number) => originY + (y + activePadTop) * scale

  if (options.showHeader) {
    ctx.fillStyle = palette.ink
    ctx.font = `700 ${Math.round(height * 0.03)}px "Archivo", "Helvetica Neue", sans-serif`
    ctx.textBaseline = "middle"
    ctx.textAlign = "left"
    ctx.fillText(options.title, pad, headerHeight * 0.5)

    ctx.fillStyle = palette.mutedFg
    ctx.font = `500 ${Math.round(height * 0.022)}px ui-monospace, "SF Mono", Menlo, monospace`
    ctx.textAlign = "right"
    ctx.fillText(options.sequenceLabel, width - pad, headerHeight * 0.5)
    ctx.textAlign = "left"
  }

  ctx.fillStyle = palette.pitchFrame
  ctx.fillRect(originX, originY, viewBoxWidth * scale, viewBoxHeight * scale)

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

  const cornerR = CORNER_ARC_RADIUS * scale
  for (const [cx, cy, startAngle, endAngle] of [
    [0, 0, 0, Math.PI / 2],
    [PITCH_LENGTH, 0, Math.PI / 2, Math.PI],
    [PITCH_LENGTH, PITCH_WIDTH, Math.PI, Math.PI * 1.5],
    [0, PITCH_WIDTH, Math.PI * 1.5, Math.PI * 2],
  ]) {
    ctx.beginPath()
    ctx.arc(px(cx), py(cy), cornerR, startAngle, endAngle)
    ctx.stroke()
  }

  if (options.showRails) {
    ctx.textBaseline = "middle"
    ctx.font = `700 ${Math.max(9, Math.round(scale * 2.25))}px "Archivo", "Helvetica Neue", sans-serif`

    ctx.fillStyle = palette.home
    ctx.strokeStyle = "#FAF8F4"
    ctx.lineWidth = Math.max(0.7, scale * 0.14)
    ctx.beginPath()
    ctx.arc(px(1.6), py(-2.05), Math.max(2.5, scale * 1.05), 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()
    ctx.fillStyle = palette.railText
    ctx.textAlign = "left"
    ctx.fillText(`${options.homeTeam.toUpperCase()} →`, px(3.6), py(-1.95))

    ctx.fillStyle = palette.pitchBg
    ctx.strokeStyle = palette.away
    ctx.lineWidth = Math.max(1.2, scale * 0.3)
    ctx.beginPath()
    ctx.arc(px(118.4), py(-2.05), Math.max(2.5, scale * 1.05), 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()
    ctx.fillStyle = palette.railText
    ctx.textAlign = "right"
    ctx.fillText(`← ${options.awayTeam.toUpperCase()}`, px(116.4), py(-1.95))
    ctx.textAlign = "left"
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
    ctx.strokeStyle = "#FAF8F4"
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
    ctx.strokeStyle =
      event.team === options.homeTeam ? palette.home : palette.away
    ctx.lineWidth = Math.max(1.2, scale * 0.35)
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

  ctx.fillStyle = "rgba(0, 0, 0, 0.34)"
  ctx.beginPath()
  ctx.arc(
    px(sample.ballX),
    py(sample.ballY) + Math.max(1, scale * 0.25),
    Math.max(2.6, scale * 1.3),
    0,
    Math.PI * 2,
  )
  ctx.fill()

  ctx.fillStyle = "#FAF8F4"
  ctx.strokeStyle = "#141C1F"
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

  if (options.showCaptionBar) {
    ctx.save()
    ctx.strokeStyle = palette.pitchLine
    ctx.globalAlpha = 0.35
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.moveTo(px(0), py(82.4))
    ctx.lineTo(px(PITCH_LENGTH), py(82.4))
    ctx.stroke()
    ctx.restore()

    ctx.fillStyle =
      event.team === options.homeTeam ? palette.home : palette.away
    ctx.beginPath()
    ctx.arc(px(1.2), py(85.25), Math.max(2.2, scale * 0.95), 0, Math.PI * 2)
    ctx.fill()

    const actor = formatCaptionPlayer(event.player, options, event.player_id)
    const recipient = event.pass_recipient
      ? ` → ${formatCaptionPlayer(event.pass_recipient, options)}`
      : ""
    const captionText = `${formatEventClock(event)} · ${actor} · ${event.type_name}${recipient}`

    ctx.textBaseline = "middle"
    ctx.textAlign = "left"
    ctx.fillStyle = palette.railText
    ctx.font = `600 ${Math.max(9, Math.round(scale * 2.25))}px "Archivo", "Helvetica Neue", sans-serif`
    ctx.fillText(captionText, px(3.2), py(85.3))

    if (event.location_x != null && event.location_y != null) {
      ctx.textAlign = "right"
      ctx.fillStyle = palette.pitchLine
      ctx.font = `500 ${Math.max(8, Math.round(scale * 2.0))}px ui-monospace, "SF Mono", Menlo, monospace`
      ctx.fillText(
        `${event.location_x.toFixed(1)}, ${event.location_y.toFixed(1)}`,
        px(119.5),
        py(85.3),
      )
      ctx.textAlign = "left"
    }
  }
}
