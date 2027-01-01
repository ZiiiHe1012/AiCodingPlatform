# CodeLab Web 容器部署

本方案适用于单台 Linux 服务器。Caddy 在宿主机终止 HTTPS，Web 容器在 `127.0.0.1:4173` 提供 Waitress、Vue 静态文件、考试计时、队列和备份。Web 通过专用用户的 rootless Docker 启动原有评测容器。学生代码仍在独立的限额容器中执行。不要扩容 Web 副本，也不要让宿主机服务和容器同时处理一套考试数据。

## 1. 安装与构建

按[原部署说明](installation.md)准备专用普通账号、Caddy 和支持 cgroup v2 的 rootless Docker，安装 Buildx 和 Compose 插件。以下命令均以该账号在 **Linux 主机项目根目录**执行。验证环境使用 Docker 29.10.1 和 Compose 5.8.1。需要 Compose 支持原样读取环境文件、BuildKit 支持符号形式的 COPY 权限。脚本默认检查实际网络命名空间，不能共享时按 1.1 节启用本机转发。已在 Docker 29.1.3 rootless 和 Compose 2.40.3 上验证这一配置。

```sh
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/docker.sock"
docker compose version
docker info --format '{{json .SecurityOptions}}'
docker build -t codelab-runner:6 backend/runner
deploy/web.sh build
python3 test/container_web.py
```

已有对应评测镜像时，可跳过评测镜像构建。验证脚本使用默认评测镜像、独立端口、随机项目名、模拟账号和空数据卷，测试登录、组卷、保存、强制重建、交卷、评测、复核、发布和备份。结束时只移除本次测试的容器与卷。不会使用正式模型凭据。E1002 默认核对当前主线基准分 50 和 25。给旧版单独加容器时，应先在该版本的原生环境实测同一答卷，再传入对应分值，例如旧版五组用例为 `python3 test/container_web.py --expected-e1002 0 33.33`。

- 通过 `deploy/web.sh` 管理 Compose。脚本定位本机 rootless Docker 套接字并读取容器中映射的组号。应用用户为 10001，根文件系统只读，容器无附加特权。即使挂载为只读，能使用套接字的 Web 进程仍能控制该用户的 Docker 服务。该账号只运行本项目，不能使用系统级 Docker 套接字。
- 数据库、WAL、API 日志和备份在项目的 `state` 命名卷中，挂载为 `/var/lib/codelab`，数据库文件为 `data/codelab.sqlite3`。固定 Compose 项目名，切勿对业务项目使用 `down -v`。
- 在宿主机设置 `CODELAB_WEB_ENV` 为受保护的配置文件绝对路径。每行一个原始 `KEY=VALUE`，不加引号、export 或行尾注释。核对旧配置中的镜像、AI 服务、额度、代理、邀请策略、线程数和并行任务数。数据库内的模型设置仍优先。样例配置默认暂停模型调用。
- `CODELAB_WEB_PORT`、`CODELAB_WEB_IMAGE`、`COMPOSE_PROJECT_NAME` 是宿主机上的部署参数，默认分别为 4173、`codelab-web:local`、`codelab`。为每次发布使用独立镜像标签，后续操作保留相同环境变量。

## 1.1 宿主机和容器的回环地址互不连通时

部分 rootless Docker 的 host 网络仍在独立命名空间内。此时使用项目的转发配置，保留现有 HTTPS 反代、Waitress 和专用模型代理的回环地址。两条连接都使用私有 Unix 套接字，容器没有发布任何公网端口。容器以用户 10001 运行，附加组 0 对应宿主机的普通服务账号组。每个项目必须有独立私有目录，不能让两个实例同时使用同一目录。宿主机需要 Python 3.10 或更新版本。

先构建镜像并执行隔离测试。测试自行创建专用的临时目录和随机回环端口，代理端口为 0，另行验证实际模型代理。若主机对 Docker 隔离了 /tmp，先指定服务账号和 Docker 都能访问的私有临时目录。

```sh
mkdir -p -m 700 "$HOME/.cache/codelab-web-test"
TMPDIR="$HOME/.cache/codelab-web-test" python3 test/container_web.py --bridge
```

以下示例假设代码在 `/opt/codelab`。在宿主机保留这些变量以便后续管理。复制用户服务模板并按实际路径和端口编辑，确保模板中的 WorkingDirectory 和三个环境变量匹配。使用模型专用代理时，将 CODELAB_PROXY_PORT 设为原先 CODELAB_OPENAI_PROXY 的本机端口号，例如 7890，凭据仍只保存在 Web 的受保护配置内。未使用时设为 0。

```sh
umask 077
export CODELAB_BRIDGE_DIR="$HOME/.local/share/codelab-web"
export CODELAB_WEB_PORT=4173 CODELAB_PROXY_PORT=0
mkdir -p "$CODELAB_BRIDGE_DIR/web" "$CODELAB_BRIDGE_DIR/proxy"
chmod 700 "$CODELAB_BRIDGE_DIR"
chmod 2770 "$CODELAB_BRIDGE_DIR/web"
chmod 2750 "$CODELAB_BRIDGE_DIR/proxy"
mkdir -p "$HOME/.config/systemd/user"
cp -n deploy/codelab-web-bridge.service "$HOME/.config/systemd/user/"
# 此处核对并按实际需要修改副本，暂时不要启动转发
systemctl --user daemon-reload
```

