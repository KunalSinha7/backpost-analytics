import { applyPalette, GIFEncoder, type PaletteColor, quantize } from "gifenc"

export type ExportFormat = "mp4" | "gif" | "png"
export type ExportGuardrailStatus = "ok" | "warn" | "blocked"

export const GIF_WARN_FRAMES = 250
export const GIF_MAX_FRAMES = 500
export const MP4_WARN_FRAMES = 900
export const MP4_MAX_FRAMES = 1800

const MAX_PALETTE_SAMPLE_PIXELS = 128_000
const DEFAULT_GLOBAL_PALETTE_COLORS = 128
const TRANSPARENT_INDEX = 0
const TRANSPARENT_PLACEHOLDER: PaletteColor = [0, 0, 0]

export interface StreamingGifSession {
  pushFrame(rgba: Uint8ClampedArray, delayMs: number): void
  finish(): Uint8Array
  readonly emittedFrameCount: number
}

interface PendingFrame {
  data: Uint8Array
  delayMs: number
  isFirst: boolean
}

export function estimateExportFrameCount(
  totalDurationMs: number,
  speed: number,
  fps: number,
): number {
  if (totalDurationMs <= 0 || speed <= 0 || fps <= 0) return 0
  return Math.max(8, Math.round((totalDurationMs / 1000 / speed) * fps))
}

export function getExportGuardrailStatus(
  format: ExportFormat,
  estimatedFrames: number,
): ExportGuardrailStatus {
  if (format === "png") return "ok"
  const warnLimit = format === "gif" ? GIF_WARN_FRAMES : MP4_WARN_FRAMES
  const maxLimit = format === "gif" ? GIF_MAX_FRAMES : MP4_MAX_FRAMES
  if (estimatedFrames > maxLimit) return "blocked"
  if (estimatedFrames > warnLimit) return "warn"
  return "ok"
}

export function computeCentisecondDelays(
  frameCount: number,
  fps: number,
): number[] {
  if (frameCount <= 0 || fps <= 0) return []
  const totalCentiseconds = Math.max(
    frameCount,
    Math.round((frameCount * 100) / fps),
  )
  const delays = new Array<number>(frameCount)
  let previousCs = 0
  for (let i = 1; i <= frameCount; i += 1) {
    const currentCs = Math.round((i * totalCentiseconds) / frameCount)
    delays[i - 1] = Math.max(0, currentCs - previousCs) * 10
    previousCs = currentCs
  }
  return delays
}

export function buildGlobalPalette(
  sampleFrames: Uint8ClampedArray[],
  maxColors = DEFAULT_GLOBAL_PALETTE_COLORS,
): PaletteColor[] {
  let totalPixels = 0
  for (const frame of sampleFrames) {
    totalPixels += Math.floor(frame.length / 4)
  }
  if (totalPixels === 0) return [TRANSPARENT_PLACEHOLDER]

  const stride =
    totalPixels <= MAX_PALETTE_SAMPLE_PIXELS
      ? 1
      : Math.ceil(totalPixels / MAX_PALETTE_SAMPLE_PIXELS)
  const sampledPixelCount = Math.ceil(totalPixels / stride)
  const merged = new Uint8ClampedArray(sampledPixelCount * 4)

  let writeOffset = 0
  let nextPixelIndex = 0
  for (const frame of sampleFrames) {
    const framePixelCount = Math.floor(frame.length / 4)
    let p = nextPixelIndex
    while (p < framePixelCount) {
      const readOffset = p * 4
      merged[writeOffset] = frame[readOffset]
      merged[writeOffset + 1] = frame[readOffset + 1]
      merged[writeOffset + 2] = frame[readOffset + 2]
      merged[writeOffset + 3] = frame[readOffset + 3]
      writeOffset += 4
      p += stride
    }
    nextPixelIndex = p - framePixelCount
  }

  const opaqueColors = quantize(merged, Math.max(2, maxColors - 1))
  return [TRANSPARENT_PLACEHOLDER, ...opaqueColors]
}

export function createStreamingGifSession(
  width: number,
  height: number,
  globalPalette: PaletteColor[],
): StreamingGifSession {
  const encoder = GIFEncoder()
  const opaquePalette = globalPalette.slice(1)
  let prevFullIndices: Uint8Array | null = null
  let pending: PendingFrame | null = null
  let emittedFrameCount = 0

  function mapToShiftedIndices(rgba: Uint8ClampedArray): Uint8Array {
    const indices = applyPalette(rgba, opaquePalette)
    for (let i = 0; i < indices.length; i += 1) {
      indices[i] += 1
    }
    return indices
  }

  function flushPending(): void {
    if (!pending) return
    if (pending.isFirst) {
      encoder.writeFrame(pending.data, width, height, {
        palette: globalPalette,
        delay: pending.delayMs,
        repeat: 0,
        dispose: 1,
      })
    } else {
      encoder.writeFrame(pending.data, width, height, {
        delay: pending.delayMs,
        transparent: true,
        transparentIndex: TRANSPARENT_INDEX,
        dispose: 1,
      })
    }
    emittedFrameCount += 1
    pending = null
  }

  return {
    pushFrame(rgba: Uint8ClampedArray, delayMs: number): void {
      const indices = mapToShiftedIndices(rgba)
      if (!prevFullIndices || !pending) {
        prevFullIndices = indices
        pending = { data: indices, delayMs, isFirst: true }
        return
      }

      let delta: Uint8Array | null = null
      for (let i = 0; i < indices.length; i += 1) {
        if (indices[i] !== prevFullIndices[i]) {
          if (!delta) {
            delta = new Uint8Array(indices.length)
          }
          delta[i] = indices[i]
        }
      }

      if (!delta) {
        pending.delayMs += delayMs
        return
      }

      flushPending()
      prevFullIndices = indices
      pending = { data: delta, delayMs, isFirst: false }
    },
    finish(): Uint8Array {
      flushPending()
      encoder.finish()
      return encoder.bytes()
    },
    get emittedFrameCount(): number {
      return emittedFrameCount
    },
  }
}
