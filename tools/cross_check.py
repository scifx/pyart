#!/usr/bin/env python3
"""Cross-check the Python port (pyart) against the reference Arturo binary.

The binary bundled with the scifx/arturo-language-skill repository is the
oracle. This tool runs the same source through both runtimes and reports
where they disagree.

Usage:

    python3 tools/cross_check.py --from-docs           # every inline @pymeta example
    python3 tools/cross_check.py --from-docs --only sort map
    python3 tools/cross_check.py --files tests/example.art
    python3 tools/cross_check.py --from-docs --jobs 8 --json out.json

The reference binary is taken from --binary, or $ARTURO_BIN, or
/tmp/arturo-skill/bin/arturo (the skill's bundled runtime).

Categories:

    identical     both ran clean, same stdout
    both-error    both failed (messages may differ; shown with --verbose)
    MISSING       reference works, port fails    (port is missing/broken)
    EXTRA         port works, reference fails    (port is more permissive)
    MISMATCH      both ran clean, different stdout
    ref-timeout   the reference hung past the timeout (usually a binary bug)
    port-timeout  the port hung past the timeout
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

DEFAULT_BINARY = "/tmp/arturo-skill/bin/arturo"
SKIP_EXAMPLE = ("benchmark",)  # timing output can never match


def run_source(source: str, binary: str, timeout: float) -> tuple[str, str, int]:
    with tempfile.TemporaryDirectory(prefix="arturo-xcheck-") as tmp:
        path = os.path.join(tmp, "case.art")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(source if source.endswith("\n") else source + "\n")
        out = {}
        for name, cmd in (("ref", [binary, "--no-color", "case.art"]),
                          ("port", [sys.executable, "-m", "arturo",
                                    "--no-color", "case.art"])):
            try:
                env = dict(os.environ)
                env["PYTHONPATH"] = ROOT
                proc = subprocess.run(cmd, capture_output=True, text=True,
                                      timeout=timeout, cwd=tmp, env=env)
                out[name] = (proc.stdout, proc.stderr, proc.returncode)
            except subprocess.TimeoutExpired:
                out[name] = ("", "<timeout>", -9)
        return out["ref"], out["port"]


import re as _re

# Environmental noise that can never match between two processes:
# heap addresses printed by inspect/info, and microsecond timestamps.
_NOISE_PATTERNS = [
    (_re.compile(r" *0x[0-9a-fA-F]+"), " 0xADDR"),
    # info prints the address as `address:0x...` with no separating space
    (_re.compile(r"(address:)0x[0-9a-fA-F]+"), r"\1 0xADDR"),
    # wall-clock timestamps differ between two processes run at slightly
    # different instants; normalise the variable part, keep the format
    (_re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"), "TS"),
    (_re.compile(r"(nanosecond\s*:) \d+"), r"\1 TS"),
    # inspect prints the wall-clock fields as they were when the two
    # processes happened to look at the clock; a one-second skew must not
    # count as a mismatch (nanosecond is already normalised above)
    (_re.compile(r"(second\s*:) \d+"), r"\1 TS"),
    (_re.compile(r"(timestamp\s*:) \d+"), r"\1 TS"),
]


def normalize(text: str) -> str:
    out = text
    for pattern, replacement in _NOISE_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


def classify(ref, port):
    ref_out, ref_err, ref_rc = ref
    port_out, port_err, port_rc = port
    ref_out = normalize(ref_out)
    port_out = normalize(port_out)
    if ref_rc == -9 and port_rc == -9:
        if ref_out == port_out:
            return "both-timeout"
        return "both-timeout"
    if ref_rc == -9:
        return "ref-timeout"
    if port_rc == -9:
        return "port-timeout"
    ref_ok, port_ok = ref_rc == 0, port_rc == 0
    if ref_ok and port_ok:
        return "identical" if ref_out == port_out else "MISMATCH"
    if not ref_ok and not port_ok:
        return "both-error"
    if ref_ok:
        return "MISSING"
    return "EXTRA"


def docs_cases():
    # the inline @pymeta/@pyword metadata lives on the registered functions;
    # install every builtin into a throwaway library to reach it (importing
    # the package alone does not populate REGISTRY)
    from arturo.library import Library
    from arturo.builtins import REGISTRY, install
    library = Library()
    install(library)
    for name, function in library.items():
        # only implemented words: the 802-case baseline counts their examples;
        # stub examples would just add hundreds of known-MISSING cases
        if name not in REGISTRY:
            continue
        doc = getattr(function, "doc", None) or {}
        example = doc.get("example") or []
        if isinstance(example, str):
            example = [example]
        for index, item in enumerate(example):
            yield f"{name}#{index}", item, name


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.environ.get("ARTURO_BIN", DEFAULT_BINARY))
    ap.add_argument("--from-docs", action="store_true")
    ap.add_argument("--files", nargs="*", default=[])
    ap.add_argument("--only", nargs="*", default=None,
                    help="only cases whose builtin name matches one of these")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--timeout", type=float, default=6.0)
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    if not os.path.isfile(args.binary):
        print(f"reference binary not found: {args.binary}\n"
              "(pass --binary, or set ARTURO_BIN, or clone "
              "scifx/arturo-language-skill to /tmp/arturo-skill)", file=sys.stderr)
        return 2

    cases = []
    if args.from_docs:
        for cid, source, name in docs_cases():
            if args.only and name not in args.only:
                continue
            if any(skip in source for skip in SKIP_EXAMPLE):
                continue
            cases.append((cid, source))
    for path in args.files:
        with open(path, encoding="utf-8") as fh:
            cases.append((os.path.basename(path), fh.read()))
    if not cases:
        print("no cases selected", file=sys.stderr)
        return 2

    results = {}
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        futures = {pool.submit(run_source, source, args.binary, args.timeout):
                   (cid, source) for cid, source in cases}
        done = 0
        for future in as_completed(futures):
            cid, source = futures[future]
            ref, port = future.result()
            kind = classify(ref, port)
            results[cid] = {"kind": kind, "source": source,
                            "ref_out": ref[0], "ref_err": ref[1], "ref_rc": ref[2],
                            "port_out": port[0], "port_err": port[1], "port_rc": port[2]}
            done += 1
            if done % 50 == 0:
                print(f"... {done}/{len(cases)}", file=sys.stderr)

    counts = {}
    for res in results.values():
        counts[res["kind"]] = counts.get(res["kind"], 0) + 1
    print("=" * 70)
    for kind in sorted(counts):
        print(f"{kind:14s} {counts[kind]}")
    interesting = [cid for cid, res in sorted(results.items())
                   if res["kind"] not in ("identical", "both-error")]
    print("=" * 70)
    for cid in interesting:
        res = results[cid]
        print(f"--- {res['kind']}: {cid}")
        print("    source   :", " ".join(res["source"].split())[:120])
        print("    reference:", repr(res["ref_out"][:200]), f"rc={res['ref_rc']}")
        print("    port     :", repr(res["port_out"][:200]), f"rc={res['port_rc']}")
        if res["kind"] in ("MISSING", "port-timeout", "MISMATCH", "EXTRA") and res["port_err"]:
            print("    port err :", " ".join(res["port_err"].split())[:200])
        if res["kind"] in ("EXTRA", "ref-timeout", "MISMATCH") and res["ref_err"]:
            print("    ref err  :", " ".join(res["ref_err"].split())[:200])
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=1, ensure_ascii=False)
        print(f"\nwrote {args.json}")
    bad = sum(counts.get(k, 0) for k in ("MISSING", "MISMATCH", "EXTRA",
                                        "port-timeout"))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
