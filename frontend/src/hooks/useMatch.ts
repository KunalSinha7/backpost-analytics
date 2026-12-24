import { queryOptions, useSuspenseQuery } from "@tanstack/react-query"

import { SoccerService } from "@/client"

export const matchQueryOptions = (matchId: string) =>
  queryOptions({
    queryKey: ["match", matchId],
    queryFn: () => SoccerService.readMatch(matchId),
  })

export const useMatch = (matchId: string) =>
  useSuspenseQuery(matchQueryOptions(matchId)).data
