# wxpusher-agent-notify-hook

离开电脑后，手机上不用一直开着 Codex 或 Claude。AI 回复了，WxPusher 会把结果发到手机。Claude Code 在等你确认时，也会有提醒。

![电脑上的 AI 工作时，WxPusher 把提醒发到手机。回复好了就直接看结果，需要确认就回到原会话处理。](docs/images/how-it-works.svg)

[English](README_EN.md) · [下载 WxPusher App](https://wxpusher.zjiecode.com/download/) · [扫码获取 SPT](https://wxpusher.zjiecode.com/api/qrcode/RwjGLMOPTYp35zSYQr0HxbCPrV9eU0wKVBXU1D5VVtya0cQXEJWPjqBdW3gKLifS.jpg)

## 一键安装

在运行 Codex 或 Claude Code 的电脑上执行。通过 SSH 或 WSL 开发时，在运行助手的环境里安装。

```bash
curl -fsSL https://raw.githubusercontent.com/wxpusher/wxpusher-agent-notify-hook/main/install.sh | bash
```

支持 macOS、Linux 和 WSL。需要 Bash、curl 和 Python 3.9 及以上版本，无需安装第三方 Python 包。如果已下载源码，在仓库目录运行 `bash install.sh` 即可。

1. **选择客户端**。可单独安装到 Codex 或 Claude Code，也可以同时安装。一次安装对当前用户的所有项目生效。
2. **连接手机**。扫描终端第一个二维码[下载 WxPusher App](https://wxpusher.zjiecode.com/download/)，登录并允许系统通知。
3. **填写 SPT**。在 App 个人页复制 SPT，或用微信扫描终端第二个二维码获取。把以 `SPT_` 开头的完整凭证粘贴到终端，输入时不会回显。
4. **确认收信**。收到测试消息后，在终端输入 `y`，安装器会备份并更新客户端配置。
5. **验证实际会话**。重启客户端。在 Codex 中输入 `/hooks`，审核并信任本工具的 `Stop` 命令。Claude Code 按客户端提示确认。让助手「只回复 OK」，手机应收到对应的完成通知。

## 会收到什么

手机消息示例，使用 WxPusher 的 Markdown 渲染器和详情页样式在本地生成。

<img src="docs/images/reply-light.png" alt="浅色模式下的 Codex 回复，包含测试结果、列表、代码和可点击链接" width="310"> <img src="docs/images/reply-dark.png" alt="深色模式下的同一条回复" width="310">

| 手机提醒 | 触发条件 | 接下来可以做什么 |
| --- | --- | --- |
| 已回复 | Codex 或 Claude Code 结束本轮回复 | 阅读结果，决定是否继续提问 |
| 等待授权 | Claude Code 发出权限提醒 | 回到原会话检查并批准或拒绝 |
| 等待回答或处理 | Claude Code 发出输入请求 | 回到原会话回答问题或完成操作 |
| 响应失败 | Claude Code 发出 `StopFailure` | 查看原因并决定是否重试 |

所有通知均使用 Markdown。默认 `full` 模式保留回复里的网页链接、标题、列表、表格和代码块，最多发送 10000 字，超长时提示截断。手机无法打开电脑上的本地文件，常见本地文件链接会显示为文件名。

通知只表示本轮响应结束，任务是否成功请以回复内容为准。授权和回答都在原客户端完成。

不会为每次工具调用、子代理结束或空闲状态发送提醒。等待提醒取决于 Claude Code 版本和实际发出的事件。详见 [Codex Hooks](https://developers.openai.com/codex/hooks/) 和 [Claude Code Hooks](https://code.claude.com/docs/en/hooks)。

## 日常使用

```bash
wxpusher-hook status                   # 查看当前模式和最近一次发送结果
wxpusher-hook test                     # 向手机发送一条测试消息
wxpusher-hook config                   # 更换 SPT 或修改通知模式
wxpusher-hook config --waiting off     # 关闭等待提醒，改为 on 可恢复
wxpusher-hook disable                  # 暂停通知
wxpusher-hook enable                   # 恢复通知
wxpusher-hook update                   # 更新到最新版本
wxpusher-hook uninstall                # 卸载，保留 SPT 和备份
wxpusher-hook uninstall --purge        # 卸载并删除本地 SPT
```

只想看前 500 字时运行 `wxpusher-hook config --mode preview`，只看状态用 `--mode status`，恢复完整回复用 `--mode full`。

配置、凭证和备份保存在 `~/.wxpusher-agent-notify-hook/`。也可以用 `WXPUSHER_SPT` 或 `WXPUSHER_SPT_FILE` 指定凭证。安装器会识别 `CODEX_HOME` 和 `CLAUDE_CONFIG_DIR`。升级时自动迁移旧目录并保留已有设置，命令路径变更后请在 Codex 中重新审核。

从 1.0 升级时，旧路径仅保留脚本链接，供仍在运行的会话调用。卸载时会移除该链接。

## 常见问题

**找不到 wxpusher-hook 命令**
使用完整路径 `~/.local/bin/wxpusher-hook`，或将 `~/.local/bin` 加入 PATH。

**测试消息也收不到**
运行 `wxpusher-hook test`。如果接口已接受请求，检查手机登录的账号是否与 SPT 对应，并确认系统允许 WxPusher 发送通知。

**测试成功，实际会话没有通知**
运行 `wxpusher-hook doctor`，确认相应客户端已注册、通知已开启。重启客户端，检查 Codex 的 `/hooks` 页面。桌面端和终端可能读取不同的配置目录或环境变量。

**同一轮收到了两条通知**
检查项目中是否还保留旧版 WxPusher 脚本，或其他插件也在发送通知。重复运行安装器会更新本工具的规则，保留其他 Hook。

## 开发

```bash
python3 -m unittest discover -s tests -v
python3 checksums.py  # 修改入口文件后同步安装校验值
```

自动化测试在临时目录内拦截推送。手动调试时可给测试进程设置 `WXPUSHER_DRY_RUN=1`。

[MIT 许可证](LICENSE) · [安全反馈](SECURITY.md)
