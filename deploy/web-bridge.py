"""Forward loopback TCP over private Unix sockets for isolated rootless networking."""
import asyncio
import os
import signal
import sys
from pathlib import Path
from urllib.parse import urlsplit

LOCAL = '127.0.0.1'
ENTRY = '/opt/codelab/deploy/web-entrypoint.sh'


async def copy(reader, writer):
    while data := await reader.read(65536):
        writer.write(data)
        await writer.drain()
    writer.write_eof()


def forward(connect):
    async def relay(reader, writer):
        peer = None
        try:
            source, peer = await asyncio.wait_for(connect(), 10)
            await asyncio.gather(copy(reader, peer), copy(source, writer))
        except (OSError, asyncio.TimeoutError):
            # The opposite endpoint can be offline during startup or recreation.
            pass
        finally:
            writer.close()
            if peer:
                peer.close()
    return relay


async def listen(path, port, tcp):
    if tcp:
        return await asyncio.start_server(forward(lambda: asyncio.open_unix_connection(path)), LOCAL, port)
    server = await asyncio.start_unix_server(forward(lambda: asyncio.open_connection(LOCAL, port)), path)
    os.chmod(path, 0o660)
    return server


async def serve(host, root, port, proxy):
    os.umask(0o007)
    servers = [await listen(root / 'web' / 'http.sock', port, host)]
    if proxy:
        servers.append(await listen(root / 'proxy' / 'ai.sock', proxy, not host))
    if host:
        await asyncio.gather(*(s.serve_forever() for s in servers))
    else:
        child = await asyncio.create_subprocess_exec('/bin/sh', ENTRY, *sys.argv[2:])
        for sig in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(sig, child.send_signal, sig)
        return await child.wait()


if __name__ == '__main__':
    if sys.argv[1] == 'host':
        os.umask(0o077)
        directory = Path(sys.argv[2])
        # Host group maps to GID 0 for the rootless engine. Setgid keeps that group on sockets.
        for name, mode in [('web', 0o2770), ('proxy', 0o2750)]:
            folder = directory / name
            folder.mkdir(parents=True, exist_ok=True)
            folder.chmod(mode)
        asyncio.run(serve(True, directory, int(sys.argv[3]), int(sys.argv[4])))
    elif sys.argv[1] == 'container':
        if sys.argv[2:3] != ['serve-production']:
            os.execv('/bin/sh', ['sh', ENTRY, *sys.argv[2:]])
        port = int(os.environ['CODELAB_PROXY_PORT'])
        proxy = os.environ.get('CODELAB_OPENAI_PROXY')
        if proxy and (not port or port != urlsplit(proxy).port):
            sys.exit('CODELAB_PROXY_PORT 与原有模型代理端口不符')
        code = asyncio.run(serve(False, Path('/run/links'), int(os.environ['CODELAB_WEB_PORT']), port))
        sys.exit(code)
    else:
        sys.exit('Usage: web-bridge.py host DIR WEB_PORT PROXY_PORT | container COMMAND')
