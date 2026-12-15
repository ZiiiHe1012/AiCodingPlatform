// Runs only in an opaque-origin iframe's disposable worker.
self.onmessage = async ({ data: { assets, files, command, driver } }) => {
  let output = "";
  const line = value => { if (output.length < 24000) output += (String(value) + "\n").slice(0, 24000 - output.length); };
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
      if (name.split("/").some(part => !part || part === ".." || part === ".") || name.includes("\\")) {
        throw new Error("工程文件路径无效。");
      }
      const path = "/project/" + name;
      runtime.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
      runtime.FS.writeFile(path, contents, {encoding: "utf8"});
    }
    runtime.FS.chdir("/project");
    runtime.runPython("import sys\nsys.path[:0] = ['/project', '/tools']");
    runtime.globals.set("browser_command", command);
    const code = await runtime.runPythonAsync(driver);
    postMessage({code, output: output.trimEnd()});
  } catch (error) {
    postMessage({code: 1, output: (output + String(error)).slice(-24000)});
  }
};
