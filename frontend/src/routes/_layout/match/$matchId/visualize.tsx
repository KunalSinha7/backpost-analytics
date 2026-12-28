import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { ArrowLeft, Download, Loader2 } from "lucide-react"
import {
  type KeyboardEvent,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react"

import { type EventPublic, SoccerService } from "@/client"
import { SectionBlock } from "@/components/Common/SectionBlock"
import {
  EventFilterPanel,
  type EventFilters,
} from "@/components/Events/EventFilterPanel"
import { NoMatchEvents } from "@/components/Events/NoMatchEvents"
import PendingTable from "@/components/Pending/PendingTable"
import { ExportGifDialog } from "@/components/Pitch/ExportGifDialog"
import {
  PitchAnimationLayer,
  PitchBottomCaption,
  PitchTopRails,
} from "@/components/Pitch/PitchAnimationLayer"
import { PitchEventLayer } from "@/components/Pitch/PitchEventLayer"
import {
  PitchPlaybackBar,
  type PlaybackSpeed,
} from "@/components/Pitch/PitchPlaybackBar"
import { PitchPlayers360Layer } from "@/components/Pitch/PitchPlayers360Layer"
import {
  PitchStaticCanvas,
  STATIC_FRAME_PAD_X,
  STATIC_FRAME_PAD_Y,
  STATIC_SVG_THRESHOLD,
  STATIC_VIEWBOX_HEIGHT,
  STATIC_VIEWBOX_WIDTH,
} from "@/components/Pitch/PitchStaticCanvas"
import { PitchSvg } from "@/components/Pitch/PitchSvg"
import { Button } from "@/components/ui/button"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useMatch } from "@/hooks/useMatch"
import {
  buildBallTimeline,
  type Frame360Snapshot,
  formatEventClock,
  formatEventOutcome,
  isGoalEvent,
  resolveAnimationScope,
  resolvePitchPoint,
  type ShotFreezePlayer,
  sampleTimelineAt,
  type TrailStyle,
} from "@/lib/pitchAnimation"
import {
  buildPlayerTimelineModel,
  DEFAULT_PLAYER_360_OPTIONS,
  type Player360Options,
  samplePlayersAt,
} from "@/lib/pitchPlayers360"
import { asPositiveInt, asString } from "@/lib/search"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/match/$matchId/visualize")({
  validateSearch: (search: Record<string, unknown>): EventFilters => {
    const types = Array.isArray(search.types)
      ? search.types.filter((t): t is string => typeof t === "string")
      : []
    return {
      types: types.length > 0 ? types : undefined,
      team: asString(search.team),
      player: asString(search.player),
      sequence:
        search.sequence === "index" || search.sequence === "possession"
          ? search.sequence
          : undefined,
      possession: asPositiveInt(search.possession),
      from: asPositiveInt(search.from),
      to: asPositiveInt(search.to),
    }
  },
  component: MatchVisualize,
})

const TEAM_COLORS = [
  "var(--team-home)",
  "var(--team-away)",
  "var(--team-alt-1)",
  "var(--team-alt-2)",
]

const DEFAULT_SHOT_TYPES = ["Shot"]
const EVENT_LOG_LIMIT = 300
const MAX_INDEX_FRAME_EVENTS = 250

type ViewMode = "static" | "animate"
type ClipReplayMode = "event" | "clip" | "possession"

function formatTime(event: EventPublic): string {
  return `${event.minute}:${String(event.second).padStart(2, "0")}`
}

function formatCoords(event: EventPublic): string | null {
  if (event.location_x == null || event.location_y == null) return null
  return `${event.location_x.toFixed(1)}, ${event.location_y.toFixed(1)}`
}

function eventFlags(event: EventPublic): string[] {
  const flags: string[] = []
  if (event.under_pressure) flags.push("UP")
  if (event.off_camera) flags.push("OC")
  if (event.out) flags.push("Out")
  return flags
}

function scrollRowIntoContainer(container: HTMLElement, row: HTMLElement) {
  const containerRect = container.getBoundingClientRect()
  const rowRect = row.getBoundingClientRect()
  const stickyHeaderHeight =
    container.querySelector("thead")?.getBoundingClientRect().height ?? 0
  const visibleTop = containerRect.top + stickyHeaderHeight
  const visibleBottom = containerRect.bottom

  if (rowRect.top < visibleTop) {
    container.scrollTop -= visibleTop - rowRect.top
  } else if (rowRect.bottom > visibleBottom) {
    container.scrollTop += rowRect.bottom - visibleBottom
  }
}

function MatchVisualize() {
  const match = useMatch(Route.useParams().matchId)

  if (!match.has_events) return <NoMatchEvents />

  return <MatchVisualizeContent key={match.id} match={match} />
}

