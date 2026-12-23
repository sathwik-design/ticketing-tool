import os, uuid, datetime as dt
from pathlib import Path
from typing import Optional
import jwt
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Header, Query, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import or_, func
from sqlalchemy.orm import Session
from .db import Base, engine, get_db, SessionLocal, SECRET, UPLOAD_DIR
from . import models as m
from .security import hash_pw, check_pw
from .seed import seed

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    if os.getenv("SEED_DEMO", "true").lower() == "true":
        with SessionLocal() as db: seed(db)
    yield
app = FastAPI(title="Company Helpdesk", lifespan=lifespan)
Path(UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
STAFF = ("employee", "manager", "admin")
STATUSES = ["Open", "Assigned", "In Progress", "Waiting for Customer", "Waiting for Internal Team", "Resolved", "Closed", "Reopened"]
PRIORITIES = ["Critical", "High", "Medium", "Low"]
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".pdf", ".xlsx", ".docx"}
MAX_FILE = 5 * 1024 * 1024

# ---------- auth ----------
def me(authorization: str = Header(None), db: Session = Depends(get_db)) -> m.User:
    try:
        p = jwt.decode(authorization.split()[1], SECRET, algorithms=["HS256"])
        u = db.get(m.User, int(p["sub"]))
    except Exception:
        raise HTTPException(401, "Not authenticated")
    if not u or not u.active: raise HTTPException(401, "Not authenticated")
    return u
def staff(u: m.User = Depends(me)):
    if u.role not in STAFF: raise HTTPException(403, "Staff only")
    return u
def admin(u: m.User = Depends(me)):
    if u.role != "admin": raise HTTPException(403, "Admin only")
    return u

class Login(BaseModel): email: str; password: str
@app.post("/api/login")
def login(b: Login, db: Session = Depends(get_db)):
    u = db.query(m.User).filter(func.lower(m.User.email) == b.email.strip().lower()).first()
    if not u or not u.active or not check_pw(b.password, u.password_hash):
        raise HTTPException(401, "Invalid email or password")
    tok = jwt.encode({"sub": str(u.id), "exp": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)}, SECRET, "HS256")
    return {"token": tok}
@app.get("/api/me")
def whoami(u: m.User = Depends(me), db: Session = Depends(get_db)):
    d = db.get(m.Department, u.department_id) if u.department_id else None
    return dict(id=u.id, name=u.name, email=u.email, role=u.role, department=d.code if d else None)

# ---------- helpers / access control ----------
def iso(x): return x.isoformat(timespec="minutes") if x else None
def visible(db, u):
    """THE department-visibility rule - every ticket query goes through here."""
    q = db.query(m.Ticket)
    if u.role == "admin": return q
    if u.role == "customer": return q.filter(m.Ticket.customer_id == u.id)
    return q.filter(m.Ticket.department_id == u.department_id)
def get_ticket(db, u, tid):
    t = visible(db, u).filter(m.Ticket.id == tid).first()
    if not t: raise HTTPException(404, "Ticket not found")  # same answer whether missing or forbidden
    return t
def log(db, t, actor, event, old=None, new=None, reason=None):
    db.add(m.History(ticket_id=t.id if t else None, actor_id=actor.id, event=event, old_value=old, new_value=new, reason=reason))
    if t: t.updated_at = m.now()
def notify(db, uid, t, text):
    if uid: db.add(m.Notification(user_id=uid, ticket_id=t.id, text=f"{t.number}: {text}"))
def notify_dept(db, dept_id, t, text, skip=None):
    for x in db.query(m.User).filter(m.User.department_id == dept_id, m.User.role.in_(["employee", "manager"]), m.User.active == True):
        if x.id != skip: notify(db, x.id, t, text)
def tj(db, t):
    c, d, a = db.get(m.User, t.customer_id), db.get(m.Department, t.department_id), db.get(m.User, t.assignee_id) if t.assignee_id else None
    cat = db.get(m.Category, t.category_id) if t.category_id else None
    return dict(id=t.id, number=t.number, subject=t.subject, description=t.description, priority=t.priority, status=t.status,
                customer=c.name, department=d.code, department_id=t.department_id, category=cat.name if cat else None,
                assignee=a.name if a else None, assignee_id=t.assignee_id, resolution=t.resolution,
                created=iso(t.created_at), updated=iso(t.updated_at))

