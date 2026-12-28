# Daily Workbench - 本地优先的个人经营工作台

Python 3 标准库（ThreadingHTTPServer）+ 原生 HTML/CSS/JS（模块化源码 + 零依赖单文件拼装）+ Notion / Obsidian / 微信 MCP / zsxq-cli 只读与白名单回写管道

<directory>
plugins/ - 随标准版分发的 X 与小红书官方采集包。server/ 从官方目录发现采集包。选题库、工作流总览、AI 协作、返工记录和 AI 写作分别使用专用安装入口。未接入的插件只显示宿主要求。
web/ - 前端模块化源码目录（3 子目录：styles/、templates/、js/，共 29 个模块，经 scripts/build-workbench.py 拼装为单文件 workbench.html）
server/ - 后端领域服务包（7 子模块：runtime、article、feeds、notion、sync、zsxq、routes_post；app.py 精简为 898 行入口与兼容层）
scripts/ - 数据同步管道（含 sync/social/ 5 平台插件包）、零依赖拼装器、工具与回归测试（sync/、tools/、tests/、analysis/、diagnostics/、legacy/）
docs/ - 官网与开发文档。updates.html 按版本记录用户可见变化，index.html 默认展示最近三条用户更新，#developer-changelog 打开历史开发者日志卡片。开发者变更记在根目录 CHANGELOG.md。
assets/ - 白名单静态品牌图片
backups/ - 自动轮转的写入前备份（data.json 保留 20 份，rss-store / workbench.local.html 各保留 10 份）
</directory>

<config>
本机起步 - 插件库支持可选用途、兴趣、域名过滤、手动任务和流程。偏好与清单由 server/plugin_guide.py 存在公开版独立 SQLite。详见 scripts/tests/test-plugin-guide.py。
AI 写作 - 在插件库安装九步提示词包，分别开启创作中心和 AI 写作。入口位于写作页和命令面板。可新建稿件或从 Markdown 编辑器带入副本。手动保存在本机，保留上一版。对比和采纳不会自动保存。工作台不调用外部模型或发布平台。运行 scripts/tests/test-ai-writing.py 核对版本、权限和回读。
AI 返工记录 - 可独立手动登记和复盘，或由 AI 协作管理分项。手动登记无需扫描。扫描默认关闭，经用户确认后按声明筛选近 30 天的本机用户消息。仅在确认候选后计入统计，示例不计数。插件卸载保留本机记录和设置。用 scripts/tests/test-rework.py 核对权限、并发和扫描范围。
AI 协作 - 安装后需手动开启。总览提供任务回执、交接和协作分析。返工与周报依赖独立的返工插件。中枢只读取进程环境变量 AGENT_MEMORY_HUB_URL 和 AGENT_MEMORY_HUB_TOKEN。不探测其他应用配置。远程地址仅支持 HTTPS，环回可用 HTTP。scripts/tests/test-memory-hub.py 与 test-memory-hub-ui.mjs 分别验证权限和卡片。
工作流总览 - 插件库可安装声明包，手动切换版本和开启。可从插件库添加个人流程。额外只读清单位于 ~/.config/daily-workbench/public/workflows.json。可从 {"sources":[],"flows":[],"events":[]} 开始。个人流程最少填写 id（小写英文、数字及短横线）和 name。可选来源需同时列入本地配置并在插件中启用。scripts/tests/test-workflows.py 和 test-workflow-watch.mjs 覆盖接口、版本、隐私和提醒。
选题库 - 通过插件库安装公开包或导入受信文件。工具使用独立沙箱。版本和选题分表存储。选题保留在本机插件数据库。1.3.0 增加 Reddit、YouTube 公开搜索。联网由用户主动触发或设置定时计划，搜索词会发送至目标平台。scripts/tests/test-topics.py 和 test-topic-search.py 验证回退、迁移、权限和到期处理。
网站与博客 - 在偏好设置中独立接入网站、RSS 和 GSC。server/web_sources.py 校验配置与快照。scripts/sync/web-monitor.py --sites-only 不启动全量同步。配置说明见 docs/sync-pipeline.md。
偏好设置 - 从更多菜单调整浏览器显示与启动页面。通过 /api/setup 单独验证并保存本机采集来源。
启动工作台.command - Mac 双击入口，区分 Python 缺失、版本过旧和组件异常。默认下载固定版本的 Python 通用包，核验 SHA-256、签名主体和 Apple 公证后打开系统安装器。已装 Homebrew 时提供 python@3.14。保留官网下载与复检。检查端口，首次设置完成前提示补装缺少的证书。app.py --open 在绑定后打开浏览器，/api/setup 负责首次教程、来源识别、按需安装、登录授权、连接验证和验证通过后的设置保存。
VERSION - 单一版本真源（供 app.py /api/status 与 scripts/build-workbench.py 同步读取）
app.py - 本地服务入口（127.0.0.1:8787，launchd 常驻；HttpOnly Cookie + Bearer + Query 三路鉴权 + CSP/安全头）
workbench.html - 拼装生成的单文件在线入口（勿直接手改，改 web/ 后运行 scripts/build-workbench.py）
workbench.local.html - scripts/sync/make-local.py 生成的 file:// 离线兜底页
zsxq-daily.html - 独立 24h 知识星球日报页（纯只读令牌门，不内嵌真实数据）
scripts/build-workbench.py - 零外部依赖拼装器与作用域感知 CSS 重复选择器门禁（当前门禁上限：0）
scripts/sync-now.sh - 4 组 DAG 并行一键全量同步脚本
</config>
