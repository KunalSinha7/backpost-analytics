import {
  type MouseEvent,
  type PointerEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react"
import type { EventPublic } from "@/client"
import {
  PITCH_FRAME_PAD_BOT_EXPANDED,
  PITCH_FRAME_PAD_TOP_EXPANDED,
  PITCH_FRAME_PAD_X,
} from "@/components/Pitch/PitchSvg"
import {
  isGoalEvent,
  PITCH_LENGTH,
  PITCH_WIDTH,
  resolvePitchPoint,
  shotMarkerRadius,
} from "@/lib/pitchAnimation"

export const STATIC_FRAME_PAD_X = PITCH_FRAME_PAD_X
export const STATIC_FRAME_PAD_TOP = PITCH_FRAME_PAD_TOP_EXPANDED
export const STATIC_FRAME_PAD_BOT = PITCH_FRAME_PAD_BOT_EXPANDED
export const STATIC_VIEWBOX_WIDTH = PITCH_LENGTH + STATIC_FRAME_PAD_X * 2
export const STATIC_VIEWBOX_HEIGHT =
  PITCH_WIDTH + STATIC_FRAME_PAD_TOP + STATIC_FRAME_PAD_BOT
export const STATIC_SVG_THRESHOLD = 250

const FALLBACK_COLOR = "var(--muted-foreground)"
const GOAL_RING_COLOR = "#F5C542"

interface PitchStaticCanvasProps {
  events: EventPublic[]
  colorByTeam: Record<string, string>
  onHoverEvent?: (event: EventPublic | null) => void
  onSelectEvent?: (event: EventPublic) => void
}

function resolveCssColor(
  styles: CSSStyleDeclaration,
  color: string,
  cache: Map<string, string>,
): string {
  const cached = cache.get(color)
  if (cached) return cached

  const match = /^var\(\s*(--[^,\s)]+)(?:\s*,\s*([^)]+))?\s*\)$/.exec(
    color.trim(),
  )
  let resolved = color
  if (match) {
    const value = styles.getPropertyValue(match[1]).trim()
    resolved = value || match[2]?.trim() || color
  }
  cache.set(color, resolved)
  return resolved
}

export function findNearestPitchEvent(
  events: EventPublic[],
  mirroredTeam: string | null,
  pitchX: number,
  pitchY: number,
  maxDistYds = 3.2,
): EventPublic | null {
  let closest: EventPublic | null = null
  let closestDistSq = maxDistYds * maxDistYds

  for (let i = events.length - 1; i >= 0; i -= 1) {
    const event = events[i]
    if (event.location_x == null || event.location_y == null) continue
    const [x, y] = resolvePitchPoint(
      event.location_x,
      event.location_y,
      mirroredTeam != null && event.team === mirroredTeam,
    )
    const dx = x - pitchX
    const dy = y - pitchY
    const distSq = dx * dx + dy * dy
    if (distSq <= closestDistSq) {
      closestDistSq = distSq
      closest = event
    }
  }

  return closest
}

function computeViewport(width: number, height: number) {
  const scale = Math.min(
    width / STATIC_VIEWBOX_WIDTH,
    height / STATIC_VIEWBOX_HEIGHT,
  )
  const offsetX = (width - STATIC_VIEWBOX_WIDTH * scale) / 2
  const offsetY = (height - STATIC_VIEWBOX_HEIGHT * scale) / 2
  return { scale, offsetX, offsetY }
}

