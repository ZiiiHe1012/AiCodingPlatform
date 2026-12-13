"""CodeLab student runner. Python standard library only, for Windows, macOS and Linux."""
import argparse
import getpass
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
from urllib import error, parse, request


class ServiceFault(Exception):
    """An infrastructure fault must never count as a failed student test."""


class TransientServiceFault(ServiceFault):
    """A temporary infrastructure error for which a delayed grading retry makes sense."""


class RunnerUnavailable(ServiceFault):
    """The isolated runner could not start the requested test."""


class Interrupted(Exception):
    pass


def _limits(memory, *, browser=False):
    return ["--init", "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--pids-limit=" + ("256" if browser else "128"), "--cpus=1", "--memory=" + memory, "--memory-swap=" + memory,
            "--ulimit", "nofile=1024:1024" if browser else "nofile=256:256", "--user=65534:65534", "--log-driver=none",
            "--tmpfs", "/tmp:rw,nodev,nosuid,size=192m", "--shm-size=64m"]


def valid_image(image):
    return isinstance(image, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/:@-]{0,254}", image)


def execute(image, task, checkpoint=lambda: None):
    docker = shutil.which("docker")
    if not docker:
        raise RunnerUnavailable("找不到 Docker，请安装并启动 Docker。")
    if not valid_image(image):
        raise RunnerUnavailable("运行镜像名称无效。")
    instruction = task["instruction"]
    preview = instruction["action"] == "preview"
    seconds = max(1, min(120, int(task["seconds"])))
    memory = str(max(64, min(1024, int(task["memory"])))) + "m"
    envelope = {k: task[k] for k in ("project", "runtime", "instruction")}
    if task.get("problem_id") in ("E1015", "E1016"):
        envelope["problem_id"] = task["problem_id"]
    serialized = json.dumps(envelope, ensure_ascii=True, allow_nan=False).encode()
    checkpoint()
    container = "codelab-job-" + uuid.uuid4().hex
    argv = [docker, "run", "--rm", "-i", "--pull=never", "--name", container, *_limits(memory, browser=preview),
            "--entrypoint", "/usr/bin/timeout", image, "-k", "2", str(seconds), "python", "-I", "/opt/codelab/entry.py"]
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as exc:
        raise RunnerUnavailable("未能启动 Docker，请检查运行环境。") from exc
    output = bytearray()
    truncated = threading.Event()
    cap = 2 * 1024 * 1024 if preview else 32768
    def read_output():
        with proc.stdout:
            while chunk := proc.stdout.read(8192):
                available = max(0, cap - len(output))
                output.extend(chunk[:available])
                if len(chunk) > available:
                    truncated.set()
    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    def write_input():
        try:
            with proc.stdin:
                proc.stdin.write(serialized)
        except (BrokenPipeError, OSError):
            pass
    writer = threading.Thread(target=write_input, daemon=True)
    writer.start()
    end = time.monotonic() + seconds + 15
    try:
        while proc.poll() is None:
            checkpoint()
            if time.monotonic() > end:
                raise TransientServiceFault("运行器未在预期时间响应。")
            time.sleep(.1)
    finally:
        # Killing the CLI alone does not stop the contained process.
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
            try:
                subprocess.run([docker, "rm", "-f", container], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=8)
            except (OSError, subprocess.TimeoutExpired):
                pass
        reader.join(timeout=3)
        writer.join(timeout=1)
    startup, _, remaining = output.partition(b"\n")
    expected = b"CODELAB-UPSTREAM-READY/4" if "problem_id" in envelope else b"CODELAB-RUNNER-READY/2"
    if startup.strip() != expected:
        raise RunnerUnavailable(f"代码运行环境未就绪，请检查 Docker 服务和运行镜像 {image}。")
    text = remaining.decode("utf-8", "replace").strip()
    if truncated.is_set():
        text += "\n[输出已截断]"
    return {"code": proc.returncode, "output": text, "timed_out": proc.returncode == 124}


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def server_origin(value, allow_http=False):
    uri = parse.urlsplit(value)
    if (uri.scheme not in ("https", "http") or not uri.hostname or uri.username is not None
            or uri.password is not None or uri.path not in ("", "/") or uri.query or uri.fragment):
        raise ValueError("请输入平台根地址，例如 https://exam.school.edu。")
    try:
        loopback = ipaddress.ip_address(uri.hostname).is_loopback
    except ValueError:
        loopback = uri.hostname.lower() == "localhost"
    if uri.scheme == "http" and not loopback and not allow_http:
        raise ValueError("课堂地址请使用 HTTPS。可信内网的明文 HTTP 需要显式添加 --allow-http。")
    return uri.scheme + "://" + uri.netloc


