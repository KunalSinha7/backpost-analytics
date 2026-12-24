import { queryOptions, useSuspenseQuery } from "@tanstack/react-query"
import { AxiosError } from "axios"

import { SoccerService } from "@/client"

export const playerQueryOptions = (playerId: string) =>
  queryOptions({
    queryKey: ["player", playerId],
    queryFn: () => SoccerService.readPlayer(playerId),
  })

export const usePlayer = (playerId: string) =>
  useSuspenseQuery(playerQueryOptions(playerId)).data

// Must match the 404 detail in backend/app/api/routes/player.py
// (read_player_match); reword both together.
const NOT_BUILT = "Stats for this match are not built yet"

// null while the match's stats job hasn't run: the page shows that instead
// of a 404.
export const playerMatchQueryOptions = (playerId: string, matchId: string) =>
  queryOptions({
    queryKey: ["player", playerId, "match", matchId],
    queryFn: async () => {
      try {
        return await SoccerService.readPlayerMatch(playerId, matchId)
      } catch (error) {
        if (
          error instanceof AxiosError &&
          error.response?.status === 404 &&
          error.response.data?.detail === NOT_BUILT
        )
          return null
        throw error
      }
    },
  })

export const usePlayerMatch = (playerId: string, matchId: string) =>
  useSuspenseQuery(playerMatchQueryOptions(playerId, matchId)).data
