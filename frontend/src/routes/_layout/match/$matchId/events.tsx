import { createFileRoute } from "@tanstack/react-router"
import { Suspense } from "react"

import {
  EVENT_SORT_COLUMNS,
  EventTable,
  type EventTableFilters,
} from "@/components/Events/EventTable"
import { NoMatchEvents } from "@/components/Events/NoMatchEvents"
import PendingTable from "@/components/Pending/PendingTable"
import { useMatch } from "@/hooks/useMatch"
import { asPositiveInt, asSort, asSortOrder, asString } from "@/lib/search"

export const Route = createFileRoute("/_layout/match/$matchId/events")({
  validateSearch: (search: Record<string, unknown>): EventTableFilters => ({
    type: asString(search.type),
    team: asString(search.team),
    period: asPositiveInt(search.period),
    sort: asSort(search.sort, EVENT_SORT_COLUMNS),
    order: asSortOrder(search.order),
  }),
  component: MatchEvents,
})

function MatchEvents() {
  const match = useMatch(Route.useParams().matchId)
  const filters = Route.useSearch()
  const navigate = Route.useNavigate()

  if (!match.has_events) return <NoMatchEvents />

  return (
    <Suspense fallback={<PendingTable />}>
      <EventTable
        matchId={match.id}
        filters={filters}
        onFiltersChange={(search) => navigate({ search, replace: true })}
      />
    </Suspense>
  )
}
