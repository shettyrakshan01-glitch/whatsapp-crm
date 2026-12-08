import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Response
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from sqlalchemy import and_, asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.phone_accessor import get_phone_for_actor
from app.core.tenant import TenantContext, require_roles, require_tenant_user
from app.models.auth import AgentActivityLog, Company, User
from app.models.crm import CallLog, Followup, Lead, LeadStatus
from app.models.whatsapp import WhatsAppMessage, WhatsAppTemplate

router = APIRouter(prefix="/analytics", tags=["Analytics & Reports"])


def _parse_range_days(range_str: str) -> int:
    if range_str == "14d":
        return 14
    if range_str == "30d":
        return 30
    return 7


def _to_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _daily_series(
    calls: List[CallLog], days: int, now: datetime
) -> List[Dict[str, Any]]:
    buckets: Dict[str, Dict[str, Any]] = {}
    for offset in range(days - 1, -1, -1):
        d = (now - timedelta(days=offset)).date()
        key = d.isoformat()
        buckets[key] = {
            "date": d.strftime("%d %b"),
            "iso": key,
            "total": 0,
            "connected": 0,
            "missed": 0,
        }
    for c in calls:
        key = _to_utc(c.started_at).date().isoformat()
        if key in buckets:
            buckets[key]["total"] += 1
            if c.status == "COMPLETED" and c.duration_sec > 0:
                buckets[key]["connected"] += 1
            elif c.status in ("MISSED", "NO_ANSWER", "BUSY"):
                buckets[key]["missed"] += 1
    return list(buckets.values())


