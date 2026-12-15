import { unzip, type Unzipped } from "fflate";
import driver from "./python-command.py?raw";
import workerCode from "./python.worker.js?raw";

export function runBrowserPython(files: Record<string, string>, command = "python -m pytest -q", signal?: AbortSignal): Promise<{code: number; output: string}> {
  return new Promise((resolve, reject) => {
    const frame = document.createElement("iframe");
    frame.hidden = true;
    frame.title = "Python运行环境";
    frame.sandbox.add("allow-scripts");
    const channel = new MessageChannel();
    const controller = new AbortController();
    let settled = false;
    const timeout = window.setTimeout(() => stop("浏览器Python任务已超时。"), 60000);
    const cancel = () => stop("浏览器Python任务已取消。");
    function stop(reason?: string) {
      if (settled) return;
      settled = true;
      controller.abort();
      clearTimeout(timeout);
      signal?.removeEventListener("abort", cancel);
      channel.port1.close();
      frame.remove();
      if (reason) reject(new Error(reason));
    }
    if (signal?.aborted) { cancel(); return; }
    signal?.addEventListener("abort", cancel, {once: true});
    channel.port1.onmessage = ({data}) => {
      if (!Number.isInteger(data?.code) || typeof data.output !== "string") return;
      stop();
      resolve({code: data.code, output: data.output.slice(-24000)});
    };
    frame.onload = async () => {
      try {
        const response = await fetch("/assets/python-0.27.7.zip", {signal: controller.signal, credentials: "omit"});
        if (!response.ok) throw new Error("无法加载浏览器Python环境。");
        const packed = new Uint8Array(await response.arrayBuffer());
        const assets = await new Promise<Unzipped>((done, fail) => unzip(packed, (err, files) => err ? fail(err) : done(files)));
        if (settled) return;
        frame.contentWindow?.postMessage({assets, files, command, driver, workerCode}, "*", [channel.port2, ...Object.values(assets).map(v => v.buffer as ArrayBuffer)]);
      } catch (error) { stop(error instanceof Error ? error.message : "加载Python环境失败。"); }
    };
    frame.srcdoc = `<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' 'wasm-unsafe-eval' blob:; worker-src blob:; connect-src 'none'; form-action 'none'; base-uri 'none'"><script>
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
    <\/script>`;
    document.body.appendChild(frame);
  });
}
