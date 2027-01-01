# CodeLab 服务器部署

需要将 Web 主服务和评测环境都放入容器时，请按 [Web 容器部署](web-container.md) 操作。以下保留原有宿主机安装方式，两种方式只能有一个实例处理同一套考试数据。

只在自己电脑上体验，请看 [本地启动](../README.md#本地启动)。下面以一台全新的 Ubuntu 24.04 服务器为例。已有部署请先备份数据库，保留原配置，不要重复初始化。

**开始前**，准备域名或公网 IP，开放 TCP 80 和 443。按官方说明安装 [Docker Engine](https://docs.docker.com/engine/install/ubuntu/)（含 Buildx 和 `docker-ce-rootless-extras`）和 [Caddy](https://caddyserver.com/docs/install)。仓库已包含前端，服务器无需安装 Node.js。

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

## 2. 安装应用

接下来用 `codelab` 执行。若已将源码包放在该账号的家目录，将 `git clone` 那一行换成 `tar -xzf ~/codelab-source.tar.gz -C /opt/codelab`。

```sh
umask 077
git clone --branch main https://github.com/ZiiiHe1012/AiCodingPlatform.git /opt/codelab
cd /opt/codelab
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

## 3. 启动服务

在同一终端启用 [rootless Docker](https://docs.docker.com/engine/security/rootless/)，构建评测镜像并启动平台。首次构建需要下载依赖，建议为 Docker 留出至少 10 GiB 空间。

```sh
dockerd-rootless-setuptool.sh install
systemctl --user enable --now docker
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/docker.sock"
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
