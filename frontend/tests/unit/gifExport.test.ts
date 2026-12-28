import { describe, expect, test } from "bun:test"
import type { EventPublic } from "../../src/client"
import {
  encodeFramesToGifBytes,
  estimateExportFrameCount,
  GIF_MAX_EVENT_COUNT,
  GIF_WARN_EVENT_COUNT,
  getExportGuardrailStatus,
  startGifExport,
} from "../../src/lib/gifExport"
import { buildBallTimeline } from "../../src/lib/pitchAnimation"
import { resolveExportPalette } from "../../src/lib/pitchCanvasRenderer"

function makeEvent(): EventPublic {
  return {
    id: "ev-1",
    statsbomb_id: "sb-1",
    match_id: "match-1",
    index: 1,
    period: 1,
    timestamp: "00:12:00.000",
    minute: 12,
    second: 0,
    type_name: "Pass",
    possession: 10,
    play_pattern_name: "Regular Play",
    location_x: 40,
    location_y: 30,
    end_location_x: 60,
    end_location_y: 35,
    duration: 1.0,
    under_pressure: null,
    off_camera: null,
    out: null,
    team: "Bayer Leverkusen",
    player: "Granit Xhaka",
    player_id: "p-xhaka",
    pass_recipient: "Florian Wirtz",
    possession_team_name: "Bayer Leverkusen",
  }
}

function createNoopCanvasContext(): CanvasRenderingContext2D {
  const noop = () => {}
  const target: Record<string, unknown> = {
    getImageData: () => ({
      data: new Uint8ClampedArray(4 * 4 * 4),
    }),
  }
  return new Proxy(target, {
    get(obj, prop) {
      if (prop in obj) return obj[prop as string]
      return noop
    },
    set(obj, prop, value) {
      obj[prop as string] = value
      return true
    },
  }) as unknown as CanvasRenderingContext2D
}

describe("gifExport", () => {
  test("classifies event count guardrails for 60 and 150 thresholds", () => {
    expect(GIF_WARN_EVENT_COUNT).toBe(60)
    expect(GIF_MAX_EVENT_COUNT).toBe(150)
    expect(getExportGuardrailStatus(0)).toBe("ok")
    expect(getExportGuardrailStatus(12)).toBe("ok")
    expect(getExportGuardrailStatus(60)).toBe("ok")
    expect(getExportGuardrailStatus(61)).toBe("warn")
    expect(getExportGuardrailStatus(150)).toBe("warn")
    expect(getExportGuardrailStatus(151)).toBe("blocked")
  })

  test("estimates frame counts proportionally to fps and inversely to speed", () => {
    expect(estimateExportFrameCount(0, 1, 15)).toBe(0)
    expect(estimateExportFrameCount(4000, 1, 15)).toBe(60)
    expect(estimateExportFrameCount(4000, 2, 15)).toBe(30)
    expect(estimateExportFrameCount(4000, 1, 20)).toBe(80)
  })

  test("encodes RGBA frames into valid GIF89a bytes", () => {
    const frameA = new Uint8ClampedArray(4 * 4 * 4).fill(255)
    const frameB = new Uint8ClampedArray(4 * 4 * 4)
    for (let i = 3; i < frameB.length; i += 4) {
      frameB[i] = 255
    }

    const bytes = encodeFramesToGifBytes([frameA, frameB], 4, 4, 100)
    const header = String.fromCharCode(...bytes.slice(0, 6))

    expect(header).toBe("GIF89a")
    expect(bytes[bytes.length - 1]).toBe(0x3b)
    expect(bytes.length).toBeGreaterThan(20)
  })

  test("cancelling an active export terminates the worker and rejects with AbortError", async () => {
    const originalDocument = globalThis.document
    const originalWorker = globalThis.Worker
    let terminated = false

    globalThis.document = {
      createElement: () => ({
        width: 0,
        height: 0,
        getContext: () => createNoopCanvasContext(),
      }),
    } as unknown as Document

    class MockWorker {
      onmessage: ((event: MessageEvent) => void) | null = null
      onerror: ((event: ErrorEvent) => void) | null = null
      postMessage() {}
      terminate() {
        terminated = true
      }
    }
    globalThis.Worker = MockWorker as unknown as typeof Worker

    try {
      const timeline = buildBallTimeline([makeEvent()], null)
      const handle = startGifExport(
        timeline,
        {
          speed: 1,
          width: 640,
          height: 460,
          fps: 15,
          trailStyle: "fading",
          theme: "paper",
          showHeader: false,
          showRails: true,
          showCaptionBar: true,
        },
        {
          showHeader: false,
          showRails: true,
          showCaptionBar: true,
          title: "Bayer Leverkusen 2 – 1 Augsburg",
          sequenceLabel: "Possession #10",
          homeTeam: "Bayer Leverkusen",
          awayTeam: "Augsburg",
          palette: resolveExportPalette("paper", false),
        },
        () => {},
      )

      handle.cancel()

      expect(terminated).toBe(true)
      let caught: unknown = null
      try {
        await handle.promise
      } catch (error) {
        caught = error
      }
      expect(caught).toBeInstanceOf(DOMException)
      expect((caught as DOMException).name).toBe("AbortError")
    } finally {
      globalThis.document = originalDocument
      globalThis.Worker = originalWorker
    }
  })
})
