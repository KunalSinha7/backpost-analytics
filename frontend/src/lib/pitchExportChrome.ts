import type { EventPublic } from "@/client"
import {
  formatEventClock,
  formatEventOutcome,
  PITCH_LENGTH,
} from "@/lib/pitchAnimation"
import type { ResolvedPitchPalette } from "@/lib/pitchPalette"
import {
  type Canvas2DContext,
  computePitchViewport,
  PITCH_STAGE_HEIGHT,
  PITCH_STAGE_WIDTH,
  type PitchViewport,
} from "@/lib/pitchSceneRenderer"

export type ExportFramingPreset = "plate" | "social"

export interface ExportChromeLayout {
  width: number
  height: number
  headerHeight: number
  railHeight: number
  captionHeight: number
  pitchRect: { x: number; y: number; width: number; height: number }
  pitchViewport: PitchViewport
}

export interface ExportChromeOptions {
  preset: ExportFramingPreset
  palette: ResolvedPitchPalette
  title: string
  sequenceLabel: string
  homeTeam: string
  awayTeam: string
  showRails: boolean
  showCaptionBar: boolean
  jerseyByPlayerId?: Record<string, number>
  jerseyByPlayerName?: Record<string, number>
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
}

const SOCIAL_HEADER_HEIGHT_RATIO = 0.085
const SOCIAL_OUTER_PAD_RATIO = 0.025
const RAIL_BAND_UNITS = 3.8
const CAPTION_BAND_UNITS = 5.4
const WHITE_INK = "#FAF8F4"
const SANS_FONT_FAMILY = '"Archivo", "Helvetica Neue", sans-serif'
const MONO_FONT_FAMILY = 'ui-monospace, "SF Mono", Menlo, monospace'

export function computeExportLayout(
  width: number,
  height: number,
  options: Pick<ExportChromeOptions, "preset" | "showRails" | "showCaptionBar">,
): ExportChromeLayout {
  const isSocial = options.preset === "social"
  const headerHeight = isSocial
    ? Math.round(height * SOCIAL_HEADER_HEIGHT_RATIO)
    : 0
  const outerPad = isSocial ? Math.round(width * SOCIAL_OUTER_PAD_RATIO) : 0
  const availWidth = Math.max(1, width - outerPad * 2)
  const availHeight = Math.max(1, height - headerHeight - outerPad * 2)

  const railUnits = options.showRails ? RAIL_BAND_UNITS : 0
  const captionUnits = options.showCaptionBar ? CAPTION_BAND_UNITS : 0
  const totalHeightUnits = PITCH_STAGE_HEIGHT + railUnits + captionUnits

  const scale = Math.min(
    availWidth / PITCH_STAGE_WIDTH,
    availHeight / totalHeightUnits,
  )
  const stageWidth = PITCH_STAGE_WIDTH * scale
  const stageHeight = PITCH_STAGE_HEIGHT * scale
  const railHeight = railUnits * scale
  const captionHeight = captionUnits * scale
  const totalBlockHeight = railHeight + stageHeight + captionHeight

  const blockX = outerPad + (availWidth - stageWidth) / 2
  const blockY = headerHeight + outerPad + (availHeight - totalBlockHeight) / 2

  const pitchRect = {
    x: blockX,
    y: blockY + railHeight,
    width: stageWidth,
    height: stageHeight,
  }
  const pitchViewport = computePitchViewport(
    pitchRect.width,
    pitchRect.height,
    pitchRect.x,
    pitchRect.y,
  )

  return {
    width,
    height,
    headerHeight,
    railHeight,
    captionHeight,
    pitchRect,
    pitchViewport,
  }
}

function measureTextWidth(ctx: Canvas2DContext, text: string): number {
  if (typeof ctx.measureText !== "function") return 0
  return ctx.measureText(text)?.width ?? 0
}

export function fitCanvasText(
  ctx: Canvas2DContext,
  text: string,
  maxWidth: number,
): string {
  if (maxWidth <= 0) return ""
  if (typeof ctx.measureText !== "function") return text
  if (measureTextWidth(ctx, text) <= maxWidth) return text

  let trimmed = text
  while (
    trimmed.length > 1 &&
    measureTextWidth(ctx, `${trimmed}…`) > maxWidth
  ) {
    trimmed = trimmed.slice(0, -1)
  }
  const candidate = `${trimmed.trimEnd()}…`
  if (measureTextWidth(ctx, candidate) <= maxWidth) {
    return candidate
  }
  return measureTextWidth(ctx, "…") <= maxWidth ? "…" : ""
}

