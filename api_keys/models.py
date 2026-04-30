import enum

import uuid6
from db import Base
from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
    text,
)


class APIKeyStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    revoked = "revoked"
    cancelled = "cancelled"


class APIKeyRequest(Base):
    __tablename__ = "api_key_requests"
    __table_args__ = (
        Index(
            "uq_api_key_requests_key_hash",
            "key_hash",
            unique=True,
            postgresql_where=text("key_hash IS NOT NULL"),
        ),
    )
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid6.uuid7)
    user_id = Column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    description = Column(String(500), nullable=True)
    status = Column(
        Enum(APIKeyStatus, name="apikeystatus"),
        nullable=False,
        default=APIKeyStatus.pending,
    )
    key_hash = Column(String(64), nullable=True)
    requested_expire_date = Column(Date, nullable=True)
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    approved_at = Column(DateTime(timezone=True), nullable=True)
    rejected_at = Column(DateTime(timezone=True), nullable=True)
    retrieved_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_by = Column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True)