@router.get("/agent-dashboard")
async def get_agent_dashboard(
    range_str: str = Query("7d", alias="range", pattern="^(7d|14d|30d)$"),
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    days = _parse_range_days(range_str)
    since = now - timedelta(days=days)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow_start = today_start + timedelta(days=1)

    me = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one()
    calls_range = (
        await db.execute(
            select(CallLog)
            .where(
                CallLog.company_id == ctx.company_id,
                CallLog.agent_id == ctx.user_id,
                CallLog.started_at >= since,
            )
            .order_by(desc(CallLog.started_at))
        )
    ).scalars().all()

    calls_today = [c for c in calls_range if _to_utc(c.started_at) >= today_start]
    connected_today = sum(
        1 for c in calls_today if c.status == "COMPLETED" and c.duration_sec > 0
    )
    missed_today = sum(
        1 for c in calls_today if c.status in ("MISSED", "NO_ANSWER", "BUSY")
    )
    talk_sec_today = sum(c.duration_sec for c in calls_today)

    converted_stage_ids = (
        await db.execute(
            select(LeadStatus.id).where(
                LeadStatus.company_id == ctx.company_id,
                LeadStatus.is_converted_stage.is_(True),
            )
        )
    ).scalars().all()
    conversions_today = 0
    if converted_stage_ids:
        conversions_today = (
            await db.execute(
                select(func.count(Lead.id)).where(
                    Lead.company_id == ctx.company_id,
                    Lead.assigned_to == ctx.user_id,
                    Lead.status_id.in_(converted_stage_ids),
                    Lead.updated_at >= today_start,
                )
            )
        ).scalar_one()

    # Follow-ups due today & overdue
    fu_rows = (
        await db.execute(
            select(Followup, Lead)
            .join(Lead, Followup.lead_id == Lead.id)
            .where(
                Followup.company_id == ctx.company_id,
                Followup.assigned_to == ctx.user_id,
                Followup.status == "PENDING",
                Followup.scheduled_at < tomorrow_start,
            )
            .order_by(asc(Followup.scheduled_at))
            .limit(15)
        )
    ).all()

    wa_sent_today = (
        await db.execute(
            select(func.count(WhatsAppMessage.id)).where(
                WhatsAppMessage.company_id == ctx.company_id,
                WhatsAppMessage.sender_user_id == ctx.user_id,
                WhatsAppMessage.direction == "OUTBOUND",
                WhatsAppMessage.created_at >= today_start,
            )
        )
    ).scalar_one()

    wa_replies_today = (
        await db.execute(
            select(func.count(WhatsAppMessage.id))
            .join(Lead, WhatsAppMessage.lead_id == Lead.id)
            .where(
                WhatsAppMessage.company_id == ctx.company_id,
                Lead.assigned_to == ctx.user_id,
                WhatsAppMessage.direction == "INBOUND",
                WhatsAppMessage.created_at >= today_start,
            )
        )
    ).scalar_one()

    recent_leads_map: Dict[str, str] = {}
    if calls_range[:8]:
        lids = [c.lead_id for c in calls_range[:8] if c.lead_id]
        if lids:
            lrows = (
                await db.execute(select(Lead).where(Lead.id.in_(lids)))
            ).scalars().all()
            recent_leads_map = {l.id: l.name for l in lrows}

    return {
        "presence": me.agent_presence,
        "cards": {
            "total_calls_today": len(calls_today),
            "connected_today": connected_today,
            "missed_today": missed_today,
            "talk_time_sec_today": talk_sec_today,
            "followups_due_today": len(fu_rows),
            "conversions_today": conversions_today,
            "wa_sent_today": wa_sent_today,
            "wa_replies_today": wa_replies_today,
        },
        "target": {
            "daily_target": me.daily_call_target,
            "achieved": len(calls_today),
            "percentage": min(
                100, round((len(calls_today) / max(1, me.daily_call_target)) * 100)
            ),
        },
        "weekly_chart": _daily_series(calls_range, days, now),
        "todays_followups": [
            {
                "id": f.id,
                "lead_id": l.id,
                "lead_name": l.name,
                "phone": get_phone_for_actor(
                    l.phone_e164, actor_role=ctx.role, purpose="DISPLAY"
                ),
                "scheduled_at": f.scheduled_at,
                "is_overdue": _to_utc(f.scheduled_at) < now,
                "note": f.note,
            }
            for f, l in fu_rows
        ],
        "recent_calls": [
            {
                "id": c.id,
                "lead_name": recent_leads_map.get(c.lead_id or "", "Manual Number"),
                "phone": get_phone_for_actor(
                    c.phone_e164, actor_role=ctx.role, purpose="DISPLAY"
                ),
                "calling_mode": c.calling_mode,
                "status": c.status,
                "duration_sec": c.duration_sec,
                "has_recording": c.recording_status == "AVAILABLE",
                "started_at": c.started_at,
            }
            for c in calls_range[:8]
        ],
    }


@router.get("/admin-dashboard")
async def get_admin_dashboard(
    range_str: str = Query("7d", alias="range", pattern="^(7d|14d|30d)$"),
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    days = _parse_range_days(range_str)
    since = now - timedelta(days=days)

    comp = (
        await db.execute(select(Company).where(Company.id == ctx.company_id))
    ).scalar_one()
    users = (
        await db.execute(
            select(User)
            .where(User.company_id == ctx.company_id, User.is_active.is_(True))
            .order_by(asc(User.full_name))
        )
    ).scalars().all()

    calls = (
        await db.execute(
            select(CallLog)
            .where(CallLog.company_id == ctx.company_id, CallLog.started_at >= since)
            .order_by(desc(CallLog.started_at))
        )
    ).scalars().all()

    connected_calls = sum(
        1 for c in calls if c.status == "COMPLETED" and c.duration_sec > 0
    )
    connected_rate = round((connected_calls / len(calls)) * 100, 1) if calls else 0.0

    total_leads = (
        await db.execute(
            select(func.count(Lead.id)).where(
                Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None)
            )
        )
    ).scalar_one()

    statuses = (
        await db.execute(
            select(LeadStatus)
            .where(LeadStatus.company_id == ctx.company_id)
            .order_by(asc(LeadStatus.sort_order))
        )
    ).scalars().all()
    conv_ids = [s.id for s in statuses if s.is_converted_stage]
    converted_leads = 0
    if conv_ids:
        converted_leads = (
            await db.execute(
                select(func.count(Lead.id)).where(
                    Lead.company_id == ctx.company_id,
                    Lead.deleted_at.is_(None),
                    Lead.status_id.in_(conv_ids),
                )
            )
        ).scalar_one()

    dist_rows = (
        await db.execute(
            select(Lead.status_id, func.count(Lead.id))
            .where(Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None))
            .group_by(Lead.status_id)
        )
    ).all()
    dist_map = {sid: cnt for sid, cnt in dist_rows}

    # Leaderboard + Live Agents
    calls_by_agent: Dict[str, List[CallLog]] = defaultdict(list)
    for c in calls:
        if c.agent_id:
            calls_by_agent[c.agent_id].append(c)

    conv_by_agent_rows = []
    if conv_ids:
        conv_by_agent_rows = (
            await db.execute(
                select(Lead.assigned_to, func.count(Lead.id))
                .where(
                    Lead.company_id == ctx.company_id,
                    Lead.deleted_at.is_(None),
                    Lead.status_id.in_(conv_ids),
                )
                .group_by(Lead.assigned_to)
            )
        ).all()
    conv_by_agent = {uid: cnt for uid, cnt in conv_by_agent_rows if uid}

    assigned_rows = (
        await db.execute(
            select(Lead.assigned_to, func.count(Lead.id))
            .where(Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None))
            .group_by(Lead.assigned_to)
        )
    ).all()
    assigned_by_agent = {uid: cnt for uid, cnt in assigned_rows if uid}
    unassigned_leads = sum(cnt for uid, cnt in assigned_rows if uid is None)

    contacted_rows = (
        await db.execute(
            select(Lead.assigned_to, func.count(Lead.id))
            .where(
                Lead.company_id == ctx.company_id,
                Lead.deleted_at.is_(None),
                Lead.assigned_to.is_not(None),
                Lead.last_contacted_at.is_not(None),
            )
            .group_by(Lead.assigned_to)
        )
    ).all()
    contacted_by_agent = {uid: cnt for uid, cnt in contacted_rows if uid}

    live_agents = []
    leaderboard = []
    agent_lead_allocation = []
    for u in users:
        ag_calls = calls_by_agent.get(u.id, [])
        ag_conn = sum(
            1 for c in ag_calls if c.status == "COMPLETED" and c.duration_sec > 0
        )
        ag_talk = sum(c.duration_sec for c in ag_calls)
        ag_conv = conv_by_agent.get(u.id, 0)
        ag_assigned = assigned_by_agent.get(u.id, 0)
        ag_contacted = contacted_by_agent.get(u.id, 0)

        agent_lead_allocation.append(
            {
                "id": u.id,
                "full_name": u.full_name,
                "role": u.role,
                "assigned_leads": ag_assigned,
                "contacted_leads": ag_contacted,
                "pending_leads": max(0, ag_assigned - ag_contacted),
                "converted_leads": ag_conv,
            }
        )

        live_agents.append(
            {
                "id": u.id,
                "full_name": u.full_name,
                "role": u.role,
                "presence": u.agent_presence,
                "calling_mode": comp.calling_mode,
                "presence_updated_at": u.presence_updated_at,
                "calls_in_range": len(ag_calls),
                "assigned_leads": ag_assigned,
            }
        )
        if u.role in ("AGENT", "MANAGER"):
            leaderboard.append(
                {
                    "id": u.id,
                    "full_name": u.full_name,
                    "total_calls": len(ag_calls),
                    "connected_calls": ag_conn,
                    "talk_time_sec": ag_talk,
                    "conversions": ag_conv,
                    "assigned_leads": ag_assigned,
                    "conversion_rate": round(
                        (ag_conv / max(1, len(ag_calls))) * 100, 1
                    ),
                }
            )

    leaderboard.sort(key=lambda x: (x["conversions"], x["connected_calls"], x["total_calls"]), reverse=True)
    agent_lead_allocation.sort(key=lambda x: (-x["assigned_leads"], x["full_name"]))

    return {
        "cards": {
            "total_calls": len(calls),
            "connected_rate": connected_rate,
            "total_leads": total_leads,
            "converted_leads": converted_leads,
            "unassigned_leads": unassigned_leads,
        },
        "weekly_chart": _daily_series(calls, days, now),
        "status_distribution": [
            {
                "id": s.id,
                "name": s.name,
                "count": dist_map.get(s.id, 0),
                "percentage": round((dist_map.get(s.id, 0) / total_leads) * 100, 1)
                if total_leads
                else 0,
            }
            for s in statuses
        ],
        "live_agents": live_agents,
        "leaderboard": leaderboard,
        "agent_lead_allocation": agent_lead_allocation,
    }


