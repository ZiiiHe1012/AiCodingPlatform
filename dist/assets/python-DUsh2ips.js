import{u as v}from"./browser-BqTTF4xZ.js";const b=`import os\r
import runpy\r
import shlex\r
import sys\r
import traceback\r
from pathlib import Path\r
\r
\r
def run_command(command):\r
    args = shlex.split(command)\r
    if not args:\r
        raise ValueError("请输入命令。")\r
    if args[0] == "pwd":\r
        print(os.getcwd())\r
    elif args[0] == "ls":\r
        print("\\n".join(sorted(os.listdir(args[1] if len(args) > 1 else "."))))\r
    elif args[0] == "cat":\r
        for path in args[1:]:\r
            print(Path(path).read_text(), end="")\r
    elif args[0] == "pytest":\r
        import pytest\r
        return int(pytest.main(args[1:]))\r
    elif args[0] in ("python", "python3"):\r
        if args[1:] == ["--version"] or args[1:] == ["-V"]:\r
            print("Python", sys.version.split()[0])\r
        elif args[1:2] == ["-m"] and len(args) > 2:\r
            sys.argv = args[2:]\r
            runpy.run_module(args[2], run_name="__main__", alter_sys=True)\r
        elif args[1:2] == ["-c"] and len(args) > 2:\r
            sys.argv = ["-c", *args[3:]]\r
            exec(compile(args[2], "<command>", "exec"), {"__name__": "__main__"})\r
        elif len(args) > 1 and not args[1].startswith("-"):\r
            sys.argv = args[1:]\r
            runpy.run_path(args[1], run_name="__main__")\r
        else:\r
            raise ValueError("请指定Python文件、-m模块、-c代码或--version。")\r
    else:\r
        raise ValueError("浏览器Python终端支持python、pytest、pwd、ls和cat。")\r
    return 0\r
\r
\r
try:\r
    exit_code = run_command(browser_command)\r
except SystemExit as exc:\r
    exit_code = exc.code if isinstance(exc.code, int) else int(exc.code is not None)\r
    if exc.code is not None and not isinstance(exc.code, int):\r
        print(exc.code, file=sys.stderr)\r
except Exception:\r
    traceback.print_exc()\r
    exit_code = 1\r
exit_code\r
`,_=`// Runs only in an opaque-origin iframe's disposable worker.\r
self.onmessage = async ({ data: { assets, files, command, driver } }) => {\r
  let output = "";\r
  const line = value => { if (output.length < 24000) output += (String(value) + "\\n").slice(0, 24000 - output.length); };\r
  try {\r
    const base = "https://runtime.invalid/";\r
    // Pyodide expects three URLs. All bytes come from the verified classroom bundle.\r
    self.fetch = async input => {\r
      const url = String(input);\r
      const name = url.startsWith(base) ? url.slice(base.length) : "";\r
      if (!Object.hasOwn(assets, name)) throw new Error("浏览器沙箱已禁用网络。");\r
      return new Response(assets[name], {headers: {"Content-Type": name.endsWith(".wasm") ? "application/wasm" : "application/octet-stream"}});\r
    };\r
    for (const name of ["pyodide.js", "pyodide.asm.js"]) {\r
      const script = URL.createObjectURL(new Blob([assets[name]], {type: "application/javascript"}));\r
      try { importScripts(script); } finally { URL.revokeObjectURL(script); }\r
    }\r
    const runtime = await loadPyodide({\r
      indexURL: base, stdout: line, stderr: line, stdin: () => null,\r
      env: {PYTEST_DISABLE_PLUGIN_AUTOLOAD: "1", PYTEST_ADDOPTS: "-p no:cacheprovider"},\r
    });\r
    runtime.unpackArchive(assets["pytest-env.zip"], "zip", {extractDir: "/tools"});\r
    runtime.FS.mkdirTree("/project");\r
    for (const [name, contents] of Object.entries(files)) {\r
      if (name.split("/").some(part => !part || part === ".." || part === ".") || name.includes("\\\\")) {\r
        throw new Error("工程文件路径无效。");\r
      }\r
      const path = "/project/" + name;\r
      runtime.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));\r
      runtime.FS.writeFile(path, contents, {encoding: "utf8"});\r
    }\r
    runtime.FS.chdir("/project");\r
    runtime.runPython("import sys\\nsys.path[:0] = ['/project', '/tools']");\r
    runtime.globals.set("browser_command", command);\r
    const code = await runtime.runPythonAsync(driver);\r
    postMessage({code, output: output.trimEnd()});\r
  } catch (error) {\r
    postMessage({code: 1, output: (output + String(error)).slice(-24000)});\r
  }\r
};\r
`;function P(u,m="python -m pytest -q",t){return new Promise((d,y)=>{const r=document.createElement("iframe");r.hidden=!0,r.title="Python运行环境",r.sandbox.add("allow-scripts");const o=new MessageChannel,c=new AbortController;let s=!1;const f=window.setTimeout(()=>n("浏览器Python任务已超时。"),6e4),a=()=>n("浏览器Python任务已取消。");function n(e){s||(s=!0,c.abort(),clearTimeout(f),t?.removeEventListener("abort",a),o.port1.close(),r.remove(),e&&y(new Error(e)))}if(t?.aborted){a();return}t?.addEventListener("abort",a,{once:!0}),o.port1.onmessage=({data:e})=>{!Number.isInteger(e?.code)||typeof e.output!="string"||(n(),d({code:e.code,output:e.output.slice(-24e3)}))},r.onload=async()=>{try{const e=await fetch("/assets/python-0.27.7.zip",{signal:c.signal,credentials:"omit"});if(!e.ok)throw new Error("无法加载浏览器Python环境。");const h=new Uint8Array(await e.arrayBuffer()),p=await new Promise((i,g)=>v(h,(l,w)=>l?g(l):i(w)));if(s)return;r.contentWindow?.postMessage({assets:p,files:u,command:m,driver:b,workerCode:_},"*",[o.port2,...Object.values(p).map(i=>i.buffer)])}catch(e){n(e instanceof Error?e.message:"加载Python环境失败。")}},r.srcdoc=`<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' 'wasm-unsafe-eval' blob:; worker-src blob:; connect-src 'none'; form-action 'none'; base-uri 'none'"><script>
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
    <\/script>`,document.body.appendChild(r)})}export{P as runBrowserPython};
