import { applyPalette, GIFEncoder, quantize } from "gifenc"

interface EncodeRequestMessage {
  frames: ArrayBuffer[]
  width: number
  height: number
  delayMs: number
}

interface WorkerScope {
  onmessage: ((event: MessageEvent<EncodeRequestMessage>) => void) | null
  postMessage(message: unknown, transfer?: Transferable[]): void
}

const workerScope = globalThis as unknown as WorkerScope

workerScope.onmessage = (event) => {
  try {
    const { frames, width, height, delayMs } = event.data
    const total = frames.length
    const encoder = GIFEncoder()

    for (let i = 0; i < total; i += 1) {
      const rgba = new Uint8ClampedArray(frames[i])
      const palette = quantize(rgba, 256)
      const index = applyPalette(rgba, palette)
      encoder.writeFrame(index, width, height, {
        palette,
        delay: delayMs,
        repeat: 0,
      })
      workerScope.postMessage({ type: "progress", done: i + 1, total })
    }

    encoder.finish()
    const bytes = encoder.bytes()
    const outputBuffer = bytes.buffer.slice(
      bytes.byteOffset,
      bytes.byteOffset + bytes.byteLength,
    )
    workerScope.postMessage({ type: "done", buffer: outputBuffer }, [
      outputBuffer,
    ])
  } catch (error) {
    workerScope.postMessage({
      type: "error",
      message: error instanceof Error ? error.message : String(error),
    })
  }
}
