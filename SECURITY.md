# Security

## Reporting a problem

Please do not open a public issue. Report it privately through GitHub: on the repository's
**Security** tab, choose **Report a vulnerability**. Say what an attacker can do, on which version and
system, and the steps to show it. You should hear back within a week; a fix and a release follow as
soon as the problem is understood, and you are credited unless you ask not to be.

Only the newest release gets fixes.

## What imr guards

These are the promises a report would most likely break:

- **The proxies and `imr serve` listen on 127.0.0.1 only.** They refuse a request whose `Host` is not
  local or that carries an `Origin` header, so a web page you visit cannot use them.
- **Your API key or sign-in passes through and is never stored or logged.** Only your own settings
  choose where requests go (`proxy.upstream`); a project's settings file cannot.
- **A cloned repository cannot take over imr.** A project's `.intelligent-model-router.json` may change
  routing only. It cannot choose the command `imr run` starts, where requests or the sign-in go, which
  model files load, or where prompts are written.
- **The settings page** (`imr settings`) is served on 127.0.0.1 behind a random token, refuses other
  hosts and origins, and is opened through an owner-only file so the token is not on a command line.
- **Prompts stay on your machine for scoring.** The decision log keeps scores and reasons, not prompt
  text, unless you turn that on.
- **The scoring model is downloaded at a pinned revision** from Hugging Face, and is loaded without
  running code from the download.

## Out of scope

- What the model chooses. A prompt routed to a weaker model than you wanted is a routing problem; please
  open a normal issue.
- Anything that needs someone who can already run commands as you, or read your files.
