import { describe, expect, test } from "bun:test"
import type { EventPublic } from "../../src/client"
import {
  computeExportLayout,
  drawExportBackdropChrome,
  drawExportBottomCaption,
  type ExportChromeOptions,
  fitCanvasText,
} from "../../src/lib/pitchExportChrome"
import { PAPER_PALETTE } from "../../src/lib/pitchPalette"
import type { Canvas2DContext } from "../../src/lib/pitchSceneRenderer"

function makeEvent(overrides: Partial<EventPublic> = {}): EventPublic {
  return {
    id: overrides.id ?? "ev-1",
    statsbomb_id: overrides.statsbomb_id ?? "sb-1",
    match_id: overrides.match_id ?? "match-1",
    index: overrides.index ?? 1,
    period: overrides.period ?? 1,
    timestamp: overrides.timestamp ?? "00:12:04.000",
    minute: overrides.minute ?? 12,
    second: overrides.second ?? 4,
    type_name: overrides.type_name ?? "Pass",
    possession: overrides.possession ?? 10,
    play_pattern_name: overrides.play_pattern_name ?? "Regular Play",
    location_x: "location_x" in overrides ? overrides.location_x : 40,
    location_y: "location_y" in overrides ? overrides.location_y : 30,
    end_location_x:
      "end_location_x" in overrides ? overrides.end_location_x : 60,
    end_location_y:
      "end_location_y" in overrides ? overrides.end_location_y : 35,
    duration: "duration" in overrides ? overrides.duration : 1.0,
    under_pressure: overrides.under_pressure ?? null,
    off_camera: overrides.off_camera ?? null,
    out: overrides.out ?? null,
    team: overrides.team ?? "Home FC",
    player: overrides.player ?? "Granit Xhaka",
    player_id: overrides.player_id ?? "p-xhaka",
    pass_recipient: overrides.pass_recipient ?? null,
    pass_outcome: overrides.pass_outcome ?? null,
    possession_team_name: overrides.possession_team_name ?? "Home FC",
    shot_outcome: overrides.shot_outcome ?? null,
    shot_statsbomb_xg: overrides.shot_statsbomb_xg ?? null,
  }
}

interface TextDrawRecord {
  text: string
  x: number
  y: number
  font: string
  textAlign: CanvasTextAlign
  fillStyle: string | CanvasGradient | CanvasPattern
  globalAlpha: number
}

interface RectRecord {
  x: number
  y: number
  w: number
  h: number
  fillStyle: string | CanvasGradient | CanvasPattern
}

interface StrokeRecord {
  strokeStyle: string | CanvasGradient | CanvasPattern
  globalAlpha: number
  lineWidth: number
}

function createMockCtx(charWidth = 7) {
  const fillTexts: TextDrawRecord[] = []
  const fillRects: RectRecord[] = []
  const strokes: StrokeRecord[] = []
  const arcs: Array<{ x: number; y: number; r: number; fillStyle: unknown }> =
    []

  const stateStack: Array<{
    fillStyle: string | CanvasGradient | CanvasPattern
    strokeStyle: string | CanvasGradient | CanvasPattern
    lineWidth: number
    globalAlpha: number
    font: string
    textAlign: CanvasTextAlign
    textBaseline: CanvasTextBaseline
  }> = []

  const ctx = {
    fillStyle: "" as string | CanvasGradient | CanvasPattern,
    strokeStyle: "" as string | CanvasGradient | CanvasPattern,
    lineWidth: 1,
    lineCap: "butt" as CanvasLineCap,
    lineJoin: "miter" as CanvasLineJoin,
    globalAlpha: 1,
    font: "12px sans-serif",
    textAlign: "left" as CanvasTextAlign,
    textBaseline: "alphabetic" as CanvasTextBaseline,
    save() {
      stateStack.push({
        fillStyle: ctx.fillStyle,
        strokeStyle: ctx.strokeStyle,
        lineWidth: ctx.lineWidth,
        globalAlpha: ctx.globalAlpha,
        font: ctx.font,
        textAlign: ctx.textAlign,
        textBaseline: ctx.textBaseline,
      })
    },
    restore() {
      const prev = stateStack.pop()
      if (!prev) return
      ctx.fillStyle = prev.fillStyle
      ctx.strokeStyle = prev.strokeStyle
      ctx.lineWidth = prev.lineWidth
      ctx.globalAlpha = prev.globalAlpha
      ctx.font = prev.font
      ctx.textAlign = prev.textAlign
      ctx.textBaseline = prev.textBaseline
    },
    beginPath() {},
    closePath() {},
    moveTo() {},
    lineTo() {},
    arc(x: number, y: number, r: number) {
      arcs.push({ x, y, r, fillStyle: ctx.fillStyle })
    },
    fillRect(x: number, y: number, w: number, h: number) {
      fillRects.push({ x, y, w, h, fillStyle: ctx.fillStyle })
    },
    fill() {},
    stroke() {
      strokes.push({
        strokeStyle: ctx.strokeStyle,
        globalAlpha: ctx.globalAlpha,
        lineWidth: ctx.lineWidth,
      })
    },
    measureText(text: string) {
      return { width: text.length * charWidth } as TextMetrics
    },
    fillText(text: string, x: number, y: number) {
      fillTexts.push({
        text,
        x,
        y,
        font: ctx.font,
        textAlign: ctx.textAlign,
        fillStyle: ctx.fillStyle,
        globalAlpha: ctx.globalAlpha,
      })
    },
  }

  return {
    ctx: ctx as unknown as Canvas2DContext,
    fillTexts,
    fillRects,
    strokes,
    arcs,
  }
}