def private_server(host):
    if host.lower().rstrip(".") == "localhost":
        return True
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            addresses = [ipaddress.ip_address(entry[4][0]) for entry in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
        except OSError:
            return False
    return bool(addresses) and all(ip.is_loopback or ip.is_private or ip.is_link_local for ip in addresses)


class Client:
    def __init__(self, server):
        self.base = server + "/api/v1/local-runner/"
        handlers = [NoRedirect()]
        if private_server(parse.urlsplit(server).hostname):
            # System proxies may intercept localhost and classroom LAN addresses on macOS or Windows.
            handlers.append(request.ProxyHandler({}))
        self.opener = request.build_opener(*handlers)
        self.token = ""

    def post(self, endpoint, data):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Runner " + self.token
        req = request.Request(self.base + endpoint, json.dumps(data, ensure_ascii=False).encode(), headers)
        with self.opener.open(req, timeout=12) as response:
            raw = response.read(32 * 1024 * 1024 + 1)
        if len(raw) > 32 * 1024 * 1024:
            raise ValueError("平台任务超过大小上限。")
        return json.loads(raw)["data"]


def prepare_image(image):
    if not valid_image(image):
        raise RunnerUnavailable("运行镜像名称无效。")
    docker = shutil.which("docker")
    if not docker:
        raise RunnerUnavailable("找不到 Docker，请在本机安装并启动 Docker。")
    try:
        subprocess.run([docker, "info", "--format", "{{.OSType}}"], check=True,
                       stdout=subprocess.DEVNULL, timeout=25)
        found = subprocess.run([docker, "image", "inspect", image], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=20)
        if found.returncode:
            print(f"正在拉取 {image}", flush=True)
            subprocess.run([docker, "pull", image], check=True, timeout=1800)
        check = execute(image, {"project": {}, "runtime": "python", "seconds": 10, "memory": 64,
                                "instruction": {"action": "command", "argv": ["/bin/true"]}})
        if check["code"]:
            raise RunnerUnavailable("本机镜像自检未通过，请检查课程镜像。")
    except (OSError, subprocess.SubprocessError) as exc:
        raise RunnerUnavailable(f"请检查本机 Docker 是否启动、仓库访问权限，以及当前系统架构是否支持镜像 {image}。") from exc


def serve(client, image):
    print("本机运行器已就绪，按 Ctrl+C 断开。", flush=True)
    while True:
        try:
            task = client.post("poll", {})["task"]
            if task:
                ticket = {"id": task["id"], "nonce": task["nonce"]}
                next_check = time.monotonic() + 3
                def checkpoint():
                    nonlocal next_check
                    if time.monotonic() >= next_check:
                        if not client.post("poll", {"busy": ticket})["active"]:
                            raise Interrupted()
                        next_check = time.monotonic() + 3
                try:
                    if task["instruction"]["action"] not in ("command", "preview"):
                        raise RunnerUnavailable("不支持的本机任务类型。")
                    outcome = execute(image, task, checkpoint)
                except Interrupted:
                    continue
                except (ServiceFault, OSError, subprocess.SubprocessError) as exc:
                    outcome = {"error": str(exc)[:500] or "本机运行中断。"}
                client.post("result", {**ticket, **outcome})
            else:
                time.sleep(2)
        except error.HTTPError as exc:
            if exc.code in (401, 403):
                raise ValueError("连接凭证已失效，请重新生成配对码并连接。") from exc
            if exc.code != 409:
                print(f"平台返回 HTTP {exc.code}，稍后重试。", file=sys.stderr)
            time.sleep(2)
        except (error.URLError, TimeoutError, ConnectionError):
            print("连接暂时中断，正在重连…", file=sys.stderr)
            time.sleep(3)


def main():
    parser = argparse.ArgumentParser(description="连接 CodeLab，在本机 Docker 中执行自己的项目和网页预览。")
    parser.add_argument("--server", required=True, help="课堂平台的根地址")
    parser.add_argument("--allow-http", action="store_true", help="允许可信课堂内网使用明文 HTTP")
    args = parser.parse_args()
    client = None
    try:
        client = Client(server_origin(args.server, args.allow_http))
        code = (getpass.getpass("粘贴工作区的一次性配对码：") if sys.stdin.isatty() else sys.stdin.readline()).strip()
        connection = client.post("connect", {"code": code, "protocol": 4})
        client.token = connection["token"]
        image = connection["image"]
        print("正在检查本机 Docker 和镜像 " + image, flush=True)
        try:
            prepare_image(image)
        except ServiceFault as exc:
            client.post("poll", {"unavailable": str(exc)[:500]})
            raise
        serve(client, image)
    except KeyboardInterrupt:
        if client and client.token:
            try:
                client.post("poll", {"unavailable": "本机运行器已断开，请重新启动并配对。"})
            except OSError:
                pass
    except (error.HTTPError, OSError, ValueError, ServiceFault) as exc:
        print(f"连接失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
