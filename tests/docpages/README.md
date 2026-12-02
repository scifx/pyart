# Vendored Arturo documentation pages

The two `.art` files in this directory are **byte-for-byte copies** of the official
Arturo documentation, vendored so the port can be held accountable to what the
documentation teaches. Do not edit them; re-sync from upstream instead (see below).

| file | page | source |
| --- | --- | --- |
| `in-a-nutshell.art` | *Learn Arturo in 15 minutes* | official website source: `arturo-lang/arturo-io`, `src/pages/documentation/in a nutshell.art` |
| `language.art` | *Language* reference | official website source: `arturo-lang/arturo-io`, `src/pages/documentation/language.art` |

Vendored 2026-11-30 from the website-source repository
(`github.com/arturo-lang/arturo-io`, commit `2cefa6b88d92bb7f12b94f005a7dcc8f99388b87`,
2026-11-20). Both copies verified byte-identical against that commit. The rendered
pages live at <https://arturo-lang.io/documentation/>.

Upstream Arturo (`github.com/arturo-lang/arturo`) is MIT-licensed; these pages are
reproduced here unmodified, for testing and interoperability.

`overrides.json` is local to this project — it records the blocks that cannot be
executed as written and why (documentation bugs, page-order artifacts, features not
yet ported). Everything not listed there is expected to run, and does:

- `in-a-nutshell.art` — one script; runs with one docs-bug line overridden
  (`map 1..10 => [2*]`, which hangs the reference binary itself).
- `language.art` — 96 `arturo` fragments, run cumulatively in page order in one
  interpreter (this is how the page is meant to be read). REPL transcript markers
  (`> `) are stripped by the runner.

## Re-syncing

```console
$ git clone --depth 1 https://github.com/arturo-lang/arturo-io /tmp/arturo-io
$ cp "/tmp/arturo-io/src/pages/documentation/in a nutshell.art" tests/docpages/in-a-nutshell.art
$ cp /tmp/arturo-io/src/pages/documentation/language.art tests/docpages/language.art
$ python3 tools/doc_examples.py all
```

Any change in the output of that last command is a real behavioral change in the port
(or in the upstream docs — in which case re-check `overrides.json` line by line).
