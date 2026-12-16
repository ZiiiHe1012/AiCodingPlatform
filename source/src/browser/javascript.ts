import testRuntimeURL from './vitest.worker?worker&url'
import webContainerURL from './webcontainerFrame?worker&url'
import vueRuntime from 'vue/dist/vue.runtime.global.prod.js?raw'
import { compileProject } from './jsCompiler'

type Files = Record<string, string>
type Result = { code: number; output: string; previewURL?: string }
const safePolicy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; worker-src blob:; form-action 'none'; base-uri 'none'"
const meta = '<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="' + safePolicy + '">'
const script = (js: string) => '<script>' + js.replace(/<\/script/gi, '<\\/script') + '</script>'
let testRuntime: Promise<string> | undefined

function runnerFrame(html: string, input: unknown, online: boolean, signal?: AbortSignal): Promise<Result> {
  signal?.throwIfAborted()
  return new Promise((resolve, reject) => {
    const frame = document.createElement('iframe')
    frame.hidden = true
    frame.title = '考试运行器'
    if (!online) frame.setAttribute('sandbox', 'allow-scripts')
    const channel = new MessageChannel()
    function finish(result?: Result) {
      clearTimeout(timer)
      signal?.removeEventListener('abort', abort)
      // Unload also terminates a broker that is still waiting on the external boot.
      if (online) frame.contentWindow?.dispatchEvent(new Event('pagehide'))
      channel.port1.close()
      frame.remove()
      if (result) resolve(result)
      else reject(new DOMException('操作已取消', 'AbortError'))
    }
    function abort() { finish() }
    let timer = window.setTimeout(() => finish({ code: 1, output: online ?
      '完整Node环境连接超时，请检查StackBlitz网络和浏览器的第三方存储设置。内置题仍可使用 npm test。' : '浏览器执行超时，已停止。' }), 15000)
    channel.port1.onmessage = ({data}) => {
      if (online && data?.ready) {
        clearTimeout(timer)
        timer = window.setTimeout(() => finish({ code: 1, output: '安装依赖或执行命令超时，已关闭完整Node环境。' }), 120000)
      } else if (online && typeof data?.previewURL === 'string') {
        const url = new URL(data.previewURL)
        if (url.protocol !== 'https:' || !url.hostname.endsWith('.webcontainer-api.io')) {
          finish({ code: 1, output: 'Vite服务返回了无效的预览地址。' })
          return
        }
        clearTimeout(timer)
        resolve({ code: 0, output: '', previewURL: url.href })
      } else if (typeof data?.code === 'number' && typeof data.output === 'string')
        finish({ code: data.code, output: data.output.slice(-32000) })
    }
    signal?.addEventListener('abort', abort, { once: true })
    frame.onload = () => {
      frame.onload = null
      frame.contentWindow?.postMessage(input, online ? window.location.origin : '*', [channel.port2])
    }
    frame.srcdoc = html
    document.body.append(frame)
  })
}

function completeNode(files: Files, args: string[], signal?: AbortSignal, preview = false): Promise<Result> {
  if (!window.crossOriginIsolated) return Promise.resolve({ code: 1, output: '完整Node环境需要HTTPS或localhost及跨源隔离。内置题可以直接使用 npm test。' })
  const url = new URL(webContainerURL, window.location.href).href
  return runnerFrame('<script src="' + url + '"></script>', { files, args, preview }, true, signal)
}

export async function startVitePreview(files: Files, signal: AbortSignal): Promise<string> {
  const result = await completeNode(files, ['npm', 'run', 'dev', '--', '--host', '0.0.0.0'], signal, true)
  if (!result.previewURL) throw new Error(result.output || 'Vite服务未启动。')
  return result.previewURL
}

