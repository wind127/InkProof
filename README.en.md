# InkProof

**Reply from your phone. Keep the work in the same Codex session.**

Halfway through a thesis, a copy edit or a code review, you leave your desk. Codex posts 20 comments. Open number seven on your phone, reply beside the source passage and check the revision in that same thread.

[Try it locally](#try-it-locally) · [Connect an agent](#connect-an-agent) · [Pair your phone](#use-your-phone) · [简体中文](README.md)

## One-prompt setup

Paste this into an assistant with terminal access. The sample runs on your computer. Pair your phone separately for real reviews.

```text
Run examples.preview from https://github.com/wind127/InkProof locally. Open it in the local browser and verify three threads.
```

In this fictional example, the score went from 72 to 78. Ask for the difference in points. Check the returned edit from **6% to 6 points**, read the calculation and approve it or send it back.

<p align="center">
  <img src="docs/mobile-review.png" width="304" alt="Phone review showing a score increase from 72 to 78. The author asks to keep both scores and report the point difference.">
  <img src="docs/mobile-diff.png" width="304" alt="The agent replaces 6% with 6 points, explains the calculation, and offers the author a choice to accept or return the change.">
</p>

**Keep your computer and the InkProof server online.** If the agent pauses, delivered replies wait in the local inbox until the session resumes. The interface and CLI prompts are in Simplified Chinese. Messages can be in any language.

## Try it locally

With Python 3.10 or later, run these commands on your computer. The preview uses only the standard library.

```sh
git clone https://github.com/wind127/InkProof.git
cd InkProof
python -m examples.preview
```

Open the **full URL**, including the fragment after `#`, in the browser on that computer. The first thread has a proposed change. Choose **通过** to accept it or **退回** to request another pass, then confirm. Use **意见清单** to open the other two threads and leave a comment. The replies are preloaded. No AI account, model, or manuscript is involved. Ctrl+C closes the preview and clears its temporary workspace.

## Connect an agent

**Using Codex?** Follow the [one-time setup guide in Chinese](docs/codex-skill.md) for the optional [InkProof skill](skills/inkproof/SKILL.md). In your existing conversation, try this prompt.

> $inkproof Review chapter 4 and send each issue to my phone over mobile data. Wait here for my replies. Only edit what I approve, verify the changes, and send them back for review.

The first remote connection requires authorization on the computer and pairing in your phone browser. To connect an agent manually, follow the steps below.

From the repository root, install with `python -m pip install .` in the environment your agent can use. Then, from your project directory, create a channel once and start the server.

```sh
inkproof -w .inkproof-review relay "Chapter 4"
inkproof -w .inkproof-review serve --port 0
```

Leave the server running. Ask your current agent to work from the same directory.

```text
Run inkproof guide. Use -w .inkproof-review before each subcommand.
Review chapter 4. Send each issue with its context as a separate thread.
Use inkproof -w .inkproof-review inbox --wait 300 in this session to read replies.
Answer questions first. Edit only what I approve. Send each revision back as a
result with before, after and verification, then wait for my decision.
```

The agent can be Codex or any tool that can run the CLI and exchange JSON. If the session stops, submitted replies stay in SQLite on your computer. Resume that session and run `inkproof -w .inkproof-review inbox` to pick them up. InkProof cannot wake a closed session.

## Use your phone

Run one of the following server commands in place of the local-only command above. The detailed setup guides are in Chinese.

- **Trusted Wi-Fi** — Use `inkproof -w .inkproof-review serve --lan --pair --qr`. Follow the [pairing guide](docs/pairing.md) to verify the local certificate before pairing.
- **Mobile data or another Wi-Fi network** — Set up the [optional Tailscale Funnel helper](docs/remote.md) on your computer first. Run `inkproof -w .inkproof-review serve --remote --remote-page`. Authorize the node on the computer, scan the one-time code with your phone, then bookmark the HTTPS home page. No phone app, VPN, or custom certificate is needed for this mode.

Keep the computer online. Browser authorization lasts up to 90 days. Pair each origin separately. List devices with `inkproof -w .inkproof-review devices` and revoke one with `inkproof -w .inkproof-review revoke DEVICE_ID`.

Keep drafts in the same tab. After a network interruption, InkProof checks which submitted replies reached the computer before retrying. An update in the same thread pauses retries for your review. Closing the tab may discard unsent drafts. The local database and exported transcripts contain plain text. Keep them, pairing links, and keys private.

[Agent protocol](docs/relay.md) · [Legacy document mode](docs/document-mode.md) · [Contribute](CONTRIBUTING.md) · [MIT license](LICENSE)
