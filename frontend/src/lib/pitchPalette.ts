export type ExportThemeMode = "match" | "paper" | "dark"

export interface ResolvedPitchPalette {
  bg: string
  ink: string
  mutedFg: string
  border: string
  primary: string
  pitchBg: string
  pitchBand: string
  pitchFrame: string
  pitchLine: string
  railText: string
  offCam: string
  frustum: string
  home: string
  away: string
  awayCenter: string
  awayInk: string
  alt1: string
  alt2: string
}

export const PAPER_PALETTE: ResolvedPitchPalette = {
  bg: "#F3EFE6",
  ink: "#141C1F",
  mutedFg: "#5D605D",
  border: "#DCD6C9",
  primary: "#1B5E42",
  pitchBg: "#1F4B38",
  pitchBand: "#1C4432",
  pitchFrame: "#163628",
  pitchLine: "rgba(247, 244, 236, 0.56)",
  railText: "rgba(247, 244, 236, 0.88)",
  offCam: "rgba(13, 28, 21, 0.54)",
  frustum: "rgba(247, 244, 236, 0.42)",
  home: "#DC4C38",
  away: "#EBB63B",
  awayCenter: "#FAF8F4",
  awayInk: "#141C1F",
  alt1: "#5CC8FF",
  alt2: "#D4A5FF",
}

export const DARK_PALETTE: ResolvedPitchPalette = {
  bg: "#161817",
  ink: "#EDEAE2",
  mutedFg: "#949188",
  border: "#2B2E2B",
  primary: "#57B38B",
  pitchBg: "#193B2C",
  pitchBand: "#163527",
  pitchFrame: "#2A332E",
  pitchLine: "rgba(237, 234, 226, 0.48)",
  railText: "rgba(237, 234, 226, 0.86)",
  offCam: "rgba(7, 13, 10, 0.62)",
  frustum: "rgba(237, 234, 226, 0.36)",
  home: "#E8624D",
  away: "#F0C04E",
  awayCenter: "#193B2C",
  awayInk: "#EDEAE2",
  alt1: "#5CC8FF",
  alt2: "#D4A5FF",
}

function isElementDark(element?: Element | null): boolean {
  if (element) {
    if (
      typeof element.closest === "function" &&
      element.closest(".dark") !== null
    ) {
      return true
    }
    if (
      element.classList &&
      typeof element.classList.contains === "function" &&
      element.classList.contains("dark")
    ) {
      return true
    }
  }
  if (
    typeof document !== "undefined" &&
    document.documentElement?.classList?.contains("dark")
  ) {
    return true
  }
  return false
}

function readPaletteWithFallback(
  element: Element | null | undefined,
  fallback: ResolvedPitchPalette,
): ResolvedPitchPalette {
  if (typeof getComputedStyle !== "function") {
    return fallback
  }

  const target =
    element ??
    (typeof document !== "undefined" ? document.documentElement : null)
  if (!target) {
    return fallback
  }

  const styles = getComputedStyle(target)
  const readVar = (name: string, fallbackValue: string): string => {
    const value = styles.getPropertyValue(name).trim()
    return value || fallbackValue
  }

  return {
    bg: readVar("--background", fallback.bg),
    ink: readVar("--foreground", fallback.ink),
    mutedFg: readVar("--muted-foreground", fallback.mutedFg),
    border: readVar("--border", fallback.border),
    primary: readVar("--primary", fallback.primary),
    pitchBg: readVar("--pitch-bg", fallback.pitchBg),
    pitchBand: readVar("--pitch-band", fallback.pitchBand),
    pitchFrame: readVar("--pitch-frame", fallback.pitchFrame),
    pitchLine: readVar("--pitch-line", fallback.pitchLine),
    railText: fallback.railText,
    offCam: readVar("--pitch-off-cam", fallback.offCam),
    frustum: readVar("--pitch-frustum", fallback.frustum),
    home: readVar("--team-home", fallback.home),
    away: readVar("--team-away", fallback.away),
    awayCenter: readVar("--pitch-away-center", fallback.awayCenter),
    awayInk: readVar("--pitch-away-ink", fallback.awayInk),
    alt1: readVar("--team-alt-1", fallback.alt1),
    alt2: readVar("--team-alt-2", fallback.alt2),
  }
}

export function resolveDocumentPitchPalette(
  element?: Element | null,
): ResolvedPitchPalette {
  const fallback = isElementDark(element) ? DARK_PALETTE : PAPER_PALETTE
  return readPaletteWithFallback(element, fallback)
}

export function resolveExportPalette(
  mode: ExportThemeMode,
  isDocumentDark: boolean,
  element?: Element | null,
): ResolvedPitchPalette {
  if (mode === "paper") return PAPER_PALETTE
  if (mode === "dark") return DARK_PALETTE
  const fallback = isDocumentDark ? DARK_PALETTE : PAPER_PALETTE
  return readPaletteWithFallback(element, fallback)
}

function slugifyPart(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
}

export function buildExportFilename(
  homeTeam: string,
  awayTeam: string,
  sequenceLabel: string,
  ext: "png" | "gif" | "mp4",
): string {
  const home = slugifyPart(homeTeam) || "home"
  const away = slugifyPart(awayTeam) || "away"
  const seq = slugifyPart(sequenceLabel) || "sequence"
  return `${home}-vs-${away}-${seq}.${ext}`
}
