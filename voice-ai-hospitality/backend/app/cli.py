import argparse
from getpass import getpass

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Hotel, StaffUser
from app.security import ROLES, hash_password


def create_user(args):
    if args.role not in ROLES:
        raise SystemExit(f"Invalid role. Choose one of: {', '.join(sorted(ROLES))}")
    if args.role == "guest":
        raise SystemExit("Create customer accounts from User Management so a guest profile can be linked.")
    if args.role == "super_admin" and args.hotel_id is not None:
        raise SystemExit("Super Admin accounts must not be assigned a hotel.")
    if args.role != "super_admin" and args.hotel_id is None:
        raise SystemExit("Hotel staff accounts require --hotel-id.")
    password = getpass("Password: ")
    confirmation = getpass("Confirm password: ")
    if len(password) < 12 or password != confirmation:
        raise SystemExit("Passwords must match and contain at least 12 characters.")
    with SessionLocal() as db:
        if db.scalar(select(StaffUser).where(StaffUser.username == args.username)):
            raise SystemExit("Username already exists.")
        if args.hotel_id is not None and not db.get(Hotel, args.hotel_id):
            raise SystemExit("Hotel does not exist.")
        db.add(StaffUser(
            username=args.username,
            password_hash=hash_password(password),
            role=args.role,
            hotel_id=args.hotel_id,
        ))
        db.commit()
    print(f"Created {args.role} account {args.username}.")


parser = argparse.ArgumentParser(prog="python -m app.cli")
commands = parser.add_subparsers(dest="command", required=True)
create = commands.add_parser("create-user")
create.add_argument("--username", required=True)
create.add_argument("--role", required=True)
create.add_argument("--hotel-id", type=int)
create.set_defaults(handler=create_user)

if __name__ == "__main__":
    args = parser.parse_args()
    args.handler(args)
