# Pair your phone on trusted Wi-Fi

**English** · [简体中文](pairing.md) · [Back to the quick start](../README.md#use-your-phone)

Keep the computer awake and the HTTPS service running. Use a private, trusted network shared by your computer and phone. For mobile data or another network, use the separate [remote access guide (in Chinese)](remote.md). Local and remote access require separate pairing. Remote access does not require installing a certificate on your phone.

## Start the service

Run commands from the same project directory as your agent. The example uses the existing `.inkproof-review` channel. If you are starting a new channel, run `inkproof -w .inkproof-review relay "Chapter 4"` once before starting the service. If your workspace is elsewhere, change the path after `-w` in every command. Put it **before** the subcommand.

```sh
inkproof -w .inkproof-review serve --lan --pair --qr
```

If there are several network adapters, replace `--lan` with `--host` followed by the computer's private IPv4 address on the phone's network. For the standalone demo, use `inkproof demo --lan --pair --qr` and use `-w .inkproof-demo` for the management commands below.

The terminal uses Chinese labels. The permanent home address appears below **配对后请收藏此固定地址** when you run `serve`, or next to **固定首页** when you run `pair`. The QR code contains a separate, single-use invitation. Keep the terminal and invitation private.

## Verify the certificate

If you already have a trusted certificate for the address, use its certificate chain and matching private key on the computer. Replace the example hostname with a name the certificate covers and the computer can bind to.

```sh
inkproof -w .inkproof-review serve --host review.example.org --cert fullchain.pem --key server.key --qr
```

Otherwise, `--pair` creates a local certificate for the selected private IPv4 or loopback address. InkProof does not change device trust settings. A phone cannot reach the computer through its loopback address.

1. Use only a workspace you created and control. Transfer **only the public certificate** `InkProof-CA.crt` to your phone through a trusted channel. Keep `server.key` and the workspace on your computer.
2. Match the SHA-256 fingerprint of the certificate's DER data on the phone against the fingerprint on your trusted computer. Stop if you cannot verify the source or the full fingerprint. Installing a root certificate changes what your device trusts. If your device policy prevents it, use a certificate the browser already trusts.
3. If you decide to trust the verified certificate, follow the [Android certificate instructions](https://support.google.com/pixelphone/answer/2844832?hl=en) or [Apple certificate trust instructions](https://support.apple.com/en-us/102390). Manually installed iOS profiles also require enabling SSL trust. Remove the local CA when you no longer need it.
4. Open the permanent HTTPS address in your usual phone browser. A new browser should show **Scan to pair**. If a certificate warning appears, stop and check the address, fingerprint, device clock and trust settings. Do not bypass the warning.

## Pair and verify

Scan the QR code or open the private invitation in the browser you plan to use. Select **Pair and open** (配对并打开). A preview alone does not consume the code. Each local code works once and expires after 60 minutes. Anyone who obtains it could use it first.

Bookmark the permanent home page after pairing. Reopen that bookmark in the same browser to check access. The bookmark alone cannot authorize a new browser. Browser authorization lasts up to 90 days. Switching browsers, clearing site data or using private browsing can require a new code.

On restart, keep the workspace, host, port and certificate unchanged. You can omit `--qr`. If the IP changes, verify the new certificate and pair again. A generated server certificate lasts 360 days. For an expired or damaged certificate, stop the service, securely move the affected host's certificate directory under `.inkproof-access` aside, restart, then verify the new fingerprint before updating trust.

## List and revoke devices

In another terminal, list the paired browsers. Check each device ID and expiry time (到期时间). Labels are only a convenience.

```sh
inkproof -w .inkproof-review devices
```

To revoke one browser, replace `DEVICE_ID` with its ID. Run `devices` again and confirm the ID is gone. That browser's next request should be rejected.

```sh
inkproof -w .inkproof-review revoke DEVICE_ID
```

To disconnect **every** browser and invalidate unused invitations, run `inkproof -w .inkproof-review revoke all`. If you suspect a private key leak, also remove trust in the old CA. Revocation cannot erase information already visible offline, recall downloads or cancel a Codex task you already approved.

To make a fresh local invitation, replace `HOST` with the running service's address and use its actual port.

```sh
inkproof -w .inkproof-review pair --host HOST --port 8787 --qr
```

## Keep access private

- Keep the workspace, private key, QR codes and invitations out of shared folders, screenshots and logs. Invitation URLs include a code in their path. Browser history, scanners and chat previews can retain it.
- The workspace stores credential digests under `.inkproof-access`. The browser uses a Secure, HttpOnly, SameSite=Lax cookie. Ports do not isolate cookies on the same host. Keep untrusted services off that hostname.
- Local pairing does not connect separate networks. Do not expose the local port to the public internet. If you use a proxy, exclude invitation paths, request bodies and cookies from logs.