// Adapted from DeepSeek Harness packages/fs/tool-fs/src/diff.ts (MIT). See DSH-LICENSE.txt.
import { structuredPatch } from 'diff'

type Line = { number: number; text: string; changed: boolean }

export function computeHunkDiffs(path: string, before: string, after: string) {
  const patch = structuredPatch('', '', before, after, undefined, undefined, { context: 3 })
  return patch.hunks.map(hunk => {
    const oldLines: Array<Line | null> = []
    const newLines: Array<Line | null> = []
    let oldNumber = hunk.oldStart, newNumber = hunk.newStart
    function align() {
      while (oldLines.length < newLines.length) oldLines.push(null)
      while (newLines.length < oldLines.length) newLines.push(null)
    }
    for (const line of hunk.lines) {
      if (line.startsWith('\\')) continue
      const text = line.slice(1)
      const changed = !line.startsWith(' ')
      if (!changed) align()
      if (!line.startsWith('+')) oldLines.push({ number: oldNumber++, text, changed })
      if (!line.startsWith('-')) newLines.push({ number: newNumber++, text, changed })
    }
    align()
    return { path, oldLines, newLines }
  })
}
