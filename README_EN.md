# wxpusher-agent-notify-hook

[中文](README.md) · [WxPusher app](https://wxpusher.zjiecode.com/docs/download.html) · [SPT QR code](https://wxpusher.zjiecode.com/api/qrcode/RwjGLMOPTYp35zSYQr0HxbCPrV9eU0wKVBXU1D5VVtya0cQXEJWPjqBdW3gKLifS.jpg)

Get HTML notifications on your phone while the Codex and Claude mobile apps are closed. See when a turn ends or Claude Code needs input, then return to the appropriate client to act. The hook cannot approve requests.

## Install

Use Bash and Python 3.9+ with sqlite3 and ssl on macOS, Linux or WSL. Run on the machine hosting your agent. No pip packages are required.

From a trusted checkout, run `bash install.sh`. For private repositories with GitHub CLI access, use this command.

```bash
gh api --hostname github.com 'repos/wxpusher/wxpusher-agent-notify-hook/contents/install.sh?ref=main' -H 'Accept: application/vnd.github.raw+json' | bash -s -- --github
```

For a publicly readable repository, use this command.

```bash
curl -fsSL https://raw.githubusercontent.com/wxpusher/wxpusher-agent-notify-hook/main/install.sh | bash
```

The wizard is in Chinese. Choose Codex (1), Claude Code (2) or both (3). Choose status (1), preview (2) or full reply (3). Scan the first QR code to install WxPusher, sign in and allow notifications. Copy your Simple Push Token from your profile or scan the second code in WeChat. Paste it at the hidden prompt. Enter y after receiving the test message.

Restart your clients and review the Stop command in Codex via `/hooks`. Ask each agent to reply OK to verify the entire chain. Remove any old project-level WxPusher rules to avoid duplicates.

## Events and privacy

Both clients report main-turn Stop events. A finished response does not guarantee task success. Claude Code also reports StopFailure and selected Notification events for pending approvals and input. No tool parameters or transcript are attached.

Status includes tool, time, event and directory basename. Preview adds a title and up to 500 reply characters. Full raises that limit to 10,000. These two modes may read local session metadata or Claude transcripts to recover titles. Titles and responses can contain confidential information despite best-effort filtering. All messages go to WxPusher over HTTPS.

Local state and backups live under `~/.config/wxpusher-agent-notify-hook/`. The SPT is stored as a mode-600 plaintext file. Environment overrides take precedence in order of `WXPUSHER_SPT`, then `WXPUSHER_SPT_FILE`. Ensure your client inherits them. Agent settings honor `CODEX_HOME` and `CLAUDE_CONFIG_DIR`. Use the same directories during updates and removal.

## Manage

```bash
~/.local/bin/wxpusher-hook doctor
~/.local/bin/wxpusher-hook test
~/.local/bin/wxpusher-hook config --mode preview
~/.local/bin/wxpusher-hook config --waiting off
~/.local/bin/wxpusher-hook disable
~/.local/bin/wxpusher-hook enable
~/.local/bin/wxpusher-hook update --source .
~/.local/bin/wxpusher-hook uninstall --purge
```

Uninstall keeps backups and preserves the SPT unless given --purge. Check the app account, OS permissions and client hook trust if messages are missing. Set WXPUSHER_DRY_RUN=1 for offline testing. Run `python3 -m unittest discover -s tests -v` and refresh hashes with `python3 checksums.py` after edits.

[MIT](LICENSE)
