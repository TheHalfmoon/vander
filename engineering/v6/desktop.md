# W11 · Private Linux desktop

The [desktop server](../../interactive/desktop.py) runs the existing invitation, takeover and recording controls against a real Xvfb framebuffer. Its [fixed release panel](../../interactive/desktop.c) is the only graphical client. The viewer can watch the screen and, with the correct grant, change one release version or review captures. The browser fixture remains a separate entry point.

## Verification

On Ubuntu 26.04 LTS under WSL, Xvfb 21.1.22, Bubblewrap 0.11.1, Xauth, GCC 15, Xlib, XTest, libpng development headers and the standard Linux tools were already installed. No additional packages or system changes were required. The fixture needs working unprivileged user, mount, PID and network namespaces. If a prerequisite is missing, leave the desktop unavailable.

From the repository root on Linux run the following.

```sh
VANDER_XVFB_TEST=1 python3 -B -m unittest -v interactive.test_desktop interactive.test_session
```

The [two desktop tests](../../interactive/test_desktop.py) and eight consent tests passed. Require all ten tests to execute. Without explicit opt-in or Linux, the desktop tests skip. The desktop checks ran two Xvfb servers concurrently on identical private display numbers. Updating one changed its decoded RGB scanlines and left the other unchanged. Both exited with status zero.

The HTTP journey proved view-only denial, single-use invitations, takeover, invalid-input rejection, changed pixels, 17 captures in a 16-frame recording ring, playback, owner-only metrics, revocation, purge, and restart with a fresh display. A separate mid-capture revocation discarded the frame. On Windows, `node --test interactive/session.test.ts` passed both shared-handler checks, including rejection of a mutation that removed post-capture consent verification. The Node check uses a synthetic page. The Linux tests read the X server directly.

## Interactive use

On a private Linux workstation, supply a fresh 32–128 character URL-safe `VANDER_SESSION_OWNER` secret through a trusted local launcher. Run `python3 -B -m interactive.desktop` and open the printed IPv4 loopback URL in separate owner and viewer windows. Keep the owner credential out of URLs and shell history. Follow the [existing viewer controls](../../interactive/README.md#try-the-local-viewer). Never forward this port. A new invitation invalidates the previous viewer and clears stored frames. Restart requires fresh consent and resets the panel to v1.

## Boundaries

- Bubblewrap creates a private network, PID and mount environment. The app checks the network namespace differs from the launcher before opening X. Only a read-only system tool tree and the fixed source file are mounted alongside private temporary storage, proc and device files. No home directory, X socket, desktop cookie, agent, proxy or display environment is inherited. The compiler writes into disposable storage. Xvfb uses private authorization and disables TCP.
- The network listener lives outside the desktop and binds only to 127.0.0.1. Pipes carry fixed frame requests and validated version strings. A permitted edit uses XTest to click the fixed Apply button in this display. It accepts up to 20 ASCII letters, numbers, dots, hyphens or underscores. No shell, desktop command, arbitrary keyboard input, navigation or file transfer is exposed.
- Capture reads a 580 × 230 RGB root image through XGetImage. The session gate checks consent before and after capture. PNG output is capped at 1 MiB per frame, with at most 16 in memory. Already delivered frames cannot be recalled. The audit endpoint adds frames, encoded bytes, edits and panel CPU and peak resident memory samples. These samples exclude the compiler, X server and viewer and cannot support billing.
- A five-minute wall timer includes compilation. Per-process limits set 30 CPU seconds, 512 MiB virtual address space, 128 file descriptors and no core dumps. These are local bounds. There is no aggregate tenant budget or independently enforced VM lease.
- This fixture demonstrates an isolated graphical session with a fixed application. General-purpose remote desktops, public ingress, external authentication, durable session restoration, guest-backed browser transport and independent isolation review remain open. The existing browser fixture uses an ephemeral profile. No host application or existing display was inspected or controlled.
