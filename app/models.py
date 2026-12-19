import uuid
from datetime import datetime, time

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

E164_PATTERN = r"^\+[1-9][0-9]{6,14}$"


class Base(DeclarativeBase):
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True), int: SmallInteger}


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def clinic_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("clinics.id"))


class Clinic(Base):
    __tablename__ = "clinics"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str]
    timezone: Mapped[str] = mapped_column(server_default="Asia/Kolkata")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Doctor(Base):
    __tablename__ = "doctors"
    __table_args__ = (UniqueConstraint("clinic_id", "id", name="uq_doctors_clinic_id_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    clinic_id: Mapped[uuid.UUID] = clinic_fk()
    name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AvailabilityRule(Base):
    """Weekly opening hours, in the clinic's local time. weekday: 0 = Monday."""

    __tablename__ = "availability_rules"
    __table_args__ = (
        ForeignKeyConstraint(
            ["clinic_id", "doctor_id"],
            ["doctors.clinic_id", "doctors.id"],
            name="fk_availability_rules_doctor",
        ),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="ck_availability_rules_weekday"),
        CheckConstraint("end_time > start_time", name="ck_availability_rules_times"),
        CheckConstraint("slot_minutes BETWEEN 5 AND 480", name="ck_availability_rules_minutes"),
        Index("ix_availability_rules_doctor", "clinic_id", "doctor_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    clinic_id: Mapped[uuid.UUID] = clinic_fk()
    doctor_id: Mapped[uuid.UUID]
    weekday: Mapped[int]
    start_time: Mapped[time]
    end_time: Mapped[time]
    slot_minutes: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Slot(Base):
    __tablename__ = "slots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["clinic_id", "doctor_id"],
            ["doctors.clinic_id", "doctors.id"],
            name="fk_slots_doctor",
        ),
        # Target of the bookings foreign key.
        UniqueConstraint("clinic_id", "doctor_id", "id", name="uq_slots_clinic_doctor_id"),
        CheckConstraint("end_ts > start_ts", name="ck_slots_times"),
        CheckConstraint(
            "status IN ('available', 'held', 'booked', 'blocked')", name="ck_slots_status"
        ),
        CheckConstraint(
            "status <> 'held' OR (hold_token IS NOT NULL AND hold_expires_at IS NOT NULL"
            " AND held_by_call_id IS NOT NULL)",
            name="ck_slots_held_fields",
        ),
        ExcludeConstraint(
            ("doctor_id", "="),
            (text("tstzrange(start_ts, end_ts)"), "&&"),
            using="gist",
            name="ex_slots_no_overlap",
        ),
        Index("ix_slots_clinic_start", "clinic_id", "start_ts"),
        Index(
            "uq_slots_one_hold_per_call",
            "clinic_id",
            "held_by_call_id",
            unique=True,
            postgresql_where=text("status = 'held'"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    clinic_id: Mapped[uuid.UUID] = clinic_fk()
    doctor_id: Mapped[uuid.UUID]
    start_ts: Mapped[datetime]
    end_ts: Mapped[datetime]
    status: Mapped[str] = mapped_column(server_default="available")
    hold_expires_at: Mapped[datetime | None]
    # Kept once booked, so that retrying a confirm finds the original booking.
    hold_token: Mapped[uuid.UUID | None]
    held_by_call_id: Mapped[str | None]
    # Set when the day is blocked around an existing booking.
    block_on_cancel: Mapped[bool] = mapped_column(server_default=text("false"))


class Booking(Base):
    """Contact details only. Never add health data here."""

    __tablename__ = "bookings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["clinic_id", "doctor_id", "slot_id"],
            ["slots.clinic_id", "slots.doctor_id", "slots.id"],
            name="fk_bookings_slot",
        ),
        UniqueConstraint("clinic_id", "booking_id", name="uq_bookings_clinic_booking"),
        CheckConstraint("status IN ('confirmed', 'cancelled')", name="ck_bookings_status"),
        CheckConstraint(f"patient_phone ~ '{E164_PATTERN}'", name="ck_bookings_phone_e164"),
        Index("ix_bookings_doctor", "clinic_id", "doctor_id"),
        Index("ix_bookings_slot", "slot_id"),
        Index(
            "uq_bookings_one_confirmed_per_slot",
            "slot_id",
            unique=True,
            postgresql_where=text("status = 'confirmed'"),
        ),
    )

    booking_id: Mapped[uuid.UUID] = uuid_pk()
    clinic_id: Mapped[uuid.UUID] = clinic_fk()
    doctor_id: Mapped[uuid.UUID]
    slot_id: Mapped[uuid.UUID]
    patient_name: Mapped[str]
    patient_phone: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="confirmed")
    language: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CallLog(Base):
    """Call metadata only: no transcripts, which could contain health data."""

    __tablename__ = "call_logs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["clinic_id", "booking_id"],
            ["bookings.clinic_id", "bookings.booking_id"],
            name="fk_call_logs_booking",
        ),
        UniqueConstraint("clinic_id", "call_id", name="uq_call_logs_clinic_call"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    clinic_id: Mapped[uuid.UUID] = clinic_fk()
    call_id: Mapped[str]
    booking_id: Mapped[uuid.UUID | None]
    language: Mapped[str | None]
    outcome: Mapped[str | None]
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    ended_at: Mapped[datetime | None]
