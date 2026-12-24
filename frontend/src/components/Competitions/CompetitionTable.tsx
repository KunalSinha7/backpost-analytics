import { useSuspenseQuery } from "@tanstack/react-query"
import { useNavigate } from "@tanstack/react-router"
import type { ColumnDef, SortingState } from "@tanstack/react-table"
import { useState } from "react"
import type { CompetitionPublic } from "@/client"
import { SoccerService } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import { EventDataBadge } from "@/components/Common/EventDataBadge"
import { EventsOnlyFilter } from "@/components/Common/EventsOnlyFilter"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useTablePageSize } from "@/hooks/useTablePageSize"
import { toSortParams } from "@/lib/search"

const SORTABLE_COLUMNS = [
  "competition_name",
  "country_name",
  "season_name",
  "competition_gender",
  "competition_youth",
  "competition_international",
] as const

export function CompetitionTable() {
  const [sorting, setSorting] = useState<SortingState>([])
  // The whole catalog is loaded and filtered below, so the server orders it
  // once and the filters keep that order.
  const { data } = useSuspenseQuery({
    queryKey: ["competitions", sorting],
    queryFn: () =>
      SoccerService.readCompetitions({
        skip: 0,
        limit: 500,
        ...toSortParams<(typeof SORTABLE_COLUMNS)[number]>(sorting),
      }),
  })

  const navigate = useNavigate()
  const [countryFilter, setCountryFilter] = useState("all")
  const [genderFilter, setGenderFilter] = useState("all")
  const [eventsOnly, setEventsOnly] = useState(false)
  const [page, setPage] = useState(0)
  const [pageSize, setPageSize] = useTablePageSize()

  if (data.count === 0) return null

  // Only surface country/gender options for competitions that have ingested matches
  const withMatches = data.data.filter((c) => (c.match_count ?? 0) > 0)
  const countries = [...new Set(withMatches.map((c) => c.country_name))].sort()
  const genders = [
    ...new Set(withMatches.map((c) => c.competition_gender)),
  ].sort()

  // Filtered in the client rather than refetching with `hasEvents`: the whole
  // catalog is already loaded above, so the toggle is instant and the country
  // and gender options stay stable instead of collapsing to the filtered set.
  const filtered = data.data.filter(
    (c) =>
      (countryFilter === "all" || c.country_name === countryFilter) &&
      (genderFilter === "all" || c.competition_gender === genderFilter) &&
      (!eventsOnly || c.has_events),
  )
  const pageData = filtered.slice(page * pageSize, (page + 1) * pageSize)

  const columns: ColumnDef<DataTableFeatures, CompetitionPublic>[] = [
    {
      accessorKey: "competition_name",
      header: "Competition",
      cell: ({ row }) => {
        const hasMatches = (row.original.match_count ?? 0) > 0
        const badge = (
          <EventDataBadge
            hasEvents={row.original.has_events ?? false}
            coverage={{
              withEvents: row.original.event_match_count ?? 0,
              total: row.original.match_count ?? 0,
            }}
          />
        )
        if (!hasMatches) {
          return (
            <span className="flex items-center gap-2">
              <span className="font-medium">
                {row.original.competition_name}
              </span>
              {badge}
            </span>
          )
        }
        return (
          <span className="flex items-center gap-2">
            <button
              type="button"
              onClick={() =>
                navigate({
                  to: "/soccer/matches",
                  search: { competitionSeasonId: row.original.id },
                })
              }
              className="font-medium text-left hover:underline hover:text-primary cursor-pointer"
            >
              {row.original.competition_name}
            </button>
            {badge}
          </span>
        )
      },
    },
    { accessorKey: "country_name", header: "Country" },
    { accessorKey: "season_name", header: "Season" },
    {
      accessorKey: "competition_gender",
      header: "Gender",
      cell: ({ row }) => (
        <span className="capitalize">{row.original.competition_gender}</span>
      ),
    },
    {
      accessorKey: "competition_youth",
      header: "Youth",
      cell: ({ row }) => (row.original.competition_youth ? "Yes" : "—"),
    },
    {
      accessorKey: "competition_international",
      header: "International",
      cell: ({ row }) => (row.original.competition_international ? "Yes" : "—"),
    },
  ]

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-3 items-center">
        <Select
          value={countryFilter}
          onValueChange={(v) => {
            setCountryFilter(v)
            setPage(0)
          }}
        >
          <SelectTrigger className="w-44">
            <SelectValue placeholder="Country" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All countries</SelectItem>
            {countries.map((c) => (
              <SelectItem key={c} value={c}>
                {c}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          value={genderFilter}
          onValueChange={(v) => {
            setGenderFilter(v)
            setPage(0)
          }}
        >
          <SelectTrigger className="w-36">
            <SelectValue placeholder="Gender" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All genders</SelectItem>
            {genders.map((g) => (
              <SelectItem key={g} value={g} className="capitalize">
                {g}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <EventsOnlyFilter
          id="competitions-events-only"
          checked={eventsOnly}
          onCheckedChange={(v) => {
            setEventsOnly(v)
            setPage(0)
          }}
        />
      </div>
      {filtered.length === 0 && data.count > 0 ? (
        <p className="text-sm text-muted-foreground">
          No competitions match the selected filters.
        </p>
      ) : (
        <DataTable
          columns={columns}
          data={pageData}
          serverPagination={{
            totalCount: filtered.length,
            page,
            pageSize,
            onPageChange: setPage,
            sorting: {
              columns: SORTABLE_COLUMNS,
              state: sorting,
              onChange: (s) => {
                setSorting(s)
                setPage(0)
              },
            },
            onPageSizeChange: (s) => {
              setPageSize(s)
              setPage(0)
            },
          }}
        />
      )}
    </div>
  )
}
