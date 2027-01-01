#!/bin/sh
set -eu
umask 077
if [ -f /var/lib/codelab/data/.importing ]; then
    echo '上次导入没有完成，请检查数据卷。' >&2
    exit 1
fi
if [ "${1:-}" = serve-production ]; then
    python deploy/web-check.py start
    # Do not touch the database until the real grading environment has passed.
    /bin/sh deploy/check-runner.sh
    shift
    set -- serve-production --port "${CODELAB_WEB_PORT:-4173}" "$@"
fi
exec python -m flask --app app "$@"
