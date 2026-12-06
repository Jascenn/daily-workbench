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

- `official_catalog.py` 只读取固定的官方 GitHub 仓。刷新读取清单，安装校验对应 Git 对象。
- `standard_collectors.py` 缓存最新目录，独立保存已安装版本的清单。它保存标准包副本和启停状态。已安装的小红书插件随宿主升级，保留启停与卸载状态。重装时校验指定版本。
- `collector_views.py` 按启用状态生成在线、离线与周报视图。
- `routes_collectors.py` 校验本地会话，提供插件设置接口。
