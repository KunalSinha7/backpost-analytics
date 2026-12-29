import {
  type KeyboardEvent,
  type MouseEvent,
  type PointerEvent,
  type ReactNode,
  type Ref,
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react"
import type { EventPublic } from "@/client"
import {
  type BallTimeline,
  formatEventClock,
  formatEventOutcome,
  formatShortPlayerName,
  isGoalEvent,
  resolvePitchPoint,
  sampleTimelineAt,
  type TrailStyle,
} from "@/lib/pitchAnimation"
import {
  PAPER_PALETTE,
  type ResolvedPitchPalette,
  resolveDocumentPitchPalette,
} from "@/lib/pitchPalette"
import {
  type Player360Options,
  type PlayerSourceKind,
  type PlayerTimelineModel,
  samplePlayersAt,
} from "@/lib/pitchPlayers360"
import {
  computePitchViewport,
  createPitchBackdropCache,
  createPitchSpatialIndex,
  drawAnimatedScene,
  drawStaticScene,
  PITCH_STAGE_HEIGHT,
  PITCH_STAGE_PAD_X,
  PITCH_STAGE_PAD_Y,
  PITCH_STAGE_WIDTH,
  queryNearestEvent,
} from "@/lib/pitchSceneRenderer"
import { cn } from "@/lib/utils"

export interface PitchPlateHandle {
  renderAnimatedAt(timeMs: number): void
}

export interface PitchPlateProps {
  mode: "static" | "animate"
  homeTeam: string
  awayTeam: string
  mirroredTeam: string | null
  teamColors: Record<string, string>
  events: EventPublic[]
  selectedEventId: string | null
  hoveredEvent: EventPublic | null
  onHoverEvent: (event: EventPublic | null) => void
  onSelectEvent: (event: EventPublic) => void
  timeline: BallTimeline
  trailStyle: TrailStyle
  playerModel: PlayerTimelineModel | null
  playerOptions: Player360Options
  initialTimeMs: number
  captionEvent: EventPublic | null
  captionEmptyText?: string
  jerseyByPlayerId?: Record<string, number>
  jerseyByPlayerName?: Record<string, number>
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
  has360Frames?: boolean
  hasShotFreezeFrames?: boolean
  overlay?: ReactNode
  ref?: Ref<PitchPlateHandle>
}

interface CanvasSize {
  width: number
  height: number
}

interface AnimateMetadata {
  playerSource: PlayerSourceKind
  hasCameraCone: boolean
  activeActorTag: string | null
}

function resolveCanvasTeamColors(
  element: Element | null,
  teamColors: Record<string, string>,
): Record<string, string> {
  const entries = Object.entries(teamColors)
  if (
    entries.length === 0 ||
    typeof getComputedStyle !== "function" ||
    !element
  ) {
    return teamColors
  }
  const styles = getComputedStyle(element)
  const resolved: Record<string, string> = {}
  for (const [team, color] of entries) {
    const match = /^var\(\s*(--[^,\s)]+)(?:\s*,\s*([^)]+))?\s*\)$/.exec(
      color.trim(),
    )
    if (match) {
      const value = styles.getPropertyValue(match[1]).trim()
      resolved[team] = value || match[2]?.trim() || color
    } else {
      resolved[team] = color
    }
  }
  return resolved
}

function formatLabeledPlayer(
  name: string | null | undefined,
  jerseyByPlayerId?: Record<string, number>,
  jerseyByPlayerName?: Record<string, number>,
  playerId?: string | null,
  displayNameByPlayerId?: Record<string, string>,
  displayNameByPlayerName?: Record<string, string>,
): string {
  if (!name) return "—"
  const shortName =
    (playerId ? displayNameByPlayerId?.[playerId] : undefined) ??
    displayNameByPlayerName?.[name] ??
    name
  const jersey =
    (playerId ? jerseyByPlayerId?.[playerId] : undefined) ??
    jerseyByPlayerName?.[name]
  return jersey != null ? `#${jersey} ${shortName}` : shortName
}

