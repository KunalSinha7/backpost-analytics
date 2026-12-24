import { createFileRoute } from "@tanstack/react-router"
import { Suspense } from "react"

import PendingTable from "@/components/Pending/PendingTable"
import { TeamMatchTable } from "@/components/Teams/TeamMatchTable"
import { TeamSeasonStats } from "@/components/Teams/TeamSeasonStats"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

export const Route = createFileRoute("/_layout/team/$teamId/")({
  component: TeamOverview,
})

// Tabs, so matches (and each match's page) are one click away rather than
// below every stat table.
function TeamOverview() {
  const { teamId } = Route.useParams()

  return (
    <Tabs defaultValue="stats" className="gap-4">
      <TabsList>
        <TabsTrigger value="stats">Stats</TabsTrigger>
        <TabsTrigger value="matches">Matches</TabsTrigger>
        <TabsTrigger value="events">Events by type</TabsTrigger>
      </TabsList>
      <TabsContent value="stats">
        <Suspense fallback={<PendingTable />}>
          <TeamSeasonStats teamId={teamId} part="stats" />
        </Suspense>
      </TabsContent>
      <TabsContent value="matches">
        <Suspense fallback={<PendingTable />}>
          <TeamMatchTable teamId={teamId} />
        </Suspense>
      </TabsContent>
      <TabsContent value="events">
        <Suspense fallback={<PendingTable />}>
          <TeamSeasonStats teamId={teamId} part="events" />
        </Suspense>
      </TabsContent>
    </Tabs>
  )
}