@app.get("/api/meta")
def meta(u: m.User = Depends(me), db: Session = Depends(get_db)):
    deps = db.query(m.Department).filter(m.Department.active == True).all()
    cats = db.query(m.Category).filter(m.Category.active == True).all()
    out = dict(statuses=STATUSES, priorities=PRIORITIES,
               departments=[dict(id=d.id, code=d.code, name=d.name) for d in deps],
               categories=[dict(id=c.id, department_id=c.department_id, name=c.name) for c in cats])
    if u.role in ("manager", "admin"):
        q = db.query(m.User).filter(m.User.role.in_(["employee", "manager"]), m.User.active == True)
        if u.role == "manager": q = q.filter(m.User.department_id == u.department_id)
        out["staff"] = [dict(id=x.id, name=x.name, department_id=x.department_id) for x in q]
    return out

# ---------- tickets ----------
class NewTicket(BaseModel):
    department_id: int; category_id: Optional[int] = None; subject: str; description: str; priority: str = "Medium"
@app.post("/api/tickets")
def create_ticket(b: NewTicket, u: m.User = Depends(me), db: Session = Depends(get_db)):
    if u.role != "customer": raise HTTPException(403, "Only customers raise tickets")
    d = db.get(m.Department, b.department_id)
    if not d or not d.active or b.priority not in PRIORITIES or not b.subject.strip() or not b.description.strip():
        raise HTTPException(400, "Invalid ticket data")
    if b.category_id:
        c = db.get(m.Category, b.category_id)
        if not c or c.department_id != d.id: raise HTTPException(400, "Category does not belong to department")
    t = m.Ticket(customer_id=u.id, department_id=d.id, category_id=b.category_id, subject=b.subject.strip()[:200],
                 description=b.description.strip(), priority=b.priority, status="Open")
    db.add(t); db.flush()
    t.number = f"TKT-{dt.date.today().year}-{t.id:05d}"
    log(db, t, u, "created", None, f"{d.code}/{b.priority}")
    notify_dept(db, d.id, t, f"New {b.priority} ticket: {t.subject}")
    db.commit()
    return tj(db, t)

@app.get("/api/tickets")
def list_tickets(status: str = "", priority: str = "", q: str = "", scope: str = "", department_id: int = 0,
                 u: m.User = Depends(me), db: Session = Depends(get_db)):
    query = visible(db, u)
    if status: query = query.filter(m.Ticket.status == status)
    if priority: query = query.filter(m.Ticket.priority == priority)
    if department_id and u.role == "admin": query = query.filter(m.Ticket.department_id == department_id)
    if q: query = query.filter(or_(m.Ticket.subject.ilike(f"%{q}%"), m.Ticket.number.ilike(f"%{q}%")))
    if scope == "unassigned": query = query.filter(m.Ticket.assignee_id == None, m.Ticket.status.notin_(["Closed", "Resolved"]))
    if scope == "mine": query = query.filter(m.Ticket.assignee_id == u.id)
    return [tj(db, t) for t in query.order_by(m.Ticket.updated_at.desc()).limit(200)]

@app.get("/api/tickets/{tid}")
def ticket_detail(tid: int, u: m.User = Depends(me), db: Session = Depends(get_db)):
    t = get_ticket(db, u, tid)
    mq = db.query(m.Message).filter(m.Message.ticket_id == t.id)
    if u.role == "customer": mq = mq.filter(m.Message.internal == False)  # internal notes never reach customers
    msgs = [dict(sender=db.get(m.User, x.sender_id).name, role=db.get(m.User, x.sender_id).role, body=x.body, internal=x.internal, at=iso(x.created_at)) for x in mq.order_by(m.Message.id)]
    atts = [dict(id=a.id, filename=a.filename, size=a.size) for a in db.query(m.Attachment).filter(m.Attachment.ticket_id == t.id)]
    hist = []
    if u.role in STAFF:
        hist = [dict(event=h.event, old=h.old_value, new=h.new_value, reason=h.reason, actor=db.get(m.User, h.actor_id).name, at=iso(h.created_at))
                for h in db.query(m.History).filter(m.History.ticket_id == t.id).order_by(m.History.id)]
    return dict(ticket=tj(db, t), messages=msgs, attachments=atts, history=hist)