@router.get("/whatsapp")
async def get_whatsapp_analytics(
    range_str: str = Query("7d", alias="range", pattern="^(7d|14d|30d)$"),
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    days = _parse_range_days(range_str)
    since = now - timedelta(days=days)

    msgs = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.company_id == ctx.company_id,
                WhatsAppMessage.created_at >= since,
            )
        )
    ).scalars().all()
    tpls = (
        await db.execute(
            select(WhatsAppTemplate).where(WhatsAppTemplate.company_id == ctx.company_id)
        )
    ).scalars().all()
    tpl_cat = {t.id: t.category for t in tpls}

    outbound = [m for m in msgs if m.direction == "OUTBOUND"]
    inbound = [m for m in msgs if m.direction == "INBOUND"]
    sent_total = len(outbound)
    delivered = sum(1 for m in outbound if m.status in ("DELIVERED", "READ"))
    read_cnt = sum(1 for m in outbound if m.status == "READ")
    failed = sum(1 for m in outbound if m.status == "FAILED")

    daily: Dict[str, Dict[str, Any]] = {}
    for offset in range(days - 1, -1, -1):
        d = (now - timedelta(days=offset)).date()
        daily[d.isoformat()] = {"date": d.strftime("%d %b"), "sent": 0, "replies": 0}
    for m in outbound:
        k = _to_utc(m.created_at).date().isoformat()
        if k in daily:
            daily[k]["sent"] += 1
    for m in inbound:
        k = _to_utc(m.created_at).date().isoformat()
        if k in daily:
            daily[k]["replies"] += 1

    cat_counts: Dict[str, int] = {"UTILITY": 0, "MARKETING": 0, "AUTHENTICATION": 0}
    for m in outbound:
        if m.template_id and m.template_id in tpl_cat:
            cat = tpl_cat[m.template_id]
            cat_counts[cat] = cat_counts.get(cat, 0) + 1

    btn_counts: Dict[str, int] = defaultdict(int)
    for m in inbound:
        if m.button_payload:
            btn_counts[m.button_payload] += 1

    return {
        "summary": {
            "sent": sent_total,
            "delivered": delivered,
            "delivery_rate": round((delivered / sent_total) * 100, 1) if sent_total else 0.0,
            "read": read_cnt,
            "read_rate": round((read_cnt / sent_total) * 100, 1) if sent_total else 0.0,
            "failed": failed,
            "replies": len(inbound),
        },
        "weekly_chart": list(daily.values()),
        "template_category_distribution": [
            {"category": k, "count": v} for k, v in cat_counts.items()
        ],
        "button_clicks": [{"button": k, "clicks": v} for k, v in btn_counts.items()],
    }


