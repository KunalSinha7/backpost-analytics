import { createFileRoute } from "@tanstack/react-router"
import { Suspense } from "react"

import PendingTable from "@/components/Pending/PendingTable"
import { PlayerMatchTable } from "@/components/Players/PlayerMatchTable"
import { PlayerSeasonStats } from "@/components/Players/PlayerSeasonStats"
import { usePlayer } from "@/hooks/usePlayer"

export const Route = createFileRoute("/_layout/player/$playerId/")({
  component: PlayerOverview,
})

function PlayerOverview() {
  const { playerId } = Route.useParams()
  const player = usePlayer(playerId)

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Season and career stats</h2>
        <Suspense fallback={<PendingTable />}>
          <PlayerSeasonStats playerId={playerId} />
        </Suspense>
      </div>
      <div className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Matches</h2>
        <Suspense fallback={<PendingTable />}>
          <PlayerMatchTable
            playerId={playerId}
            matchCount={player.match_count ?? 0}
          />
        </Suspense>
      </div>
    </div>
  )
}
