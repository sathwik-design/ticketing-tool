from . import models as m
from .security import hash_pw
def seed(db):
    if db.query(m.User).count(): return
    dep = {}
    for code, name, cats in [("IT", "IT Department", ["Hardware", "Software", "Network", "Email", "Printer"]),
                             ("SAP", "SAP Department", ["Login", "Transaction", "Report", "Master Data", "Authorization"])]:
        d = m.Department(code=code, name=name); db.add(d); db.flush(); dep[code] = d.id
        for c in cats: db.add(m.Category(department_id=d.id, name=c))
    for name, email, pw, role, d in [
        ("Admin", "admin@demo.com", "Admin@123", "admin", None),
        ("IT Employee", "it1@demo.com", "Pass@123", "employee", "IT"),
        ("IT Employee 2", "it2@demo.com", "Pass@123", "employee", "IT"),
        ("IT Manager", "itmgr@demo.com", "Pass@123", "manager", "IT"),
        ("SAP Employee", "sap1@demo.com", "Pass@123", "employee", "SAP"),
        ("SAP Manager", "sapmgr@demo.com", "Pass@123", "manager", "SAP"),
        ("Customer One", "cust1@demo.com", "Pass@123", "customer", None),
        ("Customer Two", "cust2@demo.com", "Pass@123", "customer", None)]:
        db.add(m.User(name=name, email=email, password_hash=hash_pw(pw), role=role, department_id=dep.get(d)))
    db.commit()
