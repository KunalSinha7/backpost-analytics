declare module "gifenc" {
  export type PaletteColor = [number, number, number]

  export interface GifFrameWriteOptions {
    palette?: PaletteColor[]
    delay?: number
    repeat?: number
    transparent?: boolean
    transparentIndex?: number
    colorDepth?: number
    dispose?: number
    first?: boolean
  }

  export interface GifEncoderInstance {
    writeHeader(): void
    writeFrame(
      index: Uint8Array,
      width: number,
      height: number,
      options?: GifFrameWriteOptions,
    ): void
    finish(): void
    bytes(): Uint8Array
    bytesView(): Uint8Array
    reset(): void
  }

  export function GIFEncoder(options?: {
    initialCapacity?: number
    auto?: boolean
  }): GifEncoderInstance

  export function quantize(
    rgba: Uint8ClampedArray | Uint8Array,
    maxColors: number,
    options?: {
      format?: "rgb565" | "rgb444" | "rgba4444"
      oneBitAlpha?: boolean | number
      clearAlpha?: boolean
      clearAlphaThreshold?: number
      clearAlphaColor?: number
    },
  ): PaletteColor[]

  export function applyPalette(
    rgba: Uint8ClampedArray | Uint8Array,
    palette: PaletteColor[],
    format?: "rgb565" | "rgb444" | "rgba4444",
  ): Uint8Array
}
