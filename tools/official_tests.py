#!/usr/bin/env python3
"""
official_tests.py - run the official Arturo test suite against Pyart.

Usage:

    python3 tools/official_tests.py [--upstream /path/to/arturo] [--jobs N]
                                    [--timeout SECONDS] [--suite unittests|errors|all]
                                    [--only SUBSTRING] [--list] [--keep]

``--upstream`` must point at a checkout of the reference repository
(arturo-lang/arturo).  The pinned revision used for this port is
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``; any other revision can be
used, but the expected outputs will be compared as-is.

The tests are copied to a scratch directory first (the ``errors`` suite
prints relative paths such as ``tests/errors/foo.art`` and several
``unittests`` write files into the working directory), so the checkout is
never modified.

Comparison follows ``tools/tester.art`` in the reference repository:

* ``unittests``: stdout of ``arturo --no-color <script>`` is compared to the
  ``.res`` file after ``split.lines`` + ``strip`` (line lists; trailing
  whitespace on each line is ignored).
* ``errors``: both outputs are normalized to whitespace-separated words with
  every ``═`` removed and every ``\\`` converted to ``/``, then compared.

Exit status of the child process is *not* compared (the reference runner
does not compare it either).  The report prints per-file results and a
summary; ``--only`` restricts to matching file names.
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_PINNED = "c39990de95b7bdc0b99ad58bc072bafa33b9f43f"


def find_tests(upstream: str, suite: str):
    pairs = []
    root = os.path.join(upstream, "tests")
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            if not name.endswith(".res"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, name), root)
            parts = rel.split(os.sep)
            top = parts[0]
            if suite != "all" and top != suite:
                continue
            if top == "web":
                # web suite runs the JS build; out of scope here
                continue
            script = os.path.join(dirpath, name[:-4] + ".art")
            if not os.path.exists(script):
                continue
            pairs.append((rel, os.path.join(dirpath, name), script))
    return sorted(pairs)


def norm_lines(text: str):
    lines = [line.rstrip() for line in text.strip().splitlines()]
    return [line for line in lines]


def norm_words(text: str):
    text = text.replace("═", "").replace("\\", "/")
    return text.split()


def run_one(rel, res_path, script_path, scratch, timeout, color_off):
    # recreate the relative layout inside the scratch dir
    rel_script = os.path.join("tests", rel[:-4] + ".art")
    rel_res = os.path.join("tests", rel)
    dst_script = os.path.join(scratch, rel_script)
    dst_res = os.path.join(scratch, rel_res)
    os.makedirs(os.path.dirname(dst_script), exist_ok=True)
    if not os.path.exists(dst_script):
        shutil.copy(script_path, dst_script)
        shutil.copy(res_path, dst_res)
    env = dict(os.environ)
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    env["HOME"] = scratch  # keep user's real ~/ untouched
    cmd = [sys.executable, "-m", "arturo"] + (["--no-color"] if color_off else []) + [rel_script]
    started = time.time()
    try:
        proc = subprocess.run(cmd, cwd=scratch, env=env, timeout=timeout,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stdout, stderr = proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")
        error = None
    except subprocess.TimeoutExpired:
        stdout, stderr, error = "", "", f"TIMEOUT after {timeout}s"
    elapsed = time.time() - started

    with open(dst_res, encoding="utf-8") as fh:
        expected = fh.read()

    is_errors = rel.startswith("errors")
    if is_errors:
        passed = norm_words(stdout + "\n" + stderr) == norm_words(expected)
    else:
        passed = norm_lines(stdout) == norm_lines(expected)
    return {
        "rel": rel,
        "passed": passed,
        "error": error,
        "exit": proc.returncode if error is None else None,
        "elapsed": elapsed,
        "stdout": stdout,
        "stderr": stderr,
        "expected": expected,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--upstream", default=os.environ.get("ARTURO_UPSTREAM", "/tmp/arturo-upstream"),
                        help="path to the reference checkout (default: /tmp/arturo-upstream "
                             "or $ARTURO_UPSTREAM)")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--suite", choices=["unittests", "errors", "all"], default="all")
    parser.add_argument("--only", default="", help="substring filter on the test file path")
    parser.add_argument("--list", action="store_true", help="list matching tests and exit")
    parser.add_argument("--keep", action="store_true", help="keep the scratch directory")
    args = parser.parse_args(argv)

    if not os.path.isdir(os.path.join(args.upstream, "tests")):
        print(f"error: no 'tests' directory in {args.upstream!r}; "
              f"pass --upstream /path/to/arturo (pinned revision {_PINNED})",
              file=sys.stderr)
        return 2

    pairs = find_tests(args.upstream, args.suite)
    if args.only:
        pairs = [p for p in pairs if args.only.lower() in p[0].lower()]
    if args.list:
        for rel, _res, _art in pairs:
            print(rel)
        return 0
    if not pairs:
        print("no tests matched", file=sys.stderr)
        return 1

    scratch = tempfile.mkdtemp(prefix="pyart-official-tests-")
    SCRATCH_ROOT = scratch
    # some suites reach for repository-root files by relative path
    # (`zip ... ["README.md"]` in lib.files). Upstream runs them from the
    # repository root, so mirror that in the scratch dir.
    for fixture in ("README.md", "LICENSE"):
        src = os.path.join(REPO_ROOT, fixture)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(scratch, fixture))

    def job(pair):
        rel, res, script = pair
        # every test gets its own working directory: the `unittests` suites
        # write, rename and delete files (`lib.files` zips README.md, paths
        # creates temp trees), so a shared scratch dir makes them race and
        # fail non-deterministically.
        local = tempfile.mkdtemp(prefix="pyart-case-", dir=SCRATCH_ROOT)
        try:
            for fixture in ("README.md", "LICENSE"):
                src = os.path.join(REPO_ROOT, fixture)
                if os.path.exists(src):
                    shutil.copy(src, os.path.join(local, fixture))
            return run_one(rel, res, script, local, args.timeout, True)
        except Exception as exc:  # never let one test kill the run
            return {"rel": rel, "passed": False, "error": f"{type(exc).__name__}: {exc}",
                    "exit": None, "elapsed": 0.0, "stdout": "", "stderr": "",
                    "expected": ""}

    results = []
    started = time.time()
    with futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for result in pool.map(job, pairs):
            results.append(result)
            mark = "[   YES   ]" if result["passed"] else "[  FAIL  ]"
            print(f"{mark} {result['rel']} ({result['elapsed']:.1f}s)"
                  + (f" - {result['error']}" if result["error"] else ""), flush=True)
    elapsed = time.time() - started

    passed = sum(1 for r in results if r["passed"])
    total = len(results)
    print()
    print(f"{passed} of {total} official tests passed "
          f"({100.0 * passed / total:.1f}%) in {elapsed:.1f}s")
    if passed != total:
        print("\nfailed:")
        for r in results:
            if not r["passed"]:
                print(f"  - {r['rel']}" + (f" ({r['error']})" if r["error"] else ""))

    if args.keep:
        print(f"\nscratch kept at {scratch}")
    else:
        shutil.rmtree(scratch, ignore_errors=True)
    return 0 if passed == total else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
