# server/
> L2 | Parent: /GEMINI.md

后端模块化服务包，承接从 `app.py` 拆出的全部独立领域子系统。`app.py` 作为精简启动入口（898 行，原 4,299 行）与 Facade 兼容层保留既有符号导出，确保 launchd 配置与全部历史单元测试零改动兼容。

## 成员清单

- `setup_install.py` 按需补装 Mac 工具，校验下载文件。X 只验证已有 xreach 会话。小红书自管服务仅在验证与采集期间监听本机，使用随机令牌。
- `xreach.lock.json`、`mcporter.lock.json` 固定 npm 依赖及其校验值。
- /api/setup 的 save-source 操作只开启已验证的一项。它保留教程完成记录和其他来源的设置。
- `first_run.py` 在会话校验后检查运行环境和所选来源，通过插件数据库分别记录首次访问和已确认的设置。空模式表示教程待完成，刷新仍须完成。首次保存不覆盖其他窗口已完成的设置。仅对所选来源识别本机配置。X 返回去重的候选用户名。环境变量固定导入目标。测试连接只读取主页或公开订阅。验证编号与当前配置绑定，30 分钟内有效。保存前核验全部所选来源，再写入订阅和插件开关。

- `__init__.py`：包初始化标记
- `runtime.py`：公共运行时桥接层（`bind_app_globals` / `cfg`），打破循环依赖并透明兼容单元测试 monkeypatch
- `article.py`：站内阅读文章抓取、公网 URL SSRF 防护、`_SafeArticleRedirectHandler` 与 `_ArticleHTMLParser` 正文清洗器
- `feeds.py`：RSS 订阅源读写、自动轮转与废弃 `channelStates` 裁剪、探查、解析与陈旧源刷新
- `notion.py`：项目/客户/专注记录显式白名单映射、关系搜索缓存与本地原子回写
- `sync.py`：一键同步进程组执行与超时回收、分阶段耗时/失败标记解析、同步日志与 Jev 代理调用
- `zsxq.py`：知识星球 CLI 路径解析、话题详情缓存、标签选项、AI 草稿续写、预览校验、两步发布与单源同步
- `routes_post.py`：承载全部 `POST /api/*` 路由分发（`handle_post`），含锁保护、防重、白名单校验与只读 `/api/wechat/reply-draft` 三口吻草稿生成

## 架构约定

- 新增后端能力优先在 `server/` 下建立独立领域模块，`app.py` 仅做配置声明、GET 只读分发、POST 委托与兼容导出
- 模块内访问可被测试覆盖的配置或函数时统一经 `server.runtime.cfg()` 读取，严禁反向导入 `app`

[PROTOCOL]: Update this header on change, then check GEMINI.md

- `official_catalog.py` 只读取固定的官方 GitHub 仓。刷新校验 Git 对象。采集包与配套包分开识别。配套包仅提取版本。
- `standard_collectors.py` 用 companion_snapshot 单独缓存配套版本，独立保存已安装版本的清单。它保存标准包副本和启停状态。已安装的小红书插件随宿主升级，保留启停与卸载状态。重装时校验指定版本。
- `collector_views.py` 按启用状态生成在线、离线与周报视图。
- `web_sources.py` 校验 /api/plugins/web-monitor 的地址与版本。备份设置，调度独立同步，隔离旧快照。
- `routes_collectors.py` 校验本地会话，插件设置返回 items 和只读 companions。选题、工作流、协作、返工和写作操作按来源和会话校验。
- `writing_plugin.py` 校验 /api/plugins/writing 的九条纯文本任务。安装时核对官方对象或本机文件。按代次启停和恢复。卸载不改稿件。
- `writing_drafts.py` 为 /api/plugins/writing/drafts 提供目录、读取和保存。仅允许已开启的本机创作中心访问。旧版本不得覆盖新稿。提示词与未采纳结果不入库。
- `rework_plugin.py` 管理 /api/plugins/rework。仅接受声明式 JSON，固定包校验 Git 对象。安装后默认关闭，恢复上版时保留本机记录。
- `rework.py` 管理 /api/rework 和协作开关。记录存放在 ~/.config/daily-workbench/public/rework/，写入前保留 previous.json。只开周报时不返回候选、原话、备注和检查项，禁止修改。
- `rework_scan.py` 按安装包声明增量读取 Codex 与 Claude Code 的本机主会话。过滤敏感格式，候选去重，自动扫描默认关闭，开启后每六小时执行。停用时取消在途采集。
- `collab_plugin.py` 验证 AI 协作声明。/api/plugins/collab 通过版本和代次管理安装、启停、恢复与卸载。保留分项偏好。
- `memory_hub.py` 只读 /api/memory-hub。调用 list_tasks 和 get_handoffs。仅分析时不返回回执正文。代次变化时丢弃快照。
- `workflow_plugin.py` 验证声明包。通过本机数据库保存版本、开关及变更序号。卸载前切回内置版，可恢复上个版本。
- `plugin_guide.py` 处理 /api/plugins/local。按当前开关返回本机清单，工具检查只返回状态。返工可独立登记，手动流程只读展示。
- `workflows.py` 处理 /api/workflows 和 /api/workflows/changes。仅查看本机已配置且已启用的来源。变化摘要不含任务正文。
- `topic_plugin.py` 只接受受信任的选题包。安装和恢复均检查安装代次。停用、卸载和恢复不改选题内容。
- `topic_store.py` 用 topic_library 和 topic_imports 保存选题、素材与关键词。迁移保留原件，冲突返回 409。
- `topic_discovery.py` 根据已启用来源筛选旧文和趋势。读取 X 公开回复需单独点击。
- `topic_search.py` 校验选题库版本与分组，调度即时或定时搜索。启动服务后每分钟检查计划，默认无任务。停用或回退后暂停，重新启用前可先核对计划。查询过程中插件换代时放弃过期结果。
- `topic_reddit.py` 通过本机 Ego Lite 读取 Reddit 公开列表。`topic_youtube.py` 通过 yt-dlp 获取 YouTube 视频元数据。仅主动搜索或开启计划时发送搜索词。

[PROTOCOL]: Update this header on change, then check AGENTS.md
