"""Interactive operator command for an isolated online pilot tenant."""
from getpass import getpass
from email_validator import validate_email, EmailNotValidError
from sqlalchemy.exc import IntegrityError
from .models import Organization, User, open_engine, session_factory
from .security import password_hash
def main():
    company=input("Company name: ").strip()
    name=input("First name: ").strip()
    surname=input("Surname: ").strip()
    try:email=validate_email(input("Email: ").strip(),check_deliverability=False).normalized.lower()
    except EmailNotValidError:raise SystemExit("Invalid email")
    if not all(1<=len(x)<=160 for x in (company,name,surname)):raise SystemExit("Invalid names")
    password=getpass("Owner password (12–128 characters): ")
    if not 12<=len(password)<=128 or password!=getpass("Repeat password: "):
        raise SystemExit("Invalid password or mismatch")
    with session_factory(open_engine())() as db:
        org=Organization(name=company);db.add(org);db.flush()
        db.add(User(name=name,surname=surname,email=email,password=password_hash(password),role="owner",organization_id=org.id))
        try:db.commit()
        except IntegrityError:
            db.rollback();raise SystemExit("Account cannot be created (email already in use)")
    print("New isolated owner account created. No password logged.")
if __name__=="__main__":main()
