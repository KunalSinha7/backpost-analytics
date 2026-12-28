import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect, useState } from "react"

import { SoccerService } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { SectionBlock } from "@/components/Common/SectionBlock"
import { Badge } from "@/components/ui/badge"
import { LoadingButton } from "@/components/ui/loading-button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"

export const Route = createFileRoute("/_layout/soccer/ingest")({
  component: IngestPage,
  head: () => ({ meta: [{ title: "Ingest - The Backpost" }] }),
})

const ACTIVE_STATUSES = ["todo", "doing"]

// Query keys whose data each job kind changes. Ingesting events also changes
// competitions' event_match_count and the player stats built from events.
const AFFECTED_QUERIES: Record<string, string[][]> = {
  ingest_competitions: [["competitions"], ["matches"]],
  ingest_events: [
    ["competitions"],
    ["matches"],
    ["events"],
    ["lineups"],
    ["players"],
  ],
  sync_catalog: [["competitions", "available"]],
}

// Ingest runs in the worker; poll the job until it settles (#127).
function JobStatus({ jobId }: { jobId: number }) {
  const queryClient = useQueryClient()
  const { data: job } = useQuery({
    queryKey: ["jobs", jobId],
    queryFn: () => SoccerService.readJob(jobId),
    refetchInterval: (query) =>
      query.state.status !== "error" &&
      ACTIVE_STATUSES.includes(query.state.data?.status ?? "todo")
        ? 2000
        : false,
  })

  useEffect(() => {
    if (job?.status === "succeeded") {
      for (const queryKey of AFFECTED_QUERIES[job.task_name] ?? []) {
        queryClient.invalidateQueries({ queryKey })
      }
    }
  }, [job?.status, job?.task_name, queryClient])

  if (!job) return null
  return (
    <div className="flex flex-col gap-1.5 border-t border-b border-border py-2.5 text-sm">
      <div className="flex items-center gap-2">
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
        <span className="text-muted-foreground tabular-nums">
          Attempts: {job.attempts}
        </span>
      </div>
      {job.last_error && job.status !== "succeeded" && (
        <pre className="text-destructive text-xs font-mono whitespace-pre-wrap break-words max-h-48 overflow-auto">
          {job.last_error}
        </pre>
      )}
    </div>
  )
}

function IngestPage() {
  const { showErrorToast } = useCustomToast()
  const [selectedKey, setSelectedKey] = useState<string>("")
  const [allJobId, setAllJobId] = useState<number | null>(null)
  const [eventsJobId, setEventsJobId] = useState<number | null>(null)
  const [refreshJobId, setRefreshJobId] = useState<number | null>(null)

  const { data: available = [], isLoading: loadingAvailable } = useQuery({
    queryKey: ["competitions", "available"],
    queryFn: () => SoccerService.getAvailableCompetitions(),
  })

  const { data: competitionsData } = useQuery({
    queryKey: ["competitions"],
    queryFn: () => SoccerService.readCompetitions({ skip: 0, limit: 500 }),
  })

  const loadedSeasons = competitionsData?.data ?? []
  const eventReadySeasonCount = loadedSeasons.filter((c) => c.has_events).length
  const totalLoadedMatches = loadedSeasons.reduce(
    (sum, c) => sum + (c.match_count ?? 0),
    0,
  )
  const coverageSummary = competitionsData
    ? `${loadedSeasons.length} loaded seasons · ${eventReadySeasonCount} event-ready · ${totalLoadedMatches} matches`
    : undefined

  const selected = available.find(
    (c) => `${c.competition_id}:${c.season_id}` === selectedKey,
  )

  const ingestAll = useMutation({
    mutationFn: () => SoccerService.ingestSoccerData(),
    onSuccess: (job) => setAllJobId(job.id),
    onError: handleError.bind(showErrorToast),
  })

  const refreshCatalog = useMutation({
    mutationFn: () => SoccerService.refreshAvailableCompetitions(),
    onSuccess: (job) => setRefreshJobId(job.id),
    onError: handleError.bind(showErrorToast),
  })

  const ingestEvents = useMutation({
    mutationFn: () =>
      SoccerService.ingestEvents({
        competitionStatsbombId: selected!.competition_id,
        seasonId: selected!.season_id,
      }),
    onSuccess: (job) => setEventsJobId(job.id),
    onError: handleError.bind(showErrorToast),
  })

  const groupedByCompetition = available.reduce<
    Record<string, typeof available>
  >((acc, c) => {
    const key = c.competition_name
    acc[key] = acc[key] ?? []
    acc[key].push(c)
    return acc
  }, {})

  return (
    <div className="flex flex-col gap-8 max-w-3xl min-w-0">
      <PageHeader
        title="Ingest"
        subtitle={
          coverageSummary
            ? `Import StatsBomb open data · ${coverageSummary}`
            : "Import StatsBomb open data into the database"
        }
      />

      <SectionBlock
        title="Competitions & Matches"
        subtitle="Imports the full StatsBomb open data catalog of competitions and their matches. Safe to run repeatedly — skips already-ingested rows."
      >
        <div className="flex flex-col gap-4">
          <LoadingButton
            className="w-fit"
            loading={ingestAll.isPending}
            onClick={() => ingestAll.mutate()}
          >
            {ingestAll.isPending ? "Queueing…" : "Ingest All"}
          </LoadingButton>
          {allJobId && <JobStatus jobId={allJobId} />}
        </div>
      </SectionBlock>

      <SectionBlock
        title="Events, Lineups & 360 Frames"
        subtitle="Imports detailed match data for a single competition and season. Competitions & Matches must be ingested first. The list is StatsBomb's catalog, synced daily; Refresh catalog syncs it now."
      >
        <div className="flex flex-col gap-4">
          <Select
            value={selectedKey}
            onValueChange={setSelectedKey}
            disabled={loadingAvailable}
          >
            <SelectTrigger className="w-full max-w-md">
              <SelectValue
                placeholder={
                  loadingAvailable
                    ? "Loading…"
                    : "Select a competition / season"
                }
              />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(groupedByCompetition)
                .sort(([a], [b]) => a.localeCompare(b))
                .map(([competitionName, seasons]) =>
                  seasons
                    .sort((a, b) => b.season_name.localeCompare(a.season_name))
                    .map((c) => (
                      <SelectItem
                        key={`${c.competition_id}:${c.season_id}`}
                        value={`${c.competition_id}:${c.season_id}`}
                      >
                        <span className="flex items-center gap-2">
                          {competitionName} — {c.season_name}
                          {c.has_360 && (
                            <Badge variant="secondary" className="text-xs">
                              360°
                            </Badge>
                          )}
                        </span>
                      </SelectItem>
                    )),
                )}
            </SelectContent>
          </Select>

          <div className="flex flex-wrap items-center gap-2">
            <LoadingButton
              className="w-fit"
              loading={ingestEvents.isPending}
              disabled={!selected || ingestEvents.isPending}
              onClick={() => ingestEvents.mutate()}
            >
              {ingestEvents.isPending ? "Queueing…" : "Ingest"}
            </LoadingButton>
            <LoadingButton
              className="w-fit"
              variant="outline"
              loading={refreshCatalog.isPending}
              onClick={() => refreshCatalog.mutate()}
            >
              {refreshCatalog.isPending ? "Queueing…" : "Refresh catalog"}
            </LoadingButton>
          </div>
          {eventsJobId && <JobStatus jobId={eventsJobId} />}
          {refreshJobId && <JobStatus jobId={refreshJobId} />}
        </div>
      </SectionBlock>
    </div>
  )
}
