import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import type { ColumnDef } from "@tanstack/react-table"
import { useEffect, useMemo, useState } from "react"

import { SoccerService, type StatsBombCompetition } from "@/client"
import {
  DataTable,
  type DataTableFeatures,
} from "@/components/Common/DataTable"
import { FilterBar } from "@/components/Common/FilterBar"
import { Badge } from "@/components/ui/badge"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { LoadingButton } from "@/components/ui/loading-button"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import useCustomToast from "@/hooks/useCustomToast"
import { useTablePageSize } from "@/hooks/useTablePageSize"
import {
  compareLastIngestedAt,
  competitionSeasonKey,
  filterAndSortCatalog,
  formatCoverage,
  formatLastUpdatedDate,
  formatLastUpdatedFull,
  type IngestStatusFilter,
  isSeasonIngested,
} from "@/lib/ingestCatalog"
import { cn } from "@/lib/utils"
import { handleError } from "@/utils"

const ACTIVE_STATUSES = ["todo", "doing"]

const EVENTS_AFFECTED_QUERIES = [
  ["competitions"],
  ["matches"],
  ["events"],
  ["lineups"],
  ["players"],
]

interface RowActionCellProps {
  item: StatsBombCompetition
  jobId: number | undefined
  isQueueing: boolean
  onIngest: (item: StatsBombCompetition) => void
}

function RowActionCell({
  item,
  jobId,
  isQueueing,
  onIngest,
}: RowActionCellProps) {
  const queryClient = useQueryClient()
  const { data: job } = useQuery({
    queryKey: ["jobs", jobId],
    queryFn: () => SoccerService.readJob(jobId!),
    enabled: jobId !== undefined,
    refetchInterval: (query) =>
      query.state.status !== "error" &&
      ACTIVE_STATUSES.includes(query.state.data?.status ?? "todo")
        ? 2000
        : false,
  })

  useEffect(() => {
    if (job?.status === "succeeded") {
      for (const queryKey of EVENTS_AFFECTED_QUERIES) {
        queryClient.invalidateQueries({ queryKey })
      }
    }
  }, [job?.status, queryClient])

  const ingested = isSeasonIngested(item)
  const isJobActive =
    jobId !== undefined &&
    (job === undefined || ACTIVE_STATUSES.includes(job.status))
  const busy = isQueueing || isJobActive

  const label = isQueueing
    ? "Queueing…"
    : isJobActive
      ? "Ingesting…"
      : ingested
        ? "Re-ingest"
        : "Ingest"

  return (
    <div className="flex flex-col items-start gap-1">
      <div className="flex items-center gap-2">
        <LoadingButton
          size="sm"
          variant={ingested ? "outline" : "default"}
          loading={busy}
          disabled={busy}
          onClick={() => onIngest(item)}
        >
          {label}
        </LoadingButton>
        {job && (
          <Badge
            variant={
              job.status === "failed"
                ? "destructive"
                : job.status === "succeeded"
                  ? "default"
                  : "secondary"
            }
          >
            {job.status}
          </Badge>
        )}
      </div>
      {job?.last_error && job.status !== "succeeded" && (
        <Tooltip>
          <TooltipTrigger asChild>
            <span className="max-w-xs truncate text-xs font-mono text-destructive">
              {job.last_error}
            </span>
          </TooltipTrigger>
          <TooltipContent className="max-w-md whitespace-pre-wrap break-words font-mono text-xs">
            {job.last_error}
          </TooltipContent>
        </Tooltip>
      )}
    </div>
  )
}

interface IngestCatalogTableProps {
  items: StatsBombCompetition[]
  isLoading: boolean
}

