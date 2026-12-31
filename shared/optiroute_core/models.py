"""Single canonical schema shared by APIs and the routing worker."""
from datetime import datetime, timezone
import uuid
from sqlalchemy import (JSON, Column, DateTime, ForeignKey, Integer, String,
                        UnicodeText, Uuid, Index, create_engine, func)
from sqlalchemy.orm import declarative_base, sessionmaker
from .config import database_url

Base = declarative_base()

class Organization(Base):
    __tablename__ = "organizations"
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    name = Column(String(160), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    surname = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)
    role = Column(String, nullable=False, default="user")
    # NULL is intentionally quarantined legacy data, never a shared tenant.
    organization_id = Column(Uuid, ForeignKey("organizations.id"), index=True, nullable=True)
    token_version = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class Request(Base):
    __tablename__ = "requests"
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    title = Column(String, nullable=False)
    description = Column(String, nullable=True)
    location = Column(String, nullable=False)
    status = Column(String, nullable=False, default="to do", server_default="to do", index=True)
    courier_number = Column(String, nullable=True) # legacy display only, not authorization
    user_id = Column(Integer, nullable=False, index=True)
    organization_id = Column(Uuid, ForeignKey("organizations.id"), nullable=True, index=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    assigned_driver_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    scheduled_start = Column(DateTime(timezone=True), nullable=True)
    scheduled_end = Column(DateTime(timezone=True), nullable=True)
    service_minutes = Column(Integer, nullable=False, default=30, server_default="30")
    priority = Column(Integer, nullable=False, default=2, server_default="2")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class Job(Base):
    __tablename__ = "jobs"
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    status = Column(String, default="PENDING", index=True)
    input_file_path = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    result = Column(JSON, nullable=True)
    organization_id = Column(Uuid, ForeignKey("organizations.id"), nullable=True, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)

class RequestEvent(Base):
    __tablename__ = "request_events"
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    request_id = Column(Uuid, ForeignKey("requests.id"), nullable=False, index=True)
    organization_id = Column(Uuid, ForeignKey("organizations.id"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    previous_status = Column(String(32), nullable=True)
    action = Column(String(32), nullable=False, default="status", server_default="status")
    details = Column(JSON, nullable=True)
    status = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now())

def open_engine(url=None):
    return create_engine(url or database_url(), pool_pre_ping=True)

def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
