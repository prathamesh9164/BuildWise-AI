"""Loader for fictional procurement policy markdown files into PostgreSQL."""

from datetime import date
from pathlib import Path
import re

from sqlalchemy.orm import Session

from app.models.knowledge import PolicyChunk, ProcurementPolicy
from app.models.users import User

POLICIES_DIR = Path(__file__).resolve().parents[1] / "policies"


def _parse_policy_markdown(path: Path) -> dict[str, object]:
    """Parse YAML-like frontmatter and markdown body from a policy file."""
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

    effective_to_raw = meta.get("effective_to", "null")
    effective_to = None if effective_to_raw.lower() in {"null", "none", ""} else date.fromisoformat(effective_to_raw)

    return {
        "policy_code": meta["policy_code"],
        "title": meta["title"],
        "category": meta["category"],
        "version": int(meta["version"]),
        "is_active": meta.get("is_active", "true").lower() == "true",
        "effective_from": date.fromisoformat(meta["effective_from"]),
        "effective_to": effective_to,
        "content": body.strip(),
        "source_file": path.name,
    }


def generate_policies(
    session: Session,
    users: list[User],
    max_count: int = 10,
    policies_dir: Path | None = None,
) -> list[ProcurementPolicy]:
    """Load policy markdown files into procurement_policies and policy_chunks."""
    target_dir = policies_dir or POLICIES_DIR
    files = sorted(target_dir.glob("*.md"))[:max_count]
    if not files:
        raise FileNotFoundError(f"No policy markdown files found in {target_dir}")

    owner = next((u for u in users if u.role == "finance_approver"), users[0])
    policies: list[ProcurementPolicy] = []
    parsed_items: list[dict[str, object]] = [_parse_policy_markdown(f) for f in files]

    for item in parsed_items:
        policies.append(
            ProcurementPolicy(
                policy_code=str(item["policy_code"]),
                title=str(item["title"]),
                category=str(item["category"]),
                version=int(item["version"]),  # type: ignore[arg-type]
                is_active=bool(item["is_active"]),
                effective_from=item["effective_from"],  # type: ignore[arg-type]
                effective_to=item["effective_to"],  # type: ignore[arg-type]
                content=str(item["content"]),
                owner_id=owner.id,
            )
        )

    session.add_all(policies)
    session.flush()

    chunks: list[PolicyChunk] = []
    for policy, item in zip(policies, parsed_items, strict=True):
        sections = re.split(r"\n(?=## )", str(item["content"]))
        for chunk_idx, section in enumerate(sections):
            lines = section.strip().splitlines()
            heading = lines[0].lstrip("# ").strip() if lines else None
            chunks.append(
                PolicyChunk(
                    policy_id=policy.id,
                    chunk_index=chunk_idx,
                    section_heading=heading,
                    chunk_text=section.strip(),
                    token_count=len(section.split()),
                    metadata_json={"source_file": item["source_file"], "synthetic": True},
                )
            )

    session.add_all(chunks)
    session.flush()
    return policies
