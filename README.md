# wxpusher-agent-notify-hook

[English](README_EN.md) · [下载 WxPusher App](https://wxpusher.zjiecode.com/docs/download.html) · [获取 SPT](https://wxpusher.zjiecode.com/api/qrcode/RwjGLMOPTYp35zSYQr0HxbCPrV9eU0wKVBXU1D5VVtya0cQXEJWPjqBdW3gKLifS.jpg)

让电脑上的 Codex 或 Claude Code 继续工作。即使手机上没打开 Codex 或 Claude，也能通过 WxPusher 及时知道哪一轮结束了、哪个请求在等你处理。看到提醒后，回到相应客户端查看结果、授权或继续提问。

> **✅ Codex · 本轮已完成 · my-app**<br>
> 打开对应会话查看回复。
>
> **🔔 Claude Code · 等待授权 · my-app**<br>
> 请回到 Claude Code 会话处理请求。

消息统一使用 HTML。无需自建服务、注册推送应用或安装 Python 第三方包。手机只需登录 WxPusher 并开启系统通知。Hook 不会代你批准操作，也不提供远程控制。

## 一键安装

在运行 AI 客户端的电脑、WSL 或 SSH 主机上安装一次，当前用户的各个项目均可使用。需要 Bash、Python 3.9+（含 ssl 和 sqlite3）以及支持相应 Hook 的客户端。原生 Windows 暂未支持。

**仓库可公开访问时**，使用 curl 安装。

```bash
curl -fsSL https://raw.githubusercontent.com/wxpusher/wxpusher-agent-notify-hook/main/install.sh | bash
```

**私有仓库**请用有读取权限且已登录的 GitHub CLI。

```bash
gh api --hostname github.com 'repos/wxpusher/wxpusher-agent-notify-hook/contents/install.sh?ref=main' -H 'Accept: application/vnd.github.raw+json' | bash -s -- --github
```

也可以先检查源码，进入已克隆的仓库执行 `bash install.sh`。安装器会校验 Python 文件的 SHA-256。校验用于检测文件不一致，仍需信任安装来源。

1. 选择 Codex、Claude Code 或两者。选择通知内容，默认仅发送状态。
2. 扫描终端中的二维码下载 WxPusher App，登录后允许通知。已有 App 可以跳过。
3. 在 App 的个人页找到 SPT，或用微信扫描第二个二维码。把完整的 `SPT_` 凭证粘贴到终端，输入不会回显。请使用与接收消息相同的账号。
4. 检查手机，收到测试消息后输入 `y`。确认后安装器才会写入配置。
5. 重启客户端。在 Codex 的 `/hooks` 中审核并信任本工具的 **Stop** 命令。Claude Code 按客户端提示确认配置。分别发一句「只回复 OK」，检查能否收到对应工具的通知。

如果客户端已经有项目级 WxPusher 脚本，请移除原规则，避免同一事件发送两次。安装器只管理本工具添加的命令。

## 什么时候会通知

| 客户端 | 事件 | 手机提示 |
| --- | --- | --- |
| Codex、Claude Code | 主会话 Stop | 本轮已完成 |
| Claude Code | Notification 中的 permission_prompt | 等待授权 |
| Claude Code | elicitation_dialog、elicitation_url_dialog、agent_needs_input | 等待回答或处理 |
| Claude Code | StopFailure | 响应失败 |

一轮回复结束不代表业务任务成功。用户中断、子代理结束、普通工具调用、后台任务完成和空闲事件均不提醒。Codex 当前只注册 Stop。Claude Code 何时发出等待事件取决于版本、宿主和输入状态。详见 [Codex Hooks](https://developers.openai.com/codex/hooks/) 和 [Claude Code Hooks](https://code.claude.com/docs/en/hooks)。

## 常用命令

命令安装在 `~/.local/bin/wxpusher-hook`。如果终端找不到它，请使用完整路径或把 `~/.local/bin` 加入 PATH。

```bash
wxpusher-hook status                          # 查看开关和各客户端最近一次发送状态
wxpusher-hook doctor                          # 检查凭证格式、文件权限和注册配置
wxpusher-hook test                            # 向手机发送一条真实的通道测试消息
wxpusher-hook config                          # 修改内容模式或更换 SPT
wxpusher-hook config --mode preview           # 仅修改通知内容
wxpusher-hook config --waiting off            # 关闭等待提醒
wxpusher-hook config --stop on --failure on
wxpusher-hook disable                         # 暂停所有提醒
wxpusher-hook enable                          # 恢复
wxpusher-hook update                          # 从公开 main 分支更新
wxpusher-hook update --source .               # 私有仓库在本地 git pull 后更新
wxpusher-hook uninstall                       # 保留本地 SPT 和备份
wxpusher-hook uninstall --purge               # 同时移除本工具保存的 SPT
```

重复安装会更新选中工具的规则，保留其他规则。修改前备份客户端 JSON，写入异常时尝试回滚。请在与安装时相同的自定义目录环境下更新或卸载。升级后请重新检查客户端信任状态。

## 数据和隐私

| 模式 | 发送到 WxPusher 的内容 |
| --- | --- |
| `status`（默认） | 工具名、状态、本地时间、工作目录末级名称 |
| `preview` | 增加会话标题和最后回复预览，最多 500 字 |
| `full` | 增加会话标题和最后回复，最多 10000 字 |

仅完成通知包含回复。HTML 特殊字符会转义。常见凭证和私钥会尽力过滤，无法识别全部机密。目录名也可能敏感，处理保密项目时请先暂停。详细模式会尝试从事件、Codex 本地状态库或索引、Claude 项目会话记录中读取标题。标题可能包含首条提问。不会主动附加历史对话、工具参数、完整路径或会话 ID，但回复本身可能含有这些信息。

凭证按 `WXPUSHER_SPT`、`WXPUSHER_SPT_FILE`、`~/.config/wxpusher-agent-notify-hook/spt` 顺序读取。通过向导输入的凭证以本地明文保存，权限 600。环境变量方式不会复制凭证，请确保客户端也能读取这些变量。请勿在命令行、仓库或问题报告中粘贴真实凭证。

- 配置、运行程序、发送结果、短期去重摘要和备份位于 `~/.config/wxpusher-agent-notify-hook/`。备份可能包含其他客户端设置，卸载后按需自行清理。
- 客户端配置为 `$CODEX_HOME/hooks.json` 和 `$CLAUDE_CONFIG_DIR/settings.json`，默认目录为 `~/.codex`、`~/.claude`。安装器遇到无效 JSON 或符号链接时会停止。
- 仅向 WxPusher 官方极简推送 HTTPS 接口提交消息，无遥测。网络请求超时 3 秒，整个 Hook 最多约 5 秒，失败时不阻止客户端继续工作。无离线补发。
- 对有轮次 ID 的相同完成事件去重 10 分钟，其他相同事件去重 5 秒。无轮次 ID 时，短时间内完全相同的回复也可能合并。

## 排查问题

**测试消息也收不到**　运行 `wxpusher-hook test`。接口接受仅说明推送请求通过，仍需检查 SPT 对应账号、App 登录状态、系统通知和网络。

**测试正常，实际任务没有提醒**　运行 `wxpusher-hook doctor`，检查已安装的客户端、暂停状态和最近事件。重启客户端，确认 Codex `/hooks` 中 Stop 已激活，检查是否禁用了 Hook。桌面端和终端可能使用不同的主目录或环境变量。

**重复收到**　排查旧的项目级脚本、其他插件、Codex 的 notify 和内联 hooks 配置。本项目不会覆盖这些设置。

## 开发与测试

```bash
python3 -m unittest discover -s tests -v
# 修改 Python 入口后同步安装校验值
python3 checksums.py
```

测试在临时目录中运行，拦截网络请求。手动调试时给测试进程设置 `WXPUSHER_DRY_RUN=1` 可以禁止发送。无人值守安装可预先配置凭证文件，执行 `bash install.sh --yes --skip-test --tools both --mode status`。

[MIT](LICENSE) · [安全反馈](SECURITY.md)
