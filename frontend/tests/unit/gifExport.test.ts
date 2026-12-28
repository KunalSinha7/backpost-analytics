import { describe, expect, test } from "bun:test"
import {
  encodeFramesToGifBytes,
  GIF_MAX_EVENT_COUNT,
  GIF_WARN_EVENT_COUNT,
  getExportGuardrailStatus,
} from "../../src/lib/gifExport"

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
})
