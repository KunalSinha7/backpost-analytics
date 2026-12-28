import { useSuspenseQuery } from "@tanstack/react-query"
import { useState } from "react"
import type { PlayerStatsTotals } from "@/client"
import { SoccerService } from "@/client"
import { SectionBlock } from "@/components/Common/SectionBlock"
import {
  EventTypesTable,
  type ExtraColumn,
  type Mode,
  StatSections,
  type StatsRow,
} from "@/components/Stats/StatTables"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

type Row = PlayerStatsTotals & StatsRow

// By section name (stat_group): renaming a section by hand drops its extra
// columns. The API sends Goalkeeping only for a player who has kept goal.
const extras: Record<string, ExtraColumn<Row>[]> = {
  Goalkeeping: [
    {
      header: "Minutes in goal",
      value: (r) => Math.round(r.minutes_in_goal),
      totalOnly: true,
    },
  ],
  Overview: [
    { header: "Apps", value: (r) => r.appearances, totalOnly: true },
    {
      header: "Minutes",
      value: (r) => Math.round(r.minutes_played),
      totalOnly: true,
    },
  ],
}

const RATES = ["per_90", "per_match"] as const

// One part of the page, which shows each under its own tab: the season
// tables, or the events by type of one season.
export function PlayerSeasonStats({
  playerId,
  part,
  mode,
  onModeChange,
  hideModeTabs,
}: {
  playerId: string
  part: "stats" | "events"
  mode?: Mode
  onModeChange?: (mode: Mode) => void
  hideModeTabs?: boolean
}) {
  const { data } = useSuspenseQuery({
    queryKey: ["player", playerId, "stats"],
    queryFn: () => SoccerService.readPlayerSeasonStats({ playerId }),
  })
  const [selected, setSelected] = useState("career")

  // The career row is written by the last rollup job, after the season rows.
  if (data.career == null)
    return (
      <p className="text-sm text-muted-foreground">
        Stats for this player haven't been built yet.
      </p>
    )

  const rows: Row[] = [
    ...data.seasons.map((s) => ({
      ...s,
      id: s.competition_season_id,
      label: `${s.competition_name} — ${s.season_name}`,
    })),
    { ...data.career, id: "career", label: "Career", summary: true },
  ]
  const shown = rows.find((r) => r.id === selected) ?? rows[rows.length - 1]

  if (part === "stats")
    return (
      <StatSections
        rows={rows}
        modes={["total", "per_90", "per_match"]}
        extras={extras}
        mode={mode}
        onModeChange={onModeChange}
        hideModeTabs={hideModeTabs}
      />
    )
  return (
    <SectionBlock
      headingLevel="h3"
      title="Events by type"
      right={
        <Select value={shown.id} onValueChange={setSelected}>
          <SelectTrigger
            className="w-72 h-8 text-sm"
            aria-label="Season for events by type"
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {rows.map((r) => (
              <SelectItem key={r.id} value={r.id}>
                {r.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      }
    >
      <EventTypesTable stats={shown.stats} countHeader="Total" rates={RATES} />
    </SectionBlock>
  )
}
