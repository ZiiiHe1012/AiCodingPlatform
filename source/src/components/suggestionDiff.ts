// Adapted from DeepSeek Harness packages/fs/tool-fs/src/diff.ts (MIT). See DSH-LICENSE.txt.
import { structuredPatch } from 'diff'

interface FileDiff {
  path: string
  oldStart: number
  newStart: number
  oldText: string | null
  newText: string
}

const DIFF_CONTEXT = 3

export function computeHunkDiffs(path: string, before: string, after: string): FileDiff[] {
  const patch = structuredPatch('', '', before, after, undefined, undefined, { context: DIFF_CONTEXT })
  const diffs: FileDiff[] = []
  for (const hunk of patch.hunks) {
    const oldLines: string[] = []
    const newLines: string[] = []
    for (const line of hunk.lines) {
      if (line.startsWith('\\')) continue
      const text = line.slice(1)
      if (line.startsWith('-')) {
        oldLines.push(text)
      } else if (line.startsWith('+')) {
        newLines.push(text)
      } else {
        oldLines.push(text)
        newLines.push(text)
      }
    }
    diffs.push({
      path, oldStart: hunk.oldStart, newStart: hunk.newStart,
      oldText: oldLines.length > 0 ? oldLines.join('\n') : null,
      newText: newLines.join('\n'),
    })
  }
  return diffs
}