function formatCaptionPlayer(
  name: string | null | undefined,
  options: ExportChromeOptions,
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

export function drawExportBackdropChrome(
  ctx: Canvas2DContext,
  layout: ExportChromeLayout,
  options: ExportChromeOptions,
): void {
  const { palette } = options
  const { scale, px } = layout.pitchViewport

  ctx.save()
  ctx.fillStyle = palette.bg
  ctx.fillRect(0, 0, layout.width, layout.height)

  if (options.preset === "social" && layout.headerHeight > 0) {
    const pad = Math.round(layout.width * SOCIAL_OUTER_PAD_RATIO)
    const headerCenterY = layout.headerHeight * 0.5
    const seqFont = `500 ${Math.max(9, Math.round(layout.height * 0.022))}px ${MONO_FONT_FAMILY}`
    const titleFont = `700 ${Math.max(11, Math.round(layout.height * 0.03))}px ${SANS_FONT_FAMILY}`

    ctx.textBaseline = "middle"
    ctx.font = seqFont
    const seqWidth = options.sequenceLabel
      ? measureTextWidth(ctx, options.sequenceLabel)
      : 0

    if (options.sequenceLabel) {
      ctx.fillStyle = palette.mutedFg
      ctx.textAlign = "right"
      ctx.fillText(options.sequenceLabel, layout.width - pad, headerCenterY)
    }

    const maxTitleWidth = Math.max(
      0,
      layout.width - pad * 2 - (seqWidth > 0 ? seqWidth + 12 : 0),
    )
    ctx.fillStyle = palette.ink
    ctx.font = titleFont
    ctx.textAlign = "left"
    ctx.fillText(
      fitCanvasText(ctx, options.title, maxTitleWidth),
      pad,
      headerCenterY,
    )
  }

  const frameX = layout.pitchRect.x
  const frameY = layout.pitchRect.y - layout.railHeight
  const frameWidth = layout.pitchRect.width
  const frameHeight =
    layout.railHeight + layout.pitchRect.height + layout.captionHeight

  ctx.fillStyle = palette.pitchFrame
  ctx.fillRect(frameX, frameY, frameWidth, frameHeight)

  if (options.showRails && layout.railHeight > 0) {
    const railCenterY = frameY + layout.railHeight * 0.52
    const dotRadius = Math.max(2.5, scale * 1.05)
    const maxRailTextWidth = Math.max(0, (px(116.4) - px(3.6)) * 0.46)

    ctx.textBaseline = "middle"
    ctx.font = `700 ${Math.max(9, Math.round(scale * 2.25))}px ${SANS_FONT_FAMILY}`

    ctx.fillStyle = palette.home
    ctx.strokeStyle = WHITE_INK
    ctx.lineWidth = Math.max(0.7, scale * 0.14)
    ctx.beginPath()
    ctx.arc(px(1.6), railCenterY, dotRadius, 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()

    ctx.fillStyle = palette.railText
    ctx.textAlign = "left"
    ctx.fillText(
      fitCanvasText(
        ctx,
        `${options.homeTeam.toUpperCase()} →`,
        maxRailTextWidth,
      ),
      px(3.6),
      railCenterY,
    )

    ctx.fillStyle = palette.pitchBg
    ctx.strokeStyle = palette.away
    ctx.lineWidth = Math.max(1.2, scale * 0.3)
    ctx.beginPath()
    ctx.arc(px(118.4), railCenterY, dotRadius, 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()

    ctx.fillStyle = palette.railText
    ctx.textAlign = "right"
    ctx.fillText(
      fitCanvasText(
        ctx,
        `← ${options.awayTeam.toUpperCase()}`,
        maxRailTextWidth,
      ),
      px(116.4),
      railCenterY,
    )
  }

  ctx.restore()
}

export function drawExportBottomCaption(
  ctx: Canvas2DContext,
  layout: ExportChromeLayout,
  event: EventPublic | null,
  options: ExportChromeOptions,
  fallbackText?: string,
): void {
  if (!options.showCaptionBar || layout.captionHeight <= 0) return

  const { palette } = options
  const { scale, px } = layout.pitchViewport
  const captionX = layout.pitchRect.x
  const captionY = layout.pitchRect.y + layout.pitchRect.height
  const captionWidth = layout.pitchRect.width
  const captionHeight = layout.captionHeight
  const centerY = captionY + captionHeight * 0.54

  ctx.save()
  ctx.fillStyle = palette.pitchFrame
  ctx.fillRect(captionX, captionY, captionWidth, captionHeight)

  ctx.save()
  ctx.strokeStyle = palette.pitchLine
  ctx.globalAlpha = 0.35
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.moveTo(px(0), captionY + 0.5)
  ctx.lineTo(px(PITCH_LENGTH), captionY + 0.5)
  ctx.stroke()
  ctx.restore()

  if (!event) {
    const message = fallbackText ?? "No plottable events in selection"
    const maxMessageWidth = Math.max(0, px(119.5) - px(1.2))
    ctx.font = `500 ${Math.max(9, Math.round(scale * 2.15))}px ${SANS_FONT_FAMILY}`
    ctx.fillStyle = palette.railText
    ctx.textAlign = "left"
    ctx.textBaseline = "middle"
    ctx.fillText(fitCanvasText(ctx, message, maxMessageWidth), px(1.2), centerY)
    ctx.restore()
    return
  }

  ctx.fillStyle = event.team === options.homeTeam ? palette.home : palette.away
  ctx.beginPath()
  ctx.arc(px(1.2), centerY, Math.max(2.2, scale * 0.95), 0, Math.PI * 2)
  ctx.fill()

  const rightEdgeX = px(119.5)
  const hasCoords = event.location_x != null && event.location_y != null
  let maxTextRightX = rightEdgeX

  if (hasCoords) {
    const coordsText = `${event.location_x!.toFixed(1)}, ${event.location_y!.toFixed(1)}`
    ctx.font = `500 ${Math.max(8, Math.round(scale * 2.0))}px ${MONO_FONT_FAMILY}`
    ctx.fillStyle = palette.pitchLine
    ctx.textAlign = "right"
    ctx.textBaseline = "middle"
    ctx.fillText(coordsText, rightEdgeX, centerY)
    const coordsWidth = measureTextWidth(ctx, coordsText)
    const coordsGap = Math.max(8, scale * 1.8)
    maxTextRightX = rightEdgeX - coordsWidth - coordsGap
  }

  const fontSize = Math.max(9, Math.round(scale * 2.2))
  const clockFont = `600 ${Math.max(9, Math.round(scale * 2.1))}px ${MONO_FONT_FAMILY}`
  const actorFont = `700 ${fontSize}px ${SANS_FONT_FAMILY}`
  const detailFont = `400 ${fontSize}px ${SANS_FONT_FAMILY}`

  const clockText = formatEventClock(event)
  const separator = " · "
  const actorText = formatCaptionPlayer(event.player, options, event.player_id)
  const outcome = formatEventOutcome(event)
  const recipient = event.pass_recipient
    ? ` → ${formatCaptionPlayer(event.pass_recipient, options)}`
    : ""
  const detailText = `${separator}${event.type_name}${outcome ? ` (${outcome})` : ""}${recipient}`

  let cursorX = px(3.2)
  ctx.textAlign = "left"
  ctx.textBaseline = "middle"

  ctx.font = clockFont
  ctx.fillStyle = palette.railText
  const fittedClock = fitCanvasText(
    ctx,
    clockText,
    Math.max(0, maxTextRightX - cursorX),
  )
  if (fittedClock) {
    ctx.fillText(fittedClock, cursorX, centerY)
    cursorX += measureTextWidth(ctx, fittedClock)
  }

  if (fittedClock === clockText && cursorX < maxTextRightX) {
    ctx.font = detailFont
    ctx.fillStyle = palette.pitchLine
    const sepWidth = measureTextWidth(ctx, separator)
    if (cursorX + sepWidth < maxTextRightX) {
      ctx.fillText(separator, cursorX, centerY)
      cursorX += sepWidth
    }
  }

  if (cursorX < maxTextRightX) {
    ctx.font = actorFont
    ctx.fillStyle = palette.railText
    const fittedActor = fitCanvasText(
      ctx,
      actorText,
      Math.max(0, maxTextRightX - cursorX),
    )
    if (fittedActor) {
      ctx.fillText(fittedActor, cursorX, centerY)
      cursorX += measureTextWidth(ctx, fittedActor)
    }

    if (fittedActor === actorText && cursorX < maxTextRightX) {
      ctx.font = detailFont
      ctx.fillStyle = palette.railText
      const remaining = maxTextRightX - cursorX
      if (remaining > measureTextWidth(ctx, "…")) {
        const fittedDetail = fitCanvasText(ctx, detailText, remaining)
        if (fittedDetail) {
          ctx.fillText(fittedDetail, cursorX, centerY)
        }
      }
    }
  }

  ctx.restore()
}
