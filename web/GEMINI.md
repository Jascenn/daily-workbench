# web/
> L2 | Parent: /README.md

前端源码模块目录。所有样式、页面模板与脚本按领域拆分于此，由 `scripts/build-workbench.py` 零依赖拼装为单文件 `workbench.html`（确保离线兜底页 `workbench.local.html` 与 4,582 行 `test-workbench-logic.mjs` 零改动兼容）。

## 成员清单

- `js/85-web-monitor.js` 连接本机网站设置。保存与仅同步网站使用不同操作。密钥不经过表单。
- `js/85-preferences.js` 与 `styles/70-preferences.css` 提供偏好设置。复用导航、阅读器和视图开关。单项连接调用 startSetup(false, key)。访客与离线版只提供浏览器偏好。
- `styles/86-setup-font.css` 内嵌霞鹜文楷 1.501 教程字形及 OFL 许可。首次教程、重看和实操提示离线可用。偏好设置的单项连接不切换字体。
- `js/87-setup.js` 与 `styles/87-setup.css` 提供新手教程、按需安装、授权登录与手动设置和总览、项目、时间页实操。首次启动只显示独立教程，检测明细可展开，已走过的步骤可返回。X 设置显示候选用户名并允许手填。有效用户名才可安装或验证 X。首次教程在 sessionStorage 暂存步骤与输入。刷新须重新验证来源，完成后清空草稿。登录授权由用户单独发起。连接模式要求逐项验证。99-boot.js 等待教程完成后才加载工作台。更多菜单可重看。演示中仅查看专注时长，退出访客后才能计时。

- `shell.html`：HTML 外壳，声明 `<!-- @INCLUDE_CSS -->` / `<!-- @INCLUDE_BODY -->` / `<!-- @INCLUDE_JS -->` 拼装锚点
- `styles/00-tokens-base.css`：设计令牌、暗色主题变量、全局基础样式与目标带
- `styles/10-reader-banners.css`：站内阅读抽屉、提示条、撤销条与交互能力查询
- `styles/20-sections-writing.css`：类型导航、资讯/写作编辑器与复盘阅读样式
- `styles/30-project-client-time.css`：项目、客户、时间与世界时钟样式
- `styles/40-media-focus.css`：自媒体运营页与 v3 默认减量/专注模式样式
- `styles/50-wechat.css`：微信 MCP 待办与经营分析样式
- `styles/60-zsxq.css`：知识星球大盘、独立屏、今日日报与二级菜单样式
- `styles/75-review-share.css`：复盘分享导出弹窗（`.rsh-*`）与客户抽屉跟进提示词面板（`.cpr-*`）样式
- `templates/00-topbar.html`：顶栏、状态播报与类型导航条
- `templates/10-screen-ledger.html` ~ `80-screen-content.html`：各业务主屏与知识星球子屏 HTML 结构（`50-screen-review.html` 含导出分享页与复盘提示词入口）
- `templates/90-modals.html`：写作编辑器、项目/记账/RSS/客户/阅读器、复盘分享导出弹窗与命令面板浮层
- `js/00-config-state.js`：令牌读取与 URL 清洗、接口常量、工具函数与本地状态读写
- `js/10-ledger.js`：总览 KPI、目标带、图表、来源排名、数据体检与同步日志
- `js/20-sections-core.js`：按本机会话读取晨间速览来源。404 显示未接入，失败与缓存单独标识。其他职责包括快照按需加载、页签切换、复盘阅读器与访客常量
- `js/30-project-client-wechat-time.js`：项目、客户、微信主视图逻辑
- `js/35-time-worldclock-media.js`：时间轴、世界时钟与自媒体概览趋势
- `js/40-zsxq.js`：知识星球大盘、独立屏、两步发布与今日日报卡片
- `js/50-media-health-radar.js`：运营健康分、选题雷达、资讯列表与站内阅读器
- `js/60-writing.js`：Obsidian Markdown 写作编辑器、实时预览与冲突保存
- `js/70-review-weekly.js`：晨间速览、复盘、自动周报、发布预测、AI 用量与 `renderAll`
- `js/72-review-share.js`：复盘可分享产物导出（5 套场景预设：经营全览 / 工程与 AI / 内容增长 / 年度里程碑 / 对内体检；默认三项脱敏；公平上期环比趋势；复制图片直贴剪贴板 + HTML/PNG/Markdown 导出；对内体检锁定公开导出防误发）
- `js/73-review-prompts.js`：统一对内体检真源 `rshCollectAuditData`、复盘无 API 提示词生成器（严格内外分流）与客户详情抽屉跟进提示词面板
- `js/80-editing-feeds.js`：编辑弹窗、RSS 探查管理与数据来源弹窗
- `js/90-notes-theme-cmd.js`：备忘、主题、访客模式、导入导出与命令面板
- `js/99-boot.js`：在线轮询、全局快捷键与启动引导

