/** Number of synthetic placeholder pictures in public-demo/frames (see scripts/gen-demo-images.mjs). */
export const IMAGE_COUNT = 30

/** Where the placeholder subject sits in picture `n`, as parts of the picture: [left, top, width, height]. */
export function subjectBox(n: number): [number, number, number, number] {
  return [0.14 + ((n * 7) % 5) * 0.08, 0.22 + ((n * 3) % 4) * 0.07, 0.34, 0.4]
}
