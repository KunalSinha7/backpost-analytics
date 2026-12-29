import type { StatsBombCompetition } from "@/client"

export type IngestStatusFilter = "all" | "not_ingested" | "ingested"

const shortDateFormatter = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  year: "numeric",
})

const fullDateTimeFormatter = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
})

function parseTimestamp(iso: string | null | undefined): number | null {
  if (!iso) return null
  const value = Date.parse(iso)
  return Number.isNaN(value) ? null : value
}

export function competitionSeasonKey(
  item: Pick<StatsBombCompetition, "competition_id" | "season_id">,
): string {
  return `${item.competition_id}:${item.season_id}`
}

export function isSeasonIngested(
  item: Pick<StatsBombCompetition, "last_ingested_at">,
): boolean {
  return item.last_ingested_at != null
}

export function compareLastIngestedAt(
  a: string | null | undefined,
  b: string | null | undefined,
): number {
  const timeA = parseTimestamp(a)
  const timeB = parseTimestamp(b)
  if (timeA === null && timeB === null) return 0
  if (timeA === null) return -1
  if (timeB === null) return 1
  return timeA - timeB
}

export function filterAndSortCatalog(
  items: StatsBombCompetition[],
  options: { query: string; status: IngestStatusFilter; only360?: boolean },
): StatsBombCompetition[] {
  const needle = options.query.trim().toLowerCase()
  return items
    .filter((item) => {
      if (options.only360 && !item.has_360) return false
      const ingested = isSeasonIngested(item)
      if (options.status === "ingested" && !ingested) return false
      if (options.status === "not_ingested" && ingested) return false
      if (!needle) return true
      return (
        item.competition_name.toLowerCase().includes(needle) ||
        item.country_name.toLowerCase().includes(needle) ||
        item.season_name.toLowerCase().includes(needle)
      )
    })
    .sort((a, b) => {
      const byCompetition = a.competition_name.localeCompare(b.competition_name)
      if (byCompetition !== 0) return byCompetition
      return b.season_name.localeCompare(a.season_name)
    })
}

export function formatCoverage(
  ingestedMatchCount: number,
  matchCount: number,
): string {
  if (matchCount > 0) return `${ingestedMatchCount} / ${matchCount}`
  if (ingestedMatchCount > 0) return `${ingestedMatchCount}`
  return "—"
}

export function formatLastUpdatedDate(iso: string | null | undefined): string {
  const timestamp = parseTimestamp(iso)
  if (timestamp === null) return "Never"
  return shortDateFormatter.format(new Date(timestamp))
}

export function formatLastUpdatedFull(
  iso: string | null | undefined,
): string | null {
  const timestamp = parseTimestamp(iso)
  if (timestamp === null) return null
  return fullDateTimeFormatter.format(new Date(timestamp))
}