设置 CODELAB_BRIDGE_DIR 后，管理脚本自动叠加 `deploy/web-bridge.yaml`。容器内的健康检查只覆盖本机 Web 进程。新装时先完成初始化，已有数据时按第 3 节停写、备份、导入。容器启动后，先在容器内核对数据、登录页、静态资源和健康接口。**确认允许恢复流量、旧进程已停止且端口可用后**，才能启动宿主转发。启用用户服务和 linger 确保重启恢复。

```sh
deploy/web.sh exec -T web python deploy/web-check.py health
systemctl --user enable --now codelab-web-bridge.service
systemctl --user is-active codelab-web-bridge.service
curl -fsS http://127.0.0.1:4173/api/v1/health
```

核验公网和模型代理连通性。回退前先执行 `systemctl --user disable --now codelab-web-bridge.service` 释放端口，再按第 4 节处理数据和服务。日常维护如需暂时停止流量，可单独停转发。此时容器内的考试计时和队列仍在工作。

## 2. 全新安装

已有数据直接进入第 3 节。全新安装先准备未占用的配置文件，交互式设置两个内置账号的不同密码。不要将口令、密钥或数据库提交到代码仓库。

```sh
umask 077
mkdir -p "$HOME/.config"
export CODELAB_WEB_ENV="$HOME/.config/codelab-web.env"
test -e "$CODELAB_WEB_ENV" || cp deploy/codelab.env "$CODELAB_WEB_ENV"
deploy/web.sh init
deploy/web.sh up
deploy/web.sh ps
# 使用转发时，先按 1.1 节启动转发服务
curl -fsS http://127.0.0.1:4173/api/v1/health
```

按[HTTPS 配置](installation.md#4-配置-https)接入 Caddy。外部使用 HTTPS 访问，保留原始 Host、端口和 `X-Forwarded-Proto`。Web 启动会验证评测镜像和实际 cgroup 限额。缺少有效口令、数据卷为空或端口占用时不会启动生产服务。

## 3. 迁移已有课堂

先准备新的代码目录和镜像，在临时项目完成上述验证。沿用当前业务代码、题库和评测镜像，单独迁移运行环境。以下示例假定旧路径为 `/var/lib/codelab`。如实际文件名或目录不同，先核对并在副本中调整归档层级。不要在旧目录执行初始化。

1. 核对旧服务的工作目录、配置文件和数据库路径。记录当前版本及自启动状态。在受限目录保存配置、服务定义及数据库在线快照，执行 SQLite 完整性和外键检查。保留旧代码、评测镜像和旧数据。
2. 暂停新写入。确认没有进行中和即将开始的考试、答题租约、待评测或运行中的任务。检查非零退出时停止操作。停旧服务后再检查一次，仍有活动时立即恢复旧服务。
3. 将已停写的完整数据和备份打包。仅从可信的离线归档导入**空卷**。导入校验失败时不要使用此卷启动，查清原因后用新卷复验。不要用灾备恢复命令代替迁移，该命令会撤销会话和 API 凭据。

```sh
# 在完成在线快照、检查和暂停写入后执行。提前设置 CODELAB_WEB_ENV。
set -eu
umask 077
db=/var/lib/codelab/data/codelab.sqlite3
archive=$(mktemp "$HOME/codelab-offline.XXXXXXXX")
python3 deploy/check-idle.py "$db"
systemctl --user stop codelab.service
python3 deploy/check-idle.py "$db" || { systemctl --user start codelab.service; exit 1; }
tar -C /var/lib/codelab -cf "$archive" data backups
deploy/web.sh import < "$archive"
deploy/web.sh up
deploy/web.sh ps
# 使用转发时，先在容器内核对业务数据，再按 1.1 节恢复流量
curl -fsS http://127.0.0.1:4173/api/v1/health
```

4. 开放写入前，对比用户、考试、草稿、答卷、提交、评分、会话、AI 配置、任务等业务表和日志。核对公网登录页和脚本、健康接口、反代、模型网络及备份。确认后禁用原服务的自动启动，保留旧程序和备份。容器按 `unless-stopped` 重启，确保专用账号已启用 linger，用户级 Docker 已设置自启动。

## 4. 检查与回退

迁移完成后，空闲检查、用户管理、备份和统计都应针对容器的活动卷操作。原宿主机数据库只用于留档和受控回退。

```sh
deploy/web.sh logs --tail=80
deploy/web.sh exec -T web python -m flask --app app backup
deploy/web.sh exec -T web python - /var/lib/codelab/data/codelab.sqlite3 < deploy/check-idle.py
# 只在含 API 用量统计命令的版本执行下一行
deploy/web.sh exec -T web python -m flask --app app api-usage --days 7
```

- 切换失败且**尚未开放写入**时，执行 `deploy/web.sh stop`，确认原端口已释放，再按原状态恢复 `systemctl --user start codelab.service` 及其自启动设置，核对健康接口与公网入口。
- 若容器已接收新数据，先暂停写入并确认考试和队列空闲，停止容器后使用 `umask 077` 和 `deploy/web.sh export > "$archive"` 导出到另一个全新文件。核验最新归档后再迁回兼容的服务，避免直接启用过期库。容器卷内的备份还需另存到受控位置。
- 只有镜像需要回退且数据库兼容时，切回旧镜像标签、保持项目名和数据卷不变，执行 `deploy/web.sh up`。Docker 套接字变更后用 `deploy/web.sh up --force-recreate` 重新挂载。