class Msg(BaseModel): body: str; internal: bool = False
@app.post("/api/tickets/{tid}/messages")
def add_message(tid: int, b: Msg, u: m.User = Depends(me), db: Session = Depends(get_db)):
    t = get_ticket(db, u, tid)
    if not b.body.strip(): raise HTTPException(400, "Empty message")
    internal = b.internal and u.role in STAFF
    db.add(m.Message(ticket_id=t.id, sender_id=u.id, body=b.body.strip(), internal=internal))
    log(db, t, u, "internal_note" if internal else "public_reply")
    if u.role == "customer":
        if t.status == "Waiting for Customer": t.status = "In Progress"
        if t.assignee_id: notify(db, t.assignee_id, t, "Customer replied")
        else: notify_dept(db, t.department_id, t, "Customer replied")
    elif not internal:
        if not t.first_response_at: t.first_response_at = m.now()
        notify(db, t.customer_id, t, "Support replied")
    db.commit(); return {"ok": True}

class Assign(BaseModel): user_id: Optional[int] = None
@app.post("/api/tickets/{tid}/assign")
def assign(tid: int, b: Assign, u: m.User = Depends(staff), db: Session = Depends(get_db)):
    t = get_ticket(db, u, tid)
    target = b.user_id or u.id
    if u.role == "employee" and (target != u.id or (t.assignee_id and t.assignee_id != u.id)):
        raise HTTPException(403, "Employees can only self-assign unassigned tickets")
    tu = db.get(m.User, target)
    if not tu or not tu.active or tu.role not in ("employee", "manager") or tu.department_id != t.department_id:
        raise HTTPException(400, "Assignee must be an active employee of the ticket's department")
    old = db.get(m.User, t.assignee_id).name if t.assignee_id else None
    t.assignee_id, t.assigned_at = target, m.now()
    if t.status in ("Open", "Reopened"): t.status = "Assigned"
    log(db, t, u, "assigned", old, tu.name)
    if target != u.id: notify(db, target, t, "Ticket assigned to you")
    db.commit(); return tj(db, t)

class Status(BaseModel): status: str; resolution: Optional[str] = None; priority: Optional[str] = None
@app.post("/api/tickets/{tid}/status")
def set_status(tid: int, b: Status, u: m.User = Depends(staff), db: Session = Depends(get_db)):
    t = get_ticket(db, u, tid)
    if b.status not in STATUSES: raise HTTPException(400, "Bad status")
    if b.priority and b.priority in PRIORITIES and b.priority != t.priority:
        log(db, t, u, "priority_changed", t.priority, b.priority); t.priority = b.priority
    if b.status == "Resolved":
        if not b.resolution or len(b.resolution.strip()) < 10: raise HTTPException(400, "Enter a meaningful resolution summary")
        t.resolution, t.resolved_at = b.resolution.strip(), m.now()
        notify(db, t.customer_id, t, "Your ticket was resolved - please confirm")
    if b.status != t.status:
        log(db, t, u, "status_changed", t.status, b.status); t.status = b.status
        if b.status == "Waiting for Customer": notify(db, t.customer_id, t, "We need more information from you")
    db.commit(); return tj(db, t)

class Transfer(BaseModel): department_id: int; reason: str
@app.post("/api/tickets/{tid}/transfer")
def transfer(tid: int, b: Transfer, u: m.User = Depends(staff), db: Session = Depends(get_db)):
    t = get_ticket(db, u, tid)
    d = db.get(m.Department, b.department_id)
    if not d or not d.active or d.id == t.department_id: raise HTTPException(400, "Choose a different active department")
    if not b.reason.strip(): raise HTTPException(400, "Transfer reason is required")
    src = db.get(m.Department, t.department_id)
    t.department_id, t.assignee_id, t.category_id, t.status = d.id, None, None, "Open"
    log(db, t, u, "transferred", src.code, d.code, b.reason.strip())
    notify_dept(db, d.id, t, f"Transferred from {src.code}: {b.reason.strip()[:120]}")
    db.commit()
    return {"ok": True, "department": d.code}  # source dept can no longer open it

class CAct(BaseModel): action: str; reason: str = ""
@app.post("/api/tickets/{tid}/customer-action")
def customer_action(tid: int, b: CAct, u: m.User = Depends(me), db: Session = Depends(get_db)):
    t = get_ticket(db, u, tid)
    if u.role != "customer": raise HTTPException(403, "Customers only")
    if b.action == "close":
        if t.status != "Resolved": raise HTTPException(400, "Only resolved tickets can be closed")
        t.status = "Closed"; log(db, t, u, "closed_by_customer", "Resolved", "Closed")
    elif b.action == "reopen":
        if t.status not in ("Resolved", "Closed"): raise HTTPException(400, "Only resolved or closed tickets can be reopened")
        if len(b.reason.strip()) < 5: raise HTTPException(400, "Please enter a reason for reopening")
        old = t.status
        t.status, t.resolved_at = "Reopened", None
        db.add(m.Message(ticket_id=t.id, sender_id=u.id, body="Ticket reopened by customer: " + b.reason.strip()))
        log(db, t, u, "reopened", old, "Reopened", b.reason.strip())
        if t.assignee_id: notify(db, t.assignee_id, t, "Customer reopened the ticket")
        else: notify_dept(db, t.department_id, t, "Customer reopened the ticket")
    else: raise HTTPException(400, "Bad action")
    db.commit(); return tj(db, t)