async def _compute_agent_report_rows(
    db: AsyncSession,
    *,
    company_id: str,
    date_from: Optional[datetime],
    date_to: Optional[datetime],
    agent_id: Optional[str],
) -> List[Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    start = date_from or (now - timedelta(days=30))
    end = date_to or now

    user_q = select(User).where(User.company_id == company_id)
    if agent_id:
        user_q = user_q.where(User.id == agent_id)
    users = (await db.execute(user_q.order_by(asc(User.full_name)))).scalars().all()

    calls = (
        await db.execute(
            select(CallLog).where(
                CallLog.company_id == company_id,
                CallLog.started_at >= start,
                CallLog.started_at <= end,
            )
        )
    ).scalars().all()
    leads = (
        await db.execute(
            select(Lead).where(Lead.company_id == company_id, Lead.deleted_at.is_(None))
        )
    ).scalars().all()
    conv_ids = set(
        (
            await db.execute(
                select(LeadStatus.id).where(
                    LeadStatus.company_id == company_id,
                    LeadStatus.is_converted_stage.is_(True),
                )
            )
        ).scalars().all()
    )
    fus = (
        await db.execute(select(Followup).where(Followup.company_id == company_id))
    ).scalars().all()
    wa_msgs = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.company_id == company_id,
                WhatsAppMessage.created_at >= start,
                WhatsAppMessage.created_at <= end,
            )
        )
    ).scalars().all()
    act_logs = (
        await db.execute(
            select(AgentActivityLog).where(
                AgentActivityLog.company_id == company_id,
                AgentActivityLog.started_at >= start,
            )
        )
    ).scalars().all()

    rows = []
    for u in users:
        u_calls = sorted(
            [c for c in calls if c.agent_id == u.id],
            key=lambda x: _to_utc(x.started_at),
        )
        conn = sum(1 for c in u_calls if c.status == "COMPLETED" and c.duration_sec > 0)
        talk_sec = sum(c.duration_sec for c in u_calls)

        gaps = []
        for i in range(1, len(u_calls)):
            prev_end = u_calls[i - 1].ended_at or u_calls[i - 1].started_at
            gap = (_to_utc(u_calls[i].started_at) - _to_utc(prev_end)).total_seconds()
            if 0 <= gap <= 7200:
                gaps.append(gap)
        avg_gap_sec = round(sum(gaps) / len(gaps)) if gaps else 0

        u_leads = [l for l in leads if l.assigned_to == u.id]
        u_conv = sum(1 for l in u_leads if l.status_id in conv_ids)
        u_fus = [f for f in fus if f.assigned_to == u.id]
        u_fu_done = sum(1 for f in u_fus if f.status == "COMPLETED")

        u_wa_sent = [m for m in wa_msgs if m.sender_user_id == u.id and m.direction == "OUTBOUND"]
        u_wa_read = sum(1 for m in u_wa_sent if m.status == "READ")

        u_acts = [a for a in act_logs if a.user_id == u.id]
        break_sec = sum(a.duration_sec for a in u_acts if a.status == "ON_BREAK")
        idle_sec = sum(a.duration_sec for a in u_acts if a.status == "AVAILABLE")

        rows.append(
            {
                "agent_id": u.id,
                "agent_name": u.full_name,
                "role": u.role,
                "leads_handled": len(u_leads),
                "total_calls": len(u_calls),
                "connected_calls": conn,
                "talk_time_sec": talk_sec,
                "conversions": u_conv,
                "conversion_rate": round((u_conv / len(u_leads)) * 100, 1) if u_leads else 0.0,
                "followup_completion_rate": round((u_fu_done / len(u_fus)) * 100, 1)
                if u_fus
                else 0.0,
                "wa_sent": len(u_wa_sent),
                "wa_read": u_wa_read,
                "break_time_sec": break_sec,
                "available_time_sec": idle_sec,
                "avg_gap_between_calls_sec": avg_gap_sec,
            }
        )
    return rows


