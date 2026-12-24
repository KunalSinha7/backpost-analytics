import type { SortingState } from "@tanstack/react-table"

// Search param parsers: a value of the wrong type is dropped (the filter is
// unset), never passed on to the API.

export const asString = (v: unknown) => (typeof v === "string" ? v : undefined)

// Periods, possessions and event indexes all start at 1.
export const asPositiveInt = (v: unknown) =>
  typeof v === "number" && Number.isInteger(v) && v >= 1 ? v : undefined

export type SortOrder = "asc" | "desc"

// A `sort` that isn't one of the columns the endpoint orders by is dropped.
export const asSort = <T extends string>(v: unknown, allowed: readonly T[]) =>
  allowed.find((a) => a === v)

export const asSortOrder = (v: unknown): SortOrder | undefined =>
  v === "asc" || v === "desc" ? v : undefined

// The table's sorting state (one column at most) and the endpoint's
// `sort` / `order` params, in both directions.
export const toSortingState = (
  sort: string | undefined,
  order: SortOrder | undefined,
): SortingState => (sort ? [{ id: sort, desc: order === "desc" }] : [])

export const toSortParams = <T extends string>(
  sorting: SortingState,
): { sort?: T; order?: SortOrder } => ({
  sort: sorting[0]?.id as T | undefined,
  order: sorting[0] ? (sorting[0].desc ? "desc" : "asc") : undefined,
})