function makeOptions(
  overrides: Partial<ExportChromeOptions> = {},
): ExportChromeOptions {
  return {
    preset: "plate",
    palette: PAPER_PALETTE,
    title: "Home FC 2-1 Away FC",
    sequenceLabel: "Possession #10",
    homeTeam: "Home FC",
    awayTeam: "Away FC",
    showRails: true,
    showCaptionBar: true,
    jerseyByPlayerId: { "p-xhaka": 34 },
    jerseyByPlayerName: { "Florian Wirtz": 10 },
    ...overrides,
  }
}

describe("computeExportLayout", () => {
  test("plate preset has zero headerHeight, zero outer margin, positive railHeight/captionHeight and scale", () => {
    const layout = computeExportLayout(800, 580, {
      preset: "plate",
      showRails: true,
      showCaptionBar: true,
    })

    expect(layout.width).toBe(800)
    expect(layout.height).toBe(580)
    expect(layout.headerHeight).toBe(0)
    expect(layout.railHeight).toBeGreaterThan(0)
    expect(layout.captionHeight).toBeGreaterThan(0)
    expect(layout.pitchViewport.scale).toBeGreaterThan(0)
    expect(layout.pitchRect.y).toBeCloseTo(layout.railHeight, 5)
    expect(
      layout.pitchRect.y + layout.pitchRect.height + layout.captionHeight,
    ).toBeLessThanOrEqual(580.001)
  })

  test("social preset reserves top header band and outer padding", () => {
    const layout = computeExportLayout(800, 630, {
      preset: "social",
      showRails: true,
      showCaptionBar: true,
    })

    expect(layout.headerHeight).toBeGreaterThan(0)
    expect(layout.headerHeight).toBe(Math.round(630 * 0.085))
    expect(layout.railHeight).toBeGreaterThan(0)
    expect(layout.captionHeight).toBeGreaterThan(0)
    expect(layout.pitchRect.x).toBeGreaterThan(0)
    expect(layout.pitchRect.y).toBeGreaterThan(layout.headerHeight)
    expect(layout.pitchViewport.scale).toBeGreaterThan(0)
  })

  test("omits railHeight and captionHeight when flags are false", () => {
    const layout = computeExportLayout(800, 580, {
      preset: "plate",
      showRails: false,
      showCaptionBar: false,
    })

    expect(layout.headerHeight).toBe(0)
    expect(layout.railHeight).toBe(0)
    expect(layout.captionHeight).toBe(0)
    expect(layout.pitchViewport.scale).toBeGreaterThan(0)
  })
})

describe("fitCanvasText", () => {
  test("truncates long text with trailing ellipsis to fit within maxWidth", () => {
    const { ctx } = createMockCtx(8)
    const input = "A".repeat(90)
    const fitted = fitCanvasText(ctx, input, 120)

    expect(fitted.endsWith("…")).toBe(true)
    expect(ctx.measureText(fitted).width).toBeLessThanOrEqual(120)
    expect(fitted.length).toBeLessThan(input.length)
  })

  test("returns text unchanged when it fits and empty string when maxWidth <= 0", () => {
    const { ctx } = createMockCtx(8)
    expect(fitCanvasText(ctx, "Xhaka", 120)).toBe("Xhaka")
    expect(fitCanvasText(ctx, "Xhaka", 0)).toBe("")
  })
})

describe("drawExportBackdropChrome", () => {
  test("draws background, pitchFrame, and team rails for plate preset without header text", () => {
    const { ctx, fillRects, fillTexts } = createMockCtx(7)
    const options = makeOptions({ preset: "plate" })
    const layout = computeExportLayout(800, 580, options)

    drawExportBackdropChrome(ctx, layout, options)

    expect(fillRects[0]).toEqual({
      x: 0,
      y: 0,
      w: 800,
      h: 580,
      fillStyle: PAPER_PALETTE.bg,
    })
    expect(fillRects[1]).toEqual({
      x: layout.pitchRect.x,
      y: layout.pitchRect.y - layout.railHeight,
      w: layout.pitchRect.width,
      h: layout.railHeight + layout.pitchRect.height + layout.captionHeight,
      fillStyle: PAPER_PALETTE.pitchFrame,
    })

    const texts = fillTexts.map((t) => t.text)
    expect(texts).toContain("HOME FC →")
    expect(texts).toContain("← AWAY FC")
    expect(texts).not.toContain(options.title)
    expect(texts).not.toContain(options.sequenceLabel)
  })

  test("draws title and right-aligned monospace sequenceLabel in social preset", () => {
    const { ctx, fillTexts } = createMockCtx(7)
    const options = makeOptions({ preset: "social" })
    const layout = computeExportLayout(800, 630, options)

    drawExportBackdropChrome(ctx, layout, options)

    const titleDraw = fillTexts.find((t) => t.text === options.title)
    const seqDraw = fillTexts.find((t) => t.text === options.sequenceLabel)
    expect(titleDraw).toBeDefined()
    expect(seqDraw).toBeDefined()
    expect(seqDraw?.textAlign).toBe("right")
    expect(seqDraw?.font).toContain("monospace")
  })
})

