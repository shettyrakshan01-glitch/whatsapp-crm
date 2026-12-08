from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.phone_accessor import normalize_phone
from app.core.security import hash_password
from app.models.auth import AgentActivityLog, Company, Plan, User
from app.models.crm import (
    AutoDialerItem,
    AutoDialerList,
    CallLog,
    CallQaAnalysis,
    Disposition,
    Followup,
    Lead,
    LeadAssignment,
    LeadCustomField,
    LeadStatus,
    LeadTimelineEvent,
    Notification,
    TelephonyConfig,
)
from app.models.whatsapp import (
    WhatsAppAccount,
    WhatsAppAutoResponder,
    WhatsAppConversation,
    WhatsAppMessage,
    WhatsAppTemplate,
)

DEFAULT_STATUSES = [
    ("New", "new", "blue", 1, True, False),
    ("Follow-up", "follow-up", "orange", 2, False, False),
    ("Interested", "interested", "blue", 3, False, False),
    ("Callback", "callback", "orange", 4, False, False),
    ("Converted", "converted", "green", 5, False, True),
    ("Not Interested", "not-interested", "red", 6, False, False),
]

DEFAULT_DISPOSITIONS = [
    ("INTERESTED", "Interested", True, "interested", 1),
    ("CALLBACK", "Callback Requested", True, "callback", 2),
    ("FOLLOW_UP", "Schedule Follow-up", True, "follow-up", 3),
    ("BUSY", "Line Busy", True, "follow-up", 4),
    ("NO_ANSWER", "No Answer", True, "follow-up", 5),
    ("NOT_REACHABLE", "Not Reachable", True, "follow-up", 6),
    ("WRONG_NUMBER", "Wrong Number", False, "not-interested", 7),
    ("CONVERTED", "Converted / Paid", False, "converted", 8),
]


async def seed_company_defaults(db: AsyncSession, company_id: str) -> dict[str, LeadStatus]:
    status_map: dict[str, LeadStatus] = {}
    for name, slug, color, order, is_def, is_conv in DEFAULT_STATUSES:
        st = LeadStatus(
            company_id=company_id,
            name=name,
            slug=slug,
            color_badge=color,
            sort_order=order,
            is_default=is_def,
            is_converted_stage=is_conv,
        )
        db.add(st)
        status_map[slug] = st
    await db.flush()

    for code, label, req_fu, status_slug, order in DEFAULT_DISPOSITIONS:
        db.add(
            Disposition(
                company_id=company_id,
                code=code,
                label=label,
                requires_followup=req_fu,
                auto_status_id=status_map[status_slug].id if status_slug in status_map else None,
                sort_order=order,
            )
        )

    db.add(
        LeadCustomField(
            company_id=company_id,
            field_key="city",
            label="City",
            field_type="TEXT",
            options=[],
            is_required=False,
        )
    )
    db.add(
        LeadCustomField(
            company_id=company_id,
            field_key="budget_tier",
            label="Budget / Tier",
            field_type="SELECT",
            options=["Standard", "Premium", "Enterprise"],
            is_required=False,
        )
    )
    db.add(
        TelephonyConfig(
            company_id=company_id,
            provider="MOCK",
            virtual_number="+918045678900",
            manual_dialing_enabled=True,
        )
    )
    wa_acc = WhatsAppAccount(
        company_id=company_id,
        provider_mode="MOCK",
        phone_number_id=f"mock_pn_{company_id[:8]}",
        waba_id=f"mock_waba_{company_id[:8]}",
        access_token="mock-wa-token",
        webhook_verify_token="pulsedesk-verify-token",
        connection_status="CONNECTED",
        last_tested_at=datetime.now(timezone.utc),
    )
    db.add(wa_acc)
    await db.flush()

    db.add_all(
        [
            WhatsAppTemplate(
                company_id=company_id,
                wa_account_id=wa_acc.id,
                meta_template_id="mock_tpl_1",
                name="welcome_donor_utility",
                language="en",
                category="UTILITY",
                status="APPROVED",
                body_text="Hello {{1}}, thank you for connecting with {{2}}. Reply anytime if you have questions!",
                buttons=[{"type": "QUICK_REPLY", "text": "Send Brochure"}],
                allowed_for_agents=True,
            ),
            WhatsAppTemplate(
                company_id=company_id,
                wa_account_id=wa_acc.id,
                meta_template_id="mock_tpl_2",
                name="payment_reminder_utility",
                language="en",
                category="UTILITY",
                status="APPROVED",
                body_text="Hi {{1}}, your contribution/plan of INR {{2}} is scheduled for {{3}}. Tap below for payment details.",
                buttons=[{"type": "QUICK_REPLY", "text": "Request Payment Link"}],
                allowed_for_agents=True,
            ),
            WhatsAppTemplate(
                company_id=company_id,
                wa_account_id=wa_acc.id,
                meta_template_id="mock_tpl_3",
                name="festival_appeal_marketing",
                language="en",
                category="MARKETING",
                status="APPROVED",
                body_text="Namaste {{1}}! Join our {{2}} initiative and make an impact today.",
                buttons=[{"type": "QUICK_REPLY", "text": "Interested"}],
                allowed_for_agents=False,
            ),
            WhatsAppTemplate(
                company_id=company_id,
                wa_account_id=wa_acc.id,
                meta_template_id="mock_tpl_4",
                name="otp_verify_auth",
                language="en",
                category="AUTHENTICATION",
                status="PENDING",
                body_text="Your verification code is {{1}}. Valid for 10 minutes.",
                buttons=[],
                allowed_for_agents=False,
            ),
        ]
    )
    db.add_all(
        [
            WhatsAppAutoResponder(
                company_id=company_id,
                name="Welcome Greeting",
                trigger_type="WELCOME",
                keywords=[],
                reply_text="Thank you for messaging us! Our advisor will assist you shortly.",
                is_active=True,
            ),
            WhatsAppAutoResponder(
                company_id=company_id,
                name="Brochure Keyword Reply",
                trigger_type="KEYWORD",
                keywords=["brochure", "details", "price"],
                reply_text="Here are our program details: Annual membership starts at INR 2,500 with 80G tax benefit.",
                is_active=True,
            ),
        ]
    )
    await db.flush()
    return status_map


