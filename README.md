# AiCodingPlatform

教师在网页发布工程题、设定AI辅助强度并复核成绩。学生在网页打开独立的代码工作区，点击「完整验证」即可在教师端的隔离环境运行原仓测试。Flask保存草稿、接入模型并组织评分，正式交卷的隐藏用例在教师端的独立容器中重跑。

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

在本机打开 http://127.0.0.1:4173 。交付包已含前端构建结果。教师端的Docker用于正式评分和原仓题完整验证，在同一台机器上运行 `docker build -t codelab-runner:6 backend/runner`。已使用本项目Lima实例的Mac需先执行 `limactl start codelab-exam`，再在启动Flask的终端执行 `export DOCKER_HOST="unix://$HOME/.lima/codelab-exam/sock/docker.sock"`。使用Docker Desktop的电脑直接使用其Linux容器引擎。

### 从旧版服务端个人容器升级

先停止同一数据库的所有旧版 `serve` 和 `worker` 进程，再启动新版。旧版创建的考试容器带有 `io.codelab.workspace` 标签，以 `/bin/sleep 8h` 运行。Docker 正常运行时，容器自启动起满八小时退出，由 `--rm` 自动回收。管理员可在原服务端执行 `docker ps --filter label=io.codelab.workspace` 查看剩余容器。

## 教师发布考试

先在「我的班级」创建班级，邀请学生加入。进入「创建班级考试」，选择班级、题目和权重，设置本场AI强度和额度。班级考试的调用次数与Token额度默认无上限，教师可以分别设限，平台每日额度仍然生效。定时考试使用固定的起止时间。选择「发布后立即开始」时按分钟设置时长，保存草稿不会开始计时，服务器从确认发布时起计算截止时间。

考试详情显示在线、已保存和已交卷的学生。截止后进入「成绩与复核」，处理待复核项目后发布成绩。学生在「学习记录」查看六维报告。

## 学生打开答题网页

1. 用桌面Chrome或Edge打开教师提供的网址，登录并选择题目，或在考试详情点「进入考试」。答题工作台会在独立大窗口打开，原页面仍保留。本机演示使用上面的回环地址；多台电脑上课时使用课堂网站的HTTPS地址。
2. 从题库按项目筛选，打开题目，在真实源码中定位问题并补写测试。个人沙箱按屏幕可用区域打开，浏览器拦截弹窗时会在当前页面铺满显示。
3. 在编辑器或个人沙箱点击「完整验证」。教师端会创建一次性容器，把当前代码叠加到对应的完整源码中，执行固定公开用例和学生测试。学生无需安装Docker或下载仓库。原始版本含待修复缺陷，先观察失败位置再验证改动。
4. 填写独立诊断、方案取舍和验证证据，提交后由教师端独立执行固定验收。草稿按改动保存，刷新和恢复历史版本时还原完整文件。普通Python和网页题支持浏览器内测试与预览。

再次进入有草稿的题目，可选「继续作答」或「从头开始」。考试会定位到上次作答的题目。重做时默认只重置本题，多题考试也可选择重做整卷。确认后代码恢复到初始版本，验证说明和AI对话清空。原作答可在各题的「草稿历史」恢复。重做不延长考试时间，不返还额度，也不删除提交记录。

教师让多台电脑访问本地服务时，可执行 `python -m flask --app app serve --host 0.0.0.0`，在HTTPS入口转发到Flask。保留Flask返回的COOP和COEP响应头，以便浏览器启用跨源隔离。向全班开放前，按启动提示修改演示账号密码。

## AI与难题

- **教师或管理员**在「AI服务设置」选择低、中、高档，教师还可在组卷时为单场考试设置更低的上限。低档只分析，中档以指导为主、必要时提出局部修改，高档允许整文件修改建议。学生在工作台预览并应用建议。
- **题库**共39道题，包括12道基础题、2道课程缩编题、3道原创工程练习和22道[SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified)原仓题，覆盖Django、pytest、SymPy、Sphinx和xarray。这22道原仓题每题可编辑源码至少一万行，未计入文档字符串、空行、注释和测试。来源、许可和统计详见[题目清单](backend/runner/upstream/SOURCES.md)。
- **人工复核**覆盖原仓题和课程缩编题的正式交卷。评阅模型读取学生改动及相邻代码，引用的行号对应实际作答。教师核对独立诊断、设计取舍和验证结果。考试到时仍会封存已保存的作答。
- **升级**后基础题与课程缩编题可再次选择，已有考试沿用发布时的题目版本。保留旧版程序与数据库备份，回退时成对恢复。

