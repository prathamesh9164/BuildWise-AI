"""Policy evidence context assembly for downstream LLM consumption."""

from typing import Literal

from app.schemas.policy_rag import RetrievedPolicyChunk


def assemble_policy_context(
    chunks: list[RetrievedPolicyChunk],
    mode: Literal["current", "historical"] = "current",
    max_chars: int = 4000,
) -> str:
    """Format verified policy chunks into a bounded, source-attributed context block.

    Preserves policy IDs, versions, effective dates, and section headings,
    distinguishes current vs. historical evidence, and never rewrites policy text.
    """
    if not chunks:
        return (
            "NO RELEVANT POLICY EVIDENCE FOUND. "
            "Do not assume policy compliance; escalate for human policy review."
        )

    header_label = (
        "[CURRENT AUTHORITATIVE POLICY EVIDENCE]"
        if mode == "current"
        else "[HISTORICAL / VERSIONED POLICY EVIDENCE - VERIFY APPLICABILITY]"
    )
    sections: list[str] = [header_label]
    total_len = len(header_label)
    seen_keys: set[tuple[str, int, int]] = set()

    for chunk in chunks:
        key = (chunk.policy_code, chunk.version, chunk.chunk_index)
        if key in seen_keys:
            continue
        seen_keys.add(key)

        eff_window = (
            f"{chunk.effective_from.isoformat()} to "
            f"{chunk.effective_to.isoformat() if chunk.effective_to else 'present'}"
        )
        status_tag = "ACTIVE" if chunk.is_active else "INACTIVE/HISTORICAL"
        block = (
            f"--- Policy {chunk.policy_code} (v{chunk.version}, {status_tag}, "
            f"Effective: {eff_window}) | Section: {chunk.section_heading or 'N/A'} | "
            f"Source: {chunk.source_reference} | Score: {chunk.relevance_score:.3f} ---\n"
            f"{chunk.chunk_text}"
        )
        if total_len + len(block) + 2 > max_chars:
            break
        sections.append(block)
        total_len += len(block) + 2

    return "\n\n".join(sections)
