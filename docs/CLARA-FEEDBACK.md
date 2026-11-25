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
