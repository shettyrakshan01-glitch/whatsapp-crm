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
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, JSONType, StringListType, new_uuid
from app.models.auth import TimestampMixin, utcnow


class WhatsAppAccount(Base, TimestampMixin):
    __tablename__ = "whatsapp_accounts"
    __table_args__ = (
        UniqueConstraint("company_id", name="uq_wa_account_company"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    provider_mode: Mapped[str] = mapped_column(
        String(16), default="MOCK", nullable=False
    )  # MOCK | META
    phone_number_id: Mapped[str] = mapped_column(String(80), default="mock_phone_id_1001", nullable=False)
    waba_id: Mapped[str] = mapped_column(String(80), default="mock_waba_9001", nullable=False)
    access_token: Mapped[str] = mapped_column(Text, default="mock-wa-access-token", nullable=False)
    webhook_verify_token: Mapped[str] = mapped_column(String(120), default="pulsedesk-verify-token", nullable=False)
    app_secret: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    display_phone: Mapped[str] = mapped_column(String(32), default="+918045678900", nullable=False)
    connection_status: Mapped[str] = mapped_column(String(24), default="CONNECTED", nullable=False)
    last_tested_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class WhatsAppTemplate(Base, TimestampMixin):
    __tablename__ = "whatsapp_templates"
    __table_args__ = (
        UniqueConstraint("company_id", "name", "language", name="uq_wa_tpl_company_name_lang"),
        Index("ix_wa_tpl_company_status", "company_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    wa_account_id: Mapped[str] = mapped_column(
        ForeignKey("whatsapp_accounts.id", ondelete="CASCADE"), nullable=False
    )
    meta_template_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    language: Mapped[str] = mapped_column(String(20), default="en", nullable=False)
    category: Mapped[str] = mapped_column(
        String(24), default="UTILITY", nullable=False
    )  # MARKETING | UTILITY | AUTHENTICATION
    status: Mapped[str] = mapped_column(
        String(24), default="APPROVED", nullable=False
    )  # DRAFT | APPROVED | PENDING | REJECTED
    header_type: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    header_text: Mapped[Optional[str]] = mapped_column(String(250), nullable=True)
    header_media_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    header_media_filename: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    footer_text: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    buttons: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    allowed_for_agents: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class WhatsAppConversation(Base, TimestampMixin):
    __tablename__ = "whatsapp_conversations"
    __table_args__ = (
        UniqueConstraint("company_id", "lead_id", name="uq_wa_conv_company_lead"),
        Index("ix_wa_conv_company_assigned_last", "company_id", "assigned_to", "last_message_at"),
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
    last_message_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_inbound_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    unread_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_message_preview: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)


class WhatsAppMessage(Base, TimestampMixin):
    __tablename__ = "whatsapp_messages"
    __table_args__ = (
        Index("ix_wa_msg_company_conv_created", "company_id", "conversation_id", "created_at"),
        Index("ix_wa_msg_wamid", "wamid"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("whatsapp_conversations.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[str] = mapped_column(
        ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    sender_user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # OUTBOUND | INBOUND
    msg_type: Mapped[str] = mapped_column(
        String(20), default="TEXT", nullable=False
    )  # TEXT | TEMPLATE | IMAGE | PDF | VIDEO
    template_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("whatsapp_templates.id", ondelete="SET NULL"), nullable=True
    )
    content_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    media_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    media_filename: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    wamid: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="SENT", nullable=False
    )  # QUEUED | SENT | DELIVERED | READ | FAILED
    failure_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    button_payload: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)


class WhatsAppCampaign(Base, TimestampMixin):
    __tablename__ = "whatsapp_campaigns"
    __table_args__ = (
        Index("ix_wa_camp_company_created", "company_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    template_id: Mapped[str] = mapped_column(
        ForeignKey("whatsapp_templates.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), default="COMPLETED", nullable=False
    )  # DRAFT | SCHEDULED | RUNNING | COMPLETED
    total_recipients: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    delivered_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    read_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class WhatsAppCampaignRecipient(Base):
    __tablename__ = "whatsapp_campaign_recipients"
    __table_args__ = (
        Index("ix_wa_camp_rec_company_camp", "company_id", "campaign_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[str] = mapped_column(
        ForeignKey("whatsapp_campaigns.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("leads.id", ondelete="SET NULL"), nullable=True
    )
    phone_e164: Mapped[str] = mapped_column(String(24), nullable=False)
    recipient_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    variables: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    message_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="SENT", nullable=False)
    error_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WhatsAppAutoResponder(Base, TimestampMixin):
    __tablename__ = "whatsapp_auto_responders"
    __table_args__ = (
        Index("ix_wa_ar_company_active", "company_id", "is_active"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    trigger_type: Mapped[str] = mapped_column(
        String(24), nullable=False
    )  # WELCOME | AWAY | KEYWORD
    keywords: Mapped[list] = mapped_column(StringListType, default=list, nullable=False)
    reply_text: Mapped[str] = mapped_column(Text, nullable=False)
    schedule_hours: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
