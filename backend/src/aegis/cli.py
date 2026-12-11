"""Operator CLI. `aegis bootstrap` is the only way to create organizations and users in Phase 1."""

import argparse
import logging
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from aegis.auth import new_api_key
from aegis.db import get_engine
from aegis.models import ROLES, Organization, User

log = logging.getLogger("aegis.cli")


def bootstrap(org_slug: str, email: str, role: str) -> str:
    with Session(get_engine()) as session:
        org = session.scalar(select(Organization).where(Organization.slug == org_slug))
        if org is None:
            org = Organization(slug=org_slug, name=org_slug)
            session.add(org)
            session.flush()
        key, key_hash = new_api_key()
        session.add(User(org_id=org.id, email=email, role=role, api_key_hash=key_hash))
        session.commit()
    return key


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(prog="aegis")
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser(
        "bootstrap", help="create org (if missing) + user; prints API key once"
    )
    b.add_argument("--org", required=True)
    b.add_argument("--email", required=True)
    b.add_argument("--role", choices=ROLES, default="admin")
    args = parser.parse_args()
    if args.cmd == "bootstrap":
        key = bootstrap(args.org, args.email, args.role)
        sys.stdout.write(
            f"{key}\n"
        )  # the key itself is the command's output, not a log line


if __name__ == "__main__":
    main()
