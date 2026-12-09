"""Discover RCAEval cases on disk (spec 008, RCE-002/RCE-003).

RCAEval archives unpack as::

    <dataset>-<system>/<service>_<fault>/<rep>/{inject_time.txt, metrics.csv, logs.csv, traces.csv, ...}

for example ``RE2-OB/checkoutservice_cpu/1/``. The directory name is the ground
truth (root-cause service and fault), so it must never reach a model: callers get
an opaque case id from ``registry.py`` instead.

Downloaded data is untrusted. This module only lists directories and reads small
text files; it never imports or executes anything from the data tree.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# Fault labels per dataset, as they appear in the RCAEval directory names.
# RE2 from the RCAEval paper (Table 2); RE1/RE3 are added when they are downloaded
# and inspected (spec 008 E0), so an unknown label fails loudly instead of passing.
KNOWN_FAULTS: dict[str, frozenset[str]] = {
    "RE1": frozenset({"cpu", "mem", "disk", "delay", "loss"}),
    "RE2": frozenset({"cpu", "mem", "disk", "socket", "delay", "loss"}),
    "RE3": frozenset({"f1", "f2", "f3", "f4", "f5"}),  # code-level faults, opaque labels
}
# RE3-TT ships ``ts-route-service_f3_1/``: a second batch of the same service and fault,
# with its own injection times (not a copy). RCAEval labels its cases ``1-<n>``; here they
# continue the repetition numbers: batch b, folder n -> rep = n + REPS_PER_BATCH * b.
REPS_PER_BATCH = 3
KNOWN_SYSTEMS = frozenset({"OB", "SS", "TT"})

_DATASET_DIR = re.compile(r"^(RE[123])-([A-Z]{2})$")
_CASE_DIR = re.compile(r"^(?P<service>[a-z0-9-]+)_(?P<fault>[a-z0-9]+)(?:_(?P<batch>[0-9]+))?$")


class RcaevalLayoutError(ValueError):
    """The data tree does not look like an RCAEval archive."""


@dataclass(frozen=True, order=True)
class Case:
    dataset: str      # RE1 | RE2 | RE3
    system: str       # OB | SS | TT
    service: str      # ground-truth root-cause service (lowercase, as in the archive)
    fault: str        # ground-truth fault label
    rep: int          # repetition number (1-based)
    path: Path        # absolute path of the repetition directory

    @property
    def key(self) -> str:
        """Stable, human-readable key. Contains the answer: never show it to a model."""
        return f"{self.dataset}-{self.system}/{self.service}_{self.fault}/{self.rep}"


def parse_dataset_dir(name: str) -> tuple[str, str]:
    m = _DATASET_DIR.match(name)
    if not m or m.group(2) not in KNOWN_SYSTEMS:
        raise RcaevalLayoutError(f"not an RCAEval dataset directory: {name!r}")
    return m.group(1), m.group(2)


def parse_case_dir(name: str, dataset: str) -> tuple[str, str, int]:
    """``<service>_<fault>[_<batch>]`` -> (service, fault, batch); batch 0 when absent."""
    m = _CASE_DIR.match(name)
    if not m:
        raise RcaevalLayoutError(f"not a <service>_<fault> directory: {name!r}")
    fault = m.group("fault")
    known = KNOWN_FAULTS.get(dataset)
    if known is None:
        raise RcaevalLayoutError(f"fault labels for {dataset} not declared yet (inspect first)")
    if fault not in known:
        raise RcaevalLayoutError(f"unknown fault {fault!r} for {dataset} in {name!r}")
    return m.group("service"), fault, int(m.group("batch") or 0)


def read_inject_time(case_dir: Path) -> int:
    """Injection time as a Unix timestamp in seconds."""
    raw = (case_dir / "inject_time.txt").read_text(encoding="utf-8").strip()
    if not raw.isdigit():
        raise RcaevalLayoutError(f"inject_time.txt is not an integer timestamp: {case_dir}")
    return int(raw)


def discover_cases(root: Path) -> list[Case]:
    """List every repetition under ``root`` (a folder holding ``RE?-XX`` directories).

    Only numeric repetition folders count. Anything else inside a case directory
    (``multi-source-data/``, ``.DS_Store``) is ignored: RE2-OB ships a stray copy of
    rep 1 under ``multi-source-data/`` that would otherwise be counted twice.
    """
    root = Path(root).resolve()
    if not root.is_dir():
        raise RcaevalLayoutError(f"data root does not exist: {root}")
    cases: list[Case] = []
    for ds_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        dataset, system = parse_dataset_dir(ds_dir.name)
        for case_dir in sorted(p for p in ds_dir.iterdir() if p.is_dir()):
            service, fault, batch = parse_case_dir(case_dir.name, dataset)
            for rep_dir in sorted(p for p in case_dir.iterdir() if p.is_dir()):
                if not rep_dir.name.isdigit():
                    continue
                if not (rep_dir / "inject_time.txt").is_file():
                    raise RcaevalLayoutError(f"missing inject_time.txt in {rep_dir}")
                n = int(rep_dir.name)
                if batch and not 1 <= n <= REPS_PER_BATCH:
                    raise RcaevalLayoutError(f"batch folder with rep {n} > {REPS_PER_BATCH}: {rep_dir}")
                cases.append(Case(dataset, system, service, fault, n + REPS_PER_BATCH * batch, rep_dir))
    if not cases:
        raise RcaevalLayoutError(f"no cases found under {root}")
    return sorted(cases)