@app.post("/api/tickets/{tid}/attachments")
async def upload(tid: int, file: UploadFile = File(...), u: m.User = Depends(me), db: Session = Depends(get_db)):
    t = get_ticket(db, u, tid)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT: raise HTTPException(400, "File type not allowed")
    data = await file.read()
    if len(data) > MAX_FILE: raise HTTPException(400, "File too large (max 5 MB)")
    name = uuid.uuid4().hex + ext
    (Path(UPLOAD_DIR) / name).write_bytes(data)
    db.add(m.Attachment(ticket_id=t.id, uploader_id=u.id, filename=Path(file.filename).name[:255], stored_name=name, size=len(data)))
    log(db, t, u, "attachment_added", None, Path(file.filename).name[:200]); db.commit(); return {"ok": True}
@app.get("/api/attachments/{aid}")
def download(aid: int, u: m.User = Depends(me), db: Session = Depends(get_db)):
    a = db.get(m.Attachment, aid)
    if not a: raise HTTPException(404, "Not found")
    get_ticket(db, u, a.ticket_id)  # same access rule as the ticket
    return FileResponse(Path(UPLOAD_DIR) / a.stored_name, filename=a.filename)

# ---------- dashboard / notifications ----------
@app.get("/api/stats")
def stats(u: m.User = Depends(me), db: Session = Depends(get_db)):
    ts = visible(db, u).all()
    cnt = lambda key: {k: sum(1 for t in ts if key(t) == k) for k in sorted({key(t) for t in ts})}
    depmap = {d.id: d.code for d in db.query(m.Department)}
    return dict(total=len(ts), by_status=cnt(lambda t: t.status), by_priority=cnt(lambda t: t.priority),
                by_department=cnt(lambda t: depmap[t.department_id]) if u.role == "admin" else {},
                unassigned=sum(1 for t in ts if not t.assignee_id and t.status not in ("Closed", "Resolved")),
                mine=sum(1 for t in ts if t.assignee_id == u.id))
@app.get("/api/notifications")
def notifications(u: m.User = Depends(me), db: Session = Depends(get_db)):
    rows = db.query(m.Notification).filter(m.Notification.user_id == u.id).order_by(m.Notification.id.desc()).limit(50).all()
    out = [dict(id=n.id, ticket_id=n.ticket_id, text=n.text, read=n.read, at=iso(n.created_at)) for n in rows]
    for n in rows: n.read = True
    db.commit(); return out

# ---------- admin ----------
class NewUser(BaseModel): name: str; email: str; password: str; role: str; department_id: Optional[int] = None
@app.get("/api/admin/users")
def users(u: m.User = Depends(admin), db: Session = Depends(get_db)):
    dm = {d.id: d.code for d in db.query(m.Department)}
    return [dict(id=x.id, name=x.name, email=x.email, role=x.role, department=dm.get(x.department_id), active=x.active) for x in db.query(m.User).order_by(m.User.id)]
@app.post("/api/admin/users")
def create_user(b: NewUser, a: m.User = Depends(admin), db: Session = Depends(get_db)):
    if b.role not in ("admin", "manager", "employee", "customer"): raise HTTPException(400, "Bad role")
    if b.role in ("manager", "employee") and not b.department_id: raise HTTPException(400, "Department required for staff")
    if len(b.password) < 8: raise HTTPException(400, "Password must be 8+ characters")
    if db.query(m.User).filter(func.lower(m.User.email) == b.email.lower()).first(): raise HTTPException(400, "Email already exists")
    x = m.User(name=b.name, email=b.email.strip(), password_hash=hash_pw(b.password), role=b.role,
               department_id=b.department_id if b.role in ("manager", "employee") else None)
    db.add(x); log(db, None, a, "user_created", None, f"{b.email} ({b.role})"); db.commit(); return {"id": x.id}