function deriveAnimateMetadata(
  timeline: BallTimeline,
  timeMs: number,
  playerModel: PlayerTimelineModel | null,
  playerOptions: Player360Options,
  has360Frames: boolean,
  hasShotFreezeFrames: boolean,
  displayNameByPlayerId?: Record<string, string>,
  displayNameByPlayerName?: Record<string, string>,
): AnimateMetadata {
  const sample = sampleTimelineAt(timeline, timeMs)
  if (!sample) {
    return {
      playerSource: "none",
      hasCameraCone: false,
      activeActorTag: null,
    }
  }

  const rawActorTag = formatShortPlayerName(
    sample.segment.event.player,
    sample.segment.event.player_id,
    displayNameByPlayerId,
    displayNameByPlayerName,
  )

  if (!playerModel) {
    const fallbackSource: PlayerSourceKind = !playerOptions.showPlayers
      ? "none"
      : has360Frames
        ? "360"
        : hasShotFreezeFrames
          ? "shot_freeze_frame"
          : "none"
    return {
      playerSource: fallbackSource,
      hasCameraCone:
        fallbackSource === "360" &&
        playerOptions.showPlayers &&
        playerOptions.showCameraCone,
      activeActorTag: rawActorTag,
    }
  }

  const playerSample = playerOptions.showPlayers
    ? samplePlayersAt(playerModel, sample, playerOptions)
    : null
  const playerSource: PlayerSourceKind = playerSample?.source ?? "none"
  const hasCameraCone = Boolean(
    playerSample &&
      playerOptions.showCameraCone &&
      playerSample.visibleArea &&
      playerSample.visibleArea.length >= 6,
  )
  const actorDot = playerSample?.players.find((dot) => dot.isActor) ?? null
  const activeActorTag =
    rawActorTag && (!actorDot || actorDot.opacity > 0.05) ? rawActorTag : null

  return { playerSource, hasCameraCone, activeActorTag }
}

function applyContainerAnimateDataset(
  element: HTMLDivElement | null,
  metadata: AnimateMetadata,
) {
  if (!element) return
  element.dataset.playerSource = metadata.playerSource
  if (metadata.hasCameraCone) {
    element.dataset.hasCameraCone = "true"
  } else {
    delete element.dataset.hasCameraCone
  }
  if (metadata.activeActorTag) {
    element.dataset.actorTag = metadata.activeActorTag
  } else {
    delete element.dataset.actorTag
  }
}

function PitchTopRails({
  homeTeam,
  awayTeam,
  homeColor,
  awayColor,
}: {
  homeTeam: string
  awayTeam: string
  homeColor: string
  awayColor: string
}) {
  return (
    <div className="flex h-7 items-center justify-between gap-4 px-3 text-[11px] font-bold tracking-[0.04em] text-[#F7F4EC]/88 select-none">
      <div className="flex min-w-0 items-center gap-1.5">
        <span
          aria-hidden="true"
          className="size-2.5 shrink-0 rounded-full border border-[#FAF8F4]"
          style={{ backgroundColor: homeColor }}
        />
        <span className="truncate whitespace-nowrap">
          {homeTeam.toUpperCase()} →
        </span>
      </div>
      <div className="flex min-w-0 items-center justify-end gap-1.5">
        <span className="truncate whitespace-nowrap">
          ← {awayTeam.toUpperCase()}
        </span>
        <span
          aria-hidden="true"
          className="size-2.5 shrink-0 rounded-full border-2 bg-pitch-bg"
          style={{ borderColor: awayColor }}
        />
      </div>
    </div>
  )
}