@router.get("/reports")
async def get_performance_reports(
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    agent_id: Optional[str] = None,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    rows = await _compute_agent_report_rows(
        db,
        company_id=ctx.company_id,
        date_from=date_from,
        date_to=date_to,
        agent_id=agent_id,
    )
    return {"items": rows}


@router.get("/reports/export")
async def export_performance_reports(
    format: str = Query("csv", pattern="^(csv|xlsx|pdf)$"),
    agent_id: Optional[str] = None,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    rows = await _compute_agent_report_rows(
        db, company_id=ctx.company_id, date_from=None, date_to=None, agent_id=agent_id
    )
    headers = [
        "Agent",
        "Role",
        "Leads",
        "Calls",
        "Connected",
        "Talk Sec",
        "Conversions",
        "Conv %",
        "Followup %",
        "WA Sent",
        "WA Read",
        "Break Sec",
        "Avg Gap Sec",
    ]
    data_rows = [
        [
            r["agent_name"],
            r["role"],
            r["leads_handled"],
            r["total_calls"],
            r["connected_calls"],
            r["talk_time_sec"],
            r["conversions"],
            r["conversion_rate"],
            r["followup_completion_rate"],
            r["wa_sent"],
            r["wa_read"],
            r["break_time_sec"],
            r["avg_gap_between_calls_sec"],
        ]
        for r in rows
    ]

    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(headers)
        w.writerows(data_rows)
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="performance_report.csv"'},
        )

    if format == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "Agent Performance"
        ws.append(headers)
        for dr in data_rows:
            ws.append(dr)
        out = io.BytesIO()
        wb.save(out)
        return Response(
            content=out.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="performance_report.xlsx"'},
        )

    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=landscape(A4))
    y = 550
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, "PulseDesk CRM - Performance & Productivity Report")
    y -= 28
    c.setFont("Helvetica-Bold", 9)
    c.drawString(40, y, " | ".join(headers[:8]))
    y -= 16
    c.setFont("Helvetica", 9)
    for dr in data_rows:
        c.drawString(40, y, " | ".join(str(v) for v in dr[:8]))
        y -= 14
    c.save()
    return Response(
        content=pdf_buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="performance_report.pdf"'},
    )
