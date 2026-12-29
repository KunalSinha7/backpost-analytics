import { describe, expect, test } from "bun:test"
import type { StatsBombCompetition } from "../../src/client"
import {
  compareLastIngestedAt,
  competitionSeasonKey,
  filterAndSortCatalog,
  formatCoverage,
  formatLastUpdatedDate,
  formatLastUpdatedFull,
  isSeasonIngested,
} from "../../src/lib/ingestCatalog"

type CatalogItem = StatsBombCompetition & {
  last_ingested_at?: string | null
  ingested_match_count?: number
  match_count?: number
}

function makeItem(overrides: Partial<CatalogItem>): CatalogItem {
  return {
    competition_id: 43,
    competition_name: "FIFA World Cup",
    country_name: "International",
    season_id: 106,
    season_name: "2022",
    has_360: true,
    last_ingested_at: null,
    ingested_match_count: 0,
    match_count: 0,
    ...overrides,
  }
}

describe("ingestCatalog", () => {
  test("competitionSeasonKey formats id pair", () => {
    expect(competitionSeasonKey({ competition_id: 43, season_id: 106 })).toBe(
      "43:106",
    )
  })

  test("isSeasonIngested checks presence of last_ingested_at", () => {
    expect(isSeasonIngested({ last_ingested_at: null })).toBe(false)
    expect(isSeasonIngested({ last_ingested_at: undefined })).toBe(false)
    expect(isSeasonIngested({ last_ingested_at: "2026-12-27T14:45:00Z" })).toBe(
      true,
    )
  })

  test("filterAndSortCatalog orders by competition asc then season desc", () => {
    const items = [
      makeItem({
        competition_id: 43,
        competition_name: "FIFA World Cup",
        season_id: 3,
        season_name: "2018",
      }),
      makeItem({
        competition_id: 9,
        competition_name: "1. Bundesliga",
        country_name: "Germany",
        season_id: 281,
        season_name: "2023/2024",
      }),
      makeItem({
        competition_id: 43,
        competition_name: "FIFA World Cup",
        season_id: 106,
        season_name: "2022",
      }),
    ]

    const result = filterAndSortCatalog(items, { query: "", status: "all" })
    expect(result.map((c) => `${c.competition_name}:${c.season_name}`)).toEqual(
      ["1. Bundesliga:2023/2024", "FIFA World Cup:2022", "FIFA World Cup:2018"],
    )
  })

  test("filterAndSortCatalog filters by ingest status", () => {
    const items = [
      makeItem({
        competition_id: 1,
        competition_name: "Ingested League",
        season_id: 1,
        last_ingested_at: "2026-12-27T14:45:00Z",
      }),
      makeItem({
        competition_id: 2,
        competition_name: "Pending League",
        season_id: 2,
        last_ingested_at: null,
      }),
    ]

    expect(
      filterAndSortCatalog(items, { query: "", status: "ingested" }).map(
        (c) => c.competition_name,
      ),
    ).toEqual(["Ingested League"])
    expect(
      filterAndSortCatalog(items, { query: "", status: "not_ingested" }).map(
        (c) => c.competition_name,
      ),
    ).toEqual(["Pending League"])
    expect(
      filterAndSortCatalog(items, { query: "", status: "all" }),
    ).toHaveLength(2)
  })

  test("filterAndSortCatalog searches competition, country, and season case-insensitively", () => {
    const items = [
      makeItem({
        competition_id: 11,
        competition_name: "La Liga",
        country_name: "Spain",
        season_id: 1,
        season_name: "2020/2021",
        last_ingested_at: "2026-12-20T00:00:00Z",
      }),
      makeItem({
        competition_id: 9,
        competition_name: "1. Bundesliga",
        country_name: "Germany",
        season_id: 2,
        season_name: "2023/2024",
        last_ingested_at: null,
      }),
      makeItem({
        competition_id: 43,
        competition_name: "FIFA World Cup",
        country_name: "International",
        season_id: 106,
        season_name: "2022",
        last_ingested_at: null,
      }),
    ]

    expect(
      filterAndSortCatalog(items, { query: "  spain  ", status: "all" }).map(
        (c) => c.competition_name,
      ),
    ).toEqual(["La Liga"])
    expect(
      filterAndSortCatalog(items, { query: "2022", status: "all" }).map(
        (c) => c.competition_name,
      ),
    ).toEqual(["FIFA World Cup"])
    expect(
      filterAndSortCatalog(items, { query: "bundes", status: "all" }).map(
        (c) => c.competition_name,
      ),
    ).toEqual(["1. Bundesliga"])
    expect(
      filterAndSortCatalog(items, {
        query: "spain",
        status: "not_ingested",
      }),
    ).toEqual([])
  })

  test("filterAndSortCatalog filters by 360 frame availability", () => {
    const items = [
      makeItem({
        competition_id: 43,
        competition_name: "FIFA World Cup",
        season_id: 106,
        season_name: "2022",
        has_360: true,
        last_ingested_at: null,
      }),
      makeItem({
        competition_id: 43,
        competition_name: "FIFA World Cup",
        season_id: 3,
        season_name: "2018",
        has_360: false,
        last_ingested_at: null,
      }),
      makeItem({
        competition_id: 9,
        competition_name: "1. Bundesliga",
        country_name: "Germany",
        season_id: 281,
        season_name: "2023/2024",
        has_360: true,
        last_ingested_at: "2026-12-27T14:45:00Z",
      }),
    ]

    expect(
      filterAndSortCatalog(items, {
        query: "",
        status: "all",
        only360: true,
      }).map((c) => `${c.competition_name}:${c.season_name}`),
    ).toEqual(["1. Bundesliga:2023/2024", "FIFA World Cup:2022"])

    expect(
      filterAndSortCatalog(items, {
        query: "world cup",
        status: "not_ingested",
        only360: true,
      }).map((c) => c.season_name),
    ).toEqual(["2022"])

    expect(
      filterAndSortCatalog(items, {
        query: "",
        status: "ingested",
        only360: true,
      }).map((c) => c.competition_name),
    ).toEqual(["1. Bundesliga"])

    expect(
      filterAndSortCatalog(items, {
        query: "",
        status: "all",
        only360: false,
      }),
    ).toHaveLength(3)

    expect(
      filterAndSortCatalog(items, { query: "", status: "all" }),
    ).toHaveLength(3)
  })

  test("compareLastIngestedAt sorts nulls first ascending and deterministically", () => {
    expect(compareLastIngestedAt(null, "2026-12-27T00:00:00Z")).toBeLessThan(0)
    expect(
      compareLastIngestedAt(undefined, "2026-12-27T00:00:00Z"),
    ).toBeLessThan(0)
    expect(
      compareLastIngestedAt("not-a-date", "2026-12-27T00:00:00Z"),
    ).toBeLessThan(0)
    expect(compareLastIngestedAt("2026-12-27T00:00:00Z", null)).toBeGreaterThan(
      0,
    )
    expect(compareLastIngestedAt(null, null)).toBe(0)
    expect(
      compareLastIngestedAt("2026-12-20T00:00:00Z", "2026-12-27T00:00:00Z"),
    ).toBeLessThan(0)
    expect(
      compareLastIngestedAt("2026-12-27T00:00:00Z", "2026-12-20T00:00:00Z"),
    ).toBeGreaterThan(0)
  })

  test("formatCoverage formats counts cleanly", () => {
    expect(formatCoverage(34, 34)).toBe("34 / 34")
    expect(formatCoverage(12, 34)).toBe("12 / 34")
    expect(formatCoverage(0, 34)).toBe("0 / 34")
    expect(formatCoverage(0, 0)).toBe("—")
    expect(formatCoverage(5, 0)).toBe("5")
  })

  test("formatLastUpdatedDate and formatLastUpdatedFull handle valid and missing values", () => {
    expect(formatLastUpdatedDate(null)).toBe("Never")
    expect(formatLastUpdatedDate(undefined)).toBe("Never")
    expect(formatLastUpdatedDate("not-a-date")).toBe("Never")
    expect(formatLastUpdatedFull(null)).toBeNull()
    expect(formatLastUpdatedFull(undefined)).toBeNull()
    expect(formatLastUpdatedFull("not-a-date")).toBeNull()

    const iso = "2026-12-27T14:45:00Z"
    const shortDate = formatLastUpdatedDate(iso)
    expect(shortDate).toContain("Dec")
    expect(shortDate).toContain("2026")
    const fullDate = formatLastUpdatedFull(iso)
    expect(fullDate).not.toBeNull()
    expect(fullDate).toContain("2026")
  })
})
