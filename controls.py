"""Prove that a check can fail: run it on a clean copy, plant a known fault, run it again.

usage: python controls.py PROJECT CONTROL [CONTROL ...]

Each control is a text file beside a patch. See README.md for the format.
Exit status: 0 if every fault was caught for its stated reason, 1 if not, 2 if a control cannot be read.
"""
from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CAUGHT = "caught"
OTHER = "failed for another reason"
MISSED = "missed"
NOT_RUN = "could not run"
KEYS = {"check", "fault", "reason", "origin"}


def read(path):
    """Read `key: value` lines. Every key is needed, and only `reason` may repeat."""
    control = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = (part.strip() for part in line.partition(":"))
        if key not in KEYS or not value:
            raise ValueError(f"{path}, line {number}: cannot read {line!r}")
        if key in control and key != "reason":
            raise ValueError(f"{path}, line {number}: {key} is given twice")
        control.setdefault(key, []).append(value)
    if missing := KEYS - set(control):
        raise ValueError(f"{path}: missing {', '.join(sorted(missing))}")
    return {key: value if key == "reason" else value[0] for key, value in control.items()}


def run(command, folder, timeout):
    """Return the exit status (None after a timeout) and everything the command printed."""
    # Git sets variables such as GIT_DIR inside hooks. They would point at the wrong repository.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(folder.parent)
    try:
        done = subprocess.run(
            command, cwd=folder, env=env, timeout=timeout, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        return None, f"no answer after {timeout:g} seconds"
    return done.returncode, done.stdout.replace(f"{folder}{os.sep}", "")


def telling_line(output):
    """Return the last line that mentions an error, or else the last line."""
    lines = [line.strip() for line in output.splitlines() if line.strip()] or ["no output"]
    return ([line for line in lines if "error" in line.lower()] or lines)[-1]


def prove(path, project, timeout=600):
    """Return one of the four results, and one line that explains it."""
    control = read(path)
    check = shlex.split(control["check"])
    fault = (path.parent / control["fault"]).resolve()
    if not fault.is_file():
        raise ValueError(f"{path}: no such fault {control['fault']}")

    # The fault gets its own copy, because caches left by the clean run could hide it.
    with tempfile.TemporaryDirectory() as scratch:
        clean, faulty = Path(scratch).resolve() / "clean", Path(scratch).resolve() / "faulty"
        for copy in (clean, faulty):
            shutil.copytree(project, copy, symlinks=True, ignore=shutil.ignore_patterns(".git"))

        try:
            status, output = run(check, clean, timeout)
        except OSError as error:
            return NOT_RUN, str(error)
        if status != 0:
            return NOT_RUN, f"the check does not pass without the fault: {telling_line(output)}"
        if early := [reason for reason in control["reason"] if reason in output]:
            return NOT_RUN, f"the reason appears without the fault: {early[0]}"

        status, output = run(["git", "apply", str(fault)], faulty, timeout)
        if status != 0:
            return NOT_RUN, f"renew this control, its fault no longer fits: {telling_line(output)}"

        status, output = run(check, faulty, timeout)
    if status == 0:
        return MISSED, "the check passes with the fault in place"
    if absent := [reason for reason in control["reason"] if reason not in output]:
        return OTHER, f"not in the output: {absent[0]} (it says: {telling_line(output)})"
    return CAUGHT, "; ".join(control["reason"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("project", type=Path, help="folder with the code to check")
    parser.add_argument("controls", type=Path, nargs="+", help="control files")
    parser.add_argument("--timeout", type=float, default=600, help="seconds for each run of a check")
    args = parser.parse_args(argv)
    if not args.project.is_dir():
        parser.error(f"no such folder: {args.project}")
    results = []
    for path in args.controls:
        try:
            result, detail = prove(path, args.project, args.timeout)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        results.append(result)
        print(f"{result}: {path.stem}\n    {detail}", flush=True)
    caught = results.count(CAUGHT)
    print(f"{caught} of {len(results)} faults caught for the stated reason")
    return 0 if caught == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
