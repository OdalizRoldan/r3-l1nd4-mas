"""Split phase{1,2,3}_*.md docs into section-level chunks."""

import re

from .chunk import Chunk, DOCS_DIR

_HEADING_RE = re.compile(r'^#{1,3}\s+(.+)$', re.MULTILINE)


def _chunk_doc(doc_path) -> list[Chunk]:
    text     = doc_path.read_text(encoding="utf-8")
    headings = list(_HEADING_RE.finditer(text))

    if not headings:
        if len(text.strip()) <= 100:
            return []
        return [Chunk(
            id=f"docs_{doc_path.stem}",
            text=f"{doc_path.name}\n\n{text[:3000]}",
            metadata={"service": "all", "artifact_type": "documentation", "source": doc_path.name},
        )]

    chunks = []
    for i, h in enumerate(headings):
        start   = h.start()
        end     = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        section = text[start:end].strip()
        if len(section) < 80:
            continue
        chunks.append(Chunk(
            id=f"docs_{doc_path.stem}_s{i:02d}",
            text=f"{doc_path.name} — {h.group(1)}\n\n{section[:2500]}",
            metadata={
                "service": "all",
                "artifact_type": "documentation",
                "source": doc_path.name,
                "section": h.group(1),
            },
        ))
    return chunks


def build_docs_chunks() -> list[Chunk]:
    chunks = []
    for phase_n in ["phase1", "phase2", "phase3"]:
        for doc_path in sorted(DOCS_DIR.glob(f"{phase_n}_*.md")):
            chunks.extend(_chunk_doc(doc_path))
    return chunks
