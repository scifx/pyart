# AGENTS.md

Instructions for AI agents and automated contributors working in this
repository. Read this before touching code or Git state.

`CONTRIBUTING.md` has the project rules (stdlib only, style, testing). This
file covers what is specific to working here as an agent — especially the
things that have already gone wrong once.

---

## 1. Start every session by reconciling Git state

**The sandbox working tree and the branch pointer can disagree.**

This has happened: the workspace was restored from a snapshot whose branch
pointer sat on an old merge while the files on disk were much newer work. A
commit made in that state has *no common ancestor* with the branch that is
actually on the remote — and a `git push --force` would have destroyed a full
day of commits (60 of them).

Before doing any work, run:

```sh
git fetch origin
git status -sb                      # branch, ahead/behind, dirty files
git log --oneline -1 HEAD
git log --oneline -1 origin/$(git branch --show-current)
git merge-base HEAD origin/$(git branch --show-current)   # empty == unrelated histories
```

Rules that follow from this:

* **Never `git push --force`** (nor `--force-with-lease` without explicit
  user approval). If a push is rejected, stop and investigate.
* An empty `git merge-base` means two unrelated histories. Do **not** delete
  either side. Verify equivalence first (see §2), then merge with
  `--allow-unrelated-histories` and resolve deliberately.
* Always create a backup ref before a risky operation:
  `git branch backup/<what>-<date> HEAD`.
* Commit locally; only push when asked.

### Verifying two histories are equivalent before merging

Compare *behaviour*, not just file lists:

```sh
# registered builtins must match exactly
python3 -c "from arturo import Interpreter; print(len(list(Interpreter().library.items())))"

# same for the other tree, via a worktree
git worktree add -f /tmp/other <ref>
cd /tmp/other && PYTHONPATH=/tmp/other python3 tests/test_language.py
```

Then `comm` the sorted builtin lists both ways. A difference in either
direction is a real regression — investigate before merging. Remember to
`git worktree remove /tmp/other --force` afterwards.

---

## 2. Never trust a green gate as proof

This repository has twice had a **fake green light**: automation reported
success while a core primitive was broken.

* `ensure` was silently passing on valueless blocks. Of the 8380 `ensure`
  sites in the official suites, **every one is written to pass** — a mutant
  that makes `ensure` accept everything still scored 67/80. Mutation testing
  proved the suites cannot see the bug.
* `first` and `is` were registered with their `@pymeta` decorator attached to
  a *helper function*, so they had no documentation, no attributes and no
  examples. Every gate passed because no gate checks where metadata landed.

So:

* When you fix something, **add a gate that fails without the fix**. Verify
  that by reverting the fix and watching the gate go red.
* Prefer several small, focused gates over one broad one. The existing ones:
  `tests/test_language.py`, `tools/ensure_parity.py`, `tools/types_parity.py`,
  `tools/methods_parity.py`, `tools/official_tests.py`,
  `tools/examples_check.py`.
* After changing a decorator, run the structural check in §5.

---

## 3. Follow the upstream source, not the reference binary

The reference binary and the official source can disagree; when they do,
**the source wins** (`https://github.com/arturo-lang/arturo`, currently
`0.10.1-dev`, rev 180).

Worth knowing before you "fix" a divergence:

* The reference binary **hangs** on `ensure` with a valueless block
  (`print`, `do []`, a bare store) and has to be SIGKILLed. That is the
  reference's own defect (see `docs/UPSTREAM_BUGS.md`). pyart raises a clean
  Assertion Error instead — deliberately.
* Arturo has **no** implicit "call a zero-argument method because you named
  it" rule. `a\speak` alone fetches and discards. To run it you need
  `a: to :animal []!` or `do -> a\speak`. This is by design, documented in
  upstream's own `method` example; do not "fix" it into an implicit call.
* A type's own `get` magic method is the only case where fetching runs user
  code.
* `iterator` / `iterator?` are **fork extensions**, not upstream. Their
  absence from the official source is not porting debt.

---

## 4. Running the gates

```sh
python3 tests/test_language.py                              # 163 checks
python3 tools/ensure_parity.py                              # ensure contract
python3 tools/types_parity.py                               # define/is/parse errors
python3 tools/methods_parity.py                             # when a method runs
python3 tools/official_tests.py --upstream /path/to/arturo   # 80 official tests
python3 tools/examples_check.py                             # every info example
```

`--upstream` must point at a real checkout of the reference repository. The
harness copies tests into a scratch directory and gives every case its **own**
working directory — the suites write, rename and delete files, and a shared
directory makes them race.

Use `--only <substring>` and `--keep` to iterate on one test. Note that the
score is not stable across upstream revisions; always compare against a
baseline you measured yourself on the same checkout.

---

## 5. Builtin metadata must sit on the registered function

`@pymeta(...)` describes a builtin; it must decorate the function that
`@impl` / `@builtin` registers. Attaching it to a neighbouring helper
silently strips the builtin's description, attributes and examples.

Check the whole tree:

```sh
python3 - <<'PY'
import ast, glob
bad = []
for path in sorted(glob.glob('arturo/builtins/*.py')):
    for node in ast.parse(open(path, encoding='utf-8').read()).body:
        if not isinstance(node, ast.FunctionDef):
            continue
        names = [d.func.id if isinstance(d, ast.Call) and isinstance(d.func, ast.Name)
                 else getattr(d, 'id', '') for d in node.decorator_list]
        reg = 'impl' in names or 'builtin' in names
        if reg and 'pymeta' not in names:
            bad.append((path, node.name, 'no @pymeta', node.lineno))
        if 'pymeta' in names and not reg:
            bad.append((path, node.name, '@pymeta misplaced', node.lineno))
print(bad or 'clean')
PY
```

It must print `clean`.

---

## 6. Working with the official examples

`tools/examples_check.py` runs every `info` example in a throw-away
directory. Two upstream conventions matter:

* An example may end with the documented-failure marker
  (`; >> Assertion | ...` followed by `;        error |`). Those must exit
  non-zero with the named error — succeeding is the failure.
* A handful of upstream examples are simply **wrong** (undefined variables,
  typos). Reproduce them faithfully rather than "fixing" them in pyart; see
  `docs/UPSTREAM_BUGS.md` for the known list, and check there before
  assuming pyart is at fault.

Never run an example against the checkout root — some of them really do
`rename "README.md"` and `delete` files.

---

## 7. House keeping

* stdlib only. No third-party packages (`CONTRIBUTING.md`). That rules out
  `markdown`, `mistune`, `lxml`, `html5lib` and friends.
* Heredocs in this shell mangle Arturo and Python source. Use `write_file`
  to create test scripts.
* Scratch files go in `.scratch/` (git-ignored content, never committed) or
  `/tmp`. Delete them before committing — residue in the repo root has
  broken the test suite before.
* Judge a run by its exit code, `stdout` and `stderr` separately. Piping
  through `head` truncates output and has caused a false "side effect lost"
  conclusion.
* `python3 -m arturo` needs the repository root as cwd, or
  `PYTHONPATH=/path/to/pyart`.
