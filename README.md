# AiCodingPlatform

教师在网页发布工程题、设定AI辅助强度并复核成绩。学生打开答题网页，浏览器在本机执行普通题的公开测试、终端命令和网页预览。Flask保存草稿、接入模型并组织评分，正式交卷的隐藏用例在教师端的独立容器中重跑。

## 教师启动平台

在项目根目录运行。macOS或Linux使用终端；Windows可打开命令提示符。

| | macOS / Linux | Windows（CMD） |
|---|---|---|
| 创建环境 | `python3 -m venv .venv` | `py -3 -m venv .venv` |
| 激活 | `source .venv/bin/activate` | `.venv\Scripts\activate.bat` |

```sh
python -m pip install -r requirements.txt
python -m flask --app app serve
```

在本机打开 http://127.0.0.1:4173 。交付包已含前端构建结果。教师端的Docker用于正式评分和原仓题完整验证，在同一台机器上运行 `docker build -t codelab-runner:4 backend/runner`。已使用本项目Lima实例的Mac需先执行 `limactl start codelab-exam`，再在启动Flask的终端执行 `export DOCKER_HOST="unix://$HOME/.lima/codelab-exam/sock/docker.sock"`。使用Docker Desktop的电脑直接使用其Linux容器引擎。

### 从旧版服务端个人容器升级

先停止同一数据库的所有旧版 `serve` 和 `worker` 进程，再启动新版。旧版创建的考试容器带有 `io.codelab.workspace` 标签，以 `/bin/sleep 8h` 运行。Docker 正常运行时，容器自启动起满八小时退出，由 `--rm` 自动回收。管理员可在原服务端执行 `docker ps --filter label=io.codelab.workspace` 查看剩余容器。

## 学生打开答题网页

1. 用桌面Chrome或Edge打开教师提供的网址，登录并选择题目，或在考试详情点「进入考试」。答题工作台会在独立大窗口打开，原页面仍保留。本机演示使用上面的回环地址；多台电脑上课时使用课堂网站的HTTPS地址。
2. 修改代码后点「检查项目」。普通Python题通过Pyodide运行真正的pytest；内置Node.js、TypeScript和Vue题在浏览器中执行公开用例。运行所需的课程资源随网站交付，浏览器首次运行时自动加载。
3. 点「个人沙箱」打开命令终端。按Enter执行命令，用上下方向键查看历史命令，输入 `cls` 清屏。有网页入口的题可以点「构建网页预览」打开另一个大窗口，直接点击和输入；改动后点「重新构建」。浏览器阻止弹窗时，终端和预览会在当前页面全屏显示。练习页另有「启动Vite服务」，使用联网的WebContainers工具链安装项目依赖并运行Vite；内置题的常规预览与测试只从课堂站点加载资源。考试页使用离线课程工具。草稿照常同步到Flask。
4. 标有「原仓实战」的两道题依赖固定的Linux版本。点「完整验证」才将当前代码排入教师端队列，运行该题的公开测试。浏览器返回的日志只用于调试；正式得分依据教师端重跑的隐藏测试及人工复核。

教师让多台电脑访问本地服务时，可执行 `python -m flask --app app serve --host 0.0.0.0`，在HTTPS入口转发到Flask。保留Flask返回的COOP和COEP响应头，以便浏览器启用跨源隔离。向全班开放前，按启动提示修改演示账号密码。

## AI与难题

- **教师或管理员**在「AI服务设置」选择低、中、高档，教师还可在组卷时为单场考试设置更低的上限。低档只分析，中档以指导为主、必要时提出局部修改，高档允许整文件修改建议。学生在工作台预览并应用建议。
- **题库**保留原有12题。用标签「原仓实战」可找到pytest和SymPy的两道SWE-bench Verified原题。「SWE-bench」标签下另有对应的两道课程改编题。原题附固定基线、原仓链接、许可证和可重跑的回归测试。完整验证会把当前作答叠加到固定版本的原仓源码中运行。
- **人工复核**覆盖四道新题。学生填写独立诊断、方案取舍和验证证据，教师在成绩页对照最终交卷快照复核。学生设备的公开测试结果只作为调试反馈。考试到时仍会封存已保存的作答。

完整源码包供课程团队使用，包含教师评分材料。考生通过答题网页获取公开项目和浏览器运行时。隐藏用例与评分参考保存在教师端。

## 运行测试

```sh
python -m unittest discover -s test -p "test_*.py"
```

实跑四道新题的公开测试和教师端隐藏用例时，先构建上述v4镜像，再将 `CODELAB_VERIFY_UPSTREAM` 设为 `1`，并将 `CODELAB_STUDENT_IMAGE` 和 `CODELAB_RUNNER_IMAGE` 均设为本机已有的v4镜像名，运行 `python -m unittest -v test.test_upstream_exams`。浏览器验收另需安装Google Chrome和Python包 `playwright`，在项目根目录运行 `python -m unittest -v test.browser_flow test.browser_python test.browser_workspace_window test.browser_windows`。JavaScript运行时的独立浏览器用例还需要Node.js，先在 `source` 下执行 `npm ci`，再回到项目根目录运行 `python -m unittest -v test.browser_javascript`。
