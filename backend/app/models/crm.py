from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, JSONType, StringListType, new_uuid
from app.models.auth import TimestampMixin, utcnow


class LeadStatus(Base, TimestampMixin):
    __tablename__ = "lead_statuses"
    __table_args__ = (
        UniqueConstraint("company_id", "slug", name="uq_lead_statuses_company_slug"),
        Index("ix_lead_statuses_company_order", "company_id", "sort_order"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    slug: Mapped[str] = mapped_column(String(60), nullable=False)
    color_badge: Mapped[str] = mapped_column(String(24), default="blue", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_converted_stage: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class LeadCustomField(Base, TimestampMixin):
    __tablename__ = "lead_custom_fields"
    __table_args__ = (
        UniqueConstraint("company_id", "field_key", name="uq_custom_fields_company_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    field_key: Mapped[str] = mapped_column(String(60), nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    field_type: Mapped[str] = mapped_column(
        String(20), default="TEXT", nullable=False
    )  # TEXT | NUMBER | DATE | SELECT
    options: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    is_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Disposition(Base, TimestampMixin):
    __tablename__ = "dispositions"
    __table_args__ = (
        UniqueConstraint("company_id", "code", name="uq_dispositions_company_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    requires_followup: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    auto_status_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("lead_statuses.id", ondelete="SET NULL"), nullable=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ImportBatch(Base, TimestampMixin):
    __tablename__ = "import_batches"
    __table_args__ = (
        Index("ix_import_batches_company_created", "company_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    uploaded_by: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    import_type: Mapped[str] = mapped_column(String(32), default="LEADS", nullable=False)
    batch_name: Mapped[str] = mapped_column(String(180), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    error_report_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    duplicate_policy: Mapped[str] = mapped_column(
        String(24), default="SKIP", nullable=False
    )  # SKIP | UPDATE | IMPORT_ANYWAY
    assignment_config: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    column_mapping: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    invalid_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imported_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default="PENDING", nullable=False
    )  # PENDING | PROCESSING | COMPLETED | FAILED | UNDONE
    error_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    undone_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    undone_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class Lead(Base, TimestampMixin):
    __tablename__ = "leads"
    __table_args__ = (
        Index("ix_leads_company_phone", "company_id", "phone_e164"),
        Index("ix_leads_company_last10", "company_id", "phone_last10"),
        Index("ix_leads_company_assigned_status", "company_id", "assigned_to", "status_id"),
        Index("ix_leads_company_followup", "company_id", "next_followup_at"),
        Index("ix_leads_company_batch", "company_id", "import_batch_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    phone_e164: Mapped[str] = mapped_column(String(24), nullable=False)
    phone_last10: Mapped[str] = mapped_column(String(10), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    status_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("lead_statuses.id", ondelete="SET NULL"), nullable=True
    )
    tags: Mapped[list] = mapped_column(StringListType, default=list, nullable=False)
    custom_fields: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    assigned_to: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    import_batch_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("import_batches.id", ondelete="SET NULL"), nullable=True
    )
    next_followup_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_contacted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    wa_opt_in: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    wa_opt_in_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_paid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dpdp_consent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    dpdp_consent_source: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    status: Mapped[Optional["LeadStatus"]] = relationship()


class LeadAssignment(Base):
    __tablename__ = "lead_assignments"
    __table_args__ = (
        Index("ix_lead_assignments_company_lead", "company_id", "lead_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[str] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    from_user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    to_user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_by_user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    transfer_type: Mapped[str] = mapped_column(
        String(32), default="MANUAL", nullable=False
    )  # MANUAL | BULK_ALLOCATE | TRANSFER | OFFBOARD_ALL | IMPORT
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class LeadTimelineEvent(Base):
    __tablename__ = "lead_timeline_events"
    __table_args__ = (
        Index("ix_timeline_company_lead_created", "company_id", "lead_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[str] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # CALL | NOTE | WA_IN | WA_OUT | STATUS_CHANGE | ASSIGNMENT | FOLLOWUP | DISPOSITION
    ref_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    summary: Mapped[str] = mapped_column(String(400), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Followup(Base, TimestampMixin):
    __tablename__ = "followups"
    __table_args__ = (
        Index("ix_followups_company_assigned_status", "company_id", "assigned_to", "status", "scheduled_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[str] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    assigned_to: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default="PENDING", nullable=False
    )  # PENDING | COMPLETED | MISSED | CANCELLED
    source: Mapped[str] = mapped_column(
        String(24), default="MANUAL", nullable=False
    )  # DISPOSITION | MISSED_CALL | MANUAL
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reminded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class TelephonyConfig(Base, TimestampMixin):
    __tablename__ = "telephony_configs"
    __table_args__ = (
        UniqueConstraint("company_id", name="uq_telephony_config_company"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(
        String(32), default="MOCK", nullable=False
    )  # MOCK | EXOTEL | MYOPERATOR | KNOWLARITY | OZONETEL
    virtual_number: Mapped[str] = mapped_column(String(32), default="+918045678900", nullable=False)
    webhook_secret: Mapped[str] = mapped_column(String(120), default="mock-webhook-secret", nullable=False)
    credentials: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    manual_dialing_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    working_hours: Mapped[dict] = mapped_column(
        JSONType,
        default=lambda: {"enabled": False, "start": "09:00", "end": "20:00"},
        nullable=False,
    )
    daily_dialer_limit: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CallLog(Base, TimestampMixin):
    __tablename__ = "calls"
    __table_args__ = (
        Index("ix_calls_company_agent_started", "company_id", "agent_id", "started_at"),
        Index("ix_calls_company_lead", "company_id", "lead_id"),
        UniqueConstraint("company_id", "dedup_key", name="uq_calls_company_dedup"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("leads.id", ondelete="SET NULL"), nullable=True
    )
    agent_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    direction: Mapped[str] = mapped_column(String(16), default="OUTBOUND", nullable=False)
    calling_mode: Mapped[str] = mapped_column(String(16), default="VIRTUAL", nullable=False)
    provider_call_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    dedup_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    phone_e164: Mapped[str] = mapped_column(String(24), nullable=False)
    contact_name: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="COMPLETED", nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    answered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_sec: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sim_slot: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    recording_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    recording_status: Mapped[str] = mapped_column(String(24), default="NO_RECORDING", nullable=False)
    disposition_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    disposition_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    disposition_submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_company_user_read", "company_id", "user_id", "is_read", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    body: Mapped[str] = mapped_column(String(500), nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    push_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DpdpErasureRequest(Base):
    __tablename__ = "dpdp_erasure_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[str] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    requested_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="COMPLETED", nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AutoDialerList(Base, TimestampMixin):
    __tablename__ = "auto_dialer_lists"
    __table_args__ = (
        Index("ix_auto_dialer_lists_company", "company_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default="PAUSED", nullable=False
    )  # ACTIVE | PAUSED | COMPLETED
    mode: Mapped[str] = mapped_column(
        String(24), default="PREVIEW", nullable=False
    )  # PREVIEW | PROGRESSIVE
    countdown_sec: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    target_stage_slug: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)


class AutoDialerItem(Base, TimestampMixin):
    __tablename__ = "auto_dialer_items"
    __table_args__ = (
        Index("ix_auto_dialer_items_list_pos", "company_id", "list_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    list_id: Mapped[str] = mapped_column(
        ForeignKey("auto_dialer_lists.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[str] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    assigned_to: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    state: Mapped[str] = mapped_column(
        String(24), default="QUEUED", nullable=False
    )  # QUEUED | DIALING | DONE | SKIPPED
    last_call_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)


class CallQaAnalysis(Base, TimestampMixin):
    __tablename__ = "call_qa_analyses"
    __table_args__ = (
        UniqueConstraint("company_id", "call_id", name="uq_call_qa_company_call"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[str] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), nullable=False
    )
    transcript: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    sentiment: Mapped[str] = mapped_column(
        String(24), default="POSITIVE", nullable=False
    )  # POSITIVE | NEUTRAL | NEGATIVE
    overall_score: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    scores_breakdown: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    keyword_alerts: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    ai_summary: Mapped[str] = mapped_column(Text, nullable=False)
