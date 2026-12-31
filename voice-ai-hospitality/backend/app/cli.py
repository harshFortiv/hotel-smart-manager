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
    with SessionLocal() as db:
        hotel_ids = db.scalars(select(Hotel.id).order_by(Hotel.id).limit(2)).all()
    if not hotel_ids:
        raise SystemExit("Create the hotel's profile before creating its Admin or Staff account.")
    if len(hotel_ids) != 1:
        raise SystemExit("This application supports exactly one hotel.")
    password = getpass("Password: ")
    confirmation = getpass("Confirm password: ")
    if len(password) < 12 or password != confirmation:
        raise SystemExit("Passwords must match and contain at least 12 characters.")
    with SessionLocal() as db:
        if db.scalar(select(StaffUser).where(StaffUser.username == args.username)):
            raise SystemExit("Username already exists.")
        db.add(StaffUser(
            username=args.username,
            password_hash=hash_password(password),
            role=args.role,
            hotel_id=hotel_ids[0],
        ))
        db.commit()
    print(f"Created {args.role} account {args.username}.")


def create_hotel(args):
    with SessionLocal() as db:
        if db.scalar(select(Hotel.id).limit(1)) is not None:
            raise SystemExit("This application supports exactly one hotel.")
        db.add(Hotel(name=args.name.strip(), timezone=args.timezone.strip()))
        db.commit()
    print(f"Created hotel profile {args.name.strip()}.")


parser = argparse.ArgumentParser(prog="python -m app.cli")
commands = parser.add_subparsers(dest="command", required=True)
hotel = commands.add_parser("create-hotel")
hotel.add_argument("--name", required=True)
hotel.add_argument("--timezone", required=True)
hotel.set_defaults(handler=create_hotel)
create = commands.add_parser("create-user")
create.add_argument("--username", required=True)
create.add_argument("--role", required=True)
create.set_defaults(handler=create_user)

if __name__ == "__main__":
    args = parser.parse_args()
    args.handler(args)
