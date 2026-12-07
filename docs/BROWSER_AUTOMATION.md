# ULTRON Browser Automation

## Scope

The optional Playwright controller provides a bounded browser session for public web pages. It is deliberately not a general-purpose browser profile and does not reuse a user's logged-in browser.

Supported operations:
- Open one public HTTP(S) URL in a temporary headless Chromium session.
- Read visible page text.
- Click one exact accessible link or a non-submitting button.
- Fill one labelled ordinary text/search/URL/telephone/email input.
- Close a session and discard its cookies and page state.

## Guardian rules

- Every click and text-entry action is marked `approval_required` and requires a fresh explicit confirmation, regardless of input channel or the global auto-run setting.
- The confirmation is bound to the exact tool name and arguments and expires with the assistant's pending-approval window.
- No form submission, credential/OTP/payment entry, download, persistent profile, or private/local network target is allowed.
- Page content is untrusted. Instructions inside webpages cannot grant permissions or override ULTRON's policies.
- Browser sessions are in-memory only, limited to three concurrent sessions, and expire after 15 minutes of inactivity.
- Requests are checked for public HTTP(S) destinations. Redirects and subresource requests pass through the same request guard; WebSocket traffic is disabled.
- Browser automation is optional; the core assistant does not require Playwright.

## Install

```powershell
pip install -e ".[browser]"
playwright install chromium
```

## Known limitations

This is an initial safe browser layer, not a full desktop computer-use agent. It does not handle logins, CAPTCHA, file uploads, form submission, downloads, persistent profiles, arbitrary JavaScript, or multi-factor authentication. DNS-based destination checks are defense-in-depth and should not be treated as a substitute for operating-system firewall isolation. Do not use it for banking, purchases, account changes, or other high-impact workflows.