export async function runJavaScript(files: Files, command = 'npm test', signal?: AbortSignal, allowOnline = true): Promise<Result> {
  const args = command.trim().split(/\s+/)
  signal?.throwIfAborted()
  if (args[0] === 'pwd' && args.length === 1) return { code: 0, output: '/project' }
  if (args[0] === 'ls' && args.length <= 2) {
    const prefix = (args[1] || '').replace(/^\.\/?|^\//, '').replace(/\/?$/, '/').replace(/^\/$/, '')
    const names = Object.keys(files).filter(p => p.startsWith(prefix)).map(p => p.slice(prefix.length).split('/')[0])
    return { code: names.length ? 0 : 1, output: names.length ? [...new Set(names)].sort().join('\n') : '找不到项目目录。' }
  }
  if (args[0] === 'cat' && args.length === 2) {
    const path = args[1].replace(/^\.\//, '')
    return Object.hasOwn(files, path) ? { code: 0, output: files[path] } : { code: 1, output: '找不到项目文件。' }
  }
  if (args[0] !== 'npm' || args[1] !== 'test' || !/^vitest(?:\s+run)?$/.test(JSON.parse(files['package.json'] || '{}').scripts?.test ?? '')) {
    if (!['npm','npx','node'].includes(args[0])) return { code: 2, output: '支持 npm test、ls、cat、pwd，以及完整Node环境的node、npm和npx命令。' }
    if (!allowOnline) return { code: 2, output: '封闭考试仅开放本地课程命令，请用 npm test 运行公开测试。' }
    if (args.join(' ') === 'npm run dev') return { code: 2, output: '请点击「启动Vite预览」，在页面中打开持续运行的开发服务。' }
    return completeNode(files, args, signal)
  }
  const filters = args.slice(2).filter(s => s !== '--' && s !== '--run')
  const paths = Object.keys(files).filter(p => /(?:\.|^)(?:spec|test)\.[cm]?[jt]sx?$/.test(p) && filters.every(f => p.includes(f)))
  if (!paths.length) return { code: 1, output: '没有匹配的公开测试文件。' }
  const imports = paths.map(p => JSON.stringify('/' + p) + ':()=>import(' + JSON.stringify('./' + p) + ')')
  const { js } = await compileProject(files, 'globalThis.__courseTests = {' + imports.join(',') + '}')
  testRuntime ??= fetch(testRuntimeURL).then(response => {
    if (!response.ok) throw new Error('浏览器测试组件加载失败。')
    return response.text()
  }).catch(error => { testRuntime = undefined; throw error })
  const workerCode = vueRuntime + '\n' + await testRuntime + '\n' + js
  const bootstrap = `addEventListener('message', e => {
    const port = e.ports[0];
    if(e.source !== parent || !port) return;
    const url = URL.createObjectURL(new Blob([e.data], {type:'text/javascript'}));
    const worker = new Worker(url);
    worker.onmessage = ({data}) => { port.postMessage(data); worker.terminate(); URL.revokeObjectURL(url) };
    worker.onerror = e => { port.postMessage({code:1,output:e.message||'测试程序异常退出。'}); worker.terminate() };
    worker.postMessage(null);
  }, {once:true})`
  return runnerFrame(meta + script(bootstrap), workerCode, false, signal)
}

const baseStyle = `@layer classroom {
  body{margin:0;padding:clamp(12px,4vw,40px);background:#f6f8fb;color:#243448;font:15px/1.6 system-ui,sans-serif}
  main{max-width:54rem;margin:auto;background:white;padding:clamp(16px,3vw,32px);border:1px solid #dde4ed;border-radius:12px}
  h1,h2{line-height:1.3;font-size:1.3rem}h1{margin-top:0;font-size:1.65rem}
  button,input,select,textarea{box-sizing:border-box;max-width:100%;padding:8px 14px;border:1px solid #cdd8e8;border-radius:7px;background:white;color:inherit;font:inherit}
  button{cursor:pointer;background:#eef4ff;border-color:#cbdcff;color:#244fb8;font-weight:500}
  button:enabled:hover{background:#deeaff}button:disabled{opacity:.6;cursor:default}
  :focus-visible{outline:2px solid #315fd1;outline-offset:2px}
}`

export async function buildJavaScriptPreview(files: Files, problemId: string, signal?: AbortSignal): Promise<string> {
  signal?.throwIfAborted()
  if (!files['index.html']) throw new Error('这个项目没有网页入口。')
  const page = document.createElement('template')
  page.innerHTML = files['index.html']
  const entries: string[] = []
  for (const tag of page.content.querySelectorAll('script')) {
    const src = tag.getAttribute('src')
    if (src && !/^(?:https?:|\/\/)/i.test(src)) entries.push('import ' + JSON.stringify('./' + src.replace(/^\.?\//, '')))
    else if (!src) entries.push(tag.textContent ?? '')
    else throw new Error('离线预览需要项目内的脚本文件。')
    tag.remove()
  }
  for (const tag of page.content.querySelectorAll('link[rel=stylesheet]')) {
    const href = tag.getAttribute('href') || ''
    if (href) entries.push('import ' + JSON.stringify('./' + href.replace(/^\.?\//, '')))
    tag.remove()
  }
  const { js, css } = await compileProject(files, entries.join('\n'))
  signal?.throwIfAborted()
  const customerFixture = problemId === 'E1006' ? `globalThis.fetch = async input => {
    const u=new URL(input,'https://preview.invalid');
    if(u.origin!=='https://preview.invalid' || u.pathname!=='/api/customers') throw new Error('未知的预览接口');
    const q=(u.searchParams.get('q')||'').trim().toLowerCase();
    return Response.json(['客户 A · 上海','客户 B · 北京','客户 C · 杭州'].filter(x=>x.toLowerCase().includes(q)));
  };` : ''
  return '<!doctype html><html lang="zh-CN"><head>' + meta + '<style>' + baseStyle + '\n' +
    css.replace(/<\/style/gi, '<\\/style') + '</style></head><body>' + page.innerHTML +
    script(vueRuntime + '\n' + customerFixture + '\n' + js) + '</body></html>'
}
