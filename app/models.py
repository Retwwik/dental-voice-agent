import uuid
from datetime import date, datetime, time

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
from sqlalchemy.dialects.postgresql import ARRAY, ExcludeConstraint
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
    __table_args__ = (
        CheckConstraint("cardinality(languages) > 0", name="ck_clinics_languages"),
        CheckConstraint("max_concurrent_calls BETWEEN 1 AND 100", name="ck_clinics_max_calls"),
        CheckConstraint("slot_window_weeks BETWEEN 1 AND 26", name="ck_clinics_slot_window"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str]
    timezone: Mapped[str] = mapped_column(server_default="Asia/Kolkata")
    # What the voice agent calls itself, and the languages it offers.
    agent_name: Mapped[str] = mapped_column(server_default="Assistant")
    languages: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{en}")
    # Stored for the voice phase; nothing enforces it yet.
    max_concurrent_calls: Mapped[int] = mapped_column(server_default="1")
    # How far ahead slots are generated from the rules.
    slot_window_weeks: Mapped[int] = mapped_column(server_default="8")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Doctor(Base):
    __tablename__ = "doctors"
    __table_args__ = (UniqueConstraint("clinic_id", "id", name="uq_doctors_clinic_id_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    clinic_id: Mapped[uuid.UUID] = clinic_fk()
    name: Mapped[str]
    # Last day the rolling window has covered. The daily top-up starts after it, so that slots
    # deleted or moved by hand do not come back.
    slots_generated_to: Mapped[date | None]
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
        CheckConstraint(
            "day_block IS NULL OR (status = 'blocked' AND day_block IN ('filler', 'closed'))",
            name="ck_slots_day_block",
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
    # Why a day block left this slot blocked: "filler" was created to fill a gap, "closed" was open.
    # NULL means the slot was not blocked by a day block, so unblocking the day leaves it alone.
    day_block: Mapped[str | None]
    # Only these are removed when the rules change. False for custom slots, and once moved by hand.
    from_rule: Mapped[bool] = mapped_column(server_default=text("false"))


class Booking(Base):
    """Contact details only. Never add health data here."""

    __tablename__ = "bookings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["clinic_id", "doctor_id", "slot_id"],
            ["slots.clinic_id", "slots.doctor_id", "slots.id"],
            name="fk_bookings_slot",
        ),
        # Still holds when slot_id is NULL, unlike the one above.
        ForeignKeyConstraint(
            ["clinic_id", "doctor_id"],
            ["doctors.clinic_id", "doctors.id"],
            name="fk_bookings_doctor",
        ),
        UniqueConstraint("clinic_id", "booking_id", name="uq_bookings_clinic_booking"),
        CheckConstraint("status IN ('confirmed', 'cancelled')", name="ck_bookings_status"),
        CheckConstraint("end_ts > start_ts", name="ck_bookings_times"),
        CheckConstraint(
            "status = 'cancelled' OR slot_id IS NOT NULL", name="ck_bookings_confirmed_slot"
        ),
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
    # NULL once a cancelled booking's slot has been removed.
    slot_id: Mapped[uuid.UUID | None]
    # Copied from the slot when it is booked, so later changes to the slot do not rewrite history.
    start_ts: Mapped[datetime]
    end_ts: Mapped[datetime]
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


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        ForeignKeyConstraint(
            ["clinic_id", "doctor_id"],
            ["doctors.clinic_id", "doctors.id"],
            name="fk_users_doctor",
        ),
        # Unique across all clinics: login finds the clinic from the email.
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("clinic_id", "id", name="uq_users_clinic_id_id"),
        CheckConstraint("role IN ('owner', 'staff')", name="ck_users_role"),
        CheckConstraint("email = lower(email)", name="ck_users_email_lowercase"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    clinic_id: Mapped[uuid.UUID] = clinic_fk()
    email: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]
    doctor_id: Mapped[uuid.UUID | None]
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    # Access tokens issued up to this moment are refused.
    tokens_revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class RefreshToken(Base):
    """One row per token. Rotating a token adds a row to the same family, which is one login."""

    __tablename__ = "refresh_tokens"
    __table_args__ = (
        ForeignKeyConstraint(
            ["clinic_id", "user_id"],
            ["users.clinic_id", "users.id"],
            name="fk_refresh_tokens_user",
            ondelete="CASCADE",
        ),
        UniqueConstraint("token_hash", name="uq_refresh_tokens_hash"),
        Index("ix_refresh_tokens_user", "clinic_id", "user_id"),
        Index("ix_refresh_tokens_family", "family_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    clinic_id: Mapped[uuid.UUID] = clinic_fk()
    user_id: Mapped[uuid.UUID]
    family_id: Mapped[uuid.UUID]
    token_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class ApiKey(Base):
    """A voice agent's key. Only its hash is kept."""

    __tablename__ = "api_keys"
    __table_args__ = (
        UniqueConstraint("key_hash", name="uq_api_keys_hash"),
        Index("ix_api_keys_clinic", "clinic_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    clinic_id: Mapped[uuid.UUID] = clinic_fk()
    key_hash: Mapped[str]
    name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class LoginAttempt(Base):
    """Recent failed logins, for rate limiting.

    The one table without clinic_id: a failed login may not belong to any clinic.
    """

    __tablename__ = "login_attempts"
    __table_args__ = (
        Index("ix_login_attempts_email", "email_hash", "created_at"),
        Index("ix_login_attempts_ip", "ip", "created_at"),
        Index("ix_login_attempts_created", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    email_hash: Mapped[str]
    ip: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
