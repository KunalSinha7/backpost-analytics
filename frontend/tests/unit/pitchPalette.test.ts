import { afterEach, describe, expect, test } from "bun:test"
import {
  buildExportFilename,
  DARK_PALETTE,
  PAPER_PALETTE,
  resolveDocumentPitchPalette,
  resolveExportPalette,
} from "../../src/lib/pitchPalette"

const originalGetComputedStyle = globalThis.getComputedStyle

afterEach(() => {
  globalThis.getComputedStyle = originalGetComputedStyle
})

describe("pitchPalette", () => {
  test("resolveExportPalette returns PAPER_PALETTE and DARK_PALETTE for explicit modes", () => {
    const paper = resolveExportPalette("paper", true)
    expect(paper).toEqual(PAPER_PALETTE)
    expect(paper.bg).toBe("#F3EFE6")
    expect(paper.pitchBg).toBe("#1F4B38")
    expect(paper.home).toBe("#DC4C38")
    expect(paper.away).toBe("#EBB63B")
    expect(paper.awayCenter).toBe("#FAF8F4")

    const dark = resolveExportPalette("dark", false)
    expect(dark).toEqual(DARK_PALETTE)
    expect(dark.bg).toBe("#161817")
    expect(dark.pitchBg).toBe("#193B2C")
    expect(dark.home).toBe("#E8624D")
    expect(dark.away).toBe("#F0C04E")
    expect(dark.awayCenter).toBe("#193B2C")
  })

  test("resolveExportPalette match mode falls back to PAPER_PALETTE or DARK_PALETTE when getComputedStyle is unavailable", () => {
    // @ts-expect-error testing missing global getComputedStyle
    globalThis.getComputedStyle = undefined

    expect(resolveExportPalette("match", false)).toEqual(PAPER_PALETTE)
    expect(resolveExportPalette("match", true)).toEqual(DARK_PALETTE)
  })

  test("resolveDocumentPitchPalette reads CSS custom properties from getComputedStyle when available", () => {
    const vars: Record<string, string> = {
      "--background": "#111111",
      "--foreground": "#eeeeee",
      "--muted-foreground": "#888888",
      "--border": "#333333",
      "--primary": "#22aa66",
      "--pitch-bg": "#1a3c2b",
      "--pitch-band": "#173526",
      "--pitch-frame": "#10241a",
      "--pitch-line": "rgba(255, 255, 255, 0.5)",
      "--pitch-off-cam": "rgba(0, 0, 0, 0.5)",
      "--pitch-frustum": "rgba(255, 255, 255, 0.3)",
      "--pitch-away-center": "#ffffff",
      "--pitch-away-ink": "#000000",
      "--team-home": "#ff4433",
      "--team-away": "#ffcc22",
      "--team-alt-1": "#3399ff",
      "--team-alt-2": "#cc66ff",
    }

    globalThis.getComputedStyle = (() => ({
      getPropertyValue: (name: string) => vars[name] ?? "",
    })) as unknown as typeof getComputedStyle

    const mockEl = {} as Element
    const resolved = resolveDocumentPitchPalette(mockEl)

    expect(resolved).toEqual({
      bg: "#111111",
      ink: "#eeeeee",
      mutedFg: "#888888",
      border: "#333333",
      primary: "#22aa66",
      pitchBg: "#1a3c2b",
      pitchBand: "#173526",
      pitchFrame: "#10241a",
      pitchLine: "rgba(255, 255, 255, 0.5)",
      railText: PAPER_PALETTE.railText,
      offCam: "rgba(0, 0, 0, 0.5)",
      frustum: "rgba(255, 255, 255, 0.3)",
      home: "#ff4433",
      away: "#ffcc22",
      awayCenter: "#ffffff",
      awayInk: "#000000",
      alt1: "#3399ff",
      alt2: "#cc66ff",
    })
  })

  test("resolveDocumentPitchPalette falls back to PAPER_PALETTE or DARK_PALETTE when getComputedStyle is undefined or returns empty strings", () => {
    const lightMockEl = {
      classList: { contains: () => false },
    } as unknown as Element
    const darkMockEl = {
      classList: { contains: (cls: string) => cls === "dark" },
    } as unknown as Element

    // @ts-expect-error testing missing global getComputedStyle
    globalThis.getComputedStyle = undefined
    expect(resolveDocumentPitchPalette(lightMockEl)).toEqual(PAPER_PALETTE)
    expect(resolveDocumentPitchPalette(darkMockEl)).toEqual(DARK_PALETTE)

    globalThis.getComputedStyle = (() => ({
      getPropertyValue: () => "   ",
    })) as unknown as typeof getComputedStyle
    expect(resolveDocumentPitchPalette(lightMockEl)).toEqual(PAPER_PALETTE)
    expect(resolveDocumentPitchPalette(darkMockEl)).toEqual(DARK_PALETTE)
  })

  test("buildExportFilename builds normalized slug filenames with requested extension", () => {
    expect(
      buildExportFilename(
        "Bayer Leverkusen",
        "Augsburg",
        "Possession #24",
        "mp4",
      ),
    ).toBe("bayer-leverkusen-vs-augsburg-possession-24.mp4")

    expect(
      buildExportFilename("Atlético Madrid", "FC Köln", "Index 410–421", "png"),
    ).toBe("atletico-madrid-vs-fc-koln-index-410-421.png")

    expect(
      buildExportFilename("Atlético Madrid", "FC Köln", "Clip", "gif"),
    ).toEndWith(".gif")
  })
})
