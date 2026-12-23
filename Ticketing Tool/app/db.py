import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres.kvzyjqlcnqtlmupzamzt:Sap%40ticketingtool@aws-1-ap-south-1.pooler.supabase.com:5432/postgres")
SECRET = os.getenv("SECRET_KEY", "dev-secret-change-me")
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "./uploads")
kw = {"connect_args": {"check_same_thread": False}} if DATABASE_URL.startswith("sqlite") else {"pool_pre_ping": True}
engine = create_engine(DATABASE_URL, **kw)
SessionLocal = sessionmaker(bind=engine, autoflush=False)
class Base(DeclarativeBase): pass
def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()
