import { createFileRoute } from "@tanstack/react-router"
import { Suspense } from "react"

import PendingTable from "@/components/Pending/PendingTable"
import { PlayerMatchTable } from "@/components/Players/PlayerMatchTable"
import { PlayerSeasonStats } from "@/components/Players/PlayerSeasonStats"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { usePlayer } from "@/hooks/usePlayer"

export const Route = createFileRoute("/_layout/player/$playerId/")({
  component: PlayerOverview,
})

// Tabs, so matches (and each match's page) are one click away rather than
// below every stat table.
function PlayerOverview() {
  const { playerId } = Route.useParams()
  const player = usePlayer(playerId)

  return (
    <Tabs defaultValue="stats" className="gap-4">
      <TabsList>
        <TabsTrigger value="stats">Stats</TabsTrigger>
        <TabsTrigger value="matches">Matches</TabsTrigger>
        <TabsTrigger value="events">Events by type</TabsTrigger>
      </TabsList>
      <TabsContent value="stats">
        <Suspense fallback={<PendingTable />}>
          <PlayerSeasonStats playerId={playerId} part="stats" />
        </Suspense>
      </TabsContent>
      <TabsContent value="matches">
        <Suspense fallback={<PendingTable />}>
          <PlayerMatchTable
            playerId={playerId}
            matchCount={player.match_count ?? 0}
          />
        </Suspense>
      </TabsContent>
      <TabsContent value="events">
        <Suspense fallback={<PendingTable />}>
          <PlayerSeasonStats playerId={playerId} part="events" />
        </Suspense>
      </TabsContent>
    </Tabs>
  )
}
