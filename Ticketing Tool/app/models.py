import datetime as dt
from sqlalchemy import String, Text, Boolean, Integer, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column as col
from .db import Base
def now(): return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = col(primary_key=True)
    code: Mapped[str] = col(String(20), unique=True)
    name: Mapped[str] = col(String(100))
    active: Mapped[bool] = col(Boolean, default=True)
class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = col(primary_key=True)
    department_id: Mapped[int] = col(ForeignKey("departments.id"))
    name: Mapped[str] = col(String(100))
    active: Mapped[bool] = col(Boolean, default=True)
class User(Base):  # role: admin | manager | employee | customer
    __tablename__ = "users"
    id: Mapped[int] = col(primary_key=True)
    name: Mapped[str] = col(String(120))
    email: Mapped[str] = col(String(150), unique=True)
    password_hash: Mapped[str] = col(String(255))
    role: Mapped[str] = col(String(20))
    department_id: Mapped[int | None] = col(ForeignKey("departments.id"), nullable=True)
    active: Mapped[bool] = col(Boolean, default=True)
class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = col(primary_key=True)
    number: Mapped[str | None] = col(String(20), unique=True, nullable=True)
    customer_id: Mapped[int] = col(ForeignKey("users.id"))
    department_id: Mapped[int] = col(ForeignKey("departments.id"))
    category_id: Mapped[int | None] = col(ForeignKey("categories.id"), nullable=True)
    subject: Mapped[str] = col(String(200))
    description: Mapped[str] = col(Text)
    priority: Mapped[str] = col(String(10), default="Medium")
    status: Mapped[str] = col(String(30), default="Open")
    assignee_id: Mapped[int | None] = col(ForeignKey("users.id"), nullable=True)
    resolution: Mapped[str | None] = col(Text, nullable=True)
    created_at: Mapped[dt.datetime] = col(DateTime, default=now)
    updated_at: Mapped[dt.datetime] = col(DateTime, default=now)
    assigned_at: Mapped[dt.datetime | None] = col(DateTime, nullable=True)
    first_response_at: Mapped[dt.datetime | None] = col(DateTime, nullable=True)
    resolved_at: Mapped[dt.datetime | None] = col(DateTime, nullable=True)
class Message(Base):
    __tablename__ = "ticket_messages"
    id: Mapped[int] = col(primary_key=True)
    ticket_id: Mapped[int] = col(ForeignKey("tickets.id"))
    sender_id: Mapped[int] = col(ForeignKey("users.id"))
    body: Mapped[str] = col(Text)
    internal: Mapped[bool] = col(Boolean, default=False)
    created_at: Mapped[dt.datetime] = col(DateTime, default=now)
class History(Base):  # audit trail (ticket_id null = admin/system change)
    __tablename__ = "ticket_history"
    id: Mapped[int] = col(primary_key=True)
    ticket_id: Mapped[int | None] = col(ForeignKey("tickets.id"), nullable=True)
    actor_id: Mapped[int] = col(ForeignKey("users.id"))
    event: Mapped[str] = col(String(50))
    old_value: Mapped[str | None] = col(String(255), nullable=True)
    new_value: Mapped[str | None] = col(String(255), nullable=True)
    reason: Mapped[str | None] = col(Text, nullable=True)
    created_at: Mapped[dt.datetime] = col(DateTime, default=now)
class Attachment(Base):
    __tablename__ = "ticket_attachments"
    id: Mapped[int] = col(primary_key=True)
    ticket_id: Mapped[int] = col(ForeignKey("tickets.id"))
    uploader_id: Mapped[int] = col(ForeignKey("users.id"))
    filename: Mapped[str] = col(String(255))
    stored_name: Mapped[str] = col(String(100))
    size: Mapped[int] = col(Integer)
    created_at: Mapped[dt.datetime] = col(DateTime, default=now)
class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = col(primary_key=True)
    user_id: Mapped[int] = col(ForeignKey("users.id"))
    ticket_id: Mapped[int | None] = col(ForeignKey("tickets.id"), nullable=True)
    text: Mapped[str] = col(String(255))
    read: Mapped[bool] = col(Boolean, default=False)
    created_at: Mapped[dt.datetime] = col(DateTime, default=now)
