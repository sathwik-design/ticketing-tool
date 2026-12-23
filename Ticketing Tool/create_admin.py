"""Run once on a LIVE database (with SEED_DEMO=false):  python create_admin.py"""
import getpass
from app.db import Base, engine, SessionLocal
from app import models as m
from app.security import hash_pw
Base.metadata.create_all(engine)
with SessionLocal() as db:
    if not db.query(m.Department).count():
        for code, name, cats in [("IT", "IT Department", ["Hardware", "Software", "Network", "Email", "Printer"]),
                                 ("SAP", "SAP Department", ["Login", "Transaction", "Report", "Master Data", "Authorization"])]:
            d = m.Department(code=code, name=name); db.add(d); db.flush()
            for c in cats: db.add(m.Category(department_id=d.id, name=c))
        print("Created IT and SAP departments with categories.")
    name = input("Admin name: ").strip()
    email = input("Admin email: ").strip()
    pw = getpass.getpass("Admin password (min 8 chars): ")
    assert len(pw) >= 8, "Password too short"
    db.add(m.User(name=name, email=email, password_hash=hash_pw(pw), role="admin"))
    db.commit(); print("Admin created. You can now start the app.")
