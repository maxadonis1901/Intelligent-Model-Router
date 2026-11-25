# Clara feedback

Notes from using clara-ipm 0.1.0 to run this build. Each entry: the command, what I expected,
what I got, and the workaround.

## 1. The npm package ships no `docs/` folder
- Command: `ls node_modules/clara-ipm/docs`
- Expected: `docs/CLI.md` and `docs/MCP.md`, which the README links to (and the brief tells agents to read).
- Got: no `docs/` in the tarball. The README's links (CLI.md, MCP.md, QUERY.md, STATUS.md, media
  images) all point to files that are not in the installed package.
- Workaround: `clara help <command>` is thorough, and `plugin/skills/clara/tools.md` is the MCP
  reference. Suggestion: add `docs/` to `files` in package.json, or point README links at the GitHub URLs.

## 2. `--as` has to be repeated on every command
- Command: every `clara ...` call as an agent.
- Expected: a way to set the actor once for a shell session (the MCP side reads `CLARA_ACTOR`).
- Got: `clara help` documents only the `--as` flag for the CLI. Forgetting it once means acting as the
  person, which the brief calls out as a real risk.
- Workaround: a shell function that always appends `--as agent:claude`.

## 3. Good: building a 65-ticket board from a script was smooth
- `clara add ... --json` returns the new id, so dependencies can be wired by key in one pass.
  `--criteria` repeated per criterion and `--epic` worked first time. About 0.3 s per ticket.

## 4. Epics show up as ordinary cards in `todo`
- Command: `clara board`
- Expected: epics grouped apart from tickets, or hidden from the todo column.
- Got: the nine epics sit at the top of `todo` with the tickets, so the column reads as 62 items to
  do when 9 of them are containers. `clara next` might also offer an epic to an agent (not tried).

## 5. `clara setup claude` writes an unpinned `npx -y clara-ipm mcp`
- Command: `clara setup claude`
- Expected: an MCP entry that runs the version this repo pins in package-lock.json.
- Got: `"command": "npx", "args": ["-y", "clara-ipm", "mcp"]`. With a local install npx uses it, but in
  a fresh clone with no `npm install` it silently downloads and runs the latest `clara-ipm` from the
  registry. Flagged by an automated security review. Suggestion: write `npm exec --no -- clara mcp` (fails
  closed) when the package is a local dependency, or pin `clara-ipm@<version>`. Tracked in IMR-66.

## 6. Gate tickets crowd the "Ready" list
- Command: `clara` (the status view)
- Expected: "Ready" shows the work an agent should pick up next.
- Got: "Ready (7)" lists Gate 1 to Gate 5 first. Gate tickets have no dependencies (as the brief asks)
  and are p0, so they rank as the most ready work long before their step exists. The header also says 7
  but only 5 rows print, with no "and 2 more" line.
- Workaround: the gate descriptions say what each waits for, and I claim gates only when their step is done.
  Suggestion: a `gate` ticket type, or a "waits for" field that keeps a ticket out of Ready without making
  it unclaimable.
- Outcome (IMR-66): `.mcp.json` now runs `npm exec --no -- clara-ipm mcp`, which starts the local 0.1.0 and
  fails with "npx canceled due to missing packages" where it is not installed. Rerunning
  `clara setup claude` reports "would update .mcp.json", so it puts the unpinned form back; don't rerun it
  without restoring this. Also: on npm, the bare name `clara` is a different, unrelated package
  (`clara@0.4.11`), so an `npx -y clara` anywhere would install a stranger's code. The README's
  "the command it installs is clara" makes that mistake easy.

## 7. In `human` review mode a single agent cannot get past the first ticket of a chain
- Command: `clara claim IMR-21 --as agent:claude` (IMR-21 depends on IMR-20, which is in review)
- Expected: either in-review counts as "far enough" for a dependency, or a hint that review mode is the cause.
- Got: `refused: IMR-21 waits for IMR-20.` (exit 3). Until a person approves each ticket, or switches to
  `gates` with trusted checks, a dependency chain moves one ticket per human action.
- Workaround: asked the person to set `review.mode gates`, set and trust the checks, and approve what is waiting.

## 8. `conductor.on_approve` defaults to `pr`, which assumes a branch per ticket
- Found in: `clara help approve` ("`pr` pushes the branch to origin and opens a pull request").
- This build commits straight to `main` with the ticket id in each message, as the brief asks, so tickets
  have no branch. Asked the person to set `conductor.on_approve none` so approval only records the decision.
  Not obvious from `clara init`'s output that this default exists.
