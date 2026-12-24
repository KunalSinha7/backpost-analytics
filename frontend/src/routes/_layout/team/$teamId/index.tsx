import { createFileRoute } from "@tanstack/react-router"
import { Suspense } from "react"

import PendingTable from "@/components/Pending/PendingTable"
import { TeamMatchTable } from "@/components/Teams/TeamMatchTable"
import { TeamSeasonStats } from "@/components/Teams/TeamSeasonStats"

export const Route = createFileRoute("/_layout/team/$teamId/")({
  component: TeamOverview,
})

function TeamOverview() {
  const { teamId } = Route.useParams()

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Season and all-time stats</h2>
        <Suspense fallback={<PendingTable />}>
          <TeamSeasonStats teamId={teamId} />
        </Suspense>
      </div>
      <div className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Matches</h2>
        <Suspense fallback={<PendingTable />}>
          <TeamMatchTable teamId={teamId} />
        </Suspense>
      </div>
    </div>
  )
}
