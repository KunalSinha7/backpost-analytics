import { useSuspenseQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { Suspense } from "react"

import { SoccerService } from "@/client"
import { PageHeader } from "@/components/Common/PageHeader"
import { CompetitionTable } from "@/components/Competitions/CompetitionTable"
import PendingTable from "@/components/Pending/PendingTable"

export const Route = createFileRoute("/_layout/soccer/")({
  component: CompetitionsPage,
  head: () => ({ meta: [{ title: "Competitions - The Backpost" }] }),
})

function CompetitionsContent() {
  useSuspenseQuery({
    queryKey: ["competitions"],
    queryFn: () => SoccerService.readCompetitions({ skip: 0, limit: 500 }),
  })
  return <CompetitionTable />
}

function CompetitionsPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Competitions"
        subtitle="StatsBomb open data competitions"
      />
      <Suspense fallback={<PendingTable />}>
        <CompetitionsContent />
      </Suspense>
    </div>
  )
}
