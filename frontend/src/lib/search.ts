// Search param parsers: a value of the wrong type is dropped (the filter is
// unset), never passed on to the API.

export const asString = (v: unknown) => (typeof v === "string" ? v : undefined)

// Periods, possessions and event indexes all start at 1.
export const asPositiveInt = (v: unknown) =>
  typeof v === "number" && Number.isInteger(v) && v >= 1 ? v : undefined
