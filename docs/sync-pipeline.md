# 数据同步管道

所有外部系统（Notion、Obsidian、自媒体平台、网站）默认只读。例外是工作台内对 Obsidian 已存在章节的显式写作保存：它仍受本地令牌、稳定 ID、路径边界、哈希冲突检测和写入前备份保护；项目、客户与专注记录只在用户显式点击后按字段白名单回写 Notion。

## 数据流

```mermaid
flowchart LR
    subgraph external[外部数据源（全部只读）]
        N[Notion<br/>收益/支出/项目/客户]
        O[Obsidian<br/>资讯 RSS/写作/复盘]
        S[X / 公众号 / 小红书 / 知识星球]
        W[网站与博客<br/>HTTP / GSC / Umami]
    end

    subgraph pipeline[sync-now.sh 一键管道]
        A[notion-sync.py] --> B[sections.py]
        B --> C[social-sync.py]
        C --> D[web-monitor.py]
        D --> E[make-local.py]
    end

    subgraph data[本地快照（gitignore，绝不入库）]
        J[data.json<br/>记账事实]
        K[sections.json<br/>类型区派生]
        L[social.json<br/>自媒体快照]
        M[web-presence.json<br/>网站监控]
    end

    N --> A
    O --> B
    S --> C
    W --> D
    A --> J
    B --> K
    C --> L
    D --> M
    E --> F[workbench.local.html<br/>离线兜底页]

    J & K & L & M --> G[app.py<br/>127.0.0.1:8787]
    G --> H[workbench.html<br/>单文件前端]
```

## 步骤说明

`scripts/sync-now.sh` 按固定顺序执行，每步失败码独立：

| 步 | 脚本 | 产物 | 失败码 |
|---|---|---|---|
| 0 | 前置检查（`ntn` 存在 + 代理通路 401） | — | 2 / 3 |
| 1 | `scripts/sync/notion-sync.py` | `data.json`（原子写 + 轮转备份 + 骤降护栏） | 4 |
| 2 | `scripts/sync/sections.py --write` | `sections.json`（必须在 make-local 之前） | 6 |
| 3 | `scripts/sync/social-sync.py` | `social.json` | 7 |
| 4 | `scripts/sync/web-monitor.py` | `web-presence.json`（失败只告警） | — |
| 4b | `scripts/sync/make-local.py` | `workbench.local.html` 离线兜底页 | 5 |

**顺序为什么不能变**：`make-local.py` 会把 `sections.json` 整份内嵌进离线页，先建页后建快照会把上一版数据嵌进去，页面上看不出任何异常，只是数据旧了。

## 网站与搜索设置

「更多 → 偏好设置 → 网站与博客」只保存本机配置。点击「仅同步网站」可单独运行 `python3 scripts/sync/web-monitor.py --sites-only`，跳过 Notion、AI 用量和新词来源。全量同步原有的前置检查保持不变。

| 来源 | 如何启用 |
| --- | --- |
| 网站 | 每行一个公开地址，最多 10 个。仅填域名会使用 HTTPS。不填写账号、端口、查询参数或片段。 |
| 博客 | 填写一个公开 RSS 地址。只在同一配置内回退到上一次成功的文章。 |
| 搜索流量 | 每行一个 Search Console 资源，最多 10 个。域名资源填写域名或 `sc-domain:` 开头的资源名。网址前缀资源需填写完整 URL。 |

Google 搜索需要自己的服务账号。为该账号开通目标资源的读取权限，把 JSON 密钥放在 `~/.config/daily-workbench/public/gsc-service-account.json`。请勿把密钥粘贴到设置或放入项目。无搜索资源时跳过查询。未找到密钥时不展示缓存。资源与账号均未变更时，搜索摘要可复用 20 小时。

设置文件为 `~/.config/daily-workbench/public/web-monitor.json`。覆盖前在同目录保留 `web-monitor.*.bak`。恢复时先备份当前设置，核对备份副本后再复制回来。旧的个人版密钥、未标记来源的旧快照和浏览器缓存不会自动导入。改变配置后需要重新同步。关闭来源不会删除已有备份或已导出的离线页面。

### 可选的附加来源

以下选项仅供进阶使用。默认全部关闭。服务和全量同步进程使用相同的环境设置。`WB_WEB_FALLBACK_PROXY` 可单独指定网站与 RSS 的备用代理。

| 选项 | 范围 |
| --- | --- |
| `WORDS_URL` | 指定自己的新词 JSON 地址。 |
| `WB_BLOG_REPO` | 只检查本地仓库中的 `vercel.json` 定时计划，不代表线上任务已成功。 |
| `WB_VISITORS_DS` | 使用本机 `ntn` 读取指定的 Notion 数据源。需提供日期、浏览量、访客、会话和热门页面字段。 |
| `WB_CODEX_USAGE=1` | 统计本机 Codex 会话日志。 |
| `WB_JEV_PROBE=1` | 使用公开版配置目录的 `jev.env` 调用用户配置的模型，可能消耗额度。 |
| `WB_RELAY_USAGE=1` | 读取公开版配置目录的 `relay-usage.json`。可用 `baseline` 记录自有面板数值。实时查询须提供自己的 `url`、`userId`、`accessToken` 和 `quotaPerUsd`。仅使用可信 HTTPS 接口。 |

## 关键不变式

- **data.json 是唯一的记账事实**，`sections.json` / `social.json` 都是可重算的派生快照
- 页面对四份快照**只读**；写作保存直接写回 `Obsidian-Tech/projects/` 的 Markdown，且每次写入前备份到 `backups/obsidian-writing/`
- Notion 只承载项目、客户、状态等元数据，不复制写作正文；正文唯一真源保持在 Obsidian，避免双写覆盖
- 每条同步写入 `sync-log.json`（最近 20 条），前端「同步日志」展示启动日志式步骤明细；`sync-now.sh` 以 `__WB_STEP__` 机器标记输出分阶段耗时，后端解析后标出最慢阶段
- 未接入的通道在页面上显示「未接入 / 未核验」，绝不伪装成 0

## 相关脚本

| 目录 | 用途 |
|---|---|
| `scripts/sync/` | 管道步骤（上表） |
| `scripts/tools/` | 独立工具：打开链接、装 launchd 服务、GSC 快照、AI 用量、Notion API 小工具 |
| `scripts/diagnostics/` | 诊断探针：Notion data source 结构、旧连接器状态（非关键路径） |
| `scripts/tests/` | 499 逻辑断言 + 147 冒烟 + 69 变异 + live 端到端 |
