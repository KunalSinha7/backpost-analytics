import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect, useState } from "react"

import { SoccerService } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { SectionBlock } from "@/components/Common/SectionBlock"
import { IngestCatalogTable } from "@/components/Ingest/IngestCatalogTable"
import { Badge } from "@/components/ui/badge"
import { LoadingButton } from "@/components/ui/loading-button"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"

export const Route = createFileRoute("/_layout/soccer/ingest")({
  component: IngestPage,
  head: () => ({ meta: [{ title: "Ingest - The Backpost" }] }),
})

const ACTIVE_STATUSES = ["todo", "doing"]

const AFFECTED_QUERIES: Record<string, string[][]> = {
  ingest_competitions: [["competitions"], ["matches"]],
  sync_catalog: [["competitions", "available"]],
}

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
  const [allJobId, setAllJobId] = useState<number | null>(null)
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

  return (
    <div className="flex flex-col gap-8 w-full min-w-0">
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
        right={
          <LoadingButton
            size="sm"
            variant="outline"
            loading={refreshCatalog.isPending}
            onClick={() => refreshCatalog.mutate()}
          >
            {refreshCatalog.isPending ? "Queueing…" : "Refresh catalog"}
          </LoadingButton>
        }
      >
        <div className="flex flex-col gap-4">
          {refreshJobId && <JobStatus jobId={refreshJobId} />}
          <IngestCatalogTable items={available} isLoading={loadingAvailable} />
        </div>
      </SectionBlock>
    </div>
  )
}