async def run_seed(db: AsyncSession) -> None:
    existing = await db.execute(select(Plan).limit(1))
    if existing.scalar_one_or_none():
        return

    starter = Plan(
        name="Starter",
        max_users=10,
        max_leads=50000,
        calling_mode_policy="ADMIN_CHOICE",
        enabled_modules={
            "leads": True,
            "followups": True,
            "bulk_import": True,
            "telecalling": True,
            "whatsapp": True,
            "auto_dialer": False,
            "call_qa_ai": False,
        },
        price_monthly=2999,
    )
    growth = Plan(
        name="Growth",
        max_users=50,
        max_leads=250000,
        calling_mode_policy="ADMIN_CHOICE",
        enabled_modules={
            "leads": True,
            "followups": True,
            "bulk_import": True,
            "telecalling": True,
            "whatsapp": True,
            "auto_dialer": True,
            "call_qa_ai": False,
        },
        price_monthly=6999,
    )
    enterprise = Plan(
        name="Enterprise",
        max_users=250,
        max_leads=1000000,
        calling_mode_policy="ADMIN_CHOICE",
        enabled_modules={
            "leads": True,
            "followups": True,
            "bulk_import": True,
            "telecalling": True,
            "whatsapp": True,
            "auto_dialer": True,
            "call_qa_ai": True,
        },
        price_monthly=14999,
    )
    db.add_all([starter, growth, enterprise])
    await db.flush()

    super_admin = User(
        company_id=None,
        email="superadmin@pulsedesk.com",
        phone="+919000000001",
        password_hash=hash_password("SuperAdmin@123"),
        full_name="Platform Super Admin",
        role="SUPER_ADMIN",
        can_bulk_upload=True,
    )
    db.add(super_admin)

    # Tenant 1: Apex Health Foundation
    apex = Company(
        name="Apex Health Foundation",
        slug="apex-health",
        plan_id=enterprise.id,
        calling_mode="VIRTUAL",
    )
    # Tenant 2: BrightEdu Advisors (to demonstrate strict multi-tenant isolation)
    bright = Company(
        name="BrightEdu Advisors",
        slug="brightedu",
        plan_id=growth.id,
        calling_mode="SIM",
    )
    db.add_all([apex, bright])
    await db.flush()

    apex_statuses = await seed_company_defaults(db, apex.id)
    bright_statuses = await seed_company_defaults(db, bright.id)

    apex_admin = User(
        company_id=apex.id,
        email="admin@apex.com",
        phone="+919800000010",
        password_hash=hash_password("Admin@123"),
        full_name="Ananya Rao",
        role="ADMIN",
        can_bulk_upload=True,
    )
    apex_manager = User(
        company_id=apex.id,
        email="manager@apex.com",
        phone="+919800000011",
        password_hash=hash_password("Manager@123"),
        full_name="Vikram Menon",
        role="MANAGER",
        can_bulk_upload=True,
    )
    apex_agent1 = User(
        company_id=apex.id,
        email="rahul@apex.com",
        phone="+919800000012",
        password_hash=hash_password("Agent@123"),
        full_name="Rahul Sharma",
        role="AGENT",
        can_bulk_upload=False,
    )
    apex_agent2 = User(
        company_id=apex.id,
        email="priya@apex.com",
        phone="+919800000013",
        password_hash=hash_password("Agent@123"),
        full_name="Priya Nair",
        role="AGENT",
        can_bulk_upload=True,
    )

    bright_admin = User(
        company_id=bright.id,
        email="admin@brightedu.com",
        phone="+919900000020",
        password_hash=hash_password("Admin@123"),
        full_name="Karan Mehta",
        role="ADMIN",
        can_bulk_upload=True,
    )
    bright_agent = User(
        company_id=bright.id,
        email="amit@brightedu.com",
        phone="+919900000021",
        password_hash=hash_password("Agent@123"),
        full_name="Amit Verma",
        role="AGENT",
    )
    db.add_all([apex_admin, apex_manager, apex_agent1, apex_agent2, bright_admin, bright_agent])
    await db.flush()

    now = datetime.now(timezone.utc)
    sample_apex_leads = [
        ("Rohan Kulkarni", "9876543210", "rohan.k@example.com", "Facebook Ads", "interested", apex_agent1.id, ["Donor", "Monthly"], {"city": "Bengaluru", "budget_tier": "Premium"}, now + timedelta(hours=2)),
        ("Sneha Deshmukh", "9876543211", "sneha.d@example.com", "Website", "follow-up", apex_agent1.id, ["Callback"], {"city": "Pune", "budget_tier": "Standard"}, now - timedelta(hours=3)),
        ("Arjun Patel", "9876543212", "arjun.p@example.com", "Referral", "new", apex_agent1.id, ["VIP"], {"city": "Ahmedabad", "budget_tier": "Enterprise"}, now + timedelta(days=1)),
        ("Meera Iyer", "9876543213", "meera.iyer@example.com", "Walk-in", "converted", apex_agent2.id, ["Paid", "Annual"], {"city": "Chennai", "budget_tier": "Premium"}, None),
        ("Siddharth Joshi", "9876543214", "sid.j@example.com", "Excel Import", "callback", apex_agent2.id, ["High Intent"], {"city": "Mumbai", "budget_tier": "Standard"}, now + timedelta(hours=4)),
        ("Kavita Reddy", "9876543215", "kavita.r@example.com", "Website", "new", None, ["Unassigned"], {"city": "Hyderabad", "budget_tier": "Standard"}, None),
    ]

    for name, raw_phone, email, source, slug, agent_id, tags, custom, fu_at in sample_apex_leads:
        e164, last10 = normalize_phone(raw_phone)
        lead = Lead(
            company_id=apex.id,
            name=name,
            phone_e164=e164,
            phone_last10=last10,
            email=email,
            source=source,
            status_id=apex_statuses[slug].id,
            assigned_to=agent_id,
            tags=tags,
            custom_fields=custom,
            next_followup_at=fu_at,
            last_contacted_at=now - timedelta(hours=1) if agent_id else None,
            dpdp_consent_at=now,
            dpdp_consent_source="Seed Demo Consent",
            is_paid=(slug == "converted"),
        )
        db.add(lead)
        await db.flush()

        if agent_id:
            db.add(
                LeadAssignment(
                    company_id=apex.id,
                    lead_id=lead.id,
                    from_user_id=None,
                    to_user_id=agent_id,
                    assigned_by_user_id=apex_admin.id,
                    reason="Initial lead allocation",
                    transfer_type="MANUAL",
                )
            )
            db.add(
                LeadTimelineEvent(
                    company_id=apex.id,
                    lead_id=lead.id,
                    actor_user_id=apex_admin.id,
                    event_type="ASSIGNMENT",
                    summary=f"Lead assigned to {'Rahul Sharma' if agent_id == apex_agent1.id else 'Priya Nair'}",
                    payload={"to_user_id": agent_id},
                )
            )
        db.add(
            LeadTimelineEvent(
                company_id=apex.id,
                lead_id=lead.id,
                actor_user_id=agent_id or apex_admin.id,
                event_type="NOTE",
                summary=f"Lead sourced via {source}. Initial qualification recorded.",
                payload={"note": f"Sourced from {source}"},
            )
        )
        if fu_at:
            db.add(
                Followup(
                    company_id=apex.id,
                    lead_id=lead.id,
                    assigned_to=agent_id,
                    scheduled_at=fu_at,
                    status="PENDING",
                    source="MANUAL",
                    note=f"Follow up with {name} regarding package details",
                )
            )

    # Company B sample lead (strictly isolated)
    b_e164, b_last10 = normalize_phone("9123456789")
    bright_lead = Lead(
        company_id=bright.id,
        name="Nikhil Kapoor (BrightEdu Only)",
        phone_e164=b_e164,
        phone_last10=b_last10,
        email="nikhil@bright-demo.com",
        source="Google Ads",
        status_id=bright_statuses["new"].id,
        assigned_to=bright_agent.id,
        tags=["MBA"],
        custom_fields={"city": "Delhi"},
    )
    db.add(bright_lead)

    db.add(
        Notification(
            company_id=apex.id,
            user_id=apex_agent1.id,
            type="FOLLOWUP_REMINDER",
            title="Overdue follow-up: Sneha Deshmukh",
            body="Follow-up was due 3 hours ago. Click to open lead timeline.",
            entity_type="lead",
        )
    )

    # Seed sample WhatsApp conversations for Apex (1 inside 24h window, 1 expired > 24h)
    apex_leads = (
        await db.execute(select(Lead).where(Lead.company_id == apex.id))
    ).scalars().all()
    rohan = next((l for l in apex_leads if l.name == "Rohan Kulkarni"), None)
    sneha = next((l for l in apex_leads if l.name == "Sneha Deshmukh"), None)

    if rohan:
        conv1 = WhatsAppConversation(
            company_id=apex.id,
            lead_id=rohan.id,
            assigned_to=rohan.assigned_to,
            last_message_at=now - timedelta(minutes=25),
            last_inbound_at=now - timedelta(minutes=25),
            unread_count=1,
            last_message_preview="Yes, please share the brochure and payment link!",
        )
        db.add(conv1)
        await db.flush()
        db.add_all(
            [
                WhatsAppMessage(
                    company_id=apex.id,
                    conversation_id=conv1.id,
                    lead_id=rohan.id,
                    sender_user_id=apex_agent1.id,
                    direction="OUTBOUND",
                    msg_type="TEMPLATE",
                    content_text="Hello Rohan Kulkarni, thank you for connecting with Apex Health Foundation. Reply anytime if you have questions!",
                    wamid="wamid.seed.out.1",
                    status="READ",
                ),
                WhatsAppMessage(
                    company_id=apex.id,
                    conversation_id=conv1.id,
                    lead_id=rohan.id,
                    direction="INBOUND",
                    msg_type="TEXT",
                    content_text="Yes, please share the brochure and payment link!",
                    wamid="wamid.seed.in.1",
                    status="DELIVERED",
                ),
            ]
        )

    if sneha:
        conv2 = WhatsAppConversation(
            company_id=apex.id,
            lead_id=sneha.id,
            assigned_to=sneha.assigned_to,
            last_message_at=now - timedelta(hours=36),
            last_inbound_at=now - timedelta(hours=36),  # > 24h ago -> template only!
            unread_count=0,
            last_message_preview="Please call me next week",
        )
        db.add(conv2)
        await db.flush()
        db.add(
            WhatsAppMessage(
                company_id=apex.id,
                conversation_id=conv2.id,
                lead_id=sneha.id,
                direction="INBOUND",
                msg_type="TEXT",
                content_text="Please call me next week",
                wamid="wamid.seed.in.2",
                status="DELIVERED",
            )
        )

    # Seed 7-day sample calls, activity logs, and a sample Auto-Dialer list for Phase 4 analytics
    for day_offset, dur, st, disp in [
        (0, 145, "COMPLETED", "INTERESTED"),
        (0, 0, "MISSED", "NO_ANSWER"),
        (1, 210, "COMPLETED", "CONVERTED"),
        (2, 95, "COMPLETED", "CALLBACK"),
        (3, 180, "COMPLETED", "INTERESTED"),
        (4, 0, "NO_ANSWER", "NO_ANSWER"),
        (5, 160, "COMPLETED", "FOLLOW_UP"),
    ]:
        target_lead = rohan if day_offset % 2 == 0 else sneha
        if target_lead:
            call_time = now - timedelta(days=day_offset, hours=2)
            c = CallLog(
                company_id=apex.id,
                lead_id=target_lead.id,
                agent_id=apex_agent1.id if day_offset % 2 == 0 else apex_agent2.id,
                direction="OUTBOUND",
                calling_mode="VIRTUAL" if day_offset % 3 != 0 else "SIM",
                phone_e164=target_lead.phone_e164,
                status=st,
                started_at=call_time,
                ended_at=call_time + timedelta(seconds=dur),
                duration_sec=dur,
                disposition_code=disp,
                disposition_note="Seeded call analytics record",
                disposition_submitted_at=call_time + timedelta(seconds=dur + 10),
            )
            db.add(c)
            if day_offset == 0 and dur > 0:
                await db.flush()
                db.add(
                    CallQaAnalysis(
                        company_id=apex.id,
                        call_id=c.id,
                        transcript=[
                            {"speaker": "Agent", "time": "00:02", "text": "Namaste Rohan, this is Rahul from Apex Health Foundation."},
                            {"speaker": "Lead", "time": "00:10", "text": "Hi Rahul, please share the brochure and 80G tax benefit details."},
                            {"speaker": "Agent", "time": "00:18", "text": "Sure! Sending it on WhatsApp right now."},
                        ],
                        sentiment="POSITIVE",
                        overall_score=91,
                        scores_breakdown={"greeting": 95, "pitch": 90, "talk_ratio": 88, "silence_control": 91},
                        keyword_alerts=[
                            {"keyword": "brochure", "severity": "positive"},
                            {"keyword": "80g", "severity": "positive"},
                        ],
                        ai_summary="Polite greeting, clear 80G benefit explanation, and WhatsApp follow-up confirmed.",
                    )
                )

    db.add_all(
        [
            AgentActivityLog(
                company_id=apex.id,
                user_id=apex_agent1.id,
                status="AVAILABLE",
                started_at=now - timedelta(hours=3),
                ended_at=now - timedelta(hours=1),
                duration_sec=7200,
            ),
            AgentActivityLog(
                company_id=apex.id,
                user_id=apex_agent1.id,
                status="ON_BREAK",
                started_at=now - timedelta(hours=1),
                ended_at=now - timedelta(minutes=45),
                duration_sec=900,
            ),
            AgentActivityLog(
                company_id=apex.id,
                user_id=apex_agent1.id,
                status="AVAILABLE",
                started_at=now - timedelta(minutes=45),
            ),
            AgentActivityLog(
                company_id=apex.id,
                user_id=apex_agent2.id,
                status="AVAILABLE",
                started_at=now - timedelta(minutes=30),
            ),
        ]
    )

    dialer_list = AutoDialerList(
        company_id=apex.id,
        name="Priority Follow-up Queue",
        created_by=apex_admin.id,
        total_count=len(apex_leads),
        completed_count=0,
        status="PAUSED",
    )
    db.add(dialer_list)
    await db.flush()
    for pos, al in enumerate(apex_leads, start=1):
        db.add(
            AutoDialerItem(
                company_id=apex.id,
                list_id=dialer_list.id,
                lead_id=al.id,
                assigned_to=al.assigned_to,
                position=pos,
                state="QUEUED",
            )
        )

    await db.commit()
