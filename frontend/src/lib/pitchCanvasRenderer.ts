import {
  type BallTimeline,
  formatEventClock,
  formatEventOutcome,
  formatShortPlayerName,
  getCutWindowStart,
  isGoalEvent,
  PITCH_LENGTH,
  PITCH_WIDTH,
  resolveActorTagAnchor,
  type TimelineSample,
  type TrailStyle,
} from "@/lib/pitchAnimation"
import {
  type Player360Options,
  type PlayerTimelineModel,
  samplePlayersAt,
} from "@/lib/pitchPlayers360"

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
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
  playerModel?: PlayerTimelineModel | null
  playerOptions?: Player360Options
}

const FRAME_PAD_X = 3.5
const FRAME_PAD_TOP = 5.5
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
  const shortName =
    (playerId ? options.displayNameByPlayerId?.[playerId] : undefined) ??
    options.displayNameByPlayerName?.[name] ??
    name
  const jersey =
    (playerId ? options.jerseyByPlayerId?.[playerId] : undefined) ??
    options.jerseyByPlayerName?.[name]
  return jersey != null ? `#${jersey} ${shortName}` : shortName
}

function fitCanvasText(
  ctx: CanvasRenderingContext2D,
  text: string,
  maxWidth: number,
): string {
  if (typeof ctx.measureText !== "function") return text
  const initial = ctx.measureText(text)
  if (!initial || initial.width <= maxWidth) return text
  let trimmed = text
  while (
    trimmed.length > 1 &&
    (ctx.measureText(`${trimmed}…`)?.width ?? 0) > maxWidth
  ) {
    trimmed = trimmed.slice(0, -1)
  }
  return `${trimmed.trimEnd()}…`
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
    ctx.arc(px(1.6), py(-2.8), Math.max(2.5, scale * 1.05), 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()
    ctx.fillStyle = palette.railText
    ctx.textAlign = "left"
    ctx.fillText(`${options.homeTeam.toUpperCase()} →`, px(3.6), py(-2.75))

    ctx.fillStyle = palette.pitchBg
    ctx.strokeStyle = palette.away
    ctx.lineWidth = Math.max(1.2, scale * 0.3)
    ctx.beginPath()
    ctx.arc(px(118.4), py(-2.8), Math.max(2.5, scale * 1.05), 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()
    ctx.fillStyle = palette.railText
    ctx.textAlign = "right"
    ctx.fillText(`← ${options.awayTeam.toUpperCase()}`, px(116.4), py(-2.75))
    ctx.textAlign = "left"
  }

  const drawRoundedRect = (
    x: number,
    y: number,
    w: number,
    h: number,
    r: number,
  ) => {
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
      const stroke = dot.isHome ? "#FAF8F4" : palette.away
      const strokeWidth = Math.max(
        dot.isHome ? 0.9 : 1.5,
        scale * (dot.isHome ? 0.24 : 0.44),
      )

      ctx.save()
      ctx.globalAlpha = dot.opacity

      if (dot.isActor) {
        ctx.strokeStyle = "#FAF8F4"
        ctx.lineWidth = Math.max(1.1, scale * 0.28)
        ctx.globalAlpha = dot.opacity * 0.92
        ctx.beginPath()
        ctx.arc(cx, cy, Math.max(4.5, scale * 2.55), 0, Math.PI * 2)
        ctx.stroke()
        ctx.globalAlpha = dot.opacity
      } else if (dot.isRecipient) {
        ctx.strokeStyle = "#FAF8F4"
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
        drawRoundedRect(cx - size / 2, cy - size / 2, size, size, scale * 0.7)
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
        ctx.fillStyle = dot.isHome ? "#FAF8F4" : palette.awayInk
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
    ctx.strokeStyle = isGoalEvent(event)
      ? "#F5C542"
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
      ctx.strokeStyle = "#111C18"
      ctx.lineWidth = Math.max(2.6, scale * 0.95)
      ctx.strokeText(actorTag, px(tagX), py(tagY))
      ctx.fillStyle = "#FAF8F4"
      ctx.fillText(actorTag, px(tagX), py(tagY))
      ctx.restore()
    }
  }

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
    const outcome = formatEventOutcome(event)
    const recipient = event.pass_recipient
      ? ` → ${formatCaptionPlayer(event.pass_recipient, options)}`
      : ""
    const rawCaption = `${formatEventClock(event)} · ${actor} · ${event.type_name}${outcome ? ` (${outcome})` : ""}${recipient}`
    const hasCoords = event.location_x != null && event.location_y != null
    const maxCaptionWidth = hasCoords ? px(101) - px(3.2) : px(119.5) - px(3.2)

    ctx.textBaseline = "middle"
    ctx.textAlign = "left"
    ctx.fillStyle = palette.railText
    ctx.font = `600 ${Math.max(9, Math.round(scale * 2.25))}px "Archivo", "Helvetica Neue", sans-serif`
    ctx.fillText(
      fitCanvasText(ctx, rawCaption, maxCaptionWidth),
      px(3.2),
      py(85.3),
    )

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
