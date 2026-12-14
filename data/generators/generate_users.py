"""Generator for synthetic BuildWise AI system users."""

from faker import Faker
import numpy as np
from sqlalchemy.orm import Session

from app.models.users import User

USER_ROLES = [
    ("procurement_officer", "Procurement"),
    ("project_manager", "Project Delivery"),
    ("site_engineer", "Site Operations"),
    ("quality_inspector", "Quality Assurance"),
    ("finance_approver", "Finance"),
]


def generate_users(
    session: Session,
    count: int,
    faker: Faker,
    rng: np.random.Generator,
) -> list[User]:
    """Generate deterministic synthetic users across procurement roles."""
    users: list[User] = []
    for idx in range(count):
        role, dept = USER_ROLES[idx % len(USER_ROLES)]
        full_name = faker.name()
        users.append(
            User(
                email=f"synth.user.{idx + 1:03d}@buildwise-synthetic.local",
                full_name=full_name,
                role=role,
                department=dept,
                phone=f"+91-90000{idx + 10000:05d}",
                is_active=bool(rng.random() > 0.05),
            )
        )

    session.add_all(users)
    session.flush()
    return users
