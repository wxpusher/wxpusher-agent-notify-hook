# wxpusher-agent-notify-hook

Get a phone alert when Codex or Claude Code finishes a reply, even with both mobile clients closed. Read the result in WxPusher. If Claude Code needs your input, return to the original session to act.

```mermaid
sequenceDiagram
    participant A as Codex / Claude Code
    participant H as Local hook
    participant W as WxPusher
    actor U as Phone user
    A->>H: Turn ends or Claude Code requests input
    H->>W: Send an HTML message using your SPT
    W-->>U: Deliver a phone notification
    alt Turn complete
        U->>U: Read the title and reply
    else Action needed
        U->>A: Open the session to approve, answer or retry
    end
```

[中文](README.md) · [Get the WxPusher app](https://wxpusher.zjiecode.com/download/) · [Get an SPT](https://wxpusher.zjiecode.com/api/qrcode/RwjGLMOPTYp35zSYQr0HxbCPrV9eU0wKVBXU1D5VVtya0cQXEJWPjqBdW3gKLifS.jpg)

## Install

Run this on the machine hosting your agent, including an SSH host or WSL environment.

```bash
curl -fsSL https://raw.githubusercontent.com/wxpusher/wxpusher-agent-notify-hook/main/install.sh | bash
```

Requires Bash, curl and Python 3.9+ on macOS, Linux or WSL. No third-party Python packages are needed. From a checkout, run `bash install.sh`.

The wizard is in Chinese.

1. Choose Codex (1), Claude Code (2) or both (3). The installation applies across projects for your user account.
2. Scan the first QR code to [install WxPusher](https://wxpusher.zjiecode.com/download/), sign in and allow notifications.
3. Copy the Simple Push Token (SPT) from your profile or scan the second code in WeChat. Paste the entire token at the hidden prompt.
4. Enter `y` once the test notification arrives. The installer backs up and updates client settings.
5. Restart your clients. Review and trust the Stop command in Codex via `/hooks`. Follow any prompts in Claude Code. Ask each client to reply with OK and check your phone.

## Notifications

| Alert | Trigger | Next step |
| --- | --- | --- |
| Turn complete | Codex or Claude Code emits Stop | Read the reply and decide whether to follow up |
| Approval or input needed | Claude Code emits a supported Notification | Return to the session to review the request |
| Response failed | Claude Code emits StopFailure | Check the error and decide whether to retry |

The default `full` mode sends an HTML notification with the project name, available session title and up to 10,000 characters of the final reply. A completed turn does not guarantee the task succeeded. Approvals happen in the original client. Tool calls, subagent completions and idle events are ignored.

## Manage

```bash
wxpusher-hook status
wxpusher-hook test
wxpusher-hook config                   # Change token or mode
wxpusher-hook config --mode preview    # First 500 characters
wxpusher-hook config --mode status     # Status only
wxpusher-hook config --mode full       # Restore full replies
wxpusher-hook config --waiting off
wxpusher-hook disable
wxpusher-hook enable
wxpusher-hook update
wxpusher-hook uninstall                # Keep the SPT and backups
wxpusher-hook uninstall --purge        # Also remove the local SPT
```

Settings, the SPT and backups live in `~/.wxpusher-agent-notify-hook/`. You can supply a token using `WXPUSHER_SPT` or `WXPUSHER_SPT_FILE`. The installer honors `CODEX_HOME` and `CLAUDE_CONFIG_DIR`. Updates migrate the previous directory and preserve existing preferences. Review the new command in Codex after a path change.

Upgrades from 1.0 keep only a script symlink at the old location for active sessions. Uninstall removes that link.

## Troubleshooting

If the shell cannot find the command, use `~/.local/bin/wxpusher-hook`. If the test message fails, check the app account, SPT and OS notification permissions. If only real sessions fail, run `wxpusher-hook doctor`, restart your client and inspect hook trust. For duplicates, check for older project-level scripts.

## Development

Run `python3 -m unittest discover -s tests -v` and refresh hashes with `python3 checksums.py` after editing the entry point. Set `WXPUSHER_DRY_RUN=1` to suppress delivery during manual tests.

[MIT license](LICENSE) · [Report a security issue](SECURITY.md)
