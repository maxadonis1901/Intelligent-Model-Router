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