## 开发约束

- 修改前端源码后执行 `python3 scripts/build-workbench.py` 重新生成 `workbench.html`
- 提交前执行 `python3 scripts/build-workbench.py --check --lint-css` 确保源码同构且 CSS 重复选择器不新增

小红书内容表现行按快照精度显示时间、日期或待核实。

[PROTOCOL]: Update this header on change, then check GEMINI.md

- `js/86-collectors.js` 和 `styles/71-collectors.css` 配合 templates/90-modals.html。按兼容性筛选。采集包可安装或停用。配套插件只显示使用说明和要求。选题库支持更新、从文件升级和恢复。
- `js/52-task-receipts.js` 区分结单、验收和交付。缺少数据时不推算成功率。
- `js/53-memory-hub.js` 与 `styles/55-memory-hub.css` 提供总览卡片、筛选、分析和只读抽屉。模板位于 10-screen-ledger.html 与 90-modals.html。
- `js/86-plugin-guide.js` 和 `styles/72-plugin-guide.css` 提供插件库的可选起步面板、环境检查、任务和流程维护。关闭或进入访客模式时清空内容。
- `js/87-collab.js` 处理协作和返工的安装、分项开关以及 #collab 和 #collab-analysis 入口。停用后取消读取并清空页面。插件设置复用 `styles/56-workflows.css`。
- `templates/51-rework.html`、`styles/54-rework.css` 和 `js/54-rework.js` 提供 #rework 和 #rework-weekly。总览和复盘分别挂在 10-screen-ledger.html 与 50-screen-review.html 的独立容器。权限变化或切换访客时移除旧数据。待确认和示例均不计入周报。
- `js/56-workflows.js`、`styles/56-workflows.css` 和 templates/90-modals.html 提供版本、来源、视图设置以及顶栏入口。`js/56-flow-tracker.js` 只比较匿名标识。
- `workflows.html` 和 `workflow-notices.js` 由只读路由按需装入独立沙箱。清单不进入工作台静态文件。访客模式卸载页面。
- `js/64-ai-writing.js` 接入插件目录、分项和 #ai-writing。写作页提供创作中心入口。原编辑器仅传入作者手选的副本。
- `js/65-writing-workspace.js` 驱动九步手写和手动交接。初稿与润色共用正文，按平台保留改写。保存后回读，关闭时释放临时内容。
- `templates/31-ai-writing.html` 与 `styles/64-ai-writing.css` 定义设置、稿件和步骤栏。桌面并排校对，手机切换稿件和协作。
- `js/67-topics.js` 和 `styles/67-topics.css` 在 templates/30-screen-writing.html 内展示选题库。页面校验摘要后才挂载。访客模式卸载沙箱。开始写作只预填标题。js/20-sections-core.js 支持同源会话下直接打开插件页，访客模式忽略迟到的快照，选题视图提示本机存储。1.3.0 起显示联网搜索入口，设置定时计划前先保存分组。

偏好设置允许调整顶层页签顺序和显示。时间页按浏览器默认专注时长初始化空计时器。

[PROTOCOL]: Update this header on change, then check AGENTS.md
