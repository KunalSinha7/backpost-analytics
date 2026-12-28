import {
  keepPreviousData,
  useQuery,
  useSuspenseQuery,
} from "@tanstack/react-query"
import { ChevronDown, X } from "lucide-react"
import { useEffect, useMemo, useState } from "react"
import type { EventPublic } from "@/client"
import { SoccerService } from "@/client"
import { FilterBar } from "@/components/Common/FilterBar"
import { Badge } from "@/components/ui/badge"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Slider } from "@/components/ui/slider"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"

export type SequenceMode = "off" | "index" | "possession"

export interface EventFilters {
  types?: string[]
  team?: string
  player?: string
  sequence?: SequenceMode
  possession?: number
  from?: number
  to?: number
}

function FilterPill({
  label,
  onRemove,
}: {
  label: string
  onRemove: () => void
}) {
  return (
    <Badge variant="secondary" className="gap-1 py-1 pl-2.5 pr-1">
      {label}
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${label} filter`}
        className="rounded-full p-0.5 hover:bg-foreground/10"
      >
        <X className="size-3" />
      </button>
    </Badge>
  )
}

interface EventFilterPanelProps {
  matchId: string
  filters: EventFilters
  effectiveTypes?: string[]
  isUsingDefaultShot?: boolean
  onOverrideDefault?: () => void
  onTypesListChange?: (types: string[]) => void
  onFiltersChange: (filters: EventFilters) => void
  onFilteredEventsChange: (events: EventPublic[]) => void
  onLoadingChange?: (isLoading: boolean) => void
  onTeamsChange?: (teams: string[]) => void
}

export function EventFilterPanel({
  matchId,
  filters,
  effectiveTypes,
  isUsingDefaultShot = false,
  onOverrideDefault,
  onTypesListChange,
  onFiltersChange,
  onFilteredEventsChange,
  onLoadingChange,
  onTeamsChange,
}: EventFilterPanelProps) {
  const activeTypes = effectiveTypes ?? filters.types
  const selectedTypes = useMemo(() => new Set(activeTypes ?? []), [activeTypes])
  const teamFilter = filters.team ?? "all"
  const playerFilter = filters.player ?? "all"
  const sequenceMode = filters.sequence ?? "off"
  const possessionFilter =
    filters.possession != null ? String(filters.possession) : "all"
  const update = (next: EventFilters) =>
    onFiltersChange({ ...filters, ...next })

  const { data: allEvents } = useSuspenseQuery({
    queryKey: ["events", matchId, "all"],
    queryFn: () => SoccerService.readEvents({ matchId, skip: 0, limit: 10000 }),
  })

  const types = useMemo(
    () => [...new Set(allEvents.data.map((e) => e.type_name))].sort(),
    [allEvents.data],
  )
  const teams = useMemo(
    () => [...new Set(allEvents.data.map((e) => e.team))].sort(),
    [allEvents.data],
  )
  const players = useMemo(
    () =>
      [
        ...new Set(
          allEvents.data
            .map((e) => e.player)
            .filter((p): p is string => p != null),
        ),
      ].sort(),
    [allEvents.data],
  )
  const possessions = useMemo(() => {
    const map = new Map<number, string>()
    for (const e of allEvents.data) {
      if (e.possession != null && !map.has(e.possession)) {
        map.set(e.possession, e.possession_team_name ?? "Unknown")
      }
    }
    return [...map.entries()].sort((a, b) => a[0] - b[0])
  }, [allEvents.data])

  useEffect(() => {
    onTypesListChange?.(types)
  }, [types, onTypesListChange])

  useEffect(() => {
    onTeamsChange?.(teams)
  }, [teams, onTeamsChange])

  const [minIndex, maxIndex] = useMemo(() => {
    if (allEvents.data.length === 0) return [0, 0]
    const indices = allEvents.data.map((e) => e.index)
    return [Math.min(...indices), Math.max(...indices)]
  }, [allEvents.data])

  const clamp = (v: number) => Math.min(Math.max(v, minIndex), maxIndex)
  const urlStart = clamp(filters.from ?? minIndex)
  const urlEnd = clamp(filters.to ?? maxIndex)
  const urlRangeValid = urlStart <= urlEnd
  const rangeStart = urlRangeValid ? urlStart : minIndex
  const rangeEnd = urlRangeValid ? urlEnd : maxIndex
  const [dragRange, setDragRange] = useState<number[] | null>(null)
  const [shownStart, shownEnd] = dragRange ?? [rangeStart, rangeEnd]

  const { data: displayEvents, isFetching: isFetchingDisplayEvents } = useQuery(
    {
      queryKey: [
        "events",
        matchId,
        "display",
        sequenceMode,
        teamFilter,
        playerFilter,
        possessionFilter,
        rangeStart,
        rangeEnd,
      ],
      queryFn: () =>
        sequenceMode === "index"
          ? SoccerService.readEvents({
              matchId,
              skip: rangeStart - 1,
              limit: rangeEnd - rangeStart + 1,
            })
          : SoccerService.readEvents({
              matchId,
              skip: 0,
              limit: 10000,
              team: teamFilter === "all" ? undefined : teamFilter,
              player: playerFilter === "all" ? undefined : playerFilter,
              possession:
                sequenceMode === "possession" && possessionFilter !== "all"
                  ? Number(possessionFilter)
                  : undefined,
            }),
      enabled: sequenceMode !== "index" || rangeEnd >= rangeStart,
      placeholderData: keepPreviousData,
    },
  )

  const filteredEvents = useMemo(() => {
    const base = displayEvents?.data ?? []

    return base.filter((e) => {
      if (selectedTypes.size > 0 && !selectedTypes.has(e.type_name))
        return false
      if (sequenceMode === "index") {
        if (teamFilter !== "all" && e.team !== teamFilter) return false
        if (playerFilter !== "all" && e.player !== playerFilter) return false
      }
      return true
    })
  }, [displayEvents, selectedTypes, sequenceMode, teamFilter, playerFilter])

  useEffect(() => {
    onFilteredEventsChange(filteredEvents)
  }, [filteredEvents, onFilteredEventsChange])

  useEffect(() => {
    onLoadingChange?.(isFetchingDisplayEvents)
  }, [isFetchingDisplayEvents, onLoadingChange])

  const selectAllTypes = () => {
    onOverrideDefault?.()
    update({ types: undefined })
  }

  const toggleType = (type: string) => {
    onOverrideDefault?.()
    const next = selectedTypes.has(type)
      ? [...selectedTypes].filter((t) => t !== type)
      : [...selectedTypes, type]
    update({ types: next.length > 0 ? next : undefined })
  }

  const setTeamFilter = (v: string) =>
    update({ team: v === "all" ? undefined : v })
  const setPlayerFilter = (v: string) =>
    update({ player: v === "all" ? undefined : v })

  const hasActiveFilters =
    selectedTypes.size > 0 ||
    teamFilter !== "all" ||
    playerFilter !== "all" ||
    sequenceMode !== "off"

  const clearSequence = () =>
    update({
      sequence: undefined,
      possession: undefined,
      from: undefined,
      to: undefined,
    })

  const clearFilters = () => {
    onOverrideDefault?.()
    onFiltersChange({})
  }

  const typesTriggerLabel =
    selectedTypes.size === 0
      ? "All types"
      : selectedTypes.size === 1
        ? [...selectedTypes][0]
        : `${selectedTypes.size} types`

  const sequencePillLabel =
    sequenceMode === "index"
      ? `Index ${rangeStart}–${rangeEnd}`
      : sequenceMode === "possession"
        ? possessionFilter === "all"
          ? "Possession chain"
          : `Possession #${possessionFilter} — ${
              possessions.find(
                ([id]) => String(id) === possessionFilter,
              )?.[1] ?? "Unknown"
            }`
        : null

  return (
    <div className="flex flex-col gap-3">
      <FilterBar>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              aria-label="Filter by event type"
              className="flex h-8 w-44 items-center justify-between gap-2 rounded-sm border border-input bg-card px-3 text-sm text-foreground whitespace-nowrap shadow-none outline-none transition-[color,box-shadow] focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              <span className="truncate">{typesTriggerLabel}</span>
              <ChevronDown className="size-4 shrink-0 text-muted-foreground opacity-50" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent className="max-h-72 overflow-y-auto">
            <DropdownMenuCheckboxItem
              checked={selectedTypes.size === 0}
              onCheckedChange={selectAllTypes}
              onSelect={(e) => e.preventDefault()}
            >
              All types
            </DropdownMenuCheckboxItem>
            <DropdownMenuSeparator />
            {types.map((t) => (
              <DropdownMenuCheckboxItem
                key={t}
                checked={selectedTypes.has(t)}
                onCheckedChange={() => toggleType(t)}
                onSelect={(e) => e.preventDefault()}
              >
                {t}
              </DropdownMenuCheckboxItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>

        <Select value={teamFilter} onValueChange={setTeamFilter}>
          <SelectTrigger size="sm" className="w-40 text-sm">
            <SelectValue placeholder="Team" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Both teams</SelectItem>
            {teams.map((t) => (
              <SelectItem key={t} value={t}>
                {t}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select value={playerFilter} onValueChange={setPlayerFilter}>
          <SelectTrigger size="sm" className="w-44 text-sm">
            <SelectValue placeholder="Player" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All players</SelectItem>
            {players.map((p) => (
              <SelectItem key={p} value={p}>
                {p}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Tabs
          variant="segmented"
          value={sequenceMode}
          onValueChange={(v) => {
            onOverrideDefault?.()
            update({ sequence: v === "off" ? undefined : (v as SequenceMode) })
          }}
        >
          <TabsList>
            <TabsTrigger value="off">No sequence</TabsTrigger>
            <TabsTrigger value="index">Index range</TabsTrigger>
            <TabsTrigger value="possession">Possession chain</TabsTrigger>
          </TabsList>
        </Tabs>

        {(hasActiveFilters || isUsingDefaultShot) && (
          <button
            type="button"
            onClick={clearFilters}
            className="text-xs text-muted-foreground underline hover:text-foreground"
          >
            Clear filters
          </button>
        )}
      </FilterBar>

      {hasActiveFilters && (
        <div className="flex flex-wrap items-center gap-1.5">
          {[...selectedTypes].map((type) => (
            <FilterPill
              key={type}
              label={type}
              onRemove={() => toggleType(type)}
            />
          ))}
          {teamFilter !== "all" && (
            <FilterPill
              label={teamFilter}
              onRemove={() => setTeamFilter("all")}
            />
          )}
          {playerFilter !== "all" && (
            <FilterPill
              label={playerFilter}
              onRemove={() => setPlayerFilter("all")}
            />
          )}
          {sequencePillLabel && (
            <FilterPill label={sequencePillLabel} onRemove={clearSequence} />
          )}
        </div>
      )}

      {sequenceMode === "index" && (
        <div className="flex max-w-md items-center gap-3">
          <span className="w-8 font-mono text-xs text-muted-foreground tabular-nums">
            {shownStart}
          </span>
          <Slider
            min={minIndex}
            max={maxIndex}
            step={1}
            value={[shownStart, shownEnd]}
            onValueChange={setDragRange}
            onValueCommit={(v) => {
              setDragRange(null)
              update({ from: v[0], to: v[1] })
            }}
            className="flex-1"
          />
          <span className="w-8 font-mono text-xs text-muted-foreground tabular-nums">
            {shownEnd}
          </span>
        </div>
      )}

      {sequenceMode === "possession" && (
        <Select
          value={possessionFilter}
          onValueChange={(v) =>
            update({ possession: v === "all" ? undefined : Number(v) })
          }
        >
          <SelectTrigger size="sm" className="w-64 text-sm">
            <SelectValue placeholder="Possession" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All possessions</SelectItem>
            {possessions.map(([possession, teamName]) => (
              <SelectItem key={possession} value={String(possession)}>
                #{possession} — {teamName}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
    </div>
  )
}
