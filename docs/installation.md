# CodeLab 课堂部署

[项目首页](../README.md) · [环境](#准备主机) · [安装](#安装应用) · [启动](#启动服务) · [HTTPS](#配置-https) · [验收](#上线验收)

[模型额度](#模型与额度) · [维护](#日常维护) · [备份恢复](#备份与恢复) · [更新回退](#更新与回退) · [排错](#常见问题)

本指南以**一台全新的 Ubuntu 24.04 LTS 服务器**为例。使用仓库自带的 `dist/`，主机上无需安装 Node.js。已有课堂请先看[更新与回退](#更新与回退)，保留原数据库、配置和备份。

```text
教师 / 学生浏览器
  ↓ HTTPS
Caddy（反向代理）
  ↓ 127.0.0.1:4173
Waitress + Flask
  ├─ 页面、API、队列和考试计时
  ├─ SQLite 和独立备份目录
  ├─ rootless Docker 评测容器
  └─ 模型接口（可选）
```

每个数据库只运行一个 CodeLab 服务进程。`serve-production` 自带后台任务，不要再运行 `serve`、独立 `worker` 或多个 WSGI 副本。普通 `flask run` 只提供 Web 应用，无法代替考试计时和评测队列。

## 准备主机

先准备一个能指向服务器的域名，例如 `exam.example.edu`，或使用[公网 IP 入口](#公网-ip-和校园网)。常规部署在云安全组和主机防火墙开放 TCP 80、443，保留管理通道。4173、5173 和 Docker 套接字只供本机使用。检查服务器时间同步，以免开考和截止时间偏移。

下列步骤区分两种身份。**系统管理员**负责安装软件、建账号和配置 HTTPS。**服务账号 `codelab`** 负责拉取应用、运行 Docker、管理数据库和用户级服务。以下命令均以 Bash 为例。

### 安装主机依赖

由系统管理员执行。

```sh
sudo apt-get update
sudo apt-get install -y git python3 python3-venv ca-certificates curl gnupg nano \
  uidmap dbus-user-session systemd-container slirp4netns
python3 --version
timedatectl status
```

按 [Docker 的 Ubuntu 安装说明](https://docs.docker.com/engine/install/ubuntu/) 和 [Caddy 的 Debian/Ubuntu 安装说明](https://caddyserver.com/docs/install)配置各自的官方 APT 源。以下示例仅适用于尚未配置这两个源的全新 Ubuntu 24.04 主机。

<details>
<summary>展开查看 Ubuntu 24.04 软件源配置</summary>

```sh
sudo install -d -m 0755 /etc/apt/keyrings
docker_repo=https://download.docker.com/linux/ubuntu
sudo curl -fsSL "$docker_repo/gpg" -o /etc/apt/keyrings/docker.asc
sudo chmod 0644 /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] $docker_repo noble stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list

caddy_repo=https://dl.cloudsmith.io/public/caddy/stable
curl -fsSL "$caddy_repo/gpg.key" \
  | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
sudo curl -fsSL "$caddy_repo/debian.deb.txt" -o /etc/apt/sources.list.d/caddy-stable.list
sudo chmod 0644 /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
```

</details>

```sh
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
  docker-ce-rootless-extras caddy
command -v dockerd-rootless-setuptool.sh
caddy version
```

本项目的[启动检查](../deploy/check-runner.sh)要求 [rootless Docker](https://docs.docker.com/engine/security/rootless/)。新装 Docker 可能已自动启动系统级守护进程。**仅当这是全新专用机，且没有其他容器依赖系统 Docker** 时，可以按下方命令停用系统实例。共享主机应先和管理员确认已有运行环境。

```sh
sudo systemctl disable --now docker.service docker.socket
```

### 创建专用账号

由系统管理员执行。下面的路径与 [codelab.service](../deploy/codelab.service) 和 [codelab.env](../deploy/codelab.env) 保持一致。

```sh
sudo adduser --disabled-password --gecos "" codelab
sudo install -d -o codelab -g codelab -m 0750 /opt/codelab
sudo install -d -o codelab -g codelab -m 0700 \
  /var/lib/codelab /var/lib/codelab/data /var/lib/codelab/backups
grep '^codelab:' /etc/subuid /etc/subgid
sudo loginctl enable-linger codelab
sudo machinectl shell codelab@
```

检查 `/etc/subuid` 和 `/etc/subgid` 均为该账号分配了至少 65,536 个从属 ID。`enable-linger` 让用户级服务在注销后继续运行并可随系统启动。`machinectl shell` 会进入服务账号的登录会话，后续可用 `exit` 返回管理员账号。[Docker 登录会话排障](https://docs.docker.com/engine/security/rootless/troubleshoot/)

### 启用用户级 Docker

以下命令使用 `codelab` 身份。请确认 `whoami` 输出 `codelab`，`XDG_RUNTIME_DIR` 类似 `/run/user/1001`。

```sh
whoami
echo "$XDG_RUNTIME_DIR"
dockerd-rootless-setuptool.sh install
systemctl --user enable --now docker.service
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/docker.sock"
docker info --format '{{json .SecurityOptions}} {{.CgroupVersion}} {{.CgroupDriver}}'
cat "/sys/fs/cgroup/user.slice/user-$(id -u).slice/user@$(id -u).service/cgroup.controllers"
```

预期包含 `name=rootless`、cgroup 版本 `2` 和 `systemd` 驱动，控制器列表应包含 `cpu`、`memory`、`pids`。镜像构建和应用启动都使用这个账号的 Docker，后面执行 `docker` 命令时不要加 `sudo`。

<details>
<summary>控制器列表缺少 cpu、memory 或 pids 时如何处理</summary>

确认主机启用 cgroup v2。若缺少用户级委派，可参考 [Docker 的资源限制说明](https://docs.docker.com/engine/security/rootless/tips/#limiting-resources)，由管理员只为此账号的 systemd 用户服务增加配置。

```sh
unit="user@$(id -u codelab).service"
sudo install -d -m 0755 "/etc/systemd/system/$unit.d"
printf '[Service]\nDelegate=cpu cpuset io memory pids\n' \
  | sudo tee "/etc/systemd/system/$unit.d/codelab-delegate.conf"
sudo systemctl daemon-reload
```

在维护窗口重启该用户的服务管理器或重启主机。此操作会中断该账号下的运行任务。重新登录 `codelab` 后再次检查控制器，并执行下文的 `check-runner.sh`。

</details>

## 安装应用

### 拉取代码和依赖

在空的 `/opt/codelab` 中安装。以下以远端 `main` 为例，私有仓库需要先为服务账号配置只读仓库权限。不要把访问令牌嵌入仓库地址。**若要部署尚未合并的本地提交，跳过克隆，改用下方的源码包步骤。**

以 `codelab` 执行并记录提交号。

```sh
umask 077
git clone --branch main https://github.com/ZiiiHe1012/AiCodingPlatform.git /opt/codelab
git -C /opt/codelab rev-parse HEAD
```

<details>
<summary>用本地提交生成源码包，无需服务器访问 GitHub</summary>

在开发机上从项目根目录执行。确认当前提交已包含所需的 `dist/`、后端和 Dockerfile。`git archive` 只打包已提交的文件。记下完整提交号，源码包含教师评测材料，应限制访问。

```sh
umask 077
git status --short --branch
git rev-parse HEAD
git archive --format=tar.gz --output="$HOME/codelab-source.tar.gz" HEAD
```

将包通过受控渠道传到服务器的 `codelab` 家目录。以 `codelab` 解压到空的安装目录，保留源码包供后续回退。

```sh
umask 077
tar -xzf "$HOME/codelab-source.tar.gz" -C /opt/codelab
```

</details>

两种安装方式都在服务器上以 `codelab` 继续。

```sh
cd /opt/codelab
test -s dist/index.html
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r deploy/requirements.txt
python -m pip check
```

[生产依赖](../deploy/requirements.txt)包含 Flask 和 Waitress。若 `dist/index.html` 缺失或已改过前端，请先在构建机执行[前端构建](../README.md#前端开发与构建)，将同一版本的整个 `dist/` 连同后端部署。只复制静态资源会缺失登录、草稿和评测接口。

### 配置数据和账户

以下复制操作仅用于首次安装。已有安装应编辑原配置，避免覆盖数据库路径和额度。可用 `nano ~/.config/codelab.env` 修改配置，每行写一个 `KEY=VALUE`。

```sh
install -d -m 0700 ~/.config ~/.config/systemd/user
install -m 0600 deploy/codelab.env ~/.config/codelab.env
```

首次部署时，确认数据库和备份目录归服务账号所有。注册默认需要教师发放的邀请码。模板会暂停模型调用，需要 AI 时由管理员[设置每日额度](#模型与额度)。

<details>
<summary>查看 codelab.env 的全部 10 个配置项及模板值</summary>

#### 数据与评测

- `CODELAB_DATABASE` 默认为 `/var/lib/codelab/data/codelab.sqlite3`，保存账号、题库、草稿、考试、成绩和模型设置。
- `CODELAB_BACKUP_DIR` 默认为 `/var/lib/codelab/backups`，按数据库路径生成独立子目录。
- `CODELAB_RUNNER_IMAGE` 默认为 `codelab-runner:6`，供服务端完整验证和正式验收使用。
- `CODELAB_STUDENT_IMAGE` 默认为 `codelab-runner:6`，供独立本机运行器使用。

#### 注册和会话

- `CODELAB_INVITE_ONLY=1` 要求学生注册时提供有效邀请码，并自动将其加入对应班级。
- `CODELAB_HTTPS=1` 启用 Secure 会话 Cookie，生产入口始终开启。

#### 并发和额度

- `CODELAB_HTTP_THREADS=16` 设置 Waitress 请求线程数，范围 1–128。
- `CODELAB_WORKERS=2` 设置同时执行代码的任务数上限，范围 1–8。
- `CODELAB_MODEL_SLOTS=2` 设置并发模型请求数上限，范围 1–10。
- `CODELAB_MODEL_DAILY_CALL_LIMIT=0` 暂停模型调用，数据库中已保存的每日额度优先。

</details>

**每次新开终端执行管理命令前**，用 `codelab` 登录并运行下面这组命令。Flask 读取的是当前进程的环境变量，漏掉这一步可能会在仓库的 `instance/` 下操作另一份数据库。只加载自己维护、权限受限的配置文件。

```sh
cd /opt/codelab
source .venv/bin/activate
set -a
. "$HOME/.config/codelab.env"
set +a
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/docker.sock"
printf '数据库 %s\n备份目录 %s\n' "$CODELAB_DATABASE" "$CODELAB_BACKUP_DIR"
```

确认路径后，初始化 `admin` 和 `teacher` 的密码。每个密码 8–64 个字符，两者须不同，输入时不回显。已有自定义密码的内置账号不会被重置。

```sh
python -m flask --app app init-classroom
```

如需单独的教师账号，可执行 `python -m flask --app app create-user teacher_li --role teacher`，按提示输入显示名称和密码。普通学生通过网站注册。

### 构建并检查评测镜像

继续在已加载环境的 `codelab` 终端执行。构建需要访问基础镜像、APT、PyPI 和 npm 软件源。构建上下文必须指向 [backend/runner/](../backend/runner/)。ARM64 上部分旧版 Python 包需要从源码编译，首次构建会比直接安装预编译包耗时更长。

展开后的上游项目约占 1 GB，构建期间还要存放浏览器、Python 依赖和各层缓存。建议先为 Docker 预留 10 GiB 可用空间，另行估算学生数据、备份和回退镜像的空间。检查 Docker 数据目录所在分区，使用虚拟机时应在虚拟机内查看。

```sh
docker buildx version
df -h "$(docker info --format '{{.DockerRootDir}}')"
docker system df
docker build -t "$CODELAB_RUNNER_IMAGE" backend/runner
```

<details>
<summary>可选路径 · 在同架构的构建机上准备镜像，再导入课堂服务器</summary>

如果服务器下载依赖不便，或没有足够的构建缓存空间，可以跳过服务器上的 `docker build`。先在两台机器分别运行 `docker version --format '{{.Server.Os}}/{{.Server.Arch}}'` 核对平台。Apple 芯片 Mac 常用的 `linux/arm64` 镜像不能直接当作 `linux/amd64` 服务器的原生镜像使用。

构建机使用和服务器相同的代码版本。下面按默认镜像名[导出镜像](https://docs.docker.com/reference/cli/docker/image/save/)，归档放在仓库外。

```sh
docker build -t codelab-runner:6 backend/runner
docker image save codelab-runner:6 | gzip > "$HOME/codelab-runner-6.tar.gz"
gzip -t "$HOME/codelab-runner-6.tar.gz"
```

将归档通过受控渠道复制到服务器上 `codelab` 的家目录。以该账号加载服务环境后执行[导入命令](https://docs.docker.com/reference/cli/docker/image/load/)。

```sh
docker image load --input "$HOME/codelab-runner-6.tar.gz"
```

</details>

无论在本机构建还是导入镜像，都要在课堂服务器上验证实际运行环境。

```sh
docker image inspect "$CODELAB_RUNNER_IMAGE" --format '{{.Id}}'
sh deploy/check-runner.sh && echo "评测环境检查通过"
```

检查脚本使用本机镜像，实际启动容器验证 CPU、内存、进程数限制及运行入口。检查失败时先排查 Docker 用户、套接字、cgroup 委派及镜像内容，保留服务的启动前检查。并发量应根据真实题目压测调整，增加 HTTP 线程不会增加评测槽位。

## 启动服务

仍以 `codelab` 执行。仓库提供的是 **systemd 用户单元**，安装在服务账号的家目录。

```sh
install -m 0644 deploy/codelab.service ~/.config/systemd/user/codelab.service
systemctl --user daemon-reload
systemctl --user enable --now codelab.service
systemctl --user status codelab.service --no-pager
curl -fsS --retry 8 --retry-connrefused --retry-delay 2 http://127.0.0.1:4173/api/v1/health
```

期望服务为 `active (running)`，接口返回 `code` 为 `OK` 且 `data.status` 为 `ok`。该接口检查应用与数据库连通性，评测镜像和模型还需单独验收。服务仅信任同机 `127.0.0.1` 代理提供的 `X-Forwarded-Proto`，用户登录应通过下节的 HTTPS 地址。

## 配置 HTTPS

下列操作切换回**系统管理员**。如通过 `machinectl shell` 进入过服务账号，可先输入 `exit`。域名、公网 IP 和校园网方案三选一。

### 域名入口

确认域名的 A 记录指向此机，若有 AAAA 记录也应能通过 IPv6 访问。Caddy 使用[自动 HTTPS](https://caddyserver.com/docs/automatic-https)签发和续订证书。执行 `sudoedit /etc/caddy/Caddyfile`，把以下示例中的域名换成自己的。全新主机可替换默认欢迎页，已有站点请先备份原配置，再合并站点块。

```caddyfile
exam.example.edu {
    encode zstd gzip
    request_body {
        max_size 22MiB
    }
    reverse_proxy 127.0.0.1:4173
}
```

请将整个站点转发给 Flask，包括 `/api/`、`/settings/ai`、`/assets/` 和前端路由。保留原始 `Host` 和 HTTPS 协议标记，Caddy 的 [reverse_proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#defaults) 会为 HTTP 上游处理这些请求头。不要覆盖应用返回的跨源隔离响应头。

### 公网 IP 和校园网

- **仅有公网 IP** 时，使用 [Caddyfile](../deploy/Caddyfile)。把两处 `192.0.2.10` 都替换成实际公网 IP，再写入 `/etc/caddy/Caddyfile`。模板使用 ACME 的 [shortlived 证书配置](https://letsencrypt.org/docs/profiles/)，请使用支持该配置的 Caddy 版本，并确保续订时验证入口仍可访问。示例 IP 和内网地址不能直接用于公网签发。
- **校园网只允许外部访问 TCP 80** 时，使用 [campus/Caddyfile](../deploy/campus/Caddyfile) 和 [campus/haproxy.cfg](../deploy/campus/haproxy.cfg)。将 Caddy 模板中的所有示例 IP 改为实际公网 IP。由 HAProxy 占用 80，将 TLS 流量转给本机 443，普通 HTTP 和证书验证转给本机 8080。学生访问 `https://实际公网IP:80/login`，需保留 `https://` 和 `:80`。此方案要求网络允许 80 端口承载 TLS。

### 校验并加载

```sh
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
sudo systemctl status caddy --no-pager
```

仅校园网方案需要 HAProxy。确认已加载校园网专用 Caddyfile，Caddy 不再占用 80。执行 `sudo apt-get install -y haproxy`，将 [HAProxy 模板](../deploy/campus/haproxy.cfg)合并至 `/etc/haproxy/haproxy.cfg` 后校验并加载。

```sh
sudo haproxy -c -f /etc/haproxy/haproxy.cfg
sudo systemctl enable --now haproxy
sudo systemctl reload haproxy
```

## 上线验收

先从学生所在网络测试。将变量改成实际站点地址，不加末尾斜杠。证书检查应正常通过。

```sh
site=https://exam.example.edu
curl -fsS "$site/api/v1/health"
curl -fsS -D - -o /dev/null "$site/login" | grep -i '^cross-origin-'
```

登录页应包含 `Cross-Origin-Opener-Policy: same-origin` 和 `Cross-Origin-Embedder-Policy: credentialless`。在两个独立浏览器会话中完成一次小测。

- [ ] 管理员用新密码登录，在「运行监控」确认服务正常。如课程使用模型，先按下节配置额度。
- [ ] 教师创建测试班级，学生凭邀请码注册并入班。教师核对名单后，发布一份含 `E1002` 和 `E1015` 的短卷。
- [ ] 学生进入试卷总览，打开 `E1002`，执行「检查项目」。填写验证说明，等到「已同步到服务器」，切题后返回，确认内容仍在。
- [ ] 在 `E1015` 点「完整验证」，检查教师端是否收到任务并返回原仓测试输出。起始版本含缺陷，测试失败和「运行环境未就绪」要分开处理。
- [ ] 学生交卷，教师核对交卷状态。截止后处理待复核项目、发布成绩，学生确认能查看逐题得分和报告。
- [ ] 执行一次在线备份并恢复到新文件，确认能够读取。保留一份受控的异机备份。

### 模型与额度

管理员登录后进入「AI 服务设置」（`/settings/ai`），填写与 Chat Completions 兼容的**完整接口地址**、模型名和密钥，例如 `https://model.example.edu/v1/chat/completions`。外部接口使用 HTTPS，模型在同机回环地址时也支持 HTTP。密钥填入独立的密钥栏。接入外部服务前，确认课程允许向该服务发送相关代码和评阅材料。

| 限制 | 设置位置 | 数值 `0` 的含义 |
| --- | --- | --- |
| 全平台每日请求数 | 管理员的 AI 服务设置，按 UTC 日统计 | 暂停模型请求，部署模板初始值为 `0` |
| 单场班级考试调用次数、Token 数 | 教师组卷时分别设置 | 该项不限，仍受平台总额度约束 |

如需启用模型，请设定合适的非零平台额度并用测试账号验证。平台也可读取 `CODELAB_MODEL_URL`、`CODELAB_MODEL_NAME`、`CODELAB_MODEL_KEY` 作为初始配置。页面保存的模型配置和每日额度写入数据库并优先使用。可单独为编程助手启用 Astra，评分继续使用配置的评阅模型。

没有模型时仍可登录、建班、答题和运行代码检查。AI 助手和自动评阅依赖模型服务，未完成的评阅需在配置后重评或交教师处理。数据库、快照和配置可能含学生作答、身份信息和模型密钥，不要提交进 Git 或放在公开下载目录。

## 日常维护

用 `codelab` 账号操作。更改环境文件后重启服务。更改 systemd 单元时，还需先将新单元复制到 `~/.config/systemd/user/` 并执行 `systemctl --user daemon-reload`。

```sh
systemctl --user status codelab --no-pager
journalctl --user -u codelab -n 100 --no-pager
journalctl --user -u docker -n 50 --no-pager
```

在维护窗口按需使用 `systemctl --user restart codelab` 或 `systemctl --user stop codelab`。系统管理员可用 `sudo journalctl -u caddy -n 100 --no-pager` 查看 HTTPS 和证书日志。

## 备份与恢复

先以 `codelab` 登录并按[配置数据和账户](#配置数据和账户)加载实际服务环境。**备份前先确认 `CODELAB_DATABASE` 指向正在使用的文件。**

```sh
printf '%s\n' "$CODELAB_DATABASE"
test -s "$CODELAB_DATABASE" && python -m flask --app app backup
```

在线备份命令会打印完整快照路径。应保存此路径和相应的 Git 提交号。运行中的 SQLite 使用 WAL 模式，请使用备份命令生成一致快照。

| 文件 | 生成和保留方式 |
| --- | --- |
| `manual-*.sqlite3` | 手动完整快照，按课程保留策略自行管理 |
| `daily-*.sqlite3` | 每个 UTC 日生成基线，通常保留最近 7 份，仍被恢复点依赖的基线会额外保留 |
| `exam-*.cldelta` | 考试期间按 10 分钟时段记录增量，通常保留最近 24 小时，需与同日基线一起保存 |

**恢复演练**使用一个不存在的目标文件。按提示粘贴上一条命令打印的绝对路径，也可提供考试增量文件。以下命令不会切换正在运行的数据库。

```sh
read -r -p '快照绝对路径 ' snapshot
restored="/var/lib/codelab/data/recovered-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
python -m backend.backups restore "$snapshot" "$restored"
```

增量归档默认在同目录查找匹配的每日基线。基线在其他目录时，给 `restore` 加上 `--base /实际路径/daily-YYYYMMDD.sqlite3`。工具会校验数据库完整性，拒绝覆盖已有目标。恢复后的数据库会清除旧会话与编辑租约、撤销旧 API 凭证，本机运行器需重新配对。

**实际切换**前确认可以接受恢复点之后的数据差异，安排停写并备份当前库。执行 `systemctl --user stop codelab`，保留原库和配置，在 `~/.config/codelab.env` 中将 `CODELAB_DATABASE` 改为恢复文件的绝对路径。重新加载终端环境、执行 `systemctl --user start codelab`，核对登录、班级、考试和成绩。路径改变后，自动备份也会使用新的子目录。

## 更新与回退

避开考试和集中评测时段。在 `codelab` 会话重新加载[服务环境](#配置数据和账户)。以下示例适用于 Git 安装，检查当前分支为 `main`、工作区干净、远端版本符合预期。先记录提交和镜像，再备份。

**若使用源码包安装**，请跳过 Git 操作，按打包时记录的提交号标记旧镜像。完成数据库备份并停服后，保留旧安装目录，把新包解压到空的 `/opt/codelab`，重新创建并激活虚拟环境，再继续安装依赖、构建和验收。保留原来的 `~/.config/codelab.env` 和外部数据目录。

```sh
git status --short --branch
git fetch origin main
git log --oneline HEAD..origin/main
git rev-parse HEAD
docker image inspect "$CODELAB_RUNNER_IMAGE" --format '{{.Id}}'
python -m flask --app app backup
```

保留旧版程序、依赖、镜像和快照。停止所有使用该数据库的旧版 `serve`、`worker` 或生产进程。以下示例适用于当前模板的同名 v6 镜像和 Git 工作区。若任一步失败，暂停更新并检查原因。

```sh
systemctl --user stop codelab
docker tag "$CODELAB_RUNNER_IMAGE" "codelab-runner:before-$(git rev-parse --short HEAD)"
git merge --ff-only origin/main
python -m pip install -r deploy/requirements.txt
python -m pip check
test -s dist/index.html
docker build -t "$CODELAB_RUNNER_IMAGE" backend/runner
sh deploy/check-runner.sh
```

对比新版 `deploy/codelab.env` 和 `deploy/codelab.service`，按需合并变化，保留原数据库路径和本地配置。镜像版本变化时同步调整两个镜像变量、重新加载环境并检查新镜像。执行 `systemctl --user start codelab` 后重复[上线验收](#上线验收)。

回退时先停服，使用升级前记录的提交、依赖、镜像和对应的数据库快照，按[恢复流程](#备份与恢复)切换到新文件。现有考试继续使用发布时锁定的题目版本。更早版本遗留的个人容器可通过 `docker ps --filter label=io.codelab.workspace` 检查。旧容器正常运行满 8 小时后退出并自动回收。

## 常见问题

| 现象 | 先检查什么 |
| --- | --- |
| 一直看到启动画面，或刷新页面后 404 | 通过站点地址访问。确认 `dist/index.html` 存在、`/assets/codelab-backend.js` 可访问，并将前端路由也转发给 Flask。 |
| 服务启动失败或反向代理返回 502 | 查看用户服务日志，在同一账号和环境执行 `sh deploy/check-runner.sh`，确认已运行 `init-classroom` 且本机 4173 健康检查通过。 |
| 登录后又回到登录页，写入报 403 | 使用 HTTPS，核对浏览器地址与代理转发的协议、主机和端口一致，代理使用 `127.0.0.1:4173`。 |
| 登录后看不到原来的班级或数据 | 对比 `~/.config/codelab.env` 与终端的 `CODELAB_DATABASE`。若为空，管理命令可能在使用 `instance/` 下的本地库。 |
| 找不到镜像或资源限制检查失败 | 用 `codelab` 执行 `docker info` 和 `docker image inspect "$CODELAB_RUNNER_IMAGE"`。确认 `DOCKER_HOST`、rootless 标记、cgroup v2 和委派的控制器。 |
| 构建提示 `--mount` 不受支持 | 检查 `docker buildx version`，安装 Buildx 并启用 BuildKit。使用 Mac 上已有的 Lima 实例时可[在实例内构建](../README.md#准备评测镜像)。 |
| 构建时出现 `no space left on device` | 检查 Docker 所在分区的 `df -h` 和 `df -i`，以及 `docker system df`。先确认镜像、卷和缓存的用途，避免误删仍需保留的数据或回退版本。 |
| 依赖时间的测试偶发失败，例如 Django 缓存过期用例 | 在运行 Docker 的 Linux 主机内检查 `timedatectl status`。使用虚拟机时，对比宿主机与虚拟机的时间，查看是否有频繁校时或休眠记录。待时钟稳定后用原始用例复验。 |
| 题包导入返回 413 | 检查反向代理的请求体限制。应用请求上限为 22 MiB，ZIP 题包本身不得超过 20 MiB。 |
| 能访问页面，任务一直排队或考试没有按时结束 | 确认启动的是 `serve-production`，在「运行监控」检查队列、执行槽位和失败原因，并检查服务器时间。 |
| AI 暂不可用或试卷待复核 | 核对模型完整接口、密钥、平台日额度和考试剩余额度。原仓题和课程缩编题的正式班级答卷本身也需要人工复核。 |
