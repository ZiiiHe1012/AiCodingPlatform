#!/bin/sh
# Run on the Linux host as the dedicated CodeLab service user.
set -eu
cd "$(dirname "$0")/.."
: "${CODELAB_DOCKER_SOCKET:=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/docker.sock}"
: "${CODELAB_WEB_IMAGE:=codelab-web:local}"
export CODELAB_DOCKER_SOCKET CODELAB_WEB_IMAGE
export DOCKER_HOST="unix://$CODELAB_DOCKER_SOCKET"
unset DOCKER_CONTEXT
[ -S "$CODELAB_DOCKER_SOCKET" ] || { echo "未找到 rootless Docker 的 Unix 套接字" >&2; exit 1; }
case "$(docker info --format '{{json .SecurityOptions}}')" in
    *name=rootless*) ;;
    *) echo '请使用专用普通账号的 rootless Docker。' >&2; exit 1 ;;
esac
compose() {
    if [ -n "${CODELAB_BRIDGE_DIR:-}" ]; then
        set -- -f deploy/web-bridge.yaml "$@"
    fi
    docker compose --env-file /dev/null -f compose.yaml "$@"
}
export CODELAB_SOCKET_GID=10001
case "${1:-}" in
    build|ps|logs|stop|down)
        compose "$@" ;;
    import|export)
        [ -z "$(compose ps -q web)" ] || { echo '请先停止本项目的 Web 容器。' >&2; exit 1; }
        if [ "$1" = export ]; then
            [ ! -t 1 ] || { echo '请将输出重定向到受保护的归档文件。' >&2; exit 1; }
            compose run --rm --no-deps -T --pull never --entrypoint sh web -ec '
                cd /var/lib/codelab
                test -s data/codelab.sqlite3 && test ! -e data/.importing || exit 1
                exec tar -cf - data backups'
        else
            [ ! -t 0 ] || { echo '请重定向输入可信的离线归档文件。' >&2; exit 1; }
            compose run --rm --no-deps -T --pull never --entrypoint sh web -ec '
                umask 077
                cd /var/lib/codelab
                test -z "$(ls -A data)" && test -z "$(ls -A backups)" || {
                    echo "拒绝覆盖非空数据卷。" >&2; exit 1; }
                touch data/.importing
                tar --no-same-owner -xf - data backups
                python /opt/codelab/deploy/web-check.py verify-import
                unlink data/.importing'
        fi ;;
    init|up|exec|run)
        action=$1; shift
        # Socket ownership in the daemon's user namespace differs from the host GID.
        probe=$(docker run --rm --pull=never --read-only --cap-drop=ALL \
            --security-opt=no-new-privileges --network host \
            --mount "type=bind,source=$CODELAB_DOCKER_SOCKET,target=/run/codelab-docker.sock,readonly" \
            --entrypoint sh "$CODELAB_WEB_IMAGE" -ec \
            'readlink /proc/self/ns/net; stat -c %g /run/codelab-docker.sock')
        [ -n "${CODELAB_BRIDGE_DIR:-}" ] || [ "$(printf '%s\n' "$probe" | head -1)" = "$(readlink /proc/self/ns/net)" ] || {
            echo '此 rootless Docker 未与宿主共享网络，无法保留反代与本机 AI 代理。请按部署说明设置 CODELAB_BRIDGE_DIR。' >&2
            exit 1
        }
        CODELAB_SOCKET_GID=$(printf '%s\n' "$probe" | tail -1)
        case "$action" in
            init) compose run --rm --no-deps "$@" web init-classroom ;;
            up) compose up -d --no-build --pull never --wait --wait-timeout 120 "$@" web ;;
            exec) compose exec "$@" ;;
            run) compose run --rm --no-deps "$@" ;;
        esac ;;
    *) echo '用法：deploy/web.sh {build|init|up|ps|logs|exec|run|stop|down|export|import}' >&2; exit 2 ;;
esac
