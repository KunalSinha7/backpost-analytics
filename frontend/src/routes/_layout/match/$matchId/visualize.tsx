import { createFileRoute } from "@tanstack/react-router"
import { Loader2 } from "lucide-react"
import { Suspense, useMemo, useState } from "react"

import type { EventPublic } from "@/client"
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

const TEAM_COLORS = ["#2563eb", "#dc2626", "#16a34a", "#d97706"]

function MatchVisualize() {
  const match = useMatch(Route.useParams().matchId)
  const filters = Route.useSearch()
  const navigate = Route.useNavigate()
  const [filteredEvents, setFilteredEvents] = useState<EventPublic[]>([])
  const [isLoadingEvents, setIsLoadingEvents] = useState(false)
  const [matchTeams, setMatchTeams] = useState<string[]>([])

  // Keyed off the match's full team roster (both teams, however filters are
  // set) rather than filteredEvents — otherwise isolating one team reshuffles
  // its color, and PitchEventLayer's mirroring (which follows this same
  // team order) would flip that team's attacking side too.
  const colorByTeam = useMemo(() => {
    return Object.fromEntries(
      matchTeams.map((t, i) => [t, TEAM_COLORS[i % TEAM_COLORS.length]]),
    )
  }, [matchTeams])

  if (!match.has_events) return <NoMatchEvents />

  // Some events (Starting XI, Half Start, substitutions, etc.) carry no
  // pitch coordinates, so a selection can be non-empty yet have nothing
  // plottable — most visibly the first "possession" of a match, which is
  // often just kickoff/lineup events. Surface that explicitly rather than
  // leaving an unexplained blank pitch.
  const hasPlottableEvents = filteredEvents.some(
    (e) => e.location_x != null && e.location_y != null,
  )

  return (
    <Suspense fallback={<PendingTable />}>
      <div className="flex flex-col gap-6">
        <EventFilterPanel
          matchId={match.id}
          filters={filters}
          onFiltersChange={(search) => navigate({ search, replace: true })}
          onFilteredEventsChange={setFilteredEvents}
          onLoadingChange={setIsLoadingEvents}
          onTeamsChange={setMatchTeams}
        />
        {matchTeams.length > 0 && (
          <div className="flex flex-wrap items-center gap-4">
            {matchTeams.map((team) => {
              const color = colorByTeam[team]
              return (
                <div key={team} className="flex items-center gap-2 text-sm">
                  <span
                    className="size-3 shrink-0 rounded-full"
                    style={{ backgroundColor: color }}
                  />
                  <span>{team}</span>
                </div>
              )
            })}
          </div>
        )}
        <div className="relative">
          <PitchSvg>
            <PitchEventLayer
              events={filteredEvents}
              colorByTeam={colorByTeam}
            />
          </PitchSvg>
          {isLoadingEvents && (
            <output
              aria-label="Loading events"
              className="absolute inset-0 flex items-center justify-center rounded-lg bg-background/40 backdrop-blur-[1px]"
            >
              <Loader2 className="h-8 w-8 animate-spin text-foreground" />
            </output>
          )}
          {!isLoadingEvents && !hasPlottableEvents && (
            <div className="absolute inset-0 flex items-center justify-center rounded-lg bg-background/40">
              <p className="max-w-xs text-center text-sm text-muted-foreground">
                {filteredEvents.length === 0
                  ? "No events match the current filters."
                  : "These events have no pitch location to plot (e.g. lineup or kickoff events)."}
              </p>
            </div>
          )}
        </div>
      </div>
    </Suspense>
  )
}