function drawArrowhead(
  ctx: CanvasRenderingContext2D,
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  sizePx: number,
) {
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

export function PitchStaticCanvas({
  events,
  colorByTeam,
  onHoverEvent,
  onSelectEvent,
}: PitchStaticCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const hoveredIdRef = useRef<string | null>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [themeVersion, setThemeVersion] = useState(0)

  const teams = useMemo(() => Object.keys(colorByTeam), [colorByTeam])
  const mirroredTeam = teams.length >= 2 ? teams[1] : null

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (!entry) return
      const { width, height } = entry.contentRect
      setSize((prev) =>
        prev.width === width && prev.height === height
          ? prev
          : { width, height },
      )
    })
    observer.observe(canvas)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const observer = new MutationObserver(() => {
      setThemeVersion((version) => version + 1)
    })
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    })
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || size.width <= 0 || size.height <= 0) return

    const dpr = window.devicePixelRatio || 1
    const pixelWidth = Math.max(1, Math.round(size.width * dpr))
    const pixelHeight = Math.max(1, Math.round(size.height * dpr))
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth
      canvas.height = pixelHeight
    }

    const ctx = canvas.getContext("2d")
    if (!ctx) return

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, size.width, size.height)

    // Reading themeVersion ensures repaints when root class flips light/dark.
    void themeVersion
    const styles = getComputedStyle(canvas)
    const colorCache = new Map<string, string>()
    const frameStroke = resolveCssColor(
      styles,
      "var(--pitch-frame)",
      colorCache,
    )
    const fallbackStroke = resolveCssColor(styles, FALLBACK_COLOR, colorCache)
    const teamStrokeCache = new Map<string, string>()
    for (const [team, color] of Object.entries(colorByTeam)) {
      teamStrokeCache.set(team, resolveCssColor(styles, color, colorCache))
    }

    const { scale, offsetX, offsetY } = computeViewport(size.width, size.height)
    const toPxX = (x: number) => offsetX + (x + STATIC_FRAME_PAD_X) * scale
    const toPxY = (y: number) => offsetY + (y + STATIC_FRAME_PAD_TOP) * scale
    const lineAlpha = events.length > STATIC_SVG_THRESHOLD ? 0.55 : 0.7
    const arrowSizePx = Math.max(4, scale * 1.15)
    const dashPattern = [2.4 * scale * 0.45, 1.4 * scale * 0.45]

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
      const x1 = toPxX(sx)
      const y1 = toPxY(sy)
      const x2 = toPxX(ex)
      const y2 = toPxY(ey)
      const color = teamStrokeCache.get(event.team) ?? fallbackStroke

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
    ctx.globalAlpha = 1
    ctx.strokeStyle = frameStroke
    ctx.lineWidth = 0.8

    for (let i = 0; i < events.length; i += 1) {
      const event = events[i]
      if (event.location_x == null || event.location_y == null) continue
      const mirror = mirroredTeam != null && event.team === mirroredTeam
      const [sx, sy] = resolvePitchPoint(
        event.location_x,
        event.location_y,
        mirror,
      )
      const px = toPxX(sx)
      const py = toPxY(sy)
      const r = shotMarkerRadius(event) * scale
      const isGoal = isGoalEvent(event)
      ctx.fillStyle = teamStrokeCache.get(event.team) ?? fallbackStroke

      if (event.type_name === "Shot") {
        ctx.save()
        ctx.translate(px, py)
        ctx.rotate(Math.PI / 4)
        ctx.globalAlpha = isGoal ? 1 : 0.78
        ctx.beginPath()
        ctx.rect(-r, -r, r * 2, r * 2)
        ctx.fill()
        ctx.stroke()
        if (isGoal) {
          const ringR = r + 0.5 * scale
          ctx.globalAlpha = 1
          ctx.strokeStyle = GOAL_RING_COLOR
          ctx.lineWidth = 1.6
          ctx.beginPath()
          ctx.rect(-ringR, -ringR, ringR * 2, ringR * 2)
          ctx.stroke()
          ctx.strokeStyle = frameStroke
          ctx.lineWidth = 0.8
        }
        ctx.restore()
      } else {
        ctx.beginPath()
        ctx.arc(px, py, r, 0, Math.PI * 2)
        ctx.fill()
        ctx.stroke()
      }
    }
  }, [events, colorByTeam, mirroredTeam, size, themeVersion])

  const clientToPitch = useCallback(
    (clientX: number, clientY: number): [number, number] | null => {
      const canvas = canvasRef.current
      if (!canvas) return null
      const rect = canvas.getBoundingClientRect()
      if (rect.width <= 0 || rect.height <= 0) return null
      const { scale, offsetX, offsetY } = computeViewport(
        rect.width,
        rect.height,
      )
      if (scale <= 0) return null
      const pitchX =
        (clientX - rect.left - offsetX) / scale - STATIC_FRAME_PAD_X
      const pitchY =
        (clientY - rect.top - offsetY) / scale - STATIC_FRAME_PAD_TOP
      return [pitchX, pitchY]
    },
    [],
  )

  const handlePointerMove = useCallback(
    (e: PointerEvent<HTMLCanvasElement>) => {
      if (!onHoverEvent) return
      const coords = clientToPitch(e.clientX, e.clientY)
      if (!coords) return
      const hit = findNearestPitchEvent(
        events,
        mirroredTeam,
        coords[0],
        coords[1],
      )
      const nextId = hit?.id ?? null
      if (hoveredIdRef.current !== nextId) {
        hoveredIdRef.current = nextId
        onHoverEvent(hit)
      }
    },
    [clientToPitch, events, mirroredTeam, onHoverEvent],
  )

  const handlePointerLeave = useCallback(() => {
    if (hoveredIdRef.current !== null) {
      hoveredIdRef.current = null
      onHoverEvent?.(null)
    }
  }, [onHoverEvent])

  const handleClick = useCallback(
    (e: MouseEvent<HTMLCanvasElement>) => {
      if (!onSelectEvent) return
      const coords = clientToPitch(e.clientX, e.clientY)
      if (!coords) return
      const hit = findNearestPitchEvent(
        events,
        mirroredTeam,
        coords[0],
        coords[1],
      )
      if (hit) onSelectEvent(hit)
    },
    [clientToPitch, events, mirroredTeam, onSelectEvent],
  )

  return (
    <canvas
      ref={canvasRef}
      data-layer="pitch-static-canvas"
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      onClick={handleClick}
      className="absolute inset-0 h-full w-full cursor-pointer"
    />
  )
}