export function IngestCatalogTable({
  items,
  isLoading,
}: IngestCatalogTableProps) {
  const { showErrorToast } = useCustomToast()
  const [searchQuery, setSearchQuery] = useState("")
  const [statusFilter, setStatusFilter] = useState<IngestStatusFilter>("all")
  const [only360, setOnly360] = useState(false)
  const [rowJobs, setRowJobs] = useState<Record<string, number>>({})
  const [pendingKey, setPendingKey] = useState<string | null>(null)
  const [pageSize, setPageSize] = useTablePageSize()

  const { mutate: triggerIngest } = useMutation({
    mutationFn: (item: StatsBombCompetition) =>
      SoccerService.ingestEvents({
        competitionStatsbombId: item.competition_id,
        seasonId: item.season_id,
      }),
    onMutate: (item) => {
      setPendingKey(competitionSeasonKey(item))
    },
    onSuccess: (job, item) => {
      const key = competitionSeasonKey(item)
      setRowJobs((prev) => ({ ...prev, [key]: job.id }))
    },
    onError: handleError.bind(showErrorToast),
    onSettled: () => {
      setPendingKey(null)
    },
  })

  const count360 = useMemo(
    () => items.filter((item) => item.has_360).length,
    [items],
  )

  const filtered = useMemo(
    () =>
      filterAndSortCatalog(items, {
        query: searchQuery,
        status: statusFilter,
        only360,
      }),
    [items, searchQuery, statusFilter, only360],
  )

  const columns: ColumnDef<DataTableFeatures, StatsBombCompetition>[] = useMemo(
    () => [
      {
        accessorKey: "competition_name",
        header: "Competition",
        cell: ({ row }) => (
          <span className="font-medium">{row.original.competition_name}</span>
        ),
      },
      {
        accessorKey: "country_name",
        header: "Country",
      },
      {
        accessorKey: "season_name",
        header: "Season",
        cell: ({ row }) => (
          <span className="tabular-nums">{row.original.season_name}</span>
        ),
      },
      {
        accessorKey: "has_360",
        header: "360°",
        sortDescFirst: true,
        cell: ({ row }) =>
          row.original.has_360 ? (
            <Tooltip>
              <TooltipTrigger asChild>
                <span className="inline-flex items-center gap-1 rounded-sm border border-primary/35 bg-primary/12 px-1.5 py-0.5 text-xs font-semibold leading-none text-primary">
                  360° Frames
                </span>
              </TooltipTrigger>
              <TooltipContent>
                Includes StatsBomb 360 player-position frames
              </TooltipContent>
            </Tooltip>
          ) : (
            <span className="text-muted-foreground">—</span>
          ),
      },
      {
        id: "coverage",
        accessorFn: (row) => row.ingested_match_count ?? 0,
        header: "Coverage",
        cell: ({ row }) => {
          const ingested = row.original.ingested_match_count ?? 0
          const total = row.original.match_count ?? 0
          const isComplete = ingested > 0 && (total === 0 || ingested >= total)
          const isPartial = ingested > 0 && ingested < total
          return (
            <span
              className={cn(
                "tabular-nums",
                isComplete
                  ? "font-medium text-primary"
                  : isPartial
                    ? "font-medium text-foreground"
                    : "text-muted-foreground",
              )}
            >
              {formatCoverage(ingested, total)}
            </span>
          )
        },
      },
      {
        accessorKey: "last_ingested_at",
        header: "Last updated",
        sortDescFirst: true,
        sortFn: (rowA, rowB) =>
          compareLastIngestedAt(
            rowA.original.last_ingested_at,
            rowB.original.last_ingested_at,
          ),
        cell: ({ row }) => {
          const iso = row.original.last_ingested_at
          const full = formatLastUpdatedFull(iso)
          if (!full) {
            return <span className="text-muted-foreground">Never</span>
          }
          return (
            <Tooltip>
              <TooltipTrigger asChild>
                <span className="tabular-nums">
                  {formatLastUpdatedDate(iso)}
                </span>
              </TooltipTrigger>
              <TooltipContent>{full}</TooltipContent>
            </Tooltip>
          )
        },
      },
      {
        id: "actions",
        enableSorting: false,
        header: "Action",
        cell: ({ row }) => {
          const key = competitionSeasonKey(row.original)
          return (
            <RowActionCell
              item={row.original}
              jobId={rowJobs[key]}
              isQueueing={pendingKey === key}
              onIngest={(item) => triggerIngest(item)}
            />
          )
        },
      },
    ],
    [pendingKey, rowJobs, triggerIngest],
  )

  if (isLoading) {
    return <p className="text-sm text-muted-foreground">Loading catalog…</p>
  }

  if (items.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No catalog seasons synced yet. Click Refresh catalog to fetch
        StatsBomb&apos;s list.
      </p>
    )
  }

  const countLabel =
    filtered.length !== items.length
      ? `${filtered.length} of ${items.length} seasons`
      : `${items.length} ${items.length === 1 ? "season" : "seasons"}`

  return (
    <div className="flex flex-col gap-5">
      <FilterBar count={countLabel}>
        <Input
          placeholder="Filter competitions, countries, or seasons…"
          aria-label="Filter competitions"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="w-64"
        />
        <Tabs
          variant="segmented"
          value={statusFilter}
          onValueChange={(value) =>
            setStatusFilter(value as IngestStatusFilter)
          }
        >
          <TabsList>
            <TabsTrigger value="all">All</TabsTrigger>
            <TabsTrigger value="not_ingested">Not ingested</TabsTrigger>
            <TabsTrigger value="ingested">Ingested</TabsTrigger>
          </TabsList>
        </Tabs>
        <div className="flex items-center gap-2">
          <Checkbox
            id="ingest-360-only"
            checked={only360}
            onCheckedChange={(checked) => setOnly360(checked === true)}
          />
          <label
            htmlFor="ingest-360-only"
            className="text-sm text-muted-foreground cursor-pointer select-none"
          >
            360° frames only
            {count360 > 0 && (
              <span className="ml-1 tabular-nums">({count360})</span>
            )}
          </label>
        </div>
      </FilterBar>

      {filtered.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No competitions match the current filters.
        </p>
      ) : (
        <DataTable
          columns={columns}
          data={filtered}
          pageSize={pageSize}
          onPageSizeChange={setPageSize}
        />
      )}
    </div>
  )
}