function PitchBottomCaption({
  event,
  homeTeam,
  teamColors,
  emptyText = "No plottable events in selection",
  jerseyByPlayerId,
  jerseyByPlayerName,
  displayNameByPlayerId,
  displayNameByPlayerName,
}: {
  event: EventPublic | null
  homeTeam: string
  teamColors: Record<string, string>
  emptyText?: string
  jerseyByPlayerId?: Record<string, number>
  jerseyByPlayerName?: Record<string, number>
  displayNameByPlayerId?: Record<string, string>
  displayNameByPlayerName?: Record<string, string>
}) {
  const coords =
    event && event.location_x != null && event.location_y != null
      ? `${event.location_x.toFixed(1)}, ${event.location_y.toFixed(1)}`
      : null
  const clock = event ? formatEventClock(event) : ""
  const actor = event
    ? formatLabeledPlayer(
        event.player,
        jerseyByPlayerId,
        jerseyByPlayerName,
        event.player_id,
        displayNameByPlayerId,
        displayNameByPlayerName,
      )
    : ""
  const outcome = event ? formatEventOutcome(event) : null
  const recipient = event?.pass_recipient
    ? ` → ${formatLabeledPlayer(
        event.pass_recipient,
        jerseyByPlayerId,
        jerseyByPlayerName,
        null,
        displayNameByPlayerId,
        displayNameByPlayerName,
      )}`
    : ""
  const actionDetail = event
    ? ` · ${event.type_name}${outcome ? ` (${outcome})` : ""}${recipient}`
    : ""
  const teamDotColor = event
    ? (teamColors[event.team] ??
      (event.team === homeTeam ? "var(--team-home)" : "var(--team-away)"))
    : "var(--muted-foreground)"

  return (
    <div
      aria-live="polite"
      className="flex h-8 items-center justify-between gap-3 border-t border-pitch-line/35 px-3 text-xs"
    >
      {event ? (
        <>
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <span
              aria-hidden="true"
              className="size-2 shrink-0 rounded-full border border-[#FAF8F4]/80"
              style={{ backgroundColor: teamDotColor }}
            />
            <span className="shrink-0 font-mono text-[11px] text-pitch-line tabular-nums">
              {clock}
            </span>
            <span className="shrink-0 text-pitch-line">·</span>
            <p className="min-w-0 flex-1 truncate text-[#FAF8F4]/90">
              <strong className="font-bold text-[#FAF8F4]">{actor}</strong>
              <span>{actionDetail}</span>
            </p>
          </div>
          {coords && (
            <span className="shrink-0 font-mono text-[11px] text-pitch-line tabular-nums">
              {coords}
            </span>
          )}
        </>
      ) : (
        <span className="truncate text-pitch-line">{emptyText}</span>
      )}
    </div>
  )
}

