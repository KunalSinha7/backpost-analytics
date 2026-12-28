import { describe, expect, test } from "bun:test"
import {
  buildExportFilename,
  resolveExportPalette,
} from "../../src/lib/pitchCanvasRenderer"

describe("pitchCanvasRenderer helpers", () => {
  test("resolves paper and dark Almanac palettes accurately", () => {
    const paper = resolveExportPalette("match", false)
    const dark = resolveExportPalette("match", true)

    expect(paper.bg).toBe("#F3EFE6")
    expect(paper.pitchBg).toBe("#1F4B38")
    expect(paper.home).toBe("#DC4C38")
    expect(paper.away).toBe("#EBB63B")
    expect(paper.awayCenter).toBe("#FAF8F4")

    expect(dark.bg).toBe("#161817")
    expect(dark.pitchBg).toBe("#193B2C")
    expect(dark.home).toBe("#E8624D")
    expect(dark.away).toBe("#F0C04E")
    expect(dark.awayCenter).toBe("#193B2C")

    expect(resolveExportPalette("paper", true).bg).toBe("#F3EFE6")
    expect(resolveExportPalette("dark", false).bg).toBe("#161817")
  })

  test("builds clean lowercase slug filenames for GIF exports", () => {
    expect(
      buildExportFilename("Bayer Leverkusen", "Augsburg", "Possession #24"),
    ).toBe("bayer-leverkusen-vs-augsburg-possession-24.gif")

    expect(
      buildExportFilename("Atlético Madrid", "FC Köln", "Index 410–421"),
    ).toBe("atletico-madrid-vs-fc-koln-index-410-421.gif")
  })
})
