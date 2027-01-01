# <img src="source/public/codelab.svg" alt="" width="30" height="30"> AiCodingPlatform

**CodeLab 是面向软件工程课程的在线编程练习与考试平台。** 教师用真实项目出题，学生在浏览器里读代码、修复缺陷、补写测试。交卷后，教师可以结合代码差异、运行结果和解题说明复核成绩。

[本地启动](#本地启动) · [Web 容器部署](docs/web-container.md) · [宿主机部署](docs/installation.md) · [第一次开课](#第一次开课) · [前端开发](#前端开发)

![试卷总览显示剩余时间、各题分值、作答进度和继续作答入口](docs/images/exam-overview.png)

## 项目介绍

- **学生**可以在题库练习或参加班级考试。切题时保留草稿，成绩发布后可查看逐题得分和反馈。
- **教师**可以创建班级、导入题目、按权重组卷，设定 AI 辅助范围和额度，跟踪交卷情况并发布成绩。
- **管理员**负责账号权限、模型配置、评测队列和操作审计。

平台内置 **36 道工程题**，包括 12 道基础题、2 道课程缩编题和 22 道来自 [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) 的原仓题，覆盖 Django、pytest、SymPy 等项目。[查看题目来源与许可](backend/runner/upstream/SOURCES.md)

以 `E1015` 为例，学生需要查明 pytest 为什么漏掉了一个基类的标记。在同一个工作台里就能浏览源码、运行测试、预览 AI 建议的改动，并记录验证结果。

![E1015 作答工作台，左侧是题目与文件树，中间是代码编辑器，右侧是 AI 助手](docs/images/workspace.png)

## 本地启动

准备 Python 3.11 或 3.12。仓库已包含前端构建结果。已有源码时，在项目根目录从第三行开始执行。

```sh
git clone --branch main https://github.com/ZiiiHe1012/AiCodingPlatform.git
cd AiCodingPlatform
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m flask --app app init-classroom
python -m flask --app app serve
```

Windows 命令提示符中，创建和激活环境分别用 `py -3 -m venv .venv` 和 `.venv\Scripts\activate.bat`。

首次运行时按提示为 `admin` 和 `teacher` 设置不同的密码。打开 [本机登录页](http://127.0.0.1:4173/login)，用 `teacher` 登录。下次启动只需激活虚拟环境，执行最后一行命令。

第一次体验可以在「探索题库」搜索 `E1002`，打开「订单回调」并点击「检查项目」。初始代码有意保留了缺陷，可以从失败的测试入手。

### 准备评测镜像

基础题可以在浏览器中检查。原仓题的「完整验证」和正式评分需要在运行 Flask 的机器上安装带 Buildx 的 Docker，从项目根目录构建一次镜像。学生只需浏览器。

```sh
docker build -t codelab-runner:6 backend/runner
```

Mac 上已有 `codelab-exam` 虚拟机时，先运行 `limactl start codelab-exam`，再在构建镜像和启动 Flask 的终端执行 `export DOCKER_HOST="unix://$HOME/.lima/codelab-exam/sock/docker.sock"`。

## 第一次开课

1. 教师在「我的班级」创建班级，把邀请码发给学生。学生注册或加入班级后，教师核对名单。
2. 教师在「考试中心」选题、设置权重和时间，确认 AI 使用规则后发布试卷。使用 AI 前，管理员需在「AI 服务设置」配置模型、密钥和每日额度。
3. 学生从「试卷总览」进入各题作答，确认草稿已同步后交卷。教师复核并发布成绩，学生在「学习记录」查看报告。

报告从需求达成、健壮性与安全、代码质量、工程设计、验证与测试、分析与 AI 协作六个维度给出反馈。原仓题和课程缩编题的班级考试答卷需要教师复核。

## 前端开发

前端使用 Vue 3、TypeScript 和 Monaco，后端使用 Flask 和 SQLite。保持本地后端运行，在另一个终端使用 Node.js 22.12+ 执行以下命令。

```sh
cd source
npm ci
npm run dev
```

打开 Vite 显示的地址，通常为 [http://127.0.0.1:5173](http://127.0.0.1:5173)。在 `source/` 执行 `npm run build` 会重建根目录的 `dist/`。请通过服务地址访问，直接打开 `index.html` 无法连接后端。

<details>
<summary>开发测试与第三方许可</summary>

在仓库根目录、已激活的 Python 环境中执行。浏览器测试还需要 Chrome、Playwright 和已安装的前端依赖。

```sh
python -m unittest discover -s test -p "test_*.py"
python -m pip install playwright
python -m unittest discover -s test -p "browser_*.py"
```

AI 助手的改动预览和上下文裁剪参考了 dsh 的[差异分块](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/fs/tool-fs/src/diff.ts)与[上下文裁剪](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/compaction/compaction-basic/src/recent-messages.ts)。[第三方许可](source/public/DSH-LICENSE.txt)

</details>
