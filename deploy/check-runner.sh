#!/bin/sh
# Verify effective kernel limits in the same image and daemon that will run submissions.
set -eu
security=$(docker info --format '{{json .SecurityOptions}}')
case "$security" in
    *name=rootless*) ;;
    *) echo 'CodeLab 需要专用账号的 rootless Docker。' >&2; exit 1 ;;
esac
docker run --rm --pull=never --network=none --read-only --cap-drop=ALL \
    --security-opt=no-new-privileges --user=65534:65534 --pids-limit=128 \
    --cpus=1 --memory=128m --memory-swap=128m --cgroupns=private \
    --entrypoint /bin/sh "${CODELAB_RUNNER_IMAGE:-codelab-runner:6}" -ec '
        set -- $(cat /sys/fs/cgroup/cpu.max)
        test "$1" = "$2"
        test "$1" != max
        test "$(cat /sys/fs/cgroup/memory.max)" = 134217728
        test "$(cat /sys/fs/cgroup/pids.max)" = 128
        test -r /opt/codelab/entry.py
        test -r /opt/codelab/verified.py
        test -r /opt/codelab/preview.cjs
        test -r /opt/codelab/js/js-entry.mjs
        test -x /opt/codelab/benchmark/bin/python
        test -d /opt/codelab/upstream/pytest/src
        test -d /opt/codelab/upstream/sympy/sympy
        test -r /opt/codelab/upstream/registry.json
        test -r /opt/codelab/upstream/E1036/xarray/core/dataset.py
        OPENBLAS_NUM_THREADS=1 /opt/codelab/benchmark/bin/python -B -c "import numpy, pandas, asgiref, docutils"
    ' || { echo '请检查运行镜像的入口权限、rootless Docker 与 cgroup v2 委派。' >&2; exit 1; }