describe("drawExportBottomCaption", () => {
  test("clears only caption band and draws distinct font spans without colliding with coords", () => {
    const charWidth = 7
    const { ctx, fillRects, fillTexts, strokes } = createMockCtx(charWidth)
    const oklchPalette = {
      ...PAPER_PALETTE,
      pitchFrame: "oklch(0.28 0.04 155)",
      pitchLine: "oklch(0.96 0.01 90)",
    }
    const options = makeOptions({
      preset: "plate",
      palette: oklchPalette,
      jerseyByPlayerId: { "p-long": 99 },
      jerseyByPlayerName: { "Extremely Long Recipient Name Overflow": 88 },
    })
    const layout = computeExportLayout(800, 580, options)
    const event = makeEvent({
      minute: 42,
      second: 7,
      player_id: "p-long",
      player: "Very Long Player Name That Might Overflow",
      type_name: "Pass",
      pass_outcome: "Incomplete",
      pass_recipient: "Extremely Long Recipient Name Overflow",
      location_x: 102.4,
      location_y: 41.8,
    })

    drawExportBottomCaption(ctx, layout, event, options)

    expect(fillRects).toHaveLength(1)
    expect(fillRects[0]).toEqual({
      x: layout.pitchRect.x,
      y: layout.pitchRect.y + layout.pitchRect.height,
      w: layout.pitchRect.width,
      h: layout.captionHeight,
      fillStyle: oklchPalette.pitchFrame,
    })

    expect(strokes.some((s) => s.globalAlpha < 1)).toBe(true)

    const clockDraw = fillTexts.find((t) => t.text === "42:07")
    const actorDraw = fillTexts.find((t) => t.text.startsWith("#99 "))
    const coordsDraw = fillTexts.find((t) => t.text === "102.4, 41.8")
    const detailDraw = fillTexts.find(
      (t) => t.text.includes("Pass") && t.text.includes("Incomplete"),
    )

    expect(clockDraw).toBeDefined()
    expect(clockDraw?.font).toContain("monospace")
    expect(actorDraw).toBeDefined()
    expect(actorDraw?.font).toMatch(/^700\s/)
    expect(detailDraw).toBeDefined()
    expect(detailDraw?.font).toMatch(/^400\s/)
    expect(detailDraw?.font).not.toContain("monospace")
    expect(coordsDraw).toBeDefined()
    expect(coordsDraw?.textAlign).toBe("right")
    expect(coordsDraw?.font).toContain("monospace")

    const coordsLeftX = coordsDraw!.x - ctx.measureText(coordsDraw!.text).width
    for (const draw of fillTexts) {
      if (draw === coordsDraw) continue
      const spanRightX = draw.x + ctx.measureText(draw.text).width
      expect(spanRightX).toBeLessThan(coordsLeftX)
    }
  })

  test("truncates actor span if actor alone is too long to fit before coords", () => {
    const { ctx, fillTexts } = createMockCtx(8)
    const options = makeOptions({
      preset: "plate",
      jerseyByPlayerId: { "p-huge": 77 },
    })
    const layout = computeExportLayout(640, 464, options)
    const event = makeEvent({
      player_id: "p-huge",
      player: "A".repeat(120),
      location_x: 50,
      location_y: 40,
    })

    drawExportBottomCaption(ctx, layout, event, options)

    const coordsDraw = fillTexts.find((t) => t.text === "50.0, 40.0")
    const actorDraw = fillTexts.find((t) => t.text.startsWith("#77 "))
    expect(coordsDraw).toBeDefined()
    expect(actorDraw).toBeDefined()
    expect(actorDraw?.text.endsWith("…")).toBe(true)

    const coordsLeftX = coordsDraw!.x - ctx.measureText(coordsDraw!.text).width
    const actorRightX = actorDraw!.x + ctx.measureText(actorDraw!.text).width
    expect(actorRightX).toBeLessThan(coordsLeftX)
  })

  test("renders fallbackText or default message when event is null", () => {
    const { ctx, fillTexts } = createMockCtx(7)
    const options = makeOptions({ preset: "plate" })
    const layout = computeExportLayout(800, 580, options)

    drawExportBottomCaption(ctx, layout, null, options, "Empty selection")
    expect(fillTexts.map((t) => t.text)).toContain("Empty selection")

    const second = createMockCtx(7)
    drawExportBottomCaption(second.ctx, layout, null, options)
    expect(second.fillTexts.map((t) => t.text)).toContain(
      "No plottable events in selection",
    )
  })
})
