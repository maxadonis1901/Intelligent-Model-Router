# Verified facts

Each fact from the brief's B6 (and anything else relied on), checked against the tool or official
source, with the date and how.

## Package names (2026-11-25, IMR-47)
| Name | Registry | Result | How |
|---|---|---|---|
| `intelligent-model-router` | npm | free (404) | `npm view intelligent-model-router` |
| `intelligent-model-router` | PyPI | free (404) | `GET https://pypi.org/pypi/intelligent-model-router/json` |
| `intelligent_model_router` | PyPI | free (404, same normalised name) | as above |
| `imr` | npm | **taken** (`imr@1.0.0`) | `npm view imr` |

`imr` is only our command alias, not a package name, so it does not block us. A user who also
has the npm package `imr` installed globally would have two `imr` commands; the long name
`intelligent-model-router` always works. PyPI can still refuse a free-looking name that is too similar to
an existing project; that is only known when the name is claimed.

## Clara (2026-11-25, Step 0)
| Brief says | Found | How |
|---|---|---|
| Package `clara-ipm`, command `clara`, Node 22+ | True: `clara-ipm@0.1.0`, bins `clara` and `clara-ipm`, `engines.node >=22` | `npm view clara-ipm` |
| Checks run only after a person runs `clara trust` | `clara help verify`: "The commands run only once they are trusted" | help text |
| 18 MCP tools incl. the eleven named | True: 18 listed in the bundled `plugin/skills/clara/tools.md`, all eleven present | package files |
| `review.mode` can make checks approve | `gates` is one of `human`, `agent`, `gates` | `dist/schemas/config.schema.json` |
| `clara serve` | Agents cannot start it: "the page acts for a person" | `clara help serve` |