function MatchVisualizeContent({
  match,
}: {
  match: ReturnType<typeof useMatch>
}) {
  const filters = Route.useSearch()
  const navigate = Route.useNavigate()
  const [allMatchEvents, setAllMatchEvents] = useState<EventPublic[]>([])
  const [filteredEvents, setFilteredEvents] = useState<EventPublic[]>([])
  const [isLoadingEvents, setIsLoadingEvents] = useState(false)
  const [matchTeams, setMatchTeams] = useState<string[]>([])
  const [availableTypes, setAvailableTypes] = useState<string[]>([])
  const [useDefaultShotFilter, setUseDefaultShotFilter] = useState(true)
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null)
  const [hoveredEvent, setHoveredEvent] = useState<EventPublic | null>(null)
  const [viewMode, setViewMode] = useState<ViewMode>("static")
  const [clipReplayMode, setClipReplayMode] = useState<ClipReplayMode>("event")
  const [isPlaying, setIsPlaying] = useState(false)
  const [pendingAutoPlay, setPendingAutoPlay] = useState(false)
  const [speed, setSpeed] = useState<PlaybackSpeed>(1)
  const [trailStyle, setTrailStyle] = useState<TrailStyle>("fading")
  const [currentTimeMs, setCurrentTimeMs] = useState(0)
  const [exportOpen, setExportOpen] = useState(false)
  const [player360Options, setPlayer360Options] = useState<Player360Options>(
    DEFAULT_PLAYER_360_OPTIONS,
  )
  const lastFrameRef = useRef<number | null>(null)
  const logScrollRef = useRef<HTMLDivElement | null>(null)
  const rowRefs = useRef<Map<string, HTMLTableRowElement>>(new Map())

  const framesEnabled = viewMode === "animate" || exportOpen

  const { data: lineupsData } = useQuery({
    queryKey: ["lineups", match.id],
    queryFn: () => SoccerService.readLineups({ matchId: match.id }),
  })

  const {
    jerseyByPlayerId,
    jerseyByPlayerName,
    displayNameByPlayerId,
    displayNameByPlayerName,
  } = useMemo(() => {
    const byId: Record<string, number> = {}
    const byName: Record<string, number> = {}
    const nameById: Record<string, string> = {}
    const nameByFullName: Record<string, string> = {}
    for (const entry of lineupsData?.data ?? []) {
      byId[entry.player_id] = entry.jersey_number
      byName[entry.player_name] = entry.jersey_number
      const shortName = entry.player_nickname || entry.player_name
      nameById[entry.player_id] = shortName
      nameByFullName[entry.player_name] = shortName
      if (entry.player_nickname) {
        byName[entry.player_nickname] = entry.jersey_number
        nameByFullName[entry.player_nickname] = entry.player_nickname
      }
    }
    return {
      jerseyByPlayerId: byId,
      jerseyByPlayerName: byName,
      displayNameByPlayerId: nameById,
      displayNameByPlayerName: nameByFullName,
    }
  }, [lineupsData])

  const orderedTeams = useMemo(() => {
    const base = [match.home_team, match.away_team].filter(
      (team, index, arr) => Boolean(team) && arr.indexOf(team) === index,
    )
    const extras = matchTeams.filter((team) => !base.includes(team))
    return [...base, ...extras]
  }, [match.home_team, match.away_team, matchTeams])

  const colorByTeam = useMemo(
    () =>
      Object.fromEntries(
        orderedTeams.map((team, index) => [
          team,
          TEAM_COLORS[index % TEAM_COLORS.length],
        ]),
      ),
    [orderedTeams],
  )

  const hasUrlFilters = Boolean(
    filters.types?.length ||
      filters.team ||
      filters.player ||
      filters.sequence ||
      filters.possession != null ||
      filters.from != null ||
      filters.to != null,
  )

  const isDefaultShot =
    !hasUrlFilters && useDefaultShotFilter && availableTypes.includes("Shot")
  const effectiveTypes = isDefaultShot ? DEFAULT_SHOT_TYPES : undefined

  const mirroredTeam = orderedTeams.length >= 2 ? orderedTeams[1] : null
  const homeTeamName = orderedTeams[0] ?? match.home_team

  const hasExplicitSequence =
    filters.sequence === "possession" || filters.sequence === "index"

  const selectedForScope = useMemo(
    () =>
      selectedEventId
        ? (filteredEvents.find((e) => e.id === selectedEventId) ??
          allMatchEvents.find((e) => e.id === selectedEventId) ??
          null)
        : null,
    [selectedEventId, filteredEvents, allMatchEvents],
  )

  const clipTargetEvent = useMemo(() => {
    if (selectedForScope) return selectedForScope
    return (
      filteredEvents.find(
        (event) =>
          (event.ball_location_x ?? event.location_x) != null &&
          (event.ball_location_y ?? event.location_y) != null,
      ) ?? null
    )
  }, [selectedForScope, filteredEvents])

  const useServerClip =
    framesEnabled && !hasExplicitSequence && clipTargetEvent != null

  const { data: matchClipData, isLoading: isLoadingMatchClip } = useQuery({
    queryKey: [
      "matchClip",
      match.id,
      clipReplayMode,
      clipTargetEvent?.id ?? null,
    ],
    queryFn: () =>
      SoccerService.readMatchClip({
        matchId: match.id,
        eventId: clipTargetEvent!.id,
        mode: clipReplayMode,
      }),
    enabled: useServerClip,
  })

  const animationScope = useMemo(() => {
    if (!hasExplicitSequence && matchClipData) {
      return {
        events: matchClipData.events,
        possession: matchClipData.possession ?? null,
        label: matchClipData.label,
        triggerEventId: matchClipData.trigger_event_id ?? null,
        mode: matchClipData.mode,
      }
    }
    return resolveAnimationScope(
      allMatchEvents,
      filteredEvents,
      filters,
      selectedForScope,
      { includeFullPossession: clipReplayMode === "possession" },
    )
  }, [
    hasExplicitSequence,
    matchClipData,
    allMatchEvents,
    filteredEvents,
    filters,
    selectedForScope,
    clipReplayMode,
  ])

  const targetEvent = useMemo(() => {
    if (!hasExplicitSequence && clipTargetEvent) return clipTargetEvent
    if (animationScope.triggerEventId) {
      return (
        animationScope.events.find(
          (event) => event.id === animationScope.triggerEventId,
        ) ??
        selectedForScope ??
        null
      )
    }
    return selectedForScope
  }, [
    hasExplicitSequence,
    clipTargetEvent,
    animationScope.triggerEventId,
    animationScope.events,
    selectedForScope,
  ])

  const targetPossessionCount = useMemo(() => {
    if (!hasExplicitSequence && matchClipData) {
      return matchClipData.possession_event_count ?? 0
    }
    if (targetEvent?.possession == null) return 0
    let count = 0
    for (const event of allMatchEvents) {
      if (event.possession === targetEvent.possession) count += 1
    }
    return count
  }, [
    hasExplicitSequence,
    matchClipData,
    allMatchEvents,
    targetEvent?.possession,
  ])

  const scopedEventIds = useMemo(() => {
    if (
      animationScope.possession != null ||
      animationScope.events.length === 0 ||
      animationScope.events.length > MAX_INDEX_FRAME_EVENTS
    ) {
      return null
    }
    return animationScope.events.map((event) => event.id)
  }, [animationScope.possession, animationScope.events])

  const framesQueryEnabled =
    framesEnabled &&
    hasExplicitSequence &&
    (animationScope.possession != null || scopedEventIds != null)

  const framesScopeKey =
    animationScope.possession != null
      ? ["possession", animationScope.possession]
      : animationScope.mode === "event" && scopedEventIds?.length === 1
        ? ["event", scopedEventIds[0]]
        : [
            "index",
            filters.from ?? 0,
            filters.to ?? 0,
            scopedEventIds?.length ?? 0,
          ]

  const { data: frames360Data, isLoading: isLoadingFrames360 } = useQuery({
    queryKey: ["frames360", match.id, ...framesScopeKey],
    queryFn: () =>
      animationScope.possession != null
        ? SoccerService.readFrames({
            matchId: match.id,
            limit: 500,
            possession: animationScope.possession,
          })
        : SoccerService.readFrames({
            matchId: match.id,
            limit: 500,
            eventIds: scopedEventIds,
          }),
    enabled: framesQueryEnabled,
  })

  const { data: shotFreezeData, isLoading: isLoadingShotFreeze } = useQuery({
    queryKey: ["shotFreezeFrames", match.id, ...framesScopeKey],
    queryFn: () =>
      animationScope.possession != null
        ? SoccerService.readShotFreezeFrames({
            matchId: match.id,
            possession: animationScope.possession,
          })
        : SoccerService.readShotFreezeFrames({
            matchId: match.id,
            eventIds: scopedEventIds,
          }),
    enabled: framesQueryEnabled,
  })

  const isLoadingFrames = useServerClip
    ? isLoadingMatchClip
    : framesQueryEnabled && (isLoadingFrames360 || isLoadingShotFreeze)

  const framesByEventId = useMemo(() => {
    const sourceFrames =
      !hasExplicitSequence && matchClipData
        ? matchClipData.frames
        : (frames360Data?.data ?? [])
    const map: Record<string, Frame360Snapshot> = {}
    for (const frame of sourceFrames) {
      const freezeFrame = Array.isArray(frame.freeze_frame)
        ? (frame.freeze_frame as Frame360Snapshot["freeze_frame"])
        : []
      const visibleArea = Array.isArray(frame.visible_area)
        ? (frame.visible_area as number[])
        : []
      map[frame.event_statsbomb_id] = {
        visible_area: visibleArea,
        freeze_frame: freezeFrame,
      }
    }
    return map
  }, [hasExplicitSequence, matchClipData, frames360Data])

  const shotFramesByEventId = useMemo(() => {
    const sourceShots =
      !hasExplicitSequence && matchClipData
        ? matchClipData.shot_freeze_frames
        : (shotFreezeData?.data ?? [])
    const map: Record<string, ShotFreezePlayer[]> = {}
    for (const entry of sourceShots) {
      const players: ShotFreezePlayer[] = entry.players.map((p) => ({
        player_id: p.player_id ?? null,
        player_name: p.player_name ?? null,
        jersey_number: p.jersey_number ?? null,
        location_x: p.location_x,
        location_y: p.location_y,
        is_teammate: p.is_teammate,
        is_keeper: p.is_keeper,
      }))
      map[entry.event_id] = players
      map[entry.event_statsbomb_id] = players
    }
    return map
  }, [hasExplicitSequence, matchClipData, shotFreezeData])

  const timeline = useMemo(
    () =>
      buildBallTimeline(animationScope.events, mirroredTeam, {
        framesByEventId,
        shotFramesByEventId,
      }),
    [animationScope.events, mirroredTeam, framesByEventId, shotFramesByEventId],
  )

  const timelineSample = useMemo(
    () => sampleTimelineAt(timeline, currentTimeMs),
    [timeline, currentTimeMs],
  )

  const has360Frames = useMemo(
    () => timeline.segments.some((segment) => segment.frame360 != null),
    [timeline],
  )

  const hasShotFreezeFrames = useMemo(
    () =>
      timeline.segments.some(
        (segment) => (segment.shotFreezeFrame?.length ?? 0) > 0,
      ),
    [timeline],
  )

  const playerTimelineModel = useMemo(() => {
    if (!framesEnabled) return null
    return buildPlayerTimelineModel(
      timeline,
      homeTeamName,
      jerseyByPlayerId,
      jerseyByPlayerName,
    )
  }, [
    framesEnabled,
    timeline,
    homeTeamName,
    jerseyByPlayerId,
    jerseyByPlayerName,
  ])

  const playerFrameSample = useMemo(() => {
    if (!framesEnabled || !playerTimelineModel || !timelineSample) return null
    return samplePlayersAt(
      playerTimelineModel,
      timelineSample,
      player360Options,
    )
  }, [framesEnabled, playerTimelineModel, timelineSample, player360Options])

  const segmentIndexByEventId = useMemo(() => {
    const map = new Map<string, number>()
    for (const segment of timeline.segments) {
      map.set(segment.event.id, segment.eventIndex)
    }
    return map
  }, [timeline])

  const lastEventsKeyRef = useRef("")

  const handleFilteredEventsChange = useCallback((events: EventPublic[]) => {
    const nextKey =
      events.length === 0
        ? ""
        : `${events.length}:${events[0].id}:${events[events.length - 1].id}`
    if (lastEventsKeyRef.current !== nextKey) {
      lastEventsKeyRef.current = nextKey
      setIsPlaying(false)
      setPendingAutoPlay(false)
      setClipReplayMode("event")
      setHoveredEvent(null)
      setCurrentTimeMs(0)
      setSelectedEventId(null)
      lastFrameRef.current = null
    }
    setFilteredEvents(events)
  }, [])

  useEffect(() => {
    if (!pendingAutoPlay || viewMode !== "animate" || isLoadingFrames) return
    setPendingAutoPlay(false)
    setCurrentTimeMs(0)
    lastFrameRef.current = null
    if (timeline.segments.length > 0) {
      setIsPlaying(true)
    }
  }, [pendingAutoPlay, viewMode, isLoadingFrames, timeline.segments.length])

  useEffect(() => {
    if (!isPlaying || viewMode !== "animate" || timeline.totalDurationMs <= 0) {
      lastFrameRef.current = null
      return
    }
    let frameId = 0
    const step = (timestamp: number) => {
      if (lastFrameRef.current == null) {
        lastFrameRef.current = timestamp
      }
      const deltaMs = Math.min(80, timestamp - lastFrameRef.current)
      lastFrameRef.current = timestamp
      setCurrentTimeMs((prev) => {
        const next = prev + deltaMs * speed
        return next >= timeline.totalDurationMs ? 0 : next
      })
      frameId = requestAnimationFrame(step)
    }
    frameId = requestAnimationFrame(step)
    return () => {
      cancelAnimationFrame(frameId)
      lastFrameRef.current = null
    }
  }, [isPlaying, viewMode, speed, timeline.totalDurationMs])

  const activeEventId =
    viewMode === "animate"
      ? (timelineSample?.segment.event.id ?? null)
      : selectedEventId

  useEffect(() => {
    if (viewMode !== "animate" || !activeEventId) return
    const container = logScrollRef.current
    const row = rowRefs.current.get(activeEventId)
    if (container && row) {
      scrollRowIntoContainer(container, row)
    }
  }, [viewMode, activeEventId])

  const selectedEvent =
    viewMode === "animate"
      ? (timelineSample?.segment.event ?? null)
      : selectedForScope

  const logSelectedEventId = hasExplicitSequence
    ? activeEventId
    : (targetEvent?.id ?? selectedEventId)

  const visibleEvents = useMemo(
    () => filteredEvents.slice(0, EVENT_LOG_LIMIT),
    [filteredEvents],
  )

  const handleOverrideDefault = useCallback(() => {
    setUseDefaultShotFilter(false)
  }, [])

  const startEventReplay = useCallback((event: EventPublic) => {
    setSelectedEventId(event.id)
    setHoveredEvent(null)
    setClipReplayMode("event")
    setViewMode("animate")
    setCurrentTimeMs(0)
    setIsPlaying(false)
    setPendingAutoPlay(true)
    lastFrameRef.current = null
  }, [])

  const handleSelectFromPitch = useCallback(
    (event: EventPublic) => {
      startEventReplay(event)
      const container = logScrollRef.current
      const row = rowRefs.current.get(event.id)
      if (container && row) {
        scrollRowIntoContainer(container, row)
      }
    },
    [startEventReplay],
  )

  const handleSelectLogRow = useCallback(
    (eventId: string) => {
      const event = filteredEvents.find((e) => e.id === eventId) ?? null
      if (!hasExplicitSequence && event) {
        startEventReplay(event)
        return
      }

      setSelectedEventId(eventId)
      if (viewMode === "animate") {
        setPendingAutoPlay(false)
        const segmentIndex = segmentIndexByEventId.get(eventId)
        if (segmentIndex != null) {
          setIsPlaying(false)
          setCurrentTimeMs(timeline.segments[segmentIndex].startTimeMs + 40)
        }
      }
    },
    [
      filteredEvents,
      hasExplicitSequence,
      startEventReplay,
      viewMode,
      segmentIndexByEventId,
      timeline.segments,
    ],
  )

  const handleRowKeyDown = (
    e: KeyboardEvent<HTMLTableRowElement>,
    eventId: string,
  ) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault()
      handleSelectLogRow(eventId)
    }
  }

  const handleTogglePlay = useCallback(() => {
    if (timeline.segments.length === 0) return
    setPendingAutoPlay(false)
    setIsPlaying((prev) => !prev)
  }, [timeline.segments.length])

  const handlePrevEvent = useCallback(() => {
    if (timeline.segments.length === 0) return
    setPendingAutoPlay(false)
    setIsPlaying(false)
    const currentIndex = timelineSample?.segmentIndex ?? 0
    const targetIndex = Math.max(0, currentIndex - 1)
    setCurrentTimeMs(timeline.segments[targetIndex].startTimeMs + 40)
  }, [timeline.segments, timelineSample])

  const handleNextEvent = useCallback(() => {
    if (timeline.segments.length === 0) return
    setPendingAutoPlay(false)
    setIsPlaying(false)
    const currentIndex = timelineSample?.segmentIndex ?? 0
    const targetIndex = Math.min(timeline.segments.length - 1, currentIndex + 1)
    setCurrentTimeMs(timeline.segments[targetIndex].startTimeMs + 40)
  }, [timeline.segments, timelineSample])

  const handleSeek = useCallback((timeMs: number) => {
    setPendingAutoPlay(false)
    setIsPlaying(false)
    setCurrentTimeMs(timeMs)
  }, [])

  const handleReturnToStatic = useCallback(() => {
    setPendingAutoPlay(false)
    setIsPlaying(false)
    setClipReplayMode("event")
    setHoveredEvent(null)
    setViewMode("static")
  }, [])

  const handleSetClipReplayMode = useCallback(
    (nextMode: ClipReplayMode) => {
      if (targetEvent) {
        setSelectedEventId(targetEvent.id)
      }
      setClipReplayMode(nextMode)
      setCurrentTimeMs(0)
      setIsPlaying(false)
      setPendingAutoPlay(true)
      lastFrameRef.current = null
    },
    [targetEvent],
  )

  const hasPlottableEvents =
    viewMode === "animate"
      ? timeline.plottableCount > 0
      : filteredEvents.some((e) => e.location_x != null && e.location_y != null)

  const useCanvasStatic =
    viewMode === "static" && filteredEvents.length > STATIC_SVG_THRESHOLD

  const hoveredTooltipPosition = useMemo(() => {
    if (
      viewMode !== "static" ||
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
      leftPct: ((x + STATIC_FRAME_PAD_X) / STATIC_VIEWBOX_WIDTH) * 100,
      topPct: ((y + STATIC_FRAME_PAD_Y) / STATIC_VIEWBOX_HEIGHT) * 100,
    }
  }, [viewMode, hoveredEvent, mirroredTeam])

  const matchTitle =
    match.home_score != null && match.away_score != null
      ? `${match.home_team} ${match.home_score} – ${match.away_score} ${match.away_team}`
      : `${match.home_team} vs ${match.away_team}`

  const selectedCoords = selectedEvent ? formatCoords(selectedEvent) : null
  const selectedOutcome = selectedEvent
    ? formatEventOutcome(selectedEvent)
    : null
  const hasShotInView = useMemo(
    () => filteredEvents.some((event) => event.type_name === "Shot"),
    [filteredEvents],
  )

  return (
    <Suspense fallback={<PendingTable />}>
      <div className="flex flex-col gap-5">
        <EventFilterPanel
          matchId={match.id}
          filters={filters}
          effectiveTypes={effectiveTypes}
          isUsingDefaultShot={isDefaultShot}
          onOverrideDefault={handleOverrideDefault}
          onTypesListChange={setAvailableTypes}
          onFiltersChange={(search) => navigate({ search, replace: true })}
          onAllEventsChange={setAllMatchEvents}
          onFilteredEventsChange={handleFilteredEventsChange}
          onLoadingChange={setIsLoadingEvents}
          onTeamsChange={setMatchTeams}
        />

        <div className="flex flex-wrap items-center justify-between gap-4 text-sm">
          <div className="flex flex-wrap items-center gap-4">
            {orderedTeams.map((team, index) => {
              const color = colorByTeam[team]
              const arrow = index === 0 ? "→" : index === 1 ? "←" : null
              return (
                <div key={team} className="flex items-center gap-2">
                  <span
                    className="size-2.5 shrink-0 rounded-full"
                    style={{ backgroundColor: color }}
                  />
                  <span className="font-medium text-foreground">{team}</span>
                  {arrow && (
                    <span aria-hidden="true" className="text-muted-foreground">
                      {arrow}
                    </span>
                  )}
                </div>
              )
            })}
            {hasShotInView && (
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <span
                  aria-hidden="true"
                  className="size-2.5 shrink-0 rotate-45 border-2 border-[#F5C542] bg-foreground/80"
                />
                <span>Goal</span>
              </div>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground tabular-nums">
            <span>
              {filteredEvents.length}{" "}
              {filteredEvents.length === 1 ? "event" : "events"} shown
            </span>
            {isDefaultShot && <span>· default Shot view</span>}
            <Tabs
              variant="segmented"
              value={viewMode}
              onValueChange={(value) => {
                const nextMode = value as ViewMode
                setIsPlaying(false)
                setPendingAutoPlay(false)
                setHoveredEvent(null)
                if (nextMode === "animate" && viewMode !== "animate") {
                  setCurrentTimeMs(0)
                }
                setViewMode(nextMode)
              }}
            >
              <TabsList aria-label="Visualizer mode">
                <TabsTrigger value="static" className="px-3 text-xs">
                  Static
                </TabsTrigger>
                <TabsTrigger value="animate" className="px-3 text-xs">
                  Animate
                </TabsTrigger>
              </TabsList>
            </Tabs>
            <Button
              type="button"
              size="sm"
              className="h-8 gap-1.5 px-3 text-xs"
              disabled={timeline.plottableCount === 0}
              onClick={() => {
                setPendingAutoPlay(false)
                setIsPlaying(false)
                setExportOpen(true)
              }}
            >
              <Download className="size-3.5" />
              Export GIF
            </Button>
          </div>
        </div>

        <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12">
          <div className="min-w-0 lg:col-span-7">
            <div className="relative overflow-hidden rounded-sm border border-input bg-pitch-frame">
              <PitchSvg
                topRail={
                  viewMode === "animate" ? (
                    <PitchTopRails
                      homeTeam={orderedTeams[0] ?? match.home_team}
                      awayTeam={orderedTeams[1] ?? match.away_team}
                    />
                  ) : undefined
                }
                bottomCaption={
                  viewMode === "animate" ? (
                    <PitchBottomCaption
                      event={timelineSample?.segment.event ?? null}
                      colorByTeam={colorByTeam}
                      jerseyByPlayerId={jerseyByPlayerId}
                      jerseyByPlayerName={jerseyByPlayerName}
                      displayNameByPlayerId={displayNameByPlayerId}
                      displayNameByPlayerName={displayNameByPlayerName}
                    />
                  ) : undefined
                }
              >
                {viewMode === "animate" && timelineSample ? (
                  <>
                    {playerFrameSample && (
                      <PitchPlayers360Layer
                        sample={playerFrameSample}
                        options={player360Options}
                      />
                    )}
                    <PitchAnimationLayer
                      timeline={timeline}
                      sample={timelineSample}
                      colorByTeam={colorByTeam}
                      trailStyle={trailStyle}
                    />
                  </>
                ) : (
                  <PitchEventLayer
                    events={filteredEvents}
                    colorByTeam={colorByTeam}
                    selectedEventId={selectedEvent?.id ?? null}
                    hoveredEventId={hoveredEvent?.id ?? null}
                    canvasMode={useCanvasStatic}
                    onSelectEvent={handleSelectFromPitch}
                    onHoverEvent={setHoveredEvent}
                  />
                )}
              </PitchSvg>
              {useCanvasStatic && (
                <PitchStaticCanvas
                  events={filteredEvents}
                  colorByTeam={colorByTeam}
                  onHoverEvent={setHoveredEvent}
                  onSelectEvent={handleSelectFromPitch}
                />
              )}
              {viewMode === "static" &&
                hoveredEvent &&
                hoveredTooltipPosition && (
                  <div
                    role="tooltip"
                    className="pointer-events-none absolute z-20 w-max max-w-56 -translate-x-1/2 -translate-y-[calc(100%+10px)] rounded-md bg-foreground px-2.5 py-1.5 text-xs text-background shadow-md"
                    style={{
                      left: `${hoveredTooltipPosition.leftPct}%`,
                      top: `${hoveredTooltipPosition.topPct}%`,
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
                      {` · ${formatTime(hoveredEvent)}`}
                    </div>
                    <div className="mt-0.5 text-[10px] opacity-70">
                      Click to animate event
                    </div>
                  </div>
                )}
              {(isLoadingEvents ||
                (viewMode === "animate" && isLoadingFrames)) && (
                <output
                  aria-label={
                    viewMode === "animate" && isLoadingFrames
                      ? `Loading ${animationScope.label.toLowerCase()}`
                      : "Loading events"
                  }
                  className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-background/45 backdrop-blur-[1px]"
                >
                  <Loader2 className="size-8 animate-spin text-foreground" />
                  {viewMode === "animate" && isLoadingFrames && (
                    <span className="text-xs font-medium text-foreground">
                      Loading {animationScope.label.toLowerCase()}…
                    </span>
                  )}
                </output>
              )}
              {!isLoadingEvents && !isLoadingFrames && !hasPlottableEvents && (
                <div className="absolute inset-0 flex items-center justify-center bg-background/40 px-4">
                  <p className="max-w-xs text-center text-sm text-foreground">
                    {filteredEvents.length === 0
                      ? "No events match the current filters."
                      : "These events have no pitch location to plot (e.g. lineup or kickoff events)."}
                  </p>
                </div>
              )}
            </div>

            {viewMode === "animate" && !hasExplicitSequence && targetEvent && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-sm border border-border bg-muted/40 px-3 py-1.5 text-xs">
                <span className="truncate text-muted-foreground tabular-nums">
                  {clipReplayMode === "event" ? (
                    <>
                      <span className="font-mono text-foreground">
                        {formatTime(targetEvent)}
                      </span>
                      {" · "}
                      <span className="font-medium text-foreground">
                        {targetEvent.type_name}
                      </span>
                      {targetEvent.player ? ` by ${targetEvent.player}` : ""}
                    </>
                  ) : (
                    <>
                      <span className="font-medium text-foreground">
                        {animationScope.label}
                      </span>
                      {" · "}
                      {animationScope.events.length}{" "}
                      {animationScope.events.length === 1 ? "event" : "events"}
                      {" · "}
                      {targetEvent.type_name}
                      {targetEvent.player ? ` by ${targetEvent.player}` : ""}
                      {" at "}
                      {formatTime(targetEvent)}
                    </>
                  )}
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  {clipReplayMode === "event" && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-7 px-2 text-xs"
                      onClick={() => handleSetClipReplayMode("clip")}
                    >
                      Play clip (10–15)
                    </Button>
                  )}
                  {clipReplayMode === "clip" && (
                    <>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-7 px-2 text-xs"
                        onClick={() => handleSetClipReplayMode("event")}
                      >
                        Single event
                      </Button>
                      {targetEvent.possession != null &&
                        targetPossessionCount >
                          animationScope.events.length && (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="h-7 px-2 text-xs tabular-nums"
                            onClick={() =>
                              handleSetClipReplayMode("possession")
                            }
                          >
                            Full possession ({targetPossessionCount})
                          </Button>
                        )}
                    </>
                  )}
                  {clipReplayMode === "possession" && (
                    <>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-7 px-2 text-xs"
                        onClick={() => handleSetClipReplayMode("clip")}
                      >
                        Play clip (10–15)
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-7 px-2 text-xs"
                        onClick={() => handleSetClipReplayMode("event")}
                      >
                        Single event
                      </Button>
                    </>
                  )}
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 gap-1 px-2 text-xs"
                    onClick={handleReturnToStatic}
                  >
                    <ArrowLeft className="size-3.5" />
                    Back to {isDefaultShot ? "Shots" : "Static"}
                  </Button>
                </div>
              </div>
            )}

            {viewMode === "animate" ? (
              <PitchPlaybackBar
                timeline={timeline}
                colorByTeam={colorByTeam}
                currentTimeMs={currentTimeMs}
                currentEventIndex={timelineSample?.segmentIndex ?? 0}
                currentClock={
                  timelineSample
                    ? formatEventClock(timelineSample.segment.event)
                    : "0:00"
                }
                isPlaying={isPlaying}
                speed={speed}
                trailStyle={trailStyle}
                onTogglePlay={handleTogglePlay}
                onPrev={handlePrevEvent}
                onNext={handleNextEvent}
                onSeek={handleSeek}
                onSpeedChange={setSpeed}
                onTrailStyleChange={setTrailStyle}
                has360Frames={has360Frames}
                hasShotFreezeFrames={hasShotFreezeFrames}
                playerOptions={player360Options}
                onPlayerOptionsChange={setPlayer360Options}
                triggerEventId={animationScope.triggerEventId}
              />
            ) : (
              <p className="mt-2 min-h-5 truncate text-xs text-muted-foreground">
                {selectedEvent ? (
                  <>
                    <span className="font-mono text-foreground tabular-nums">
                      {formatTime(selectedEvent)}
                    </span>
                    {" · "}
                    <span className="font-medium text-foreground">
                      {selectedEvent.player ?? "—"}
                    </span>
                    {" · "}
                    <span>{selectedEvent.type_name}</span>
                    {selectedOutcome && (
                      <>
                        {" · "}
                        <span
                          className={
                            isGoalEvent(selectedEvent)
                              ? "font-semibold text-[#D4A017] dark:text-[#F5C542]"
                              : undefined
                          }
                        >
                          {selectedOutcome}
                        </span>
                      </>
                    )}
                    {" · "}
                    <span>{selectedEvent.team}</span>
                    {selectedEvent.play_pattern_name && (
                      <> · {selectedEvent.play_pattern_name}</>
                    )}
                    {selectedEvent.pass_recipient && (
                      <> → {selectedEvent.pass_recipient}</>
                    )}
                    {selectedCoords && (
                      <>
                        {" · "}
                        <span className="font-mono">{selectedCoords}</span>
                      </>
                    )}
                  </>
                ) : (
                  "Click a marker or row to animate that event."
                )}
              </p>
            )}
          </div>

          <div className="min-w-0 lg:col-span-5">
            <SectionBlock
              headingLevel="h3"
              title={isDefaultShot ? "Shot log" : "Event log"}
              right={
                <span className="text-xs text-muted-foreground tabular-nums">
                  {filteredEvents.length}
                </span>
              }
            >
              <div
                ref={logScrollRef}
                className="max-h-[460px] min-w-0 overflow-x-auto overflow-y-auto [scrollbar-gutter:stable]"
              >
                <table className="w-full border-collapse text-sm">
                  <thead className="sticky top-0 z-10 bg-background">
                    <tr className="border-b border-border text-left text-xs font-medium text-muted-foreground">
                      <th className="py-2 pr-2 sm:pr-3 font-medium">Time</th>
                      <th className="py-2 pr-2 sm:pr-3 font-medium">Player</th>
                      <th className="py-2 pr-2 sm:pr-3 font-medium">Type</th>
                      <th className="py-2 pr-2 sm:pr-3 text-right font-medium whitespace-nowrap">
                        Loc / Flags
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleEvents.length === 0 ? (
                      <tr>
                        <td
                          colSpan={4}
                          className="py-8 text-center text-xs text-muted-foreground"
                        >
                          No events match the current filters.
                        </td>
                      </tr>
                    ) : (
                      visibleEvents.map((event) => {
                        const isSelected = event.id === logSelectedEventId
                        const isGoal = isGoalEvent(event)
                        const outcome = formatEventOutcome(event)
                        const coords = formatCoords(event)
                        const flags = eventFlags(event)
                        const secondaryDetail =
                          outcome ??
                          (event.pass_recipient
                            ? `→ ${event.pass_recipient}`
                            : event.play_pattern_name)

                        return (
                          <tr
                            key={event.id}
                            ref={(el) => {
                              if (el) {
                                rowRefs.current.set(event.id, el)
                              } else {
                                rowRefs.current.delete(event.id)
                              }
                            }}
                            tabIndex={0}
                            aria-current={isSelected ? "true" : undefined}
                            onClick={() => handleSelectLogRow(event.id)}
                            onKeyDown={(e) => handleRowKeyDown(e, event.id)}
                            className={cn(
                              "cursor-pointer border-b border-border align-top transition-colors hover:bg-muted/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
                              isSelected && "bg-muted",
                            )}
                          >
                            <td className="py-2 pr-2 sm:pr-3 font-mono text-xs text-muted-foreground whitespace-nowrap tabular-nums">
                              {formatTime(event)}
                            </td>
                            <td className="max-w-[100px] sm:max-w-[140px] py-2 pr-2 sm:pr-3">
                              <div className="flex items-center gap-1.5">
                                <span
                                  className="size-2 shrink-0 rounded-full"
                                  style={{
                                    backgroundColor:
                                      colorByTeam[event.team] ??
                                      "var(--muted-foreground)",
                                  }}
                                />
                                <span className="truncate text-xs font-medium text-foreground">
                                  {event.player ?? "—"}
                                </span>
                              </div>
                            </td>
                            <td className="max-w-[96px] sm:max-w-[160px] py-2 pr-2 sm:pr-3">
                              <div className="flex items-center gap-1.5 text-xs text-foreground">
                                <span>{event.type_name}</span>
                                {isGoal && (
                                  <span className="rounded-xs bg-[#F5C542]/20 px-1 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[#9A6F00] dark:text-[#F5C542]">
                                    Goal
                                  </span>
                                )}
                              </div>
                              {secondaryDetail && (
                                <div className="truncate text-[11px] text-muted-foreground tabular-nums">
                                  {secondaryDetail}
                                </div>
                              )}
                            </td>
                            <td className="py-2 pr-2 sm:pr-3 text-right font-mono text-[11px] text-muted-foreground whitespace-nowrap">
                              {coords && <div>{coords}</div>}
                              {flags.length > 0 && (
                                <div>{flags.join(" · ")}</div>
                              )}
                            </td>
                          </tr>
                        )
                      })
                    )}
                  </tbody>
                </table>
              </div>
              {filteredEvents.length > EVENT_LOG_LIMIT && (
                <p className="mt-2 text-xs text-muted-foreground tabular-nums">
                  Showing {EVENT_LOG_LIMIT} of {filteredEvents.length} events
                </p>
              )}
            </SectionBlock>
          </div>
        </div>

        <ExportGifDialog
          open={exportOpen}
          onOpenChange={setExportOpen}
          timeline={timeline}
          defaultTrailStyle={trailStyle}
          matchTitle={matchTitle}
          homeTeam={orderedTeams[0] ?? match.home_team}
          awayTeam={orderedTeams[1] ?? match.away_team}
          sequenceLabel={animationScope.label}
          jerseyByPlayerId={jerseyByPlayerId}
          jerseyByPlayerName={jerseyByPlayerName}
          displayNameByPlayerId={displayNameByPlayerId}
          displayNameByPlayerName={displayNameByPlayerName}
          playerModel={playerTimelineModel}
          defaultPlayerOptions={player360Options}
          has360Frames={has360Frames}
          hasShotFreezeFrames={hasShotFreezeFrames}
        />
      </div>
    </Suspense>
  )
}
