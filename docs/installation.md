# CodeLab 服务器部署

只在自己电脑上体验，请看 [本地启动](../README.md#本地启动)。下面以一台全新的 Ubuntu 24.04 服务器为例。已有课堂请先备份，按[迁移说明](web-container.md#3-迁移已有课堂)操作，不要重复初始化。

**开始前**，准备域名或公网 IP，开放 TCP 80 和 443。按官方说明安装 [Docker Engine](https://docs.docker.com/engine/install/ubuntu/)（含 Buildx、Compose 插件和 `docker-ce-rootless-extras`）和 [Caddy](https://caddyserver.com/docs/install)。仓库已包含前端，服务器无需安装 Node.js。

## 1. 准备账号

用有 `sudo` 权限的账号执行。最后一条命令会切换到专门运行平台的 `codelab` 账号。

```sh
sudo apt-get update
sudo apt-get install -y git python3-venv curl uidmap dbus-user-session systemd-container slirp4netns
sudo adduser --disabled-password --gecos "" codelab
sudo install -d -o codelab -g codelab -m 0750 /opt/codelab
sudo install -d -o codelab -g codelab -m 0700 /var/lib/codelab /var/lib/codelab/data /var/lib/codelab/backups
sudo loginctl enable-linger codelab
sudo machinectl shell codelab@
```

## 2. 准备代码和 Docker

接下来用 `codelab` 获取代码并启用 [rootless Docker](https://docs.docker.com/engine/security/rootless/)。若已将源码包放在该账号的家目录，将 `git clone` 那一行换成 `tar -xzf ~/codelab-source.tar.gz -C /opt/codelab`。

```sh
umask 077
git clone --branch main https://github.com/ZiiiHe1012/AiCodingPlatform.git /opt/codelab
cd /opt/codelab
dockerd-rootless-setuptool.sh install
systemctl --user enable --now docker
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/docker.sock"
```

## 3. 启动服务

在同一终端选择一种方式启动 Web 服务。首次构建评测镜像需要下载依赖，建议为 Docker 预留至少 10 GiB 空间。

### Web 容器部署

`init` 仅在首次部署时执行，按提示为 `admin` 和 `teacher` 设置不同的密码。

```sh
docker build -t codelab-runner:6 backend/runner
deploy/web.sh build
deploy/web.sh init
deploy/web.sh up
curl -fsS http://127.0.0.1:4173/api/v1/health
```

看到 `"status":"ok"` 后直接进入[第 4 步](#4-配置-https)。若提示无法共享宿主机网络，按[本机转发配置](web-container.md#11-宿主机和容器的回环地址互不连通时)操作。

### 宿主机部署

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r deploy/requirements.txt
install -d -m 0700 ~/.config/systemd/user
install -m 0600 deploy/codelab.env ~/.config/codelab.env
set -a
. ~/.config/codelab.env
set +a
.venv/bin/python -m flask --app app init-classroom
```

按提示为管理员 `admin` 和教师 `teacher` 设置不同的密码。[默认配置](../deploy/codelab.env)将数据库和备份保存在 `/var/lib/codelab/`，与代码分开。

```sh
docker build -t "$CODELAB_RUNNER_IMAGE" backend/runner
install -m 0644 deploy/codelab.service ~/.config/systemd/user/codelab.service
systemctl --user daemon-reload
systemctl --user enable --now codelab
curl -fsS --retry 8 --retry-connrefused --retry-delay 2 http://127.0.0.1:4173/api/v1/health
```

看到 `"status":"ok"` 就可以继续。若启动失败，运行 `journalctl --user -u codelab -n 50 --no-pager` 查看原因。服务会自动[检查评测镜像和资源限制](../deploy/check-runner.sh)，并启动考试计时和评测队列。

## 4. 配置 HTTPS

输入 `exit` 回到管理员账号。执行 `sudoedit /etc/caddy/Caddyfile`，把默认欢迎页替换成下面的配置。将 `exam.example.edu` 换成已指向服务器的域名。

```caddyfile
exam.example.edu {
    reverse_proxy 127.0.0.1:4173
}
```

如果只有公网 IP，改用[仓库里的 IP 配置](../deploy/Caddyfile)，将两处 `192.0.2.10` 换成实际公网 IP。保存后检查并加载配置。

```sh
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
```

用浏览器访问站点的 `/login`，例如 `https://exam.example.edu/login`。用 `teacher` 登录并[创建班级](../README.md#第一次开课)。学生通过邀请码注册。先用学生账号打开 `E1015`，点击「完整验证」，确认能看到测试输出。

**需要 AI 时**，用 `admin` 进入「AI 服务设置」，填写模型接口、模型名和密钥，将每日额度从 `0` 改为允许的次数。默认配置暂停模型调用。
