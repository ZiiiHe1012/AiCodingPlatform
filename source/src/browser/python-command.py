import os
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
        print("\n".join(sorted(os.listdir(args[1] if len(args) > 1 else "."))))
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