@app.post("/api/admin/users/{uid}/toggle")
def toggle_user(uid: int, a: m.User = Depends(admin), db: Session = Depends(get_db)):
    x = db.get(m.User, uid)
    if not x or x.id == a.id: raise HTTPException(400, "Cannot change this user")
    x.active = not x.active; log(db, None, a, "user_active_changed", None, f"{x.email}={x.active}"); db.commit(); return {"active": x.active}
class NewDept(BaseModel): code: str; name: str
@app.post("/api/admin/departments")
def add_dept(b: NewDept, a: m.User = Depends(admin), db: Session = Depends(get_db)):
    if db.query(m.Department).filter(m.Department.code == b.code.upper()).first(): raise HTTPException(400, "Code exists")
    db.add(m.Department(code=b.code.upper().strip(), name=b.name)); log(db, None, a, "department_created", None, b.code); db.commit(); return {"ok": True}
class NewCat(BaseModel): department_id: int; name: str
@app.post("/api/admin/categories")
def add_cat(b: NewCat, a: m.User = Depends(admin), db: Session = Depends(get_db)):
    db.add(m.Category(department_id=b.department_id, name=b.name)); log(db, None, a, "category_created", None, b.name); db.commit(); return {"ok": True}

# ---------- passwords ----------
class PwReset(BaseModel): password: str
@app.post("/api/admin/users/{uid}/password")
def reset_pw(uid: int, b: PwReset, a: m.User = Depends(admin), db: Session = Depends(get_db)):
    x = db.get(m.User, uid)
    if not x: raise HTTPException(404, "User not found")
    if len(b.password) < 8: raise HTTPException(400, "Password must be 8+ characters")
    x.password_hash = hash_pw(b.password); log(db, None, a, "password_reset_by_admin", None, x.email); db.commit(); return {"ok": True}

# ---------- reports ----------
def report_tickets(db, u, frm, to):
    if u.role not in ("manager", "admin"): raise HTTPException(403, "Managers and admins only")
    q = visible(db, u)
    try:
        if frm: q = q.filter(m.Ticket.created_at >= dt.datetime.fromisoformat(frm))
        if to: q = q.filter(m.Ticket.created_at < dt.datetime.fromisoformat(to) + dt.timedelta(days=1))
    except ValueError: raise HTTPException(400, "Bad date")
    return q.all()
@app.get("/api/reports")
def reports(frm: str = Query("", alias="from"), to: str = "", u: m.User = Depends(me), db: Session = Depends(get_db)):
    ts = report_tickets(db, u, frm, to)
    cats = {c.id: c.name for c in db.query(m.Category)}; deps = {d.id: d.code for d in db.query(m.Department)}
    names = {x.id: x.name for x in db.query(m.User)}
    def cnt(key, sort=True):
        o = {}
        for t in ts: k = key(t); o[k] = o.get(k, 0) + 1
        return dict(sorted(o.items(), key=(lambda i: -i[1]) if sort else (lambda i: i[0])))
    def avg(pairs):
        v = [(b - a).total_seconds() / 3600 for a, b in pairs if a and b]
        return round(sum(v) / len(v), 1) if v else None
    return dict(total=len(ts), by_status=cnt(lambda t: t.status), by_priority=cnt(lambda t: t.priority),
                by_category=cnt(lambda t: cats.get(t.category_id, "Uncategorised")),
                by_department=cnt(lambda t: deps[t.department_id]) if u.role == "admin" else {},
                by_employee=cnt(lambda t: names.get(t.assignee_id, "Unassigned")),
                by_month=cnt(lambda t: t.created_at.strftime("%Y-%m"), sort=False),
                unassigned=sum(1 for t in ts if not t.assignee_id and t.status not in ("Closed", "Resolved")),
                avg_first_response_hours=avg((t.created_at, t.first_response_at) for t in ts),
                avg_resolution_hours=avg((t.created_at, t.resolved_at) for t in ts))
@app.get("/api/reports/export")
def export_csv(frm: str = Query("", alias="from"), to: str = "", u: m.User = Depends(me), db: Session = Depends(get_db)):
    import csv, io
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["Ticket", "Subject", "Customer", "Department", "Category", "Priority", "Status", "Assigned to", "Created", "Updated"])
    for t in report_tickets(db, u, frm, to):
        d = tj(db, t)
        w.writerow([safe(x or "") for x in (d["number"], d["subject"], d["customer"], d["department"], d["category"], d["priority"], d["status"], d["assignee"], d["created"], d["updated"])])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=tickets.csv"})

app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "static", html=True), name="static")