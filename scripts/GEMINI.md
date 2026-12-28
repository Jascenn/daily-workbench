# scripts/
> L2 | Parent: /GEMINI.md

## 网站监控

- `sync/web-monitor.py` 读取已保存的站点、RSS 和搜索资源。独立同步跳过附加来源。
- `tools/gsc.py` 只查询配置中的资源。按资源和服务账号区分缓存。
- `sync/words.py` 按用户选择的新词来源区分已读状态和缓存。
- `tools/ai_usage.py` 分别控制用量统计、面板查询与模型探测。
- `sync/make-local.py` 导出当前配置对应的快照。
- `tests/test-web-monitor.py` 隔离验证空配置、独立同步与来源切换。
- `tests/test-sync-timings.py` 核对同步日志里的站点统计。

其他数据源与脚本入口见 [同步流程](../docs/sync-pipeline.md)。

[PROTOCOL]: Update this header on change, then check AGENTS.md
