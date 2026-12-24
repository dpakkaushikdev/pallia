"""The whole test suite in parts that run at the same time: ``python -m scripts.run_tests [--parts 4] [pytest options]``.

Every test file goes to exactly one part, so nothing is left out; each part is a pytest of its own with its own throwaway
database (``tests/conftest.py`` makes one a process). Files keep their alphabetical order inside a part. The parts are
balanced by how long each file took the last time (``data/test_times.json``, not in git). Exits 1 when any part fails.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMES = ROOT / "data" / "test_times.json"


def split(files: list[Path], parts: int, times: dict[str, float]) -> list[list[Path]]:
    """The longest file first, each to the part with the least to do so far."""
    loads: list[tuple[float, list[Path]]] = [(0.0, []) for _ in range(parts)]
    for path in sorted(files, key=lambda p: (-times.get(p.stem, 2.0), p.stem)):
        at = min(range(parts), key=lambda i: loads[i][0])
        loads[at] = (loads[at][0] + times.get(path.stem, 2.0), [*loads[at][1], path])
    return [sorted(chosen) for _, chosen in loads if chosen]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--parts", type=int, default=4)   # half the cores of the PC this is run on
    options, extra = parser.parse_known_args()
    files = sorted((ROOT / "tests").glob("test_*.py"))
    times = json.loads(TIMES.read_text(encoding="utf-8")) if TIMES.exists() else {}
    began, counts, failed = time.monotonic(), {}, False
    with tempfile.TemporaryDirectory() as folder:
        running = []
        for number, chosen in enumerate(split(files, options.parts, times)):
            log, report = Path(folder) / f"{number}.log", Path(folder) / f"{number}.xml"
            command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}", *extra,
                       *(str(path.relative_to(ROOT)) for path in chosen)]
            running.append((subprocess.Popen(command, cwd=ROOT, stdout=log.open("wb"), stderr=subprocess.STDOUT), log, report))
        for process, log, report in running:
            code = process.wait()
            text = log.read_text(encoding="utf-8", errors="replace")
            for number, word in re.findall(r"(\d+) (passed|failed|skipped|errors?)\b", text.strip().splitlines()[-1]):
                counts[word] = counts.get(word, 0) + int(number)
            if code:
                failed = True
                print(text)
            if report.exists():
                took: dict[str, float] = {}
                for case in ET.parse(report).iter("testcase"):
                    stem = next((bit for bit in case.get("classname", "").split(".") if bit.startswith("test_")), "")
                    took[stem] = took.get(stem, 0.0) + float(case.get("time") or 0)
                times.update({stem: round(seconds, 2) for stem, seconds in took.items() if stem})
    TIMES.parent.mkdir(exist_ok=True)
    TIMES.write_text(json.dumps(times, indent=1, sort_keys=True), encoding="utf-8")
    print(f"{len(files)} files in {len(running)} parts, {time.monotonic() - began:.0f} s: "
          + ", ".join(f"{count} {word}" for word, count in sorted(counts.items())) + (" -- FAILED" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
