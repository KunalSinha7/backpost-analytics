import { queryOptions, useSuspenseQuery } from "@tanstack/react-query"
import { AxiosError } from "axios"

import { SoccerService } from "@/client"

export const teamQueryOptions = (teamId: string) =>
  queryOptions({
    queryKey: ["team", teamId],
    queryFn: () => SoccerService.readTeam(teamId),
  })

export const useTeam = (teamId: string) =>
  useSuspenseQuery(teamQueryOptions(teamId)).data

// Must match the 404 detail in backend/app/api/routes/team.py
// (read_team_match); reword both together.
const NOT_BUILT = "Stats for this match are not built yet"

// null while the match's stats job hasn't run: the page shows that instead
// of a 404.
export const teamMatchQueryOptions = (teamId: string, matchId: string) =>
  queryOptions({
    queryKey: ["team", teamId, "match", matchId],
    queryFn: async () => {
      try {
        return await SoccerService.readTeamMatch(teamId, matchId)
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

export const useTeamMatch = (teamId: string, matchId: string) =>
  useSuspenseQuery(teamMatchQueryOptions(teamId, matchId)).data