完整源码包供课程团队使用，包含教师评分材料。考生通过答题网页获取公开项目和浏览器运行时。隐藏用例与评分参考保存在教师端。

## 六维评分

题目决定各维权重。一般题的 D1、D2 按各自验收组的通过比例计算。原仓题 v1.2 在独立环境分别运行起始版和提交版，D1 按修复率（F2P）、D2 按回归保持率（P2P）逐项计分。原版已通过的用例只计回归，两次均跳过的单列并转教师复核。D3 代码质量、D4 工程设计看实现改动，D5 看学生补写的测试，D6 看验证说明和项目文档。未使用 AI 不扣分。答题页「评分量规」可展开判据与档位，报告可查看得分对应的原文。

## 课堂服务器

在Linux上将代码放入 `/opt/codelab`，由独立普通账号运行一个服务进程。该账号需有可写的数据和备份目录，使用支持cgroup v2资源限制的rootless Docker并构建上面的v6镜像。服务账号的用户级systemd需允许开机运行。

1. 用项目虚拟环境执行 `python -m pip install -r deploy/requirements.txt`。将 `deploy/codelab.env` 复制到服务账号的 `~/.config/codelab.env`，权限设为600。配置中的数据库路径用于初始化和运行，升级现有系统时沿用原数据库并先备份。
2. 在同一终端执行 `set -a; . ~/.config/codelab.env; set +a`，再执行 `python -m flask --app app init-classroom`，分别设置管理员和教师密码。执行 `sh deploy/check-runner.sh` 检查镜像、CPU、进程和内存限制。
3. 将 `deploy/codelab.service` 放入 `~/.config/systemd/user/`，执行 `systemctl --user daemon-reload` 和 `systemctl --user enable --now codelab`。Waitress仅监听127.0.0.1的4173端口，队列、考试计时和备份随服务启动。
4. 用同机Caddy反向代理，将 `deploy/Caddyfile` 中的示例IP替换为实际公网IP。只有80端口开放的课堂可改用 `deploy/campus/` 内的两份配置，由HAProxy将TLS和证书验证分别转给Caddy，访问地址需显式写成 `https://实际IP:80/login`。上线前检查浏览器证书和 `/api/v1/health`。
5. 管理员在「AI服务设置」配置模型、密钥和每日额度。新安装的示例配置暂停计费请求，数据库中保存的额度优先。可为编程助手单独启用Astra，评分仍使用原评阅模型。教师创建班级并单独分享邀请码。

在同一服务环境中运行 `python -m flask --app app backup` 生成在线快照。使用 `python -m backend.backups restore 快照路径 新数据库路径` 恢复到新文件，核对后再停服切换。数据库与备份含私密信息，须独立于源码保存。

## 助手 Harness

`backend/harness.py` 负责对话循环与上下文，`backend/agent_tools.py` 只操作授权文件的工作副本。建议按改动片段预览，确认后才写入编辑器。中断恢复复用已记录的模型回复和公开测试结果。

预览复用 [dsh 的差异分块](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/fs/tool-fs/src/diff.ts)，上下文裁剪移植自 [recentMessages / cutMiddle](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/compaction/compaction-basic/src/recent-messages.ts)。无需安装 dsh CLI。[许可](source/public/DSH-LICENSE.txt)

## 运行测试

```sh
python -m unittest discover -s test -p "test_*.py"
```

项目自身的 P2P 回归测试可单独运行 `python -m unittest -v test.test_p2p_contracts`，覆盖题库分页一致性、过期考试会话的写入隔离，以及交卷版本冲突后的事务完整性。

实跑22道原仓题的公开测试和教师端隐藏用例时，先构建上述v6镜像，再将 `CODELAB_VERIFY_UPSTREAM` 设为 `1`，并将 `CODELAB_STUDENT_IMAGE` 和 `CODELAB_RUNNER_IMAGE` 均设为本机已有的v6镜像名，运行 `python -m unittest -v test.test_upstream_exams test.test_full_check`。浏览器验收另需安装Google Chrome和Python包 `playwright`，在项目根目录运行 `python -m unittest -v test.browser_classroom test.browser_draft_restart test.browser_exam_quota test.browser_flow test.browser_python test.browser_workspace_window test.browser_windows`。JavaScript运行时的独立浏览器用例还需要Node.js，先在 `source` 下执行 `npm ci`，再回到项目根目录运行 `python -m unittest -v test.browser_javascript`。
