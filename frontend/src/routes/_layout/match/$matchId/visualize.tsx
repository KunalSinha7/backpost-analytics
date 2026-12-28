import { createFileRoute } from "@tanstack/react-router"
import { Loader2 } from "lucide-react"
import {
  type KeyboardEvent,
  Suspense,
  useCallback,
  useMemo,
  useRef,
  useState,
} from "react"

import type { EventPublic } from "@/client"
import { SectionBlock } from "@/components/Common/SectionBlock"
import {
  EventFilterPanel,
  type EventFilters,
} from "@/components/Events/EventFilterPanel"
import { NoMatchEvents } from "@/components/Events/NoMatchEvents"
import PendingTable from "@/components/Pending/PendingTable"
import { PitchEventLayer } from "@/components/Pitch/PitchEventLayer"
import { PitchSvg } from "@/components/Pitch/PitchSvg"
import { useMatch } from "@/hooks/useMatch"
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
  const [filteredEvents, setFilteredEvents] = useState<EventPublic[]>([])
  const [isLoadingEvents, setIsLoadingEvents] = useState(false)
  const [matchTeams, setMatchTeams] = useState<string[]>([])
  const [availableTypes, setAvailableTypes] = useState<string[]>([])
  const [useDefaultShotFilter, setUseDefaultShotFilter] = useState(true)
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null)
  const rowRefs = useRef<Map<string, HTMLTableRowElement>>(new Map())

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

  const selectedEvent = useMemo(
    () => filteredEvents.find((e) => e.id === selectedEventId) ?? null,
    [filteredEvents, selectedEventId],
  )

  const visibleEvents = useMemo(
    () => filteredEvents.slice(0, EVENT_LOG_LIMIT),
    [filteredEvents],
  )

  const handleOverrideDefault = useCallback(() => {
    setUseDefaultShotFilter(false)
  }, [])

  const handleSelectFromPitch = useCallback((event: EventPublic) => {
    setSelectedEventId(event.id)
    rowRefs.current.get(event.id)?.scrollIntoView({ block: "nearest" })
  }, [])

  const handleRowKeyDown = (
    e: KeyboardEvent<HTMLTableRowElement>,
    eventId: string,
  ) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault()
      setSelectedEventId(eventId)
    }
  }

  const hasPlottableEvents = filteredEvents.some(
    (e) => e.location_x != null && e.location_y != null,
  )

  const selectedCoords = selectedEvent ? formatCoords(selectedEvent) : null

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
          onFilteredEventsChange={setFilteredEvents}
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
          </div>
          <div className="flex items-center gap-2 text-xs text-muted-foreground tabular-nums">
            <span>
              {filteredEvents.length}{" "}
              {filteredEvents.length === 1 ? "event" : "events"} shown
            </span>
            {isDefaultShot && <span>· default Shot view</span>}
          </div>
        </div>

        <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12">
          <div className="min-w-0 lg:col-span-7">
            <div className="relative overflow-hidden rounded-sm border border-input bg-pitch-frame">
              <PitchSvg>
                <PitchEventLayer
                  events={filteredEvents}
                  colorByTeam={colorByTeam}
                  selectedEventId={selectedEvent?.id ?? null}
                  onSelectEvent={handleSelectFromPitch}
                />
              </PitchSvg>
              {isLoadingEvents && (
                <output
                  aria-label="Loading events"
                  className="absolute inset-0 flex items-center justify-center bg-background/40 backdrop-blur-[1px]"
                >
                  <Loader2 className="size-8 animate-spin text-foreground" />
                </output>
              )}
              {!isLoadingEvents && !hasPlottableEvents && (
                <div className="absolute inset-0 flex items-center justify-center bg-background/40 px-4">
                  <p className="max-w-xs text-center text-sm text-foreground">
                    {filteredEvents.length === 0
                      ? "No events match the current filters."
                      : "These events have no pitch location to plot (e.g. lineup or kickoff events)."}
                  </p>
                </div>
              )}
            </div>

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
                "Select a marker or event row to inspect details."
              )}
            </p>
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
              <div className="max-h-[460px] min-w-0 overflow-x-auto overflow-y-auto [scrollbar-gutter:stable]">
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
                        const isSelected = event.id === selectedEvent?.id
                        const coords = formatCoords(event)
                        const flags = eventFlags(event)
                        const secondaryDetail = event.pass_recipient
                          ? `→ ${event.pass_recipient}`
                          : event.play_pattern_name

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
                            onClick={() => setSelectedEventId(event.id)}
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
                              <div className="text-xs text-foreground">
                                {event.type_name}
                              </div>
                              {secondaryDetail && (
                                <div className="truncate text-[11px] text-muted-foreground">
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
      </div>
    </Suspense>
  )
}
