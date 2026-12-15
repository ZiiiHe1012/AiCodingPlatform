import { WebContainer, type FileSystemTree } from '@webcontainer/api'

// This trusted broker has a fresh lifetime for each command. Student code executes in the WebContainer.
window.addEventListener('message', async event => {
  if (event.source !== parent || event.origin !== parent.location.origin || !event.ports[0]) return
  const port = event.ports[0]
  const { files, args, preview } = event.data as { files: Record<string, string>; args: string[]; preview: boolean }
  let vm: WebContainer | undefined
  let output = ''
  function close() {
    vm?.teardown()
    vm = undefined
  }
  window.addEventListener('pagehide', close, { once: true })
  try {
    if (!window.crossOriginIsolated) throw new Error('完整Node环境需要HTTPS或localhost及跨源隔离。')
    vm = await WebContainer.boot({ coep: 'credentialless' })
    port.postMessage({ ready: true })
    const tree: FileSystemTree = Object.create(null)
    for (const [path, contents] of Object.entries(files)) {
      const parts = path.split('/')
      if (parts.some(p => !p || p === '.' || p === '..')) throw new Error('项目路径无效。')
      let folder = tree
      for (const name of parts.slice(0, -1)) {
        const entry = folder[name] ??= { directory: Object.create(null) }
        if (!('directory' in entry)) throw new Error('项目路径冲突。')
        folder = entry.directory
      }
      folder[parts[parts.length - 1]] = { file: { contents } }
    }
    await vm.mount(tree)
    async function run(command: string, argv: string[]) {
      const proc = await vm!.spawn(command, argv)
      const stream = proc.output.pipeTo(new WritableStream({ write(chunk) { output = (output + chunk).slice(-32000) } }))
      const code = await proc.exit
      await stream
      return code
    }
    let code = 0
    if (files['package.json'] && !(args[0] === 'npm' && ['install', 'ci'].includes(args[1])))
      code = await run('npm', ['install', '--no-audit', '--no-fund'])
    if (!code) {
      if (preview) vm.on('server-ready', (_port, url) => port.postMessage({ previewURL: url }))
      code = await run(args[0], args.slice(1))
    }
    port.postMessage({ code, output: output.replace(/\u001b\[[0-?]*[ -/]*[@-~]/g, '') })
  } catch (error) {
    port.postMessage({ code: 1, output: '完整Node环境启动或执行失败。' + String(error) })
  } finally {
    close()
  }
}, { once: true })
