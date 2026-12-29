import { describe, expect, test } from "bun:test"
import { applyPalette, GIFEncoder, quantize } from "gifenc"
import {
  buildGlobalPalette,
  computeCentisecondDelays,
  createStreamingGifSession,
  estimateExportFrameCount,
  GIF_MAX_FRAMES,
  GIF_WARN_FRAMES,
  getExportGuardrailStatus,
  MP4_MAX_FRAMES,
  MP4_WARN_FRAMES,
} from "../../src/lib/gifDeltaEncoder"

function fillSolidFrame(
  width: number,
  height: number,
  r: number,
  g: number,
  b: number,
): Uint8ClampedArray {
  const data = new Uint8ClampedArray(width * height * 4)
  for (let i = 0; i < data.length; i += 4) {
    data[i] = r
    data[i + 1] = g
    data[i + 2] = b
    data[i + 3] = 255
  }
  return data
}

function drawSquare(
  frame: Uint8ClampedArray,
  width: number,
  x: number,
  y: number,
  size: number,
  r: number,
  g: number,
  b: number,
): void {
  for (let row = y; row < y + size; row += 1) {
    for (let col = x; col < x + size; col += 1) {
      const offset = (row * width + col) * 4
      frame[offset] = r
      frame[offset + 1] = g
      frame[offset + 2] = b
      frame[offset + 3] = 255
    }
  }
}

function createTexturedBackground(
  width: number,
  height: number,
): Uint8ClampedArray {
  const data = new Uint8ClampedArray(width * height * 4)
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const offset = (y * width + x) * 4
      data[offset] = (x * 7 + y * 13) & 255
      data[offset + 1] = (x * 11 + y * 5) & 255
      data[offset + 2] = (x * 3 + y * 17) & 255
      data[offset + 3] = 255
    }
  }
  return data
}

function encodePerFrameFullGif(
  frames: Uint8ClampedArray[],
  width: number,
  height: number,
  delays: number[],
): Uint8Array {
  const encoder = GIFEncoder()
  for (let i = 0; i < frames.length; i += 1) {
    const rgba = frames[i]
    const palette = quantize(rgba, 256)
    const index = applyPalette(rgba, palette)
    encoder.writeFrame(index, width, height, {
      palette,
      delay: delays[i],
      repeat: 0,
    })
  }
  encoder.finish()
  return encoder.bytes()
}

describe("gifDeltaEncoder guardrails", () => {
  test("classifies frame guardrails for gif, mp4, and png formats", () => {
    expect(GIF_WARN_FRAMES).toBe(250)
    expect(GIF_MAX_FRAMES).toBe(500)
    expect(MP4_WARN_FRAMES).toBe(900)
    expect(MP4_MAX_FRAMES).toBe(1800)

    expect(getExportGuardrailStatus("gif", 0)).toBe("ok")
    expect(getExportGuardrailStatus("gif", 250)).toBe("ok")
    expect(getExportGuardrailStatus("gif", 251)).toBe("warn")
    expect(getExportGuardrailStatus("gif", 500)).toBe("warn")
    expect(getExportGuardrailStatus("gif", 501)).toBe("blocked")

    expect(getExportGuardrailStatus("mp4", 900)).toBe("ok")
    expect(getExportGuardrailStatus("mp4", 901)).toBe("warn")
    expect(getExportGuardrailStatus("mp4", 1800)).toBe("warn")
    expect(getExportGuardrailStatus("mp4", 1801)).toBe("blocked")

    expect(getExportGuardrailStatus("png", 5000)).toBe("ok")
  })

  test("estimates export frame counts from duration, speed, and fps", () => {
    expect(estimateExportFrameCount(0, 1, 15)).toBe(0)
    expect(estimateExportFrameCount(4000, 1, 15)).toBe(60)
    expect(estimateExportFrameCount(4000, 2, 15)).toBe(30)
    expect(estimateExportFrameCount(4000, 1, 30)).toBe(120)
  })

  test("computes centisecond-aligned frame delays summing to exact duration", () => {
    const delays = computeCentisecondDelays(15, 15)
    expect(delays).toHaveLength(15)
    for (const delay of delays) {
      expect(delay % 10).toBe(0)
      expect(delay).toBeGreaterThan(0)
    }
    const total = delays.reduce((sum, d) => sum + d, 0)
    expect(total).toBe(1000)
  })
})

describe("buildGlobalPalette", () => {
  test("returns at most 128 colors by default with [0, 0, 0] reserved at index 0", () => {
    const gradientFrame = createTexturedBackground(64, 64)
    const palette = buildGlobalPalette([gradientFrame])

    expect(palette.length).toBeGreaterThan(1)
    expect(palette.length).toBeLessThanOrEqual(128)
    expect(palette[0]).toEqual([0, 0, 0])
  })

  test("respects custom maxColors and stride-samples large inputs", () => {
    const largeFrameA = createTexturedBackground(320, 240)
    const largeFrameB = createTexturedBackground(320, 240)
    const palette = buildGlobalPalette([largeFrameA, largeFrameB], 64)

    expect(palette.length).toBeGreaterThan(1)
    expect(palette.length).toBeLessThanOrEqual(64)
    expect(palette[0]).toEqual([0, 0, 0])
  })
})

describe("createStreamingGifSession", () => {
  test("writes valid GIF89a bytes ending in 0x3B and coalesces identical frames", () => {
    const width = 16
    const height = 16
    const frame = fillSolidFrame(width, height, 40, 120, 80)
    const palette = buildGlobalPalette([frame])
    const session = createStreamingGifSession(width, height, palette)

    session.pushFrame(frame, 60)
    session.pushFrame(frame, 70)
    session.pushFrame(frame, 60)
    session.pushFrame(frame, 70)

    const bytes = session.finish()
    const header = String.fromCharCode(...bytes.slice(0, 6))

    expect(header).toBe("GIF89a")
    expect(bytes[bytes.length - 1]).toBe(0x3b)
    expect(session.emittedFrameCount).toBe(1)
  })

  test("produces smaller output than per-frame 256-color quantization on mostly static animation", () => {
    const width = 64
    const height = 64
    const background = createTexturedBackground(width, height)
    const frames: Uint8ClampedArray[] = []
    for (let i = 0; i < 6; i += 1) {
      const frame = new Uint8ClampedArray(background)
      drawSquare(frame, width, 4 + i * 6, 28, 6, 240, 40, 40)
      frames.push(frame)
    }
    const delays = computeCentisecondDelays(frames.length, 15)

    const baselineBytes = encodePerFrameFullGif(frames, width, height, delays)
    const globalPalette = buildGlobalPalette(frames)
    const session = createStreamingGifSession(width, height, globalPalette)
    for (let i = 0; i < frames.length; i += 1) {
      session.pushFrame(frames[i], delays[i])
    }
    const deltaBytes = session.finish()
    const header = String.fromCharCode(...deltaBytes.slice(0, 6))

    expect(header).toBe("GIF89a")
    expect(deltaBytes[deltaBytes.length - 1]).toBe(0x3b)
    expect(session.emittedFrameCount).toBe(6)
    expect(deltaBytes.length).toBeLessThan(baselineBytes.length)
  })
})
