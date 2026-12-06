# 每日工作台（Daily Workbench）

> 本地优先的个人经营工作台。把收益、项目、客户、时间、资讯、写作和内容运营放进一个可自己掌控的工作区。

[在线预览](https://workbench.lingyi.tools/) · [用户更新日志](https://workbench.lingyi.tools/updates.html) · [安全说明](SECURITY.md) · [问题反馈](https://github.com/Jascenn/daily-workbench/issues)

[![CI](https://github.com/Jascenn/daily-workbench/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Jascenn/daily-workbench/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/Jascenn/daily-workbench)](https://github.com/Jascenn/daily-workbench/releases) [![License](https://img.shields.io/github/license/Jascenn/daily-workbench)](LICENSE)

![每日工作台界面预览](docs/screenshots/overview.png)

当前版本：**v1.6.0**

## Mac 安装与升级

升级前先退出工作台，备份原工作台文件夹和 `~/.config/daily-workbench`。把新版程序文件合并进原文件夹，保留账本和快照。不要用 Finder 的「替换文件夹」。继续用原浏览器和地址打开，以保留显示偏好。

解压到可写的文件夹，双击「启动工作台.command」。如果没找到可用的 Python 3.10 或更高版本，按回车下载 Python 官网安装包。工作台检查文件完整性、官方签名和 Apple 公证，再打开系统安装器。确认安装并关闭安装器后自动复检。已装 Homebrew 的用户也可选 b。选 w 可用浏览器下载，装好后回到原窗口按回车。缺少 HTTPS 证书时可运行 Python 自带的证书工具，也可先离线记账。运行期间保留终端窗口，按 Control+C 退出。

### 首次打开，提示「Apple 无法验证」？

> [!IMPORTANT]
> 如果已经看到工作台的终端窗口，直接按窗口提示继续。遇到拦截时，先确认安装包来自工作台官网或官方 GitHub 发布页，再执行下面的操作。

1. 在提示框点「完成」。按 ⌘ 空格，搜索并打开「终端」。
2. 如果工作台解压在「下载」文件夹，复制下面的命令，粘贴后按回车。

   ```bash
   /usr/bin/xattr -d com.apple.quarantine "$HOME/Downloads/Daily-Workbench/启动工作台.command"
   ```

   如果解压到了其他位置，在终端输入 `/usr/bin/xattr -d com.apple.quarantine`，加一个空格，把实际的「启动工作台.command」从访达拖进终端，再按回车。
3. 回到访达，再次双击「启动工作台.command」。命令只移除这个脚本的下载隔离标记，成功时通常没有输出。

完成教程后，在「更多 → 偏好设置」调整启动页面、主题、资讯字体、专注模式和指标显示。设置自动保存在当前浏览器。也可管理本机订阅与插件，或单独验证并开启 X、小红书。

首次打开本机工作台只显示新手教程。点击「完成教程」后才进入工作台。在同一标签页刷新会保留教程步骤和填写内容。已选来源须重新验证。升级时已有账本且没有教程记录的用户可以继续使用。首次打开空账本时可选择本地使用、体验演示或连接数据源。「更多 → 新手教程」可重新打开向导。完成记录与 X 用户名保存在本机插件数据库。选择连接数据源时，逐项测试 X、小红书或验证 RSS 地址。全部通过后才可保存。验证在当前服务中保留 30 分钟，修改用户名或地址后需要重试。不用的来源可取消勾选。重看教程时选择「跟着做」可在总览、项目和时间页练习操作。演示模式不写入真实账本。账本保存在工作台文件夹，升级前请备份。

## X 和小红书插件

在本机工作台打开「更多 → 插件设置」，可按名称或用途搜索官方采集插件。X 和小红书随工作台安装。打开设置会刷新目录，也可点「刷新官方插件库」。新上架的兼容插件可直接安装，脚本通过文件校验后才保存到本机。关闭或卸载会隐藏该来源，历史快照保留。在「新手教程 → 连接数据源」选择 X 或小红书，点「一键安装并验证」。Mac 会按需补装 Node.js 和采集工具到 `~/.config/daily-workbench/tools`，无需管理员权限。也可点「手动设置」。X 依次识别 `WB_X_ACCOUNT`、已保存的用户名和 xreach 登录记录中的用户名。有多个候选用户时选一个导入，也可以直接填写其他用户名或主页链接。如果本机已配置 xreach 账号，选好用户名后即可测试连接；首次配置也可以先跳过 X。小红书优先使用已有服务。Apple 芯片 Mac 可自动安装小红书 MCP，首次使用会下载专用浏览器并打开扫码窗口。登录后自动读取主页验证，失败可重试。登录文件可访问账号，请勿共享。[查看插件库](https://github.com/Jascenn/daily-workbench-plugins)

## 适合谁

适合希望在本机整理经营记录、客户跟进和内容工作的独立开发者、一人公司与内容创作者。它尤其适合已经使用 Notion 管理业务资料、使用 Obsidian 保存 Markdown 正文的人。

它不是云端多人协作服务，也不会替你自动发送消息、发布内容或写入所有数据源。Notion 写回只支持明确列出的项目与客户字段，并且需要你主动操作。

## 能做什么

- 汇总收益、项目、客户跟进和专注记录；缺数据时明确显示未接入，不用虚构数字填充。
- 阅读资讯、管理写作草稿和复盘笔记；正文保存在本机 Markdown 文件中。
- 查看自媒体、知识星球和微信 MCP 的只读快照。
- 对项目与客户信息执行白名单回写；每次写入都由用户在工作台内明确触发。
- 使用访客模式查看脱敏演示数据。演示数据与本地个人数据隔离。

## 隐私与数据边界

- 工作台运行在自己的电脑上。下载的程序不包含你的个人数据连接配置、客户记录或本机数据快照。
- 默认同步脚本只读读取已配置的数据源。Notion 写回仅限明确列出的字段，并由用户主动操作触发。
- 收益、自媒体平台、微信和 Obsidian 索引保持只读；工作台不会自动发送微信消息或发布内容。
- 访客模式使用内置脱敏样例，不读取或覆盖本机真实快照。
- 连接 Notion、Obsidian 或本地微信 MCP 前，请先阅读下方安装与配置说明，并只配置你希望此工具访问的数据。

## 在线预览

打开[工作台介绍页](https://workbench.lingyi.tools/)。页面包含产品界面演示；在线介绍页不会连接你的 Notion、微信或本机文件。

## 本地运行

需要 Python 3.10 或更新版本。服务使用 Python 标准库，不需要安装 pip 依赖。

```bash
git clone https://github.com/Jascenn/daily-workbench.git
cd daily-workbench
python3 app.py
```

服务启动后，在终端按提示打开带访问令牌的本地链接。默认地址为 `http://127.0.0.1:8787`。只在本机访问时不要将服务绑定到公共网络。

没有接入数据源时，对应页面会显示“未接入”；你仍可以使用访客模式查看工作台和脱敏演示内容。首次连接 Notion、Obsidian 或微信 MCP 前，请按 [`docs/sync-pipeline.md`](docs/sync-pipeline.md) 配置所需访问权限。令牌、数据库标识和个人快照应留在本机，不要分享或上传。

## 数据源接入

工作台按需读取独立快照。没有配置某个数据源时，对应页面会显示未接入状态。

| 数据 | 来源 | 行为 |
| --- | --- | --- |
| 收益、项目、客户、专注 | Notion 同步快照 | 收益只读；项目和客户仅按白名单显式回写 |
| 资讯、写作、复盘 | 本地订阅和 Obsidian | 快照与 Markdown 留在本机 |
| 自媒体、知识星球 | 平台同步快照 | 只读展示 |
| 微信待办与会话 | 本机微信 MCP 快照 | 只读展示，不自动发消息 |

快照文件保存在本机，且由 `.gitignore` 排除。各数据源的配置和同步命令见 [`docs/sync-pipeline.md`](docs/sync-pipeline.md) 与 [应用内说明](docs/index.html)。

## 访客演示

工作台内的访客模式可查看脱敏样例，不需要连接个人数据源。切换到访客模式不会读取或写入真实数据快照；退出后恢复原有视图。

## 设计与参与

- 产品设计约定：[`docs/DESIGN.md`](docs/DESIGN.md)
- 贡献与本地测试：[`CONTRIBUTING.md`](CONTRIBUTING.md)
- 安全问题：[`SECURITY.md`](SECURITY.md)
- [开发者 Changelog](CHANGELOG.md) 记录实现变更、兼容性和维护事项。

提交问题或 PR 前，请勿附上真实收益、客户资料、平台凭据、Notion 标识或本机快照。
