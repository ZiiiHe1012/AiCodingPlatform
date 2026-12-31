# <img src="source/public/codelab.svg" alt="" width="30" height="30"> AiCodingPlatform

**CodeLab 是面向软件工程课程的在线编程练习与考试平台。** 教师用真实工程组织考试，学生在浏览器里阅读源码、修改代码、补写测试，提交时说明自己的判断和验证过程。教师结合自动验收结果、代码变更和学生的说明复核成绩。

[本地启动](#本地启动) · [课堂部署](docs/installation.md) · [开课](#第一次开课) · [评分](#评分方式) · [构建](#前端开发与构建) · [测试](#运行测试)

![班级考试的试卷总览，显示剩余时间、作答进度、每题分值及继续作答入口](docs/images/exam-overview.png)

## 项目介绍

一场考试可以同时包含订单服务的库存缺陷、Vue 搜索框的异步问题和 pytest 的多重继承问题。学生从试卷总览进入任意一道题，切题时保留草稿。成绩发布后，同一张试卷会显示总分与各题得分。

- **学生**可以按技术栈、难度和任务类型筛题，在多文件工作台运行检查、恢复历史版本，也可以用私有题库组织个人模拟。
- **教师**可以创建班级、导入 ZIP 题包、按权重组卷，设定 AI 使用规则，跟踪保存和交卷状态，复核并发布成绩。
- **管理员**负责账号与权限、操作审计、运行队列、模型服务和平台额度。

**内置 36 道工程题**，其中有 12 道基础题、2 道课程缩编题和 22 道来自 [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) 的原仓题。原仓题使用上游项目的固定版本，覆盖 Django、pytest、SymPy、Sphinx 和 xarray。每题至少有一万行可编辑源码，统计时排除了测试、注释、空行与文档字符串。[查看题目来源、版本和许可](backend/runner/upstream/SOURCES.md)

以 `E1015` 为例，学生要查明 pytest 为什么会漏掉一个基类的标记。左侧列出任务和验收标准，中间可以沿着文件树追踪实现，右侧助手按本场规则给出建议。学生可以先预览差异，再决定应用哪些改动。

![E1015 作答工作台，展示 pytest 源码、验收要求、AI 辅助档位和本场额度](docs/images/workspace.png)

## 本地启动

| 目标 | 需要准备 | 入口 |
| --- | --- | --- |
| 体验题库、组卷、编辑代码，运行基础题的浏览器检查 | Git、Python 3.11 或 3.12、桌面 Chrome 或 Edge | [启动应用](#启动应用) |
| 运行原仓题完整验证、正式提交的隐藏用例 | 上述环境和支持 Linux 容器的 Docker | [准备评测镜像](#准备评测镜像) |
| 修改 Vue 页面或重新生成 `dist/` | 再安装 Node.js 22.12+ 和 npm | [前端开发与构建](#前端开发与构建) |
| 让班级通过 HTTPS 访问 | Linux、用户级 systemd、rootless Docker、Caddy | [服务器部署指南](docs/installation.md) |

### 启动应用

仓库包含已构建的 [dist/](dist/)。本地体验只需启动 Python 服务，首次启动会自动创建 SQLite 数据库。已有源码的用户可直接进入含 `app.py` 的项目根目录。

```sh
git clone --branch main https://github.com/ZiiiHe1012/AiCodingPlatform.git
cd AiCodingPlatform
```

在 macOS 或 Linux 上创建并激活虚拟环境。先确认 `python3` 指向上表中的版本，如有多个版本，可把它换成 `python3.11` 或 `python3.12`。

```sh
python3 --version
python3 -m venv .venv
source .venv/bin/activate
```

<details>
<summary>Windows 命令提示符（CMD）</summary>

已安装 Python 3.12 时运行下面两行。使用 3.11 时将 `-3.12` 换为 `-3.11`。

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
```

</details>

在已激活的环境中执行以下命令。首次运行 `init-classroom` 时，按提示为 `admin` 和 `teacher` 分别设置不同的密码，每个密码为 8–64 个字符。已初始化过的数据库会保留原密码。

```sh
python -m pip install -r requirements.txt
python -m flask --app app init-classroom
python -m flask --app app serve
```

1. 打开 [本机登录页](http://127.0.0.1:4173/login)，用 `teacher` 和刚设置的密码登录。另开隐私窗口可注册学生账号。默认本地配置允许直接注册。
2. 在「探索题库」搜索 `E1002`，进入「订单回调」并点「检查项目」。初始代码有意保留了缺陷，看到失败的测试及输出就说明浏览器运行环境已经工作。
3. 如页面未打开，先访问 [健康检查](http://127.0.0.1:4173/api/v1/health)。正常响应包含 `"data":{"status":"ok"}`。请通过 HTTP 地址访问，直接双击 `index.html` 无法启动后端。

按 `Ctrl+C` 停止服务。下次进入仓库、激活环境后，只需执行 `python -m flask --app app serve`。本地数据默认位于 `instance/codelab.sqlite3`，自动备份位于 `instance/backups/`。如 4173 已被占用，可执行 `python -m flask --app app serve --port 4174` 并改用对应地址。前端开发代理默认仍连接 4173。

### 准备评测镜像

基础 Python 和网页题可以在浏览器中检查或预览。原仓题的「完整验证」和正式评分用到教师端的 Docker。学生使用网页答题无需安装 Docker 或下载仓库。

在**运行 Flask 的机器**上启动 Docker，从项目根目录构建 v6 镜像。Dockerfile 需要 [BuildKit](https://docs.docker.com/build/buildkit/)，首次构建会下载依赖。Docker Desktop 使用 Linux 容器。使用已有 Lima 实例的 Mac 用户请先看下方说明。

```sh
docker info
docker buildx version
docker build -t codelab-runner:6 backend/runner
docker image inspect codelab-runner:6 --format "{{.Id}}"
```

<details>
<summary>macOS 已有 codelab-exam Lima 实例</summary>

如果实例没有运行，先执行 `limactl start codelab-exam`。在构建和启动 Flask 的终端分别设置 Docker 地址，保证两者使用同一守护进程。

```sh
export DOCKER_HOST="unix://$HOME/.lima/codelab-exam/sock/docker.sock"
docker info
```

若宿主机缺少 Buildx，而实例中 `limactl shell codelab-exam docker buildx version` 可用，可从项目根目录把构建上下文交给实例内的 Docker。

```sh
COPYFILE_DISABLE=1 tar --format=ustar -C backend/runner --exclude __pycache__ --exclude '*.pyc' -czf - . \
  | limactl shell codelab-exam docker build -t codelab-runner:6 -
```

</details>

重启 `serve`，打开 `E1015` 并点「完整验证」。服务端把当前代码叠加到对应仓库，在一次性容器里运行公开用例和学生测试。看到原仓测试输出后，再根据失败位置修改代码。交卷时隐藏用例会在独立容器中重新运行。

> **向班级开放前请完成 [Linux 课堂部署](docs/installation.md)。** 生产入口由 Caddy 提供 HTTPS，Waitress 只监听本机 4173。完整仓库含教师评分材料，学生只需获得站点地址和本班邀请码。

## 第一次开课

1. **教师建班。** 在「我的班级」创建班级，单独发放邀请码。学生注册时填写邀请码，已有账号可在「我的班级」加入。核对成员后再发布考试，发布时系统会锁定参加考试的学生名单和题目版本。
2. **按需设置 AI 规则。** 管理员在「AI 服务设置」填写模型接口、名称和密钥。教师或管理员可选择低档分析、中档指导、高档代码修改建议，教师可进一步限制单场考试的档位、上下文、调用次数和 Token 额度。班级考试的两项额度默认不限，平台每日上限仍生效。[查看配置优先级](docs/installation.md#模型与额度)
3. **发布试卷。** 在「考试中心」创建班级考试，选择题目并分配权重，合计 100%。定时考试使用固定起止时间。选「发布后立即开始」时，保存草稿不会开始计时，确认发布才开始倒计时。
4. **学生作答。** 阅读并确认规则，从「试卷总览」选择题目。工作台通常在新窗口打开，若浏览器拦截弹窗则在当前页打开。补写测试并记录独立诊断、方案取舍和验证证据。留意「已同步到服务器」提示，「提交项目」针对当前题，「交卷」结束整场考试。
5. **复核与发布。** 教师可在考试详情跟踪在线、已保存和已交卷的学生。到时服务器封存已保存的作答。考试结束后处理待复核项、发布成绩，学生可在「学习记录」查看报告。

<details>
<summary>如何续答或重新开始</summary>

再次打开有草稿的题目，可选「继续作答」或「从头开始」。默认只重置本题，多题考试还可选择重做整卷。重做会恢复初始代码、清空验证说明和 AI 对话，旧作答可从各题的「草稿历史」恢复。重做不会延长时间、返还额度或删除提交记录。

</details>

## 评分方式

每题单独设置六个维度的权重，作答页的「评分量规」列出判据，成绩报告展示得分和依据。

| 维度 | 评阅依据 |
| --- | --- |
| D1 需求达成 | 功能验收结果，原仓题考察原先失败的用例能修复多少 |
| D2 健壮性与安全 | 边界和异常用例，原仓题考察原先通过的用例能保留多少 |
| D3 代码质量 | 具体改动的可读性和可维护性 |
| D4 工程设计 | 设计选择、职责划分和改动范围 |
| D5 验证与测试 | 学生补写的测试能否区分正确和错误行为 |
| D6 分析与 AI 协作 | 独立诊断、方案取舍、验证说明和项目文档，未使用 AI 不扣分 |

普通题的 D1、D2 按相应验收组的通过比例计算。原仓题 v1.2 分别运行初始版和提交版，计算修复率（F2P）与回归保持率（P2P）。两次都跳过的用例单列并交教师确认。课程缩编题和原仓题的班级考试正式答卷需要教师复核。缺少评阅模型时，涉及模型的维度需要配置后重评或人工处理。

## 前端开发与构建

在第一个终端保持 `python -m flask --app app serve` 运行。在第二个终端从项目根目录进入 [source/](source/)。下列流程使用 Node.js 22.12 或更高版本，例如 Node.js 24。

```sh
cd source
node --version
npm ci
npm run dev
```

打开 Vite 打印的地址，通常是 [http://127.0.0.1:5173](http://127.0.0.1:5173)。[代理配置](source/vite.config.ts)将 API、AI 设置页、Python 运行时和后端脚本转发到 `127.0.0.1:4173`。页面开发用 5173，检查构建结果用 4173。

停止 Vite 后在 `source/` 执行以下命令。构建会先运行 `vue-tsc -b`，再由 Vite **清空并重建**根目录的 `dist/`。不要将用户数据或人工维护的文件放在此目录中。

```sh
npm run build
cd ..
git status --short
```

### 代码结构

| 路径 | 职责 |
| --- | --- |
| [source/src/](source/src/) | Vue 3、TypeScript、Element Plus、Monaco 编辑器和浏览器运行时 |
| [app.py](app.py) · [backend/](backend/) | Flask 页面和 API、账号权限、题库、考试时钟、SQLite 存储及后台任务 |
| [backend/practice/](backend/practice/) · [backend/curriculum/](backend/curriculum/) | 基础题、课程缩编题、原仓题和教师评测材料 |
| [backend/runner/](backend/runner/) | Docker 镜像、上游项目归档、运行和评分入口 |
| [deploy/](deploy/) · [test/](test/) | 服务配置、部署检查、后端与浏览器回归测试 |

[助手工作流](backend/harness.py)负责对话和上下文管理，[文件工具](backend/agent_tools.py)在授权文件的工作副本上操作。中断恢复会复用已记录的模型回复和公开测试结果。改动预览和上下文裁剪分别参考 dsh 的[差异分块](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/fs/tool-fs/src/diff.ts)与[上下文裁剪](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/compaction/compaction-basic/src/recent-messages.ts)，无需安装 dsh CLI。[第三方许可](source/public/DSH-LICENSE.txt)

## 运行测试

从仓库根目录、已激活的虚拟环境执行。测试使用独立数据库。

**后端测试**默认跳过需要显式启用的原仓 Docker 集成用例。

```sh
python -m unittest discover -s test -p "test_*.py"
```

**浏览器测试**需要安装 Google Chrome、Python 版 Playwright，并已在 `source/` 执行 `npm ci`。JavaScript 运行时用例会调用 Node.js。

```sh
python -m pip install playwright
python -m unittest discover -s test -p "browser_*.py"
```

**原仓题集成测试**会用 v6 镜像实跑公开用例和教师端隐藏用例，耗时较长。以下命令适用于 macOS 和 Linux。在当前终端先确认 Docker 能找到该镜像，建议与镜像构建和其他耗时测试分开运行。

```sh
CODELAB_VERIFY_UPSTREAM=1 \
CODELAB_STUDENT_IMAGE=codelab-runner:6 \
CODELAB_RUNNER_IMAGE=codelab-runner:6 \
python -m unittest -v test.test_upstream_exams test.test_full_check
```

初始版和参考修复版均缺少可选依赖的子用例会标为 `skipped`。若有 `ERROR` 或 `FAIL`，先看第一处异常及对应题号，确认容器启动、资源限制和超时情况。

服务器维护请查阅[部署与验收](docs/installation.md)、[备份与恢复](docs/installation.md#备份与恢复)、[更新与回退](docs/installation.md#更新与回退)和[常见问题](docs/installation.md#常见问题)。
