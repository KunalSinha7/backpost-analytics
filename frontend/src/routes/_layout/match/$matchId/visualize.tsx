import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { Copy, Download, Loader2 } from "lucide-react"
import {
  type KeyboardEvent,
  memo,
  type RefObject,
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
import { ExportDialog } from "@/components/Pitch/ExportDialog"
import {
  PitchPlate,
  type PitchPlateHandle,
} from "@/components/Pitch/PitchPlate"
import {
  type ClipReplayScope,
  PitchPlaybackBar,
  type PlaybackSpeed,
} from "@/components/Pitch/PitchPlaybackBar"
import { Button } from "@/components/ui/button"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import useCustomToast from "@/hooks/useCustomToast"
import { useMatch } from "@/hooks/useMatch"
import {
  canCopyImageToClipboard,
  copyPngBlobToClipboard,
  exportStaticPng,
} from "@/lib/mediaExport"
import {
  buildBallTimeline,
  type Frame360Snapshot,
  formatEventClock,
  formatEventOutcome,
  isGoalEvent,
  resolveAnimationScope,
  type ShotFreezePlayer,
  sampleTimelineAt,
  type TrailStyle,
} from "@/lib/pitchAnimation"
import { resolveExportPalette } from "@/lib/pitchPalette"
import {
  buildPlayerTimelineModel,
  DEFAULT_PLAYER_360_OPTIONS,
  type Player360Options,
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
      sequence: search.sequence === "possession" ? "possession" : undefined,
      possession: asPositiveInt(search.possession),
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

type ViewMode = "static" | "animate"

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

interface EventLogPanelProps {
  visibleEvents: EventPublic[]
  totalCount: number
  isDefaultShot: boolean
  selectedEventId: string | null
  colorByTeam: Record<string, string>
  onSelectEvent: (eventId: string) => void
  scrollRef: RefObject<HTMLDivElement | null>
  rowRefs: RefObject<Map<string, HTMLTableRowElement>>
}

const EventLogPanel = memo(function EventLogPanel({
  visibleEvents,
  totalCount,
  isDefaultShot,
  selectedEventId,
  colorByTeam,
  onSelectEvent,
  scrollRef,
  rowRefs,
}: EventLogPanelProps) {
  const handleRowKeyDown = (
    e: KeyboardEvent<HTMLTableRowElement>,
    eventId: string,
  ) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault()
      onSelectEvent(eventId)
    }
  }

  return (
    <div className="min-w-0 lg:col-span-5">
      <SectionBlock
        headingLevel="h3"
        title={isDefaultShot ? "Shot log" : "Event log"}
        right={
          <span className="text-xs text-muted-foreground tabular-nums">
            {totalCount}
          </span>
        }
      >
        <div
          ref={scrollRef}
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
                  const isSelected = event.id === selectedEventId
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
                      onClick={() => onSelectEvent(event.id)}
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
                        {flags.length > 0 && <div>{flags.join(" · ")}</div>}
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
        {totalCount > EVENT_LOG_LIMIT && (
          <p className="mt-2 text-xs text-muted-foreground tabular-nums">
            Showing {EVENT_LOG_LIMIT} of {totalCount} events
          </p>
        )}
      </SectionBlock>
    </div>
  )
})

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
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [allMatchEvents, setAllMatchEvents] = useState<EventPublic[]>([])
  const [filteredEvents, setFilteredEvents] = useState<EventPublic[]>([])
  const [isLoadingEvents, setIsLoadingEvents] = useState(false)
  const [matchTeams, setMatchTeams] = useState<string[]>([])
  const [availableTypes, setAvailableTypes] = useState<string[]>([])
  const [useDefaultShotFilter, setUseDefaultShotFilter] = useState(true)
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null)
  const [hoveredEvent, setHoveredEvent] = useState<EventPublic | null>(null)
  const [viewMode, setViewMode] = useState<ViewMode>("static")
  const [clipReplayMode, setClipReplayMode] = useState<ClipReplayScope>("event")
  const [isPlaying, setIsPlaying] = useState(false)
  const [pendingAutoPlay, setPendingAutoPlay] = useState(false)
  const [speed, setSpeed] = useState<PlaybackSpeed>(1)
  const [trailStyle, setTrailStyle] = useState<TrailStyle>("fading")
  const [activeSegmentIndex, setActiveSegmentIndex] = useState(0)
  const [scrubberTimeMs, setScrubberTimeMs] = useState(0)
  const [plateSyncTimeMs, setPlateSyncTimeMs] = useState(0)
  const [showLoadingOverlay, setShowLoadingOverlay] = useState(false)
  const [exportOpen, setExportOpen] = useState(false)
  const [isCopyingImage, setIsCopyingImage] = useState(false)
  const [player360Options, setPlayer360Options] = useState<Player360Options>(
    DEFAULT_PLAYER_360_OPTIONS,
  )
  const pitchPlateRef = useRef<PitchPlateHandle | null>(null)
  const currentTimeRef = useRef(0)
  const activeSegmentIndexRef = useRef(0)
  const lastFrameRef = useRef<number | null>(null)
  const lastScrubberSyncAtRef = useRef(0)
  const timelineRef = useRef<ReturnType<typeof buildBallTimeline>>({
    segments: [],
    totalDurationMs: 0,
    plottableCount: 0,
    skippedCount: 0,
  })
  const logScrollRef = useRef<HTMLDivElement | null>(null)
  const rowRefs = useRef<Map<string, HTMLTableRowElement>>(new Map())

  const syncTimeImmediate = useCallback((nextMs: number) => {
    currentTimeRef.current = nextMs
    const nextSegmentIndex =
      sampleTimelineAt(timelineRef.current, nextMs)?.segmentIndex ?? 0
    activeSegmentIndexRef.current = nextSegmentIndex
    setActiveSegmentIndex(nextSegmentIndex)
    setScrubberTimeMs(nextMs)
    setPlateSyncTimeMs(nextMs)
    lastScrubberSyncAtRef.current = performance.now()
    pitchPlateRef.current?.renderAnimatedAt(nextMs)
  }, [])

  const framesEnabled = viewMode === "animate"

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
      filters.possession != null,
  )

  const isDefaultShot =
    !hasUrlFilters && useDefaultShotFilter && availableTypes.includes("Shot")
  const effectiveTypes = isDefaultShot ? DEFAULT_SHOT_TYPES : undefined

  const mirroredTeam = orderedTeams.length >= 2 ? orderedTeams[1] : null
  const homeTeamName = orderedTeams[0] ?? match.home_team

  const hasExplicitSequence = filters.sequence === "possession"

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

  const fallbackScope = useMemo(
    () =>
      resolveAnimationScope(
        allMatchEvents,
        filteredEvents,
        filters,
        selectedForScope,
        { includeFullPossession: clipReplayMode === "possession" },
      ),
    [allMatchEvents, filteredEvents, filters, selectedForScope, clipReplayMode],
  )

  const targetPossession = hasExplicitSequence
    ? (filters.possession ?? fallbackScope.possession)
    : null

  const useServerClip =
    framesEnabled &&
    (hasExplicitSequence ? targetPossession != null : clipTargetEvent != null)

  const {
    data: matchClipData,
    isLoading: isLoadingMatchClip,
    isPlaceholderData: isPlaceholderMatchClip,
  } = useQuery({
    queryKey: hasExplicitSequence
      ? ["matchClip", match.id, "possession", targetPossession]
      : ["matchClip", match.id, clipReplayMode, clipTargetEvent?.id ?? null],
    queryFn: () =>
      hasExplicitSequence
        ? SoccerService.readMatchClip({
            matchId: match.id,
            mode: "possession",
            possession: targetPossession!,
          })
        : SoccerService.readMatchClip({
            matchId: match.id,
            eventId: clipTargetEvent!.id,
            mode: clipReplayMode,
          }),
    enabled: useServerClip,
    placeholderData: keepPreviousData,
  })

  const activeClipData = useServerClip ? matchClipData : undefined

  const animationScope = useMemo(() => {
    if (activeClipData) {
      return {
        events: activeClipData.events,
        possession: activeClipData.possession ?? null,
        label: activeClipData.label,
        triggerEventId: activeClipData.trigger_event_id ?? null,
        mode: activeClipData.mode,
      }
    }
    return fallbackScope
  }, [activeClipData, fallbackScope])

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
    if (!hasExplicitSequence && activeClipData) {
      return activeClipData.possession_event_count ?? 0
    }
    if (targetEvent?.possession == null) return 0
    let count = 0
    for (const event of allMatchEvents) {
      if (event.possession === targetEvent.possession) count += 1
    }
    return count
  }, [
    hasExplicitSequence,
    activeClipData,
    allMatchEvents,
    targetEvent?.possession,
  ])

  const isLoadingFrames =
    useServerClip && (isLoadingMatchClip || isPlaceholderMatchClip)
  const isBusyLoading =
    isLoadingEvents || (viewMode === "animate" && isLoadingFrames)

  useEffect(() => {
    if (!isBusyLoading) {
      setShowLoadingOverlay(false)
      return
    }
    const timer = window.setTimeout(() => {
      setShowLoadingOverlay(true)
    }, 150)
    return () => window.clearTimeout(timer)
  }, [isBusyLoading])

  const framesByEventId = useMemo(() => {
    const sourceFrames = activeClipData?.frames ?? []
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
  }, [activeClipData])

  const shotFramesByEventId = useMemo(() => {
    const sourceShots = activeClipData?.shot_freeze_frames ?? []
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
  }, [activeClipData])

  const timeline = useMemo(
    () =>
      buildBallTimeline(animationScope.events, mirroredTeam, {
        framesByEventId,
        shotFramesByEventId,
      }),
    [animationScope.events, mirroredTeam, framesByEventId, shotFramesByEventId],
  )
  timelineRef.current = timeline

  const clampedSegmentIndex =
    timeline.segments.length > 0
      ? Math.min(activeSegmentIndex, timeline.segments.length - 1)
      : 0
  const activeSegment =
    viewMode === "animate"
      ? (timeline.segments[clampedSegmentIndex] ?? null)
      : null
  const activeAnimateEvent = activeSegment?.event ?? null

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

  const segmentIndexByEventId = useMemo(() => {
    const map = new Map<string, number>()
    for (const segment of timeline.segments) {
      map.set(segment.event.id, segment.eventIndex)
    }
    return map
  }, [timeline])

  const lastEventsKeyRef = useRef("")

  const handleFilteredEventsChange = useCallback(
    (events: EventPublic[]) => {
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
        syncTimeImmediate(0)
        setSelectedEventId(null)
        lastFrameRef.current = null
      }
      setFilteredEvents(events)
    },
    [syncTimeImmediate],
  )

  useEffect(() => {
    if (!pendingAutoPlay || viewMode !== "animate" || isLoadingFrames) return
    setPendingAutoPlay(false)
    syncTimeImmediate(0)
    lastFrameRef.current = null
    if (timeline.segments.length > 0) {
      setIsPlaying(true)
    }
  }, [
    pendingAutoPlay,
    viewMode,
    isLoadingFrames,
    timeline.segments.length,
    syncTimeImmediate,
  ])

  useEffect(() => {
    if (!isPlaying || viewMode !== "animate" || timeline.totalDurationMs <= 0) {
      lastFrameRef.current = null
      return
    }
    const isSingleEventTimeline = timeline.segments.length === 1
    let frameId = 0
    const step = (timestamp: number) => {
      if (lastFrameRef.current == null) {
        lastFrameRef.current = timestamp
        lastScrubberSyncAtRef.current = timestamp
      }
      const deltaMs = Math.min(80, timestamp - lastFrameRef.current)
      lastFrameRef.current = timestamp
      const rawNextMs = currentTimeRef.current + deltaMs * speed

      if (rawNextMs >= timeline.totalDurationMs) {
        if (isSingleEventTimeline) {
          const endMs = timeline.totalDurationMs
          currentTimeRef.current = endMs
          pitchPlateRef.current?.renderAnimatedAt(endMs)
          const endSegmentIndex =
            sampleTimelineAt(timeline, endMs)?.segmentIndex ?? 0
          if (activeSegmentIndexRef.current !== endSegmentIndex) {
            activeSegmentIndexRef.current = endSegmentIndex
            setActiveSegmentIndex(endSegmentIndex)
          }
          setScrubberTimeMs(endMs)
          setPlateSyncTimeMs(endMs)
          lastScrubberSyncAtRef.current = timestamp
          setIsPlaying(false)
          return
        }
        currentTimeRef.current = 0
        pitchPlateRef.current?.renderAnimatedAt(0)
        if (activeSegmentIndexRef.current !== 0) {
          activeSegmentIndexRef.current = 0
          setActiveSegmentIndex(0)
        }
        setScrubberTimeMs(0)
        lastScrubberSyncAtRef.current = timestamp
      } else {
        currentTimeRef.current = rawNextMs
        pitchPlateRef.current?.renderAnimatedAt(rawNextMs)
        const nextSegmentIndex =
          sampleTimelineAt(timeline, rawNextMs)?.segmentIndex ?? 0
        if (activeSegmentIndexRef.current !== nextSegmentIndex) {
          activeSegmentIndexRef.current = nextSegmentIndex
          setActiveSegmentIndex(nextSegmentIndex)
        }
        if (timestamp - lastScrubberSyncAtRef.current >= 100) {
          lastScrubberSyncAtRef.current = timestamp
          setScrubberTimeMs(rawNextMs)
        }
      }
      frameId = requestAnimationFrame(step)
    }
    frameId = requestAnimationFrame(step)
    return () => {
      cancelAnimationFrame(frameId)
      lastFrameRef.current = null
    }
  }, [isPlaying, viewMode, speed, timeline])

  const activeEventId =
    viewMode === "animate" ? (activeAnimateEvent?.id ?? null) : selectedEventId

  useEffect(() => {
    if (viewMode !== "animate" || !activeEventId) return
    const container = logScrollRef.current
    const row = rowRefs.current.get(activeEventId)
    if (container && row) {
      scrollRowIntoContainer(container, row)
    }
  }, [viewMode, activeEventId])

  const selectedEvent =
    viewMode === "animate" ? activeAnimateEvent : selectedForScope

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

  const handleFiltersChange = useCallback(
    (search: EventFilters) => {
      navigate({ search, replace: true })
    },
    [navigate],
  )

  const startEventReplay = useCallback(
    (event: EventPublic) => {
      setSelectedEventId(event.id)
      setHoveredEvent(null)
      setClipReplayMode("event")
      setViewMode("animate")
      syncTimeImmediate(0)
      setIsPlaying(false)
      setPendingAutoPlay(true)
      lastFrameRef.current = null
    },
    [syncTimeImmediate],
  )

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
          syncTimeImmediate(
            timelineRef.current.segments[segmentIndex].startTimeMs + 40,
          )
        }
      }
    },
    [
      filteredEvents,
      hasExplicitSequence,
      startEventReplay,
      viewMode,
      segmentIndexByEventId,
      syncTimeImmediate,
    ],
  )

  const handleTogglePlay = useCallback(() => {
    const currentTimeline = timelineRef.current
    if (currentTimeline.segments.length === 0) return
    setPendingAutoPlay(false)
    if (isPlaying) {
      syncTimeImmediate(currentTimeRef.current)
      setIsPlaying(false)
      return
    }
    if (
      currentTimeline.segments.length === 1 &&
      currentTimeRef.current >= currentTimeline.totalDurationMs
    ) {
      syncTimeImmediate(0)
    } else {
      syncTimeImmediate(currentTimeRef.current)
    }
    setIsPlaying(true)
  }, [isPlaying, syncTimeImmediate])

  const handlePrevEvent = useCallback(() => {
    const currentTimeline = timelineRef.current
    if (currentTimeline.segments.length === 0) return
    setPendingAutoPlay(false)
    setIsPlaying(false)
    const targetIndex = Math.max(0, activeSegmentIndexRef.current - 1)
    syncTimeImmediate(currentTimeline.segments[targetIndex].startTimeMs + 40)
  }, [syncTimeImmediate])

  const handleNextEvent = useCallback(() => {
    const currentTimeline = timelineRef.current
    if (currentTimeline.segments.length === 0) return
    setPendingAutoPlay(false)
    setIsPlaying(false)
    const targetIndex = Math.min(
      currentTimeline.segments.length - 1,
      activeSegmentIndexRef.current + 1,
    )
    syncTimeImmediate(currentTimeline.segments[targetIndex].startTimeMs + 40)
  }, [syncTimeImmediate])

  const handleSeek = useCallback(
    (timeMs: number) => {
      setPendingAutoPlay(false)
      setIsPlaying(false)
      syncTimeImmediate(timeMs)
    },
    [syncTimeImmediate],
  )

  const handleReturnToStatic = useCallback(() => {
    setPendingAutoPlay(false)
    setIsPlaying(false)
    setClipReplayMode("event")
    setHoveredEvent(null)
    syncTimeImmediate(currentTimeRef.current)
    setViewMode("static")
  }, [syncTimeImmediate])

  useEffect(() => {
    if (viewMode !== "animate" || exportOpen) return
    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return
      if (
        event.target instanceof HTMLInputElement ||
        event.target instanceof HTMLTextAreaElement ||
        event.target instanceof HTMLSelectElement
      ) {
        return
      }
      if (
        document.querySelector(
          '[role="dialog"], [role="menu"], [role="listbox"]',
        )
      ) {
        return
      }
      handleReturnToStatic()
    }
    window.addEventListener("keydown", handleKeyDown)
    return () => window.removeEventListener("keydown", handleKeyDown)
  }, [viewMode, exportOpen, handleReturnToStatic])

  const handleSetClipReplayMode = useCallback(
    (nextMode: ClipReplayScope) => {
      if (targetEvent) {
        setSelectedEventId(targetEvent.id)
      }
      setClipReplayMode(nextMode)
      syncTimeImmediate(0)
      setIsPlaying(false)
      setPendingAutoPlay(true)
      lastFrameRef.current = null
    },
    [targetEvent, syncTimeImmediate],
  )

  const hasPlottableEvents =
    viewMode === "animate"
      ? timeline.plottableCount > 0
      : filteredEvents.some((e) => e.location_x != null && e.location_y != null)

  const matchTitle =
    match.home_score != null && match.away_score != null
      ? `${match.home_team} ${match.home_score} – ${match.away_score} ${match.away_team}`
      : `${match.home_team} vs ${match.away_team}`

  const staticSequenceLabel = useMemo(() => {
    if (filters.sequence === "possession" && filters.possession != null) {
      return `Possession #${filters.possession}`
    }
    if (isDefaultShot) return "Shots"
    if (filters.types?.length) return filters.types.join(", ")
    if (filters.player) return filters.player
    if (filters.team) return filters.team
    return "All events"
  }, [filters, isDefaultShot])

  const handleCopyStaticImage = useCallback(async () => {
    if (isCopyingImage) return
    setIsCopyingImage(true)
    try {
      const isDocumentDark = document.documentElement.classList.contains("dark")
      const palette = resolveExportPalette("match", isDocumentDark)
      const exported = await exportStaticPng({
        width: 800,
        height: 580,
        framing: "plate",
        palette,
        title: matchTitle,
        sequenceLabel: staticSequenceLabel,
        homeTeam: orderedTeams[0] ?? match.home_team,
        awayTeam: orderedTeams[1] ?? match.away_team,
        mirroredTeam,
        showRails: true,
        showCaptionBar: true,
        events: filteredEvents,
        selectedEventId: selectedForScope?.id ?? null,
        jerseyByPlayerId,
        jerseyByPlayerName,
        displayNameByPlayerId,
        displayNameByPlayerName,
      })
      URL.revokeObjectURL(exported.url)
      const ok = await copyPngBlobToClipboard(exported.blob)
      if (ok) {
        showSuccessToast("Pitch image copied to clipboard")
      } else {
        showErrorToast("Failed to copy image to clipboard")
      }
    } catch (error) {
      showErrorToast(
        error instanceof Error ? error.message : "Failed to copy image.",
      )
    } finally {
      setIsCopyingImage(false)
    }
  }, [
    isCopyingImage,
    matchTitle,
    staticSequenceLabel,
    orderedTeams,
    match.home_team,
    match.away_team,
    mirroredTeam,
    filteredEvents,
    selectedForScope?.id,
    jerseyByPlayerId,
    jerseyByPlayerName,
    displayNameByPlayerId,
    displayNameByPlayerName,
    showSuccessToast,
    showErrorToast,
  ])

  const hasShotInView = useMemo(
    () => filteredEvents.some((event) => event.type_name === "Shot"),
    [filteredEvents],
  )

  const homeTeamLabel = orderedTeams[0] ?? match.home_team
  const awayTeamLabel = orderedTeams[1] ?? match.away_team
  const showCopyButton = viewMode === "static" && canCopyImageToClipboard()

  const pitchOverlay = (
    <>
      {showLoadingOverlay && (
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
    </>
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
          onFiltersChange={handleFiltersChange}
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
            <Tabs
              variant="segmented"
              value={viewMode}
              onValueChange={(value) => {
                const nextMode = value as ViewMode
                if (nextMode === "static") {
                  handleReturnToStatic()
                  return
                }
                setIsPlaying(false)
                setPendingAutoPlay(false)
                setHoveredEvent(null)
                if (viewMode !== "animate") {
                  syncTimeImmediate(0)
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
            {showCopyButton && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-8 gap-1.5 px-3 text-xs"
                disabled={!hasPlottableEvents || isCopyingImage}
                onClick={handleCopyStaticImage}
              >
                {isCopyingImage ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <Copy className="size-3.5" />
                )}
                Copy Image
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              className="h-8 gap-1.5 px-3 text-xs"
              disabled={
                !hasPlottableEvents ||
                (viewMode === "animate" && isLoadingFrames)
              }
              onClick={() => {
                setPendingAutoPlay(false)
                setIsPlaying(false)
                if (viewMode === "animate") {
                  syncTimeImmediate(currentTimeRef.current)
                }
                setExportOpen(true)
              }}
            >
              <Download className="size-3.5" />
              Export
            </Button>
          </div>
        </div>

        <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12">
          <div className="min-w-0 lg:col-span-7">
            <PitchPlate
              ref={pitchPlateRef}
              mode={viewMode}
              homeTeam={homeTeamLabel}
              awayTeam={awayTeamLabel}
              mirroredTeam={mirroredTeam}
              teamColors={colorByTeam}
              events={filteredEvents}
              selectedEventId={selectedEvent?.id ?? null}
              hoveredEvent={hoveredEvent}
              onHoverEvent={setHoveredEvent}
              onSelectEvent={handleSelectFromPitch}
              timeline={timeline}
              trailStyle={trailStyle}
              playerModel={playerTimelineModel}
              playerOptions={player360Options}
              initialTimeMs={plateSyncTimeMs}
              captionEvent={
                viewMode === "animate"
                  ? activeAnimateEvent
                  : (hoveredEvent ?? selectedEvent)
              }
              captionEmptyText={
                viewMode === "static"
                  ? "Click a marker or row to animate that event"
                  : undefined
              }
              jerseyByPlayerId={jerseyByPlayerId}
              jerseyByPlayerName={jerseyByPlayerName}
              displayNameByPlayerId={displayNameByPlayerId}
              displayNameByPlayerName={displayNameByPlayerName}
              has360Frames={has360Frames}
              hasShotFreezeFrames={hasShotFreezeFrames}
              overlay={pitchOverlay}
            />

            {viewMode === "animate" && (
              <PitchPlaybackBar
                timeline={timeline}
                colorByTeam={colorByTeam}
                currentTimeMs={scrubberTimeMs}
                currentEventIndex={clampedSegmentIndex}
                currentClock={
                  activeAnimateEvent
                    ? formatEventClock(activeAnimateEvent)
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
                replayScope={
                  !hasExplicitSequence && targetEvent
                    ? clipReplayMode
                    : undefined
                }
                onReplayScopeChange={
                  !hasExplicitSequence && targetEvent
                    ? handleSetClipReplayMode
                    : undefined
                }
                canSelectPossession={targetEvent?.possession != null}
                possessionLabel={
                  targetEvent?.possession != null
                    ? targetPossessionCount > 0
                      ? `Full possession #${targetEvent.possession} (${targetPossessionCount} events)`
                      : `Full possession #${targetEvent.possession}`
                    : "No possession data for this event"
                }
              />
            )}
          </div>

          <EventLogPanel
            visibleEvents={visibleEvents}
            totalCount={filteredEvents.length}
            isDefaultShot={isDefaultShot}
            selectedEventId={logSelectedEventId}
            colorByTeam={colorByTeam}
            onSelectEvent={handleSelectLogRow}
            scrollRef={logScrollRef}
            rowRefs={rowRefs}
          />
        </div>

        <ExportDialog
          open={exportOpen}
          onOpenChange={setExportOpen}
          mode={viewMode}
          events={filteredEvents}
          selectedEventId={selectedForScope?.id ?? null}
          mirroredTeam={mirroredTeam}
          timeline={timeline}
          currentTimeMs={plateSyncTimeMs}
          defaultSpeed={speed}
          defaultTrailStyle={trailStyle}
          matchTitle={matchTitle}
          homeTeam={homeTeamLabel}
          awayTeam={awayTeamLabel}
          sequenceLabel={
            viewMode === "animate" ? animationScope.label : staticSequenceLabel
          }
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
