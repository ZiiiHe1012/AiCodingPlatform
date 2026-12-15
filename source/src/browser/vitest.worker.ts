import * as runner from '@vitest/runner'
import { fn, spyOn } from '@vitest/spy'
import * as chai from 'chai'
import { GLOBAL_EXPECT, JestChaiExpect, JestAsymmetricMatchers, setState, type ExpectStatic } from '@vitest/expect'

chai.use(JestChaiExpect)
chai.use(JestAsymmetricMatchers)
Object.defineProperty(globalThis, GLOBAL_EXPECT, { value: chai.expect })
setState({ assertionCalls: 0 }, chai.expect as ExpectStatic)
Object.assign(globalThis, { __courseVitest: { ...runner, expect: chai.expect, assert: chai.assert, vi: { fn, spyOn } } })

declare const __courseTests: Record<string, () => Promise<unknown>>
self.onmessage = async () => {
  const lines: string[] = []
  let length = 0
  function log(line: string) {
    if (length >= 32000) return
    const text = line.slice(0, 32000 - length)
    length += text.length + 1
    lines.push(text)
  }
  for (const level of ['log', 'info', 'warn', 'error'] as const)
    console[level] = (...args) => log(args.map(String).join(' '))
  try {
    const files = await runner.startTests(Object.keys(__courseTests), {
      config: { root: '/', setupFiles: [], passWithNoTests: false, allowOnly: false, retry: 0,
        maxConcurrency: 1, testTimeout: 4500, hookTimeout: 4500,
        sequence: { seed: 0, hooks: 'stack', setupFiles: 'list' } },
      importFile: path => __courseTests[path](),
      onAfterRunTask(test) {
        log((test.result?.state === 'pass' ? '✓ ' : '× ') + test.name)
        for (const e of test.result?.errors ?? []) log('  ' + e.message)
      }
    })
    for (const file of files) {
      log(file.name + ' · ' + file.result?.state)
      for (const e of file.result?.errors ?? []) log('  ' + e.message)
    }
    postMessage({ code: files.length && files.every(f => f.result?.state === 'pass') ? 0 : 1, output: lines.join('\n') })
  } catch (e) {
    log(String(e))
    postMessage({ code: 1, output: lines.join('\n') })
  }
}
