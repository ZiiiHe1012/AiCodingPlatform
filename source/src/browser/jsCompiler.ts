import * as esbuild from 'esbuild-wasm'
import wasmURL from 'esbuild-wasm/esbuild.wasm?url'
import { parse, compileScript, compileTemplate, compileStyle } from '@vue/compiler-sfc'

type Files = Record<string, string>
let initialized: Promise<void> | undefined

function vueComponent(path: string, source: string) {
  const { descriptor, errors } = parse(source, { filename: path })
  if (errors.length) throw new Error(String(errors[0]))
  const id = 'data-v-' + Array.from(path).reduce((n, c) => (Math.imul(n, 31) + c.charCodeAt(0)) >>> 0, 0).toString(16)
  const script = descriptor.script || descriptor.scriptSetup
    ? compileScript(descriptor, { id, genDefaultAs: '__component' })
    : undefined
  let code = script?.content ?? 'const __component = {};'
  if (descriptor.template) {
    const template = compileTemplate({ id, source: descriptor.template.content, filename: path,
      scoped: descriptor.styles.some(s => s.scoped),
      compilerOptions: { bindingMetadata: script?.bindings, isTS: script?.lang === 'ts' } })
    if (template.errors.length) throw new Error(String(template.errors[0]))
    code += '\n' + template.code + '\n__component.render = render;'
  }
  if (descriptor.styles.some(s => s.scoped)) code += '\n__component.__scopeId = ' + JSON.stringify(id) + ';'
  const css = descriptor.styles.map(style => {
    const result = compileStyle({ source: style.content, filename: path, id, scoped: style.scoped })
    if (result.errors.length) throw new Error(String(result.errors[0]))
    return result.code
  }).join('\n')
  if (css) code += '\nif(typeof document!=="undefined"){const s=document.createElement("style");s.textContent=' + JSON.stringify(css) + ';document.head.append(s)}'
  return code + '\nexport default __component;'
}

// Resolve only student-visible files. No input is fetched from the platform API.
export async function compileProject(files: Files, entry: string) {
  initialized ??= esbuild.initialize({ wasmURL, worker: true }).catch(error => { initialized = undefined; throw error })
  await initialized
  const project: esbuild.Plugin = {
    name: 'exam-project',
    setup(build) {
      build.onResolve({ filter: /.*/ }, args => {
        if (args.path === 'vitest' || args.path === 'vue') return { path: args.path, namespace: 'library' }
        if (!args.path.startsWith('.') && !args.path.startsWith('/'))
          return { errors: [{ text: '课程离线环境未包含依赖 ' + args.path + '，可在终端使用 npm run test 运行完整Node环境。' }] }
        const path = new URL(args.path, 'https://project.invalid/' + args.importer).pathname.slice(1)
        for (const suffix of ['', '.ts', '.tsx', '.js', '.jsx', '.mjs', '.vue', '.json', '/index.ts', '/index.js'])
          if (Object.hasOwn(files, path + suffix)) return { path: path + suffix, namespace: 'project' }
        return { errors: [{ text: '找不到项目文件 ' + path }] }
      })
      build.onLoad({ filter: /.*/, namespace: 'library' }, ({path}) => ({
        contents: 'module.exports = globalThis.' + (path === 'vitest' ? '__courseVitest' : 'Vue') + ';'
      }))
      build.onLoad({ filter: /.*/, namespace: 'project' }, ({path}) => {
        const ext = path.split('.').at(-1) ?? ''
        if (ext === 'vue') return { contents: vueComponent(path, files[path]), loader: 'ts' }
        const loaders: Record<string, esbuild.Loader> = { ts: 'ts', tsx: 'tsx', js: 'js', mjs: 'js', jsx: 'jsx', json: 'json', css: 'css' }
        return { contents: files[path], loader: loaders[ext] ?? 'text' }
      })
    }
  }
  const result = await esbuild.build({ stdin: { contents: entry, sourcefile: 'exam-entry.js' }, plugins: [project],
    bundle: true, write: false, outdir: '/out', platform: 'browser', target: 'es2022', format: 'iife', logLevel: 'silent' })
  return { js: result.outputFiles.find(f => f.path.endsWith('.js'))!.text,
    css: result.outputFiles.find(f => f.path.endsWith('.css'))?.text ?? '' }
}
