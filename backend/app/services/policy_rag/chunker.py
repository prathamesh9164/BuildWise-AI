"""Markdown policy parser and hierarchy-preserving chunker."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
import re


@dataclass(frozen=True)
class ParsedPolicyDocument:
    """Parsed policy frontmatter and body."""

    policy_code: str
    title: str
    category: str
    version: int
    is_active: bool
    effective_from: date
    effective_to: date | None
    content: str
    source_reference: str


@dataclass(frozen=True)
class PolicyTextChunk:
    """Single section-aware chunk ready for embedding and indexing."""

    policy_code: str
    policy_title: str
    category: str
    version: int
    is_active: bool
    effective_from: date
    effective_to: date | None
    section_heading: str
    chunk_index: int
    chunk_text: str
    token_count: int
    source_reference: str


def parse_policy_markdown(path: Path) -> ParsedPolicyDocument:
    """Parse YAML-like frontmatter and markdown content from a policy file."""
    raw = path.read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw, flags=re.DOTALL)
    if not match:
        raise ValueError(f"Policy file missing frontmatter: {path}")

    header_text, body = match.groups()
    meta: dict[str, str] = {}
    for line in header_text.splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            meta[key.strip()] = val.strip()

    eff_to_raw = meta.get("effective_to", "null")
    effective_to = (
        None
        if eff_to_raw.lower() in {"null", "none", ""}
        else date.fromisoformat(eff_to_raw)
    )

    return ParsedPolicyDocument(
        policy_code=meta["policy_code"],
        title=meta["title"],
        category=meta["category"],
        version=int(meta["version"]),
        is_active=meta.get("is_active", "true").lower() == "true",
        effective_from=date.fromisoformat(meta["effective_from"]),
        effective_to=effective_to,
        content=body.strip(),
        source_reference=path.name,
    )


def chunk_policy_document(
    doc: ParsedPolicyDocument,
    chunk_size_tokens: int = 500,
    chunk_overlap_tokens: int = 75,
) -> list[PolicyTextChunk]:
    """Split a policy document by markdown sections, preserving hierarchy and overlap."""
    sections = re.split(r"\n(?=## )", doc.content.strip())
    chunks: list[PolicyTextChunk] = []
    chunk_idx = 0

    for section in sections:
        sec_clean = section.strip()
        if not sec_clean:
            continue
        lines = sec_clean.splitlines()
        # Skip title-only preamble chunks (e.g. "# Policy Title" with no body text)
        if len(lines) == 1 and lines[0].startswith("# "):
            continue
        raw_heading = lines[0].lstrip("# ").strip() if lines else "Overview"
        section_heading = f"{doc.title} > {raw_heading}"

        words = sec_clean.split()
        if len(words) <= chunk_size_tokens:
            chunks.append(
                PolicyTextChunk(
                    policy_code=doc.policy_code,
                    policy_title=doc.title,
                    category=doc.category,
                    version=doc.version,
                    is_active=doc.is_active,
                    effective_from=doc.effective_from,
                    effective_to=doc.effective_to,
                    section_heading=section_heading,
                    chunk_index=chunk_idx,
                    chunk_text=sec_clean,
                    token_count=len(words),
                    source_reference=doc.source_reference,
                )
            )
            chunk_idx += 1
        else:
            step = max(1, chunk_size_tokens - chunk_overlap_tokens)
            for start in range(0, len(words), step):
                window = words[start : start + chunk_size_tokens]
                if not window:
                    break
                text_slice = " ".join(window)
                chunks.append(
                    PolicyTextChunk(
                        policy_code=doc.policy_code,
                        policy_title=doc.title,
                        category=doc.category,
                        version=doc.version,
                        is_active=doc.is_active,
                        effective_from=doc.effective_from,
                        effective_to=doc.effective_to,
                        section_heading=section_heading,
                        chunk_index=chunk_idx,
                        chunk_text=text_slice,
                        token_count=len(window),
                        source_reference=doc.source_reference,
                    )
                )
                chunk_idx += 1
                if start + chunk_size_tokens >= len(words):
                    break

    return chunks
