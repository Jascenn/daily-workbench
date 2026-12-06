# scripts/sync/social/
> L2 | Parent: /GEMINI.md

自媒体与知识库只读抓取插件包，由 `scripts/sync/social-sync.py` 统一编排全量刷新与 `--only` 单平台增量刷新。

## 成员清单

- `common.py`：工作台工具路径、临时小红书连接、`bind_entry_globals/scfg` 运行时桥接及日期/XLSX/PDF/CLI 公共工具
- `zsxq.py`：知识星球三级降级抓手（`zsxq-cli` → Web API Cookie → 历史导出）、帖子归属标记与正文/标签清洗
- `wechat_mp.py`：微信公众号官方 API 与本机 `mpdt`（Chrome 登录态）抓手
- `x_xhs.py`：X（`xreach` + PDF 历史兜底）与小红书公开笔记抓手
- `knowledge.py`：Obsidian-Tech 只读知识库索引、自动化健康状态与周复盘汇总；星球统计仅纳入 `mine=true` 的本人发布

[PROTOCOL]: Update this header on change, then check GEMINI.md

标准版 X 和小红书由仓库根目录 plugins/ 提供。旧 x_xhs.py 保留历史实现，运行时从标准包读取。
