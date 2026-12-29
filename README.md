# InkProof

<p align="center">
  <strong>English</strong> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="#one-prompt-setup"><strong>One-prompt setup</strong></a> ·
  <a href="#try-it-locally">Local preview</a> ·
  <a href="#connect-an-agent">Connect Codex</a> ·
  <a href="#use-your-phone">Pair phone</a>
</p>

<a id="what-the-review-looks-like"></a>

**Your draft says “up 6%.” The scores went from 72 to 78.** Review the document on your phone, reply to the Codex comment next to the sentence and check that the edit says “up 6 points” before you approve it.

<p align="center">
  <img src="docs/mobile-review.png" width="304" alt="Phone review showing a score increase from 72 to 78. The author asks to keep both scores and report the point difference.">
  <img src="docs/mobile-diff.png" width="304" alt="The agent replaces 6% with 6 points, explains the calculation, and offers the author a choice to accept or return the change.">
</p>

The screenshots use fictional data. The same workflow works for thesis drafts, copy edits and code reviews.

<a id="one-prompt-setup"></a>

## Quick start

Try the sample with Git and Python 3.10+ before you [pair your phone](#phone-setup).

```text
Run the local preview at https://github.com/wind127/InkProof without connecting a phone or Codex, verify the three prefilled threads and the six-point correction, then report the result without sharing the private link.
```

### Try it locally

The preview uses only the Python standard library and needs no phone, account or model. Use `python3` if that is the Python 3 command on your computer.

```sh
git clone https://github.com/wind127/InkProof.git
cd InkProof
python -m examples.preview
```

Alternatively, [download the ZIP](https://github.com/wind127/InkProof/archive/refs/heads/main.zip), extract it and run the last command from the project root. Open the **full URL** in a browser on the same computer, including the fragment after `#`. Keep it private. Press `Ctrl+C` to stop and clear temporary data.

### From 6% to 6 points

**All three threads are prefilled. The preview does not reply automatically.** On thread 1, check that the score went from 72 to 78 (`78 − 72 = 6`), then choose **Approve** and confirm the decision. Check for the approved status. Choose **Return** instead to request a change. Open **Reviews** to try asking a question on thread 2 or 3.

For a live reply, [connect the original Codex session](#connect-an-agent) and pair your phone. **Keep your computer and the InkProof server online.** If the agent pauses, delivered replies wait in the local SQLite inbox until the session resumes.

## Phone setup

Paste this into the active Codex session inside the project you want to review. Requires Python 3.10+ on your computer and a browser on your phone. InkProof uses your existing session and needs no separate API key. You will need to verify the certificate and scan a private QR code on trusted Wi-Fi.

```text
Follow https://github.com/wind127/InkProof to pair my phone with this Codex session and verify a reply both ways.
```

1. Follow the [setup guide](docs/codex-skill.md). Keep the source in a stable folder, install with `python -m pip install .` inside a Python 3.10+ virtual environment and verify `inkproof guide`. Reuse existing settings and channels; the [skill](skills/inkproof/SKILL.md) can also run directly from the source folder.
2. Use the skill's `session.py` to open or resume `.inkproof-review` in the **user's project**. Default to [trusted Wi-Fi](#use-your-phone): have the owner verify the local certificate fingerprint and scan the private QR code. Enable remote access only on request. Keep pairing links, keys and channel data private and out of Git.
3. Send a harmless check-in from the active session. Wait for a phone reply via `inbox`, answer it in the same thread and confirm the phone receives the reply. Report any unfinished step and leave project files untouched.
4. Share the bookmarkable home URL, channel path and steps to reopen the same channel after a restart.

<p align="center">
  <a href="#records-and-privacy"><img src="https://img.shields.io/badge/privacy-local--first-007f72?style=flat-square" alt="Local-first"></a>
  <a href="#try-it-locally"><img src="https://img.shields.io/badge/python-3.10%2B-3265bc?style=flat-square" alt="Python 3.10+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-536579?style=flat-square" alt="MIT license"></a>
  <a href="https://github.com/wind127/InkProof/actions/workflows/checks.yml"><img src="https://github.com/wind127/InkProof/actions/workflows/checks.yml/badge.svg?branch=main" alt="Checks"></a>
</p>

### Choose a language

Open the globe menu in the top bar. **Interface language** follows the first Chinese or English preference in your browser and falls back to English. Choose **简体中文** or **English** to override it. The browser saves your choices for this site. Messages can be in any language. The CLI still uses Simplified Chinese.

**Review output language** can match the interface or stay in Chinese or English. For example, you can use English menus while requesting Chinese comments on an English manuscript. In relay mode, each new reply carries your preference to the original agent, which decides how to respond. The default leaves the choice to that agent. In [document mode](docs/document-mode.md), new Codex tasks and copied prompts default to Simplified Chinese. Changing settings leaves existing messages, sample text and the manuscript untouched.

## How it works away from your desk

- **Read beside the source.** Expand any thread to inspect the exact passage. InkProof only sends and receives items chosen by your workspace.
- **Drafts survive commutes.** Unsent drafts stay in the active tab per thread. After a network switch, the page checks what already reached your computer before retrying, and pauses for your check if a thread has a newer reply.
- **Inspect exact edits.** When the agent returns a revision, InkProof highlights additions and deletions inline. Return a revision for another pass while keeping earlier requests and diffs intact.

The same relay works for reviewing [product copy](docs/relay-feedback.png), [checking copy edits](docs/relay-result.png) or discussing code and experiment logs. Reading, editing and verifying Word, LaTeX, Markdown or PDF files remains in the original workspace.

## Connect an agent

**Using Codex?** Follow the [one-time setup guide (Chinese)](docs/codex-skill.md) for the optional [InkProof skill](skills/inkproof/SKILL.md), then prompt in your existing session:

> $inkproof Review chapter 4 and send each issue to my phone over mobile data. Wait here for my replies. Only edit what I approve, verify the changes, and send them back for review.

<details>
<summary>Connect Codex or another agent manually</summary>

Install InkProof into the environment your agent uses (`python -m pip install .`), then create a channel once inside your project directory:

```sh
inkproof -w .inkproof-review relay "Chapter 4"
```

Leave the server running (see modes below) and ask your active agent in the same directory:

```text
Run inkproof guide. Use -w .inkproof-review before each subcommand.
Review chapter 4. Send each issue with its context as a separate thread.
Use inkproof -w .inkproof-review inbox --wait 300 in this session to read replies.
Answer questions first. Edit only what I approve. Send each revision back as a
result with before, after and verification, then wait for my decision.
```

Any agent that runs CLI commands and exchanges JSON can use the [agent protocol](docs/relay.md). InkProof cannot wake a closed session.

</details>

## Use your phone

Choose how your phone reaches the server. For a first connection on a trusted network, follow the [English pairing guide](docs/pairing.en.md).

| Where you review | Command on your computer |
| --- | --- |
| Local browser | `inkproof -w .inkproof-review serve --port 0` and open the printed URL |
| Same trusted Wi-Fi | `inkproof -w .inkproof-review serve --lan --pair --qr` — [verify the certificate](docs/pairing.en.md#verify-the-certificate) before scanning |
| Mobile data or another Wi-Fi | Set up the [optional Tailscale Funnel helper (guide in Chinese)](docs/remote.md), then run `inkproof -w .inkproof-review serve --remote --remote-page` |

Remote access is off by default. Browser authorization lasts up to 90 days per origin and requires no phone app, VPN or custom certificate in remote mode.

### Optional desktop model controls

On Windows with the Simplified Chinese Codex desktop interface, follow the [setup guide](docs/desktop-controls.md) to bind one visible conversation. Add `--desktop-controls` to the relay server command to let authorized devices select the model and reasoning level through a local cua-driver. Controls are off by default. Permission prompts require local action.

## Records and privacy

Delivered threads stay in local SQLite on your computer (`inkproof -w .inkproof-review status`). Closing the tab may discard unsent drafts. The channel folder and exported transcripts contain plain text—never commit or publish them.

<details>
<summary>Manage paired devices and export transcripts</summary>

```sh
inkproof -w .inkproof-review devices
inkproof -w .inkproof-review revoke DEVICE_ID
inkproof -w .inkproof-review report .inkproof-review/transcript.md
inkproof -w .inkproof-review stop-remote
```

</details>

[Agent protocol](docs/relay.md) · [Pairing guide](docs/pairing.en.md) · [Remote access (in Chinese)](docs/remote.md) · [Legacy document mode](docs/document-mode.md) · [Formats & limits](docs/formats.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
