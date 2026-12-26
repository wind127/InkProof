<p align="center">
  <img src="docs/inkproof.svg" width="100%" alt="InkProof: mobile review desk. Reply comment by comment from your phone while your original Codex session keeps working.">
</p>

<p align="center">
  <strong>English</strong> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="#one-prompt-setup"><strong>One-prompt setup</strong></a> ·
  <a href="#try-it-locally">Local preview</a> ·
  <a href="#connect-an-agent">Connect Codex</a> ·
  <a href="#use-your-phone">Pair phone</a>
</p>

<p align="center">
  <a href="#records-and-privacy"><img src="https://img.shields.io/badge/privacy-local--first-007f72?style=flat-square" alt="Local-first"></a>
  <a href="#try-it-locally"><img src="https://img.shields.io/badge/python-3.10%2B-3265bc?style=flat-square" alt="Python 3.10+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-536579?style=flat-square" alt="MIT license"></a>
  <a href="https://github.com/wind127/InkProof/actions/workflows/checks.yml"><img src="https://github.com/wind127/InkProof/actions/workflows/checks.yml/badge.svg?branch=main" alt="Checks"></a>
</p>

# InkProof

**Reply from your phone. Keep the work in the same Codex session.**

Halfway through a thesis, a copy edit or a code review, you step away from your desk. Codex posts 20 comments. Open number seven on your phone, reply right beside the source passage, and inspect the before/after diff in that same thread before approving or sending it back.

## One-prompt setup

Paste this into the active Codex session inside the project you want to review. Requires Python 3.10+ on your computer and a browser on your phone. InkProof uses your existing session and needs no separate API key.

```text
Use README.md in https://github.com/wind127/InkProof. Pair my phone with this project and verify two-way replies. Ask only for missing settings.
```

### Phone setup

1. Follow the [setup guide](docs/codex-skill.md). Keep the source in a stable folder, install with `python -m pip install .` inside a Python 3.10+ virtual environment and verify `inkproof guide`. Reuse existing settings and channels; the [skill](skills/inkproof/SKILL.md) can also run directly from the source folder.
2. Use the skill's `session.py` to open or resume `.inkproof-review` in the **user's project**. Default to [trusted Wi-Fi](#use-your-phone): have the owner verify the local certificate fingerprint and scan the private QR code. Enable remote access only on request. Keep pairing links, keys and channel data private and out of Git.
3. Send a harmless check-in from the active session. Wait for a phone reply via `inbox`, answer it in the same thread and confirm the phone receives the reply. Report any unfinished step and leave project files untouched.
4. Share the bookmarkable home URL, channel path and steps to reopen the same channel after a restart.

### What the review looks like

In this fictional example, the average score rose from 72 to 78. Reply on your phone to keep both scores and report the difference in points. Review the returned edit from **6% to 6 points**, verify `78 − 72 = 6` and approve or return it.

<p align="center">
  <img src="docs/mobile-review.png" width="304" alt="Phone review showing a score increase from 72 to 78. The author asks to keep both scores and report the point difference.">
  <img src="docs/mobile-diff.png" width="304" alt="The agent replaces 6% with 6 points, explains the calculation, and offers the author a choice to accept or return the change.">
</p>

**Keep your computer and the InkProof server online.** If the agent pauses, delivered replies wait in the local SQLite inbox until the session resumes. The UI and CLI prompts are in Simplified Chinese; messages can be in any language.

## How it works away from your desk

- **Read beside the source.** Expand any thread to inspect the exact passage. InkProof only sends and receives items chosen by your workspace.
- **Drafts survive commutes.** Unsent drafts stay in the active tab per thread. After a network switch, the page checks what already reached your computer before retrying, and pauses for your check if a thread has a newer reply.
- **Inspect exact edits.** When the agent returns a revision, InkProof highlights additions and deletions inline. Return a revision for another pass while keeping earlier requests and diffs intact.

The same relay works for reviewing [product copy](docs/relay-feedback.png), [checking copy edits](docs/relay-result.png) or discussing code and experiment logs. Reading, editing and verifying Word, LaTeX, Markdown or PDF files remains in the original workspace.

## Try it locally

With Python 3.10+, run these commands on your computer. The preview uses only the Python standard library and needs no phone, account or model.

```sh
git clone https://github.com/wind127/InkProof.git
cd InkProof
python -m examples.preview
```

Open the **full URL**, including the fragment after `#`, in a browser on that computer. Choose **通过** (Approve) or **退回** (Return) on thread 1, or inspect threads 2 and 3 under **意见清单**. Press `Ctrl+C` to stop and clear the temporary preview state.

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

Choose how your phone reaches the server (detailed guides are in Chinese):

| Where you review | Command on your computer |
| --- | --- |
| Local browser | `inkproof -w .inkproof-review serve --port 0` and open the printed URL |
| Same trusted Wi-Fi | `inkproof -w .inkproof-review serve --lan --pair --qr` — verify the local cert via [pairing guide](docs/pairing.md) |
| Mobile data or another Wi-Fi | Set up the [optional Tailscale Funnel helper](docs/remote.md), then run `inkproof -w .inkproof-review serve --remote --remote-page` |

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

[Agent protocol](docs/relay.md) · [Pairing guide](docs/pairing.md) · [Remote access](docs/remote.md) · [Legacy document mode](docs/document-mode.md) · [Formats & limits](docs/formats.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
