
from getpass import getpass

from app import create_app, db
from app.models import Admin


app = create_app()

with app.app_context():

    # Create any missing database tables
    db.create_all()

    print("\nBRAINTECH SOLUTION - ADMIN ACCOUNT SETUP\n")

    username = input("Enter administrator username: ").strip()

    if not username:
        print("Username cannot be empty.")
        raise SystemExit

    existing_admin = Admin.query.filter_by(
        username=username
    ).first()

    if existing_admin:
        print("This administrator username already exists.")
        raise SystemExit

    password = getpass("Create a password: ")
    confirm_password = getpass("Confirm your password: ")

    if len(password) < 12:
        print("Password must contain at least 12 characters.")
        raise SystemExit

    if password != confirm_password:
        print("Passwords do not match.")
        raise SystemExit

    admin = Admin(username=username)
    admin.set_password(password)

    db.session.add(admin)
    db.session.commit()

    print("\nAdministrator account created successfully!")
