"""RAG corpus over the raw artifacts the KG is built from (spec 007 plan §5, RDS-041).

Same inputs as the KG, minus the observed traces: S1 configuration (manifests, Helm values,
service configuration files), S2 code (the files the S2 extractor scans), S3 contracts and
the S5 curated file. S4 (normal-period traces) is not text a retriever can index; the KG
without S4 is the comparable condition and is reported separately (RCE-009).

The file list is read from the KG build output (``candidates.json``: ``input_sha256``) and
the S2 enumeration is repeated with the S2 extractor's own filters, so the RAG and the KG
read exactly the same files of the same pinned commit. Every file's sha256 is checked
against the KG build before it is chunked.

Chunks are windows of whole lines with overlap. Each chunk's text starts with its path
relative to the source checkout (no repository or organisation name).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from agent_v2.kg.build import curated_path
from agent_v2.kg.model import file_sha256, load_profile
from agent_v2.kg.sources.s2_code import EXTENSIONS, _excluded
from agent_v2.knowledge.interface import PROFILES, ROOT, short_system

CANDIDATES_JSON = {"OB": ROOT / "experiments/v2/kg/ob/candidates.json",
                   "TT": ROOT / "experiments/v2/kg/tt/candidates.json"}
CHUNK_LINES = 60
CHUNK_OVERLAP = 15


@dataclass(frozen=True)
class Chunk:
    id: str          # "<path>:<start>-<end>"
    path: str        # relative to the source checkout
    start: int       # first line, 1-based
    end: int         # last line, inclusive
    source: str      # S1 | S2 | S3 | S5
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


def _sha256(path: Path) -> str:
    # The same hash as the KG build (raw bytes), so the two can be compared.
    return file_sha256(path)


def s2_files(profile, source_root: Path) -> list[str]:
    """The files the S2 extractor scans, enumerated with its own filters."""
    src = profile.raw["source"]
    excludes = src.get("s2_exclude", [])
    out: list[str] = []
    for svc in profile.services:
        if svc.get("src") is None:
            continue
        base = source_root / src["src_dir"] / svc["src"]
        for f in sorted(base.rglob("*")):
            if f.suffix not in EXTENSIONS or not f.is_file():
                continue
            rel = f.relative_to(source_root).as_posix()
            if not _excluded(rel, excludes):
                out.append(rel)
    return out


def corpus_files(system: str, source_root: Path) -> dict[str, str]:
    """rel path -> source tag, for every file in the corpus."""
    s = short_system(system)
    profile = load_profile(PROFILES[s])
    build = json.loads(CANDIDATES_JSON[s].read_text(encoding="utf-8"))
    src = profile.raw["source"]
    protos = set(src.get("proto_files", []))
    files: dict[str, str] = {}
    for rel in build["input_sha256"]:
        # KG inputs are S1 configuration plus S3 contracts: .proto files, or, for a REST
        # system, the controller sources the S3 extractor reads (code files among the inputs).
        files[rel] = "S3" if rel in protos or Path(rel).suffix in EXTENSIONS else "S1"
    for rel in s2_files(profile, source_root):
        files.setdefault(rel, "S2")
    missing = [r for r, h in build["input_sha256"].items() if _sha256(source_root / r) != h]
    if missing:
        raise ValueError(f"{len(missing)} files differ from the KG build (wrong checkout?): "
                         f"{missing[:3]}")
    return dict(sorted(files.items()))


def chunk_text(rel: str, text: str, source: str, lines: int = CHUNK_LINES,
               overlap: int = CHUNK_OVERLAP) -> list[Chunk]:
    rows = text.replace("\r\n", "\n").split("\n")
    while rows and not rows[-1].strip():
        rows.pop()
    step = lines - overlap
    out: list[Chunk] = []
    i = 0
    while i < len(rows):
        j = min(i + lines, len(rows))
        body = "\n".join(rows[i:j])
        if body.strip():
            out.append(Chunk(f"{rel}:{i + 1}-{j}", rel, i + 1, j, source,
                             f"File: {rel} (lines {i + 1}-{j})\n{body}"))
        if j == len(rows):
            break
        i += step
    return out


def build_corpus(system: str, source_root: Path) -> tuple[list[Chunk], dict]:
    """Chunks plus a manifest (files with sha256 and source tag, chunker parameters)."""
    s = short_system(system)
    profile = load_profile(PROFILES[s])
    files = corpus_files(s, source_root)
    chunks: list[Chunk] = []
    manifest_files = []
    for rel, tag in files.items():
        p = source_root / rel
        chunks.extend(chunk_text(rel, p.read_text(encoding="utf-8", errors="replace"), tag))
        manifest_files.append({"path": rel, "source": tag, "sha256": _sha256(p)})
    cur = curated_path(profile)
    cur_rel = cur.relative_to(ROOT).as_posix()
    # Indexed under a neutral name: the profile file name carries the system name.
    chunks.extend(chunk_text("curated/curated.yaml", cur.read_text(encoding="utf-8"), "S5"))
    manifest_files.append({"path": cur_rel, "source": "S5", "sha256": _sha256(cur)})
    manifest = {"system": s, "source": {k: profile.raw["source"][k] for k in ("repo", "tag", "commit")},
                "chunk_lines": CHUNK_LINES, "chunk_overlap": CHUNK_OVERLAP,
                "n_files": len(manifest_files), "n_chunks": len(chunks),
                "by_source": {t: sum(1 for f in manifest_files if f["source"] == t)
                              for t in ("S1", "S2", "S3", "S5")},
                "files": manifest_files}
    return chunks, manifest