export function PitchPlate({
  mode,
  homeTeam,
  awayTeam,
  mirroredTeam,
  teamColors,
  events,
  selectedEventId,
  hoveredEvent,
  onHoverEvent,
  onSelectEvent,
  timeline,
  trailStyle,
  playerModel,
  playerOptions,
  initialTimeMs,
  captionEvent,
  captionEmptyText,
  jerseyByPlayerId,
  jerseyByPlayerName,
  displayNameByPlayerId,
  displayNameByPlayerName,
  has360Frames = false,
  hasShotFreezeFrames = false,
  overlay,
  ref,
}: PitchPlateProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const backdropCacheRef = useRef(createPitchBackdropCache())
  const paletteRef = useRef<ResolvedPitchPalette>(PAPER_PALETTE)
  const resolvedTeamColorsRef = useRef<Record<string, string>>(teamColors)
  const hoveredIdRef = useRef<string | null>(null)
  const lastRenderedTimeRef = useRef<number>(initialTimeMs)
  const prevInitialTimeMsRef = useRef<number>(initialTimeMs)
  const prevModeRef = useRef<"static" | "animate">(mode)
  const [size, setSize] = useState<CanvasSize>({ width: 0, height: 0 })
  const [themeVersion, setThemeVersion] = useState(0)

  const spatialIndex = useMemo(
    () => createPitchSpatialIndex(events, mirroredTeam),
    [events, mirroredTeam],
  )

  const plottableEvents = useMemo(
    () =>
      events.filter(
        (event) => event.location_x != null && event.location_y != null,
      ),
    [events],
  )

  const goalCount = useMemo(() => events.filter(isGoalEvent).length, [events])

  useEffect(() => {
    hoveredIdRef.current = hoveredEvent?.id ?? null
  }, [hoveredEvent])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || typeof ResizeObserver === "undefined") return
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
    const updateTheme = () => {
      paletteRef.current = resolveDocumentPitchPalette(containerRef.current)
      resolvedTeamColorsRef.current = resolveCanvasTeamColors(
        containerRef.current,
        teamColors,
      )
      setThemeVersion((version) => version + 1)
    }

    updateTheme()

    if (
      typeof MutationObserver === "undefined" ||
      typeof document === "undefined"
    ) {
      return
    }
    const observer = new MutationObserver(() => {
      updateTheme()
    })
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    })
    return () => observer.disconnect()
  }, [teamColors])

  const prepareCanvasContext = useCallback(() => {
    const canvas = canvasRef.current
    if (!canvas || size.width <= 0 || size.height <= 0) return null
    const dpr = typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1
    const pixelWidth = Math.max(1, Math.round(size.width * dpr))
    const pixelHeight = Math.max(1, Math.round(size.height * dpr))
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth
      canvas.height = pixelHeight
    }
    const ctx = canvas.getContext("2d")
    if (!ctx) return null
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, size.width, size.height)
    const viewport = computePitchViewport(size.width, size.height)
    return { ctx, viewport }
  }, [size.height, size.width])

  const renderAnimatedAt = useCallback(
    (timeMs: number) => {
      lastRenderedTimeRef.current = timeMs
      const meta = deriveAnimateMetadata(
        timeline,
        timeMs,
        playerModel,
        playerOptions,
        has360Frames,
        hasShotFreezeFrames,
        displayNameByPlayerId,
        displayNameByPlayerName,
      )
      applyContainerAnimateDataset(containerRef.current, meta)

      const prepared = prepareCanvasContext()
      if (!prepared) return
      const { ctx, viewport } = prepared
      const sample = sampleTimelineAt(timeline, timeMs)
      if (!sample) {
        drawStaticScene(ctx, viewport, [], {
          palette: paletteRef.current,
          homeTeam,
          awayTeam,
          teamColors: resolvedTeamColorsRef.current,
          mirroredTeam,
          backdropCache: backdropCacheRef.current,
        })
        return
      }

      drawAnimatedScene(ctx, viewport, timeline, sample, {
        palette: paletteRef.current,
        homeTeam,
        trailStyle,
        displayNameByPlayerId,
        displayNameByPlayerName,
        playerModel,
        playerOptions,
        backdropCache: backdropCacheRef.current,
      })
    },
    [
      awayTeam,
      displayNameByPlayerId,
      displayNameByPlayerName,
      has360Frames,
      hasShotFreezeFrames,
      homeTeam,
      mirroredTeam,
      playerModel,
      playerOptions,
      prepareCanvasContext,
      timeline,
      trailStyle,
    ],
  )

  useImperativeHandle(
    ref,
    () => ({
      renderAnimatedAt,
    }),
    [renderAnimatedAt],
  )

  useLayoutEffect(() => {
    if (prevModeRef.current !== mode) {
      prevModeRef.current = mode
      if (mode === "animate") {
        lastRenderedTimeRef.current = initialTimeMs
        prevInitialTimeMsRef.current = initialTimeMs
      }
    } else if (prevInitialTimeMsRef.current !== initialTimeMs) {
      prevInitialTimeMsRef.current = initialTimeMs
      lastRenderedTimeRef.current = initialTimeMs
    }

    const nextMeta: AnimateMetadata =
      mode === "animate"
        ? deriveAnimateMetadata(
            timeline,
            lastRenderedTimeRef.current,
            playerModel,
            playerOptions,
            has360Frames,
            hasShotFreezeFrames,
            displayNameByPlayerId,
            displayNameByPlayerName,
          )
        : {
            playerSource: "none",
            hasCameraCone: false,
            activeActorTag: null,
          }
    applyContainerAnimateDataset(containerRef.current, nextMeta)
  }, [
    displayNameByPlayerId,
    displayNameByPlayerName,
    has360Frames,
    hasShotFreezeFrames,
    initialTimeMs,
    mode,
    playerModel,
    playerOptions,
    timeline,
  ])

  useEffect(() => {
    void initialTimeMs
    void themeVersion
    if (mode !== "animate") return
    renderAnimatedAt(lastRenderedTimeRef.current)
  }, [initialTimeMs, mode, renderAnimatedAt, themeVersion])

  const clientToPitch = useCallback(
    (clientX: number, clientY: number): [number, number] | null => {
      const canvas = canvasRef.current
      if (!canvas) return null
      const rect = canvas.getBoundingClientRect()
      if (rect.width <= 0 || rect.height <= 0) return null
      const viewport = computePitchViewport(rect.width, rect.height)
      if (viewport.scale <= 0) return null
      const pitchX =
        (clientX - rect.left - viewport.originX) / viewport.scale -
        PITCH_STAGE_PAD_X
      const pitchY =
        (clientY - rect.top - viewport.originY) / viewport.scale -
        PITCH_STAGE_PAD_Y
      return [pitchX, pitchY]
    },
    [],
  )

  const handlePointerMove = useCallback(
    (e: PointerEvent<HTMLCanvasElement>) => {
      if (mode !== "static") return
      const coords = clientToPitch(e.clientX, e.clientY)
      if (!coords) return
      const hit = queryNearestEvent(spatialIndex, coords[0], coords[1])
      const nextId = hit?.id ?? null
      if (hoveredIdRef.current !== nextId) {
        hoveredIdRef.current = nextId
        onHoverEvent(hit)
      }
    },
    [clientToPitch, mode, onHoverEvent, spatialIndex],
  )

  const handlePointerLeave = useCallback(() => {
    if (mode !== "static") return
    if (hoveredIdRef.current !== null) {
      hoveredIdRef.current = null
      onHoverEvent(null)
    }
  }, [mode, onHoverEvent])

  const handleClick = useCallback(
    (e: MouseEvent<HTMLCanvasElement>) => {
      if (mode !== "static") return
      const coords = clientToPitch(e.clientX, e.clientY)
      if (!coords) return
      const hit = queryNearestEvent(spatialIndex, coords[0], coords[1])
      if (hit) onSelectEvent(hit)
    },
    [clientToPitch, mode, onSelectEvent, spatialIndex],
  )

  const handleKeyDown = useCallback(
    (e: KeyboardEvent<HTMLCanvasElement>) => {
      if (mode !== "static" || plottableEvents.length === 0) return

      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault()
        const activeId = hoveredEvent?.id ?? selectedEventId
        const currentIndex = activeId
          ? plottableEvents.findIndex((event) => event.id === activeId)
          : -1
        const nextIndex =
          e.key === "ArrowRight"
            ? currentIndex === -1
              ? 0
              : (currentIndex + 1) % plottableEvents.length
            : currentIndex === -1
              ? plottableEvents.length - 1
              : (currentIndex - 1 + plottableEvents.length) %
                plottableEvents.length
        const nextEvent = plottableEvents[nextIndex]
        hoveredIdRef.current = nextEvent.id
        onHoverEvent(nextEvent)
        return
      }

      if (e.key === "Enter" || e.key === " ") {
        const activeEvent =
          hoveredEvent ??
          (selectedEventId
            ? plottableEvents.find((event) => event.id === selectedEventId)
            : undefined)
        if (!activeEvent) return
        e.preventDefault()
        onSelectEvent(activeEvent)
      }
    },
    [
      hoveredEvent,
      mode,
      onHoverEvent,
      onSelectEvent,
      plottableEvents,
      selectedEventId,
    ],
  )

  const tooltipPosition = useMemo(() => {
    if (
      mode !== "static" ||
      !hoveredEvent ||
      hoveredEvent.location_x == null ||
      hoveredEvent.location_y == null
    ) {
      return null
    }
    const [x, y] = resolvePitchPoint(
      hoveredEvent.location_x,
      hoveredEvent.location_y,
      mirroredTeam != null && hoveredEvent.team === mirroredTeam,
    )
    return {
      leftPct: ((x + PITCH_STAGE_PAD_X) / PITCH_STAGE_WIDTH) * 100,
      topPct: ((y + PITCH_STAGE_PAD_Y) / PITCH_STAGE_HEIGHT) * 100,
    }
  }, [hoveredEvent, mirroredTeam, mode])

  useEffect(() => {
    void themeVersion
    if (mode !== "static") return
    applyContainerAnimateDataset(containerRef.current, {
      playerSource: "none",
      hasCameraCone: false,
      activeActorTag: null,
    })
    const prepared = prepareCanvasContext()
    if (!prepared) return
    const { ctx, viewport } = prepared
    drawStaticScene(ctx, viewport, events, {
      palette: paletteRef.current,
      homeTeam,
      awayTeam,
      teamColors: resolvedTeamColorsRef.current,
      mirroredTeam,
      selectedEventId,
      hoveredEventId: hoveredEvent?.id ?? null,
      backdropCache: backdropCacheRef.current,
    })
  }, [
    awayTeam,
    events,
    homeTeam,
    hoveredEvent?.id,
    mirroredTeam,
    mode,
    prepareCanvasContext,
    selectedEventId,
    themeVersion,
  ])

  const homeColor = teamColors[homeTeam] ?? "var(--team-home)"
  const awayColor = teamColors[awayTeam] ?? "var(--team-away)"

  return (
    /* biome-ignore lint/a11y/useSemanticElements: explicit region role preserved for pitch plate container */
    <div
      ref={containerRef}
      role="region"
      aria-label="Soccer pitch"
      data-pitch-mode={mode}
      data-goal-count={String(goalCount)}
      className="relative overflow-hidden rounded-sm border border-input bg-pitch-frame"
    >
      <PitchTopRails
        homeTeam={homeTeam}
        awayTeam={awayTeam}
        homeColor={homeColor}
        awayColor={awayColor}
      />

      <div className="relative w-full aspect-[127/85]">
        <canvas
          ref={canvasRef}
          tabIndex={0}
          data-layer="pitch-canvas"
          onPointerMove={handlePointerMove}
          onPointerLeave={handlePointerLeave}
          onClick={handleClick}
          onKeyDown={handleKeyDown}
          className={cn(
            "block h-full w-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            mode === "static" && "cursor-pointer",
          )}
        />

        {mode === "static" && hoveredEvent && tooltipPosition && (
          <div
            role="tooltip"
            className="pointer-events-none absolute z-20 w-max max-w-56 -translate-x-1/2 -translate-y-[calc(100%+10px)] rounded-md bg-foreground px-2.5 py-1.5 text-xs text-background shadow-md"
            style={{
              left: `${tooltipPosition.leftPct}%`,
              top: `${tooltipPosition.topPct}%`,
            }}
          >
            <div className="font-medium">
              {hoveredEvent.player ?? "Unknown player"}
            </div>
            <div className="text-[11px] opacity-80">
              {hoveredEvent.type_name}
              {formatEventOutcome(hoveredEvent)
                ? ` · ${formatEventOutcome(hoveredEvent)}`
                : ""}
              {` · ${formatEventClock(hoveredEvent)}`}
            </div>
            <div className="mt-0.5 text-[10px] opacity-70">
              Click to animate event
            </div>
          </div>
        )}
      </div>

      <PitchBottomCaption
        event={captionEvent}
        homeTeam={homeTeam}
        teamColors={teamColors}
        emptyText={captionEmptyText}
        jerseyByPlayerId={jerseyByPlayerId}
        jerseyByPlayerName={jerseyByPlayerName}
        displayNameByPlayerId={displayNameByPlayerId}
        displayNameByPlayerName={displayNameByPlayerName}
      />

      {overlay}
    </div>
  )
}
