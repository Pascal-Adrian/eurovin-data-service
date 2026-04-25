import uuid6
from db import Base
from sqlalchemy import Column, Date, ForeignKey, Index, Integer, String, Uuid


class Record(Base):
    __tablename__ = "records"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid6.uuid7)
    date = Column(Date, nullable=False)
    vin = Column(String(17), nullable=False)


class RecordToken(Base):
    __tablename__ = "record_tokens"

    record_id = Column(Uuid(as_uuid=True), ForeignKey("records.id"), primary_key=True)
    token_request_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("api_token_requests.id"),
        nullable=False,
        index=True,
    )


class ServiceAction(Base):
    __tablename__ = "service_actions"
    __table_args__ = (Index("uq_service_actions_code", "code", unique=True),)

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid6.uuid7)
    code = Column(Integer, nullable=False)
    name = Column(String(100), nullable=False)


class RecordServiceAction(Base):
    __tablename__ = "record_service_actions"

    record_id = Column(
        Uuid(as_uuid=True), ForeignKey("records.id"), primary_key=True
    )
    service_action_id = Column(
        Uuid(as_uuid=True), ForeignKey("service_actions.id"), primary_key=True
    )