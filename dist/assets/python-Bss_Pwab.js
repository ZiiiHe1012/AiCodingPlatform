import{E as v}from"./index-JrmDWC_f.js";import"./element-plus-DgaryZgA.js";import"./monaco-CRR7gc-5.js";const b=`import os
import runpy
import shlex
import sys
import traceback
from pathlib import Path


def run_command(command):
    args = shlex.split(command)
    if not args:
        raise ValueError("请输入命令。")
    if args[0] == "pwd":
        print(os.getcwd())
    elif args[0] == "ls":
        print("\\n".join(sorted(os.listdir(args[1] if len(args) > 1 else "."))))
    elif args[0] == "cat":
        for path in args[1:]:
            print(Path(path).read_text(), end="")
    elif args[0] == "pytest":
        import pytest
        return int(pytest.main(args[1:]))
    elif args[0] in ("python", "python3"):
        if args[1:] == ["--version"] or args[1:] == ["-V"]:
            print("Python", sys.version.split()[0])
        elif args[1:2] == ["-m"] and len(args) > 2:
            sys.argv = args[2:]
            runpy.run_module(args[2], run_name="__main__", alter_sys=True)
        elif args[1:2] == ["-c"] and len(args) > 2:
            sys.argv = ["-c", *args[3:]]
            exec(compile(args[2], "<command>", "exec"), {"__name__": "__main__"})
        elif len(args) > 1 and not args[1].startswith("-"):
            sys.argv = args[1:]
            runpy.run_path(args[1], run_name="__main__")
        else:
            raise ValueError("请指定Python文件、-m模块、-c代码或--version。")
    else:
        raise ValueError("浏览器Python终端支持python、pytest、pwd、ls和cat。")
    return 0


try:
    exit_code = run_command(browser_command)
except SystemExit as exc:
    exit_code = exc.code if isinstance(exc.code, int) else int(exc.code is not None)
    if exc.code is not None and not isinstance(exc.code, int):
        print(exc.code, file=sys.stderr)
except Exception:
    traceback.print_exc()
    exit_code = 1
exit_code
`,_=`// Runs only in an opaque-origin iframe's disposable worker.
self.onmessage = async ({ data: { assets, files, command, driver } }) => {
  let output = "";
  const line = value => { if (output.length < 24000) output += (String(value) + "\\n").slice(0, 24000 - output.length); };
  try {
    const base = "https://runtime.invalid/";
    // Pyodide expects three URLs. All bytes come from the verified classroom bundle.
    self.fetch = async input => {
      const url = String(input);
      const name = url.startsWith(base) ? url.slice(base.length) : "";
      if (!Object.hasOwn(assets, name)) throw new Error("浏览器沙箱已禁用网络。");
      return new Response(assets[name], {headers: {"Content-Type": name.endsWith(".wasm") ? "application/wasm" : "application/octet-stream"}});
    };
    for (const name of ["pyodide.js", "pyodide.asm.js"]) {
      const script = URL.createObjectURL(new Blob([assets[name]], {type: "application/javascript"}));
      try { importScripts(script); } finally { URL.revokeObjectURL(script); }
    }
    const runtime = await loadPyodide({
      indexURL: base, stdout: line, stderr: line, stdin: () => null,
      env: {PYTEST_DISABLE_PLUGIN_AUTOLOAD: "1", PYTEST_ADDOPTS: "-p no:cacheprovider"},
    });
    runtime.unpackArchive(assets["pytest-env.zip"], "zip", {extractDir: "/tools"});
    runtime.FS.mkdirTree("/project");
    for (const [name, contents] of Object.entries(files)) {
      if (name.split("/").some(part => !part || part === ".." || part === ".") || name.includes("\\\\")) {
        throw new Error("工程文件路径无效。");
      }
      const path = "/project/" + name;
      runtime.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
      runtime.FS.writeFile(path, contents, {encoding: "utf8"});
    }
    runtime.FS.chdir("/project");
    runtime.runPython("import sys\\nsys.path[:0] = ['/project', '/tools']");
    runtime.globals.set("browser_command", command);
    const code = await runtime.runPythonAsync(driver);
    postMessage({code, output: output.trimEnd()});
  } catch (error) {
    postMessage({code: 1, output: (output + String(error)).slice(-24000)});
  }
};
`;function E(m,u="python -m pytest -q",r){return new Promise((d,y)=>{const n=document.createElement("iframe");n.hidden=!0,n.title="Python运行环境",n.sandbox.add("allow-scripts");const o=new MessageChannel,c=new AbortController;let s=!1;const f=window.setTimeout(()=>t("浏览器Python任务已超时。"),6e4),a=()=>t("浏览器Python任务已取消。");function t(e){s||(s=!0,c.abort(),clearTimeout(f),r?.removeEventListener("abort",a),o.port1.close(),n.remove(),e&&y(new Error(e)))}if(r?.aborted){a();return}r?.addEventListener("abort",a,{once:!0}),o.port1.onmessage=({data:e})=>{!Number.isInteger(e?.code)||typeof e.output!="string"||(t(),d({code:e.code,output:e.output.slice(-24e3)}))},n.onload=async()=>{try{const e=await fetch("/assets/python-0.27.7.zip",{signal:c.signal,credentials:"omit"});if(!e.ok)throw new Error("无法加载浏览器Python环境。");const h=new Uint8Array(await e.arrayBuffer()),p=await new Promise((i,g)=>v(h,(l,w)=>l?g(l):i(w)));if(s)return;n.contentWindow?.postMessage({assets:p,files:m,command:u,driver:b,workerCode:_},"*",[o.port2,...Object.values(p).map(i=>i.buffer)])}catch(e){t(e instanceof Error?e.message:"加载Python环境失败。")}},n.srcdoc=`<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' 'wasm-unsafe-eval' blob:; worker-src blob:; connect-src 'none'; form-action 'none'; base-uri 'none'"><script>
      addEventListener('message', event => {
        if (event.source !== parent || !event.ports[0]) return;
        const {workerCode, ...payload} = event.data;
        const port = event.ports[0];
        const url = URL.createObjectURL(new Blob([workerCode], {type:'application/javascript'}));
        const worker = new Worker(url);
        worker.onmessage = ({data}) => { port.postMessage(data); worker.terminate(); URL.revokeObjectURL(url); };
        worker.onerror = event => { port.postMessage({code:1,output:event.message || 'Python运行器异常。'}); worker.terminate(); };
        worker.postMessage(payload, Object.values(payload.assets).map(v => v.buffer));
      }, {once:true});
    <\/script>`,document.body.appendChild(n)})}export{E as runBrowserPython};
