# Contributing to pyart

Pyart is a from-scratch Python port of the [Arturo](https://arturo-lang.io) language. There are
no third-party dependencies and no build step — Python 3.9+, run from the repository root.

This document is the short version of the development contract. The long-form story of every
stage lives in [`docs/PROGRESS.md`](docs/PROGRESS.md); changes are logged in
[`docs/CHANGELOG.md`](docs/CHANGELOG.md). Known traps are catalogued in
[`docs/PITFALLS.md`](docs/PITFALLS.md), the extension contract in [`docs/EXTENDING.md`](docs/EXTENDING.md).

---

## Ground rules

1. **Upstream is the source of truth — the upstream *source*, not the bundled binary.**
   When the bundled binary (`arturo 0.10.1-dev+43`) and its own source disagree, the source
   wins and the binary divergence is documented (see
   [`README.md`](README.md) → "Reference source vs the bundled binary"). When in doubt,
   probe both and write the result down.
2. **Evidence first.** Every fix starts from a minimal reproduction script; the fix lands with a
   regression test; the full gate suite runs at the end of the batch — not after every commit.
3. **One fix per commit.** Keep commits small enough to review and revert independently. Docs-only
   commits are separate from code commits.
4. **No third-party dependencies.** The interpreter is standard-library only. Benchmarks and tools
   must also stay stdlib-only.
5. **Never commit generated artifacts** listed in `.gitignore` (benchmark output, caches) or large
   datasets. Reference binaries and scratch probes live in `/tmp`, not in the repo.
6. **Not Implemented beats wrong.** A declared-but-missing builtin raises `Not Implemented` rather
   than silently returning a wrong answer.

## Setting up

```console
$ python3 -m arturo -e 'print 2 * 3 + 4'      # -> 14
$ python3 -m arturo                           # interactive console
```

No `pip install` is required for development.

## Running the gates

Run these from the repository root; all of them must be green before a PR is opened:

```console
$ python3 tests/test_language.py              # 141 language-level checks (fast)
$ python3 tools/doc_examples.py all           # both official doc pages (nutshell + language reference)
$ python3 tools/doc_examples.py nutshell      # in-a-nutshell page only
$ python3 tools/doc_examples.py language      # language reference page only
$ python3 benchmarks/run_examples.py --jobs 4 --timeout 60   # 338/338 reference-pass examples
$ python3 benchmarks/one.py "bead sort"       # debug a single example against its .res file
$ python3 tools/inventory.py                  # builtin coverage report (implemented / stubs)
$ python3 -m compileall -q arturo tests tools # byte-compile check
```

`pytest` is not used; the repository's direct test runner is the gate.

## Working against the reference binary

If you have the reference binary (e.g. from `scifx/arturo-language-skill`), the strongest
single check is byte-identical output comparison — this is how the doc pages and the census
are gated:

```console
$ python3 -m arturo /tmp/arturo-skill/tests/smoke.art   > out.txt && diff out.txt /tmp/arturo-skill/tests/expected-smoke.txt
$ python3 -m arturo /tmp/arturo-skill/tests/verify-rules.art    # 39/39
$ python3 tools/cross_check.py --from-docs --binary /tmp/arturo-skill/bin/arturo --jobs 8   # census
$ python3 tools/cross_check.py --case "builtin.name" --binary ...                           # single case
```

A good habit while porting: write the snippet to a file (the reference implementation parses
`-e` differently), run both, and diff. Some upstream acceptance suites (e.g.
`tests/unittests/lib.iterators.art`) must be executed under a try-wrapped harness — one bad
`ensure` otherwise kills the whole run and hides the rest of the failures.

## Adding or changing a builtin

- Read [`docs/EXTENDING.md`](docs/EXTENDING.md) first — the `@pyword` / `@pymeta` decorators
  are the supported path; annotations drive argument conversion *and* reflection metadata.
- `arturo/signatures.py` declares every name the reference library declares. Parsing is complete
  even for unimplemented words; without an implementation the word installs as a "Not Implemented"
  stub. Fill stubs in per module, mirroring the upstream `src/library/*.nim` layout one-to-one.
- Type annotations on `@pyword` functions become reflection metadata (`info.get`, `arity`,
  `symbols`) with zero extra bookkeeping — keep them honest.
- If a change affects a builtin with an `@pymeta` example, that example runs in
  `test_language.py`; update both together.

## Commits and the changelog

- Commit messages: imperative subject line, a body that says *why* (see `git log` for the style).
- Every user-visible fix or semantic change carries a [`docs/CHANGELOG.md`](docs/CHANGELOG.md)
  entry — same-day, newest first, `Changed` / `Fixed` / `Tests` / `Added` sections, with the gate results that
  closed the stage. Entries marked _(backfilled)_ were reconstructed from `docs/PROGRESS.md`.
- Keep [`docs/PROGRESS.md`](docs/PROGRESS.md) for the full session narrative; the changelog entry
  should be a faithful summary, not a copy.
- Docs-only commits are separate from code commits.

## Filing an issue

Include, in this order:

1. The minimal `.art` snippet that reproduces the problem.
2. What you expected (and, if you can, the reference binary's output: `arturo --no-color probe.art`).
3. What pyart does instead (full traceback or diff).
4. Whether it also happens on the latest `master` of this repository.

## Known deviations and pending work

- [`docs/PITFALLS.md`](docs/PITFALLS.md) — everything known to be broken/unverified right now.
- [`docs/PENDING_FIXES.md`](docs/PENDING_FIXES.md) — the tracked list of pending fixes.
- [`docs/ARTURO_PORT_PLAN.md`](docs/ARTURO_PORT_PLAN.md) — module-by-module port plan.
- [`docs/BUILTIN_STATUS.md`](docs/BUILTIN_STATUS.md) — implemented/stub status (regenerate with
  `python3 tools/inventory.py --markdown > docs/BUILTIN_STATUS.md`).
