import asyncio
import csv
import io
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from openpyxl import Workbook, load_workbook
from pydantic import BaseModel
from sqlalchemy import and_, desc, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import add_timeline_event, create_notification, write_audit_log
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.phone_accessor import normalize_phone
from app.core.realtime import realtime_hub
from app.core.storage import storage_service
from app.core.tenant import TenantContext, require_roles, require_tenant_user
from app.models.auth import User
from app.models.crm import ImportBatch, Lead, LeadAssignment, LeadStatus

router = APIRouter(prefix="/imports", tags=["Bulk Imports"])
settings = get_settings()


class PreviewRequest(BaseModel):
    column_mapping: Dict[str, str]  # crm_field -> spreadsheet_column_header


class ExecuteImportRequest(BaseModel):
    column_mapping: Dict[str, str]
    duplicate_policy: str = "SKIP"  # SKIP | UPDATE | IMPORT_ANYWAY
    assignment_mode: str = "UNASSIGNED"  # UNASSIGNED | SINGLE | EQUAL_SPLIT | CUSTOM_COUNT
    agent_ids: List[str] = []
    custom_counts: Dict[str, int] = {}
    default_status_id: Optional[str] = None
    source_tag: Optional[str] = "Excel Import"
    batch_name: Optional[str] = None


def _require_bulk_upload_perm(ctx: TenantContext = Depends(require_tenant_user)) -> TenantContext:
    if not ctx.can_bulk_upload:
        raise HTTPException(
            status_code=403,
            detail="Bulk upload permission is not enabled for your account",
        )
    return ctx


def _parse_spreadsheet_bytes(filename: str, content: bytes) -> tuple[List[str], List[Dict[str, str]]]:
    lower = filename.lower()
    if lower.endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        headers = [h.strip() for h in (reader.fieldnames or []) if h is not None]
        rows = []
        for row in reader:
            cleaned = {
                (k.strip() if k else ""): ("" if v is None else str(v).strip())
                for k, v in row.items()
            }
            if any(cleaned.values()):
                rows.append(cleaned)
        return headers, rows

    if lower.endswith(".xlsx") or lower.endswith(".xlsm"):
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        first = next(it, None)
        if not first:
            return [], []
        headers = [str(c).strip() if c is not None else f"Column_{idx+1}" for idx, c in enumerate(first)]
        rows = []
        for raw_row in it:
            row_dict = {}
            has_val = False
            for idx, h in enumerate(headers):
                val = raw_row[idx] if idx < len(raw_row) else None
                sval = "" if val is None else str(val).strip()
                if sval:
                    has_val = True
                row_dict[h] = sval
            if has_val:
                rows.append(row_dict)
        wb.close()
        return headers, rows

    raise HTTPException(
        status_code=400,
        detail="Unsupported file format. Please upload .xlsx or .csv",
    )


def _auto_detect_mapping(headers: List[str]) -> Dict[str, str]:
    aliases = {
        "name": ["name", "full name", "fullname", "lead name", "donor name", "customer name"],
        "phone": ["phone", "mobile", "phone number", "mobile number", "contact", "whatsapp", "tel"],
        "email": ["email", "email address", "e-mail", "mail"],
        "source": ["source", "lead source", "channel", "campaign"],
        "tags": ["tags", "tag", "labels", "category"],
        "notes": ["notes", "note", "remarks", "comment", "comments"],
        "city": ["city", "location", "town"],
    }
    lower_map = {h.lower(): h for h in headers}
    mapping: Dict[str, str] = {}
    for field, keys in aliases.items():
        for k in keys:
            if k in lower_map:
                mapping[field] = lower_map[k]
                break
        if field not in mapping:
            for h_low, orig in lower_map.items():
                if any(k in h_low for k in keys):
                    mapping[field] = orig
                    break
    return mapping


@router.get("/sample-template")
async def download_sample_template(format: str = "xlsx"):
    headers = ["Name", "Phone", "Email", "Source", "Tags", "City", "Notes"]
    sample_rows = [
        ["Aarav Mehta", "9876501234", "aarav@example.com", "Facebook Ads", "Donor,Warm", "Bengaluru", "Requested brochure"],
        ["Divya Shetty", "+919876501235", "divya@example.com", "Website", "VIP", "Mangalore", "Interested in annual plan"],
    ]
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(headers)
        w.writerows(sample_rows)
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="leads_sample_template.csv"'},
        )

    wb = Workbook()
    ws = wb.active
    ws.title = "Leads Template"
    ws.append(headers)
    for r in sample_rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="leads_sample_template.xlsx"'},
    )


@router.post("/upload")
async def upload_import_file(
    file: UploadFile = File(...),
    ctx: TenantContext = Depends(_require_bulk_upload_perm),
    db: AsyncSession = Depends(get_db),
):
    content = await file.read()
    max_bytes = settings.MAX_IMPORT_FILE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"File exceeds {settings.MAX_IMPORT_FILE_MB} MB limit",
        )
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required")

    headers, rows = _parse_spreadsheet_bytes(file.filename, content)
    if not rows:
        raise HTTPException(status_code=400, detail="Spreadsheet contains no data rows")
    if len(rows) > settings.MAX_IMPORT_ROWS:
        raise HTTPException(
            status_code=400,
            detail=f"Row count {len(rows)} exceeds limit of {settings.MAX_IMPORT_ROWS}",
        )

    batch = ImportBatch(
        company_id=ctx.company_id,
        uploaded_by=ctx.user_id,
        import_type="LEADS",
        batch_name=file.filename.rsplit(".", 1)[0],
        original_filename=file.filename,
        total_rows=len(rows),
        status="PENDING",
    )
    db.add(batch)
    await db.flush()

    rel_path = storage_service.save_bytes(
        f"{ctx.company_id}/imports/{batch.id}_{file.filename}", content
    )
    batch.file_path = rel_path
    await db.commit()

    return {
        "batch_id": batch.id,
        "filename": file.filename,
        "total_rows": len(rows),
        "headers": headers,
        "suggested_mapping": _auto_detect_mapping(headers),
        "sample_rows": rows[:5],
    }


@router.post("/{batch_id}/preview")
async def preview_import_validation(
    batch_id: str,
    body: PreviewRequest,
    ctx: TenantContext = Depends(_require_bulk_upload_perm),
    db: AsyncSession = Depends(get_db),
):
    batch = (
        await db.execute(
            select(ImportBatch).where(
                ImportBatch.id == batch_id, ImportBatch.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not batch or not batch.file_path:
        raise HTTPException(status_code=404, detail="Import batch not found")
    if not body.column_mapping.get("phone"):
        raise HTTPException(status_code=400, detail="Phone column mapping is mandatory")

    content, fname = storage_service.read_bytes(batch.file_path)
    _, rows = _parse_spreadsheet_bytes(fname, content)

    existing_rows = (
        await db.execute(
            select(Lead.phone_e164, Lead.phone_last10).where(
                Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None)
            )
        )
    ).all()
    existing_e164 = {r[0] for r in existing_rows}
    existing_last10 = {r[1] for r in existing_rows}

    seen_in_file: set[str] = set()
    valid_count = 0
    duplicate_count = 0
    invalid_count = 0
    preview_items = []

    phone_col = body.column_mapping["phone"]
    name_col = body.column_mapping.get("name")

    for idx, r in enumerate(rows, start=2):
        raw_phone = r.get(phone_col, "")
        raw_name = r.get(name_col, "") if name_col else ""
        row_state = "VALID"
        reason = None
        norm_phone = None
        try:
            e164, last10 = normalize_phone(raw_phone)
            norm_phone = e164
            if e164 in existing_e164 or last10 in existing_last10 or e164 in seen_in_file:
                row_state = "DUPLICATE"
                reason = "Phone already exists in CRM or file"
                duplicate_count += 1
            else:
                seen_in_file.add(e164)
                valid_count += 1
        except ValueError as exc:
            row_state = "INVALID"
            reason = str(exc)
            invalid_count += 1

        if len(preview_items) < 25:
            preview_items.append(
                {
                    "row_num": idx,
                    "name": raw_name or f"Lead {norm_phone or idx}",
                    "raw_phone": raw_phone,
                    "normalized_phone": norm_phone,
                    "state": row_state,
                    "reason": reason,
                }
            )

    batch.column_mapping = body.column_mapping
    batch.valid_rows = valid_count
    batch.duplicate_rows = duplicate_count
    batch.invalid_rows = invalid_count
    await db.commit()

    return {
        "batch_id": batch.id,
        "total_rows": len(rows),
        "valid_rows": valid_count,
        "duplicate_rows": duplicate_count,
        "invalid_rows": invalid_count,
        "preview": preview_items,
    }


async def _run_import_job(
    batch_id: str,
    company_id: str,
    actor_user_id: str,
    req_data: Dict[str, Any],
) -> None:
    async with AsyncSessionLocal() as db:
        batch = (
            await db.execute(
                select(ImportBatch).where(
                    ImportBatch.id == batch_id, ImportBatch.company_id == company_id
                )
            )
        ).scalar_one_or_none()
        if not batch or not batch.file_path:
            return

        try:
            content, fname = storage_service.read_bytes(batch.file_path)
            _, rows = _parse_spreadsheet_bytes(fname, content)

            mapping: Dict[str, str] = req_data["column_mapping"]
            duplicate_policy: str = req_data["duplicate_policy"]
            assignment_mode: str = req_data["assignment_mode"]
            agent_ids: List[str] = req_data.get("agent_ids") or []
            custom_counts: Dict[str, int] = req_data.get("custom_counts") or {}
            default_status_id: Optional[str] = req_data.get("default_status_id")
            source_tag: Optional[str] = req_data.get("source_tag")

            if not default_status_id:
                st = (
                    await db.execute(
                        select(LeadStatus).where(
                            LeadStatus.company_id == company_id,
                            LeadStatus.is_default.is_(True),
                        )
                    )
                ).scalar_one_or_none()
                default_status_id = st.id if st else None

            existing_leads = (
                await db.execute(
                    select(Lead).where(
                        Lead.company_id == company_id, Lead.deleted_at.is_(None)
                    )
                )
            ).scalars().all()
            existing_by_last10: Dict[str, Lead] = {l.phone_last10: l for l in existing_leads}

            # Prepare assignment iterator
            def next_assignee(index: int) -> Optional[str]:
                if assignment_mode == "SINGLE" and agent_ids:
                    return agent_ids[0]
                if assignment_mode == "EQUAL_SPLIT" and agent_ids:
                    return agent_ids[index % len(agent_ids)]
                if assignment_mode == "CUSTOM_COUNT" and custom_counts:
                    running = 0
                    for uid, cnt in custom_counts.items():
                        running += max(0, cnt)
                        if index < running:
                            return uid
                    return None
                return None

            error_rows: List[List[str]] = [["Row", "Phone", "Name", "Reason"]]
            imported_count = 0
            dup_count = 0
            invalid_count = 0
            assigned_counts: Dict[str, int] = {}

            phone_col = mapping["phone"]
            name_col = mapping.get("name")
            email_col = mapping.get("email")
            source_col = mapping.get("source")
            tags_col = mapping.get("tags")
            notes_col = mapping.get("notes")
            city_col = mapping.get("city")

            for idx, r in enumerate(rows):
                raw_phone = r.get(phone_col, "")
                raw_name = (r.get(name_col, "") if name_col else "").strip()
                try:
                    e164, last10 = normalize_phone(raw_phone)
                except ValueError as exc:
                    invalid_count += 1
                    error_rows.append([str(idx + 2), raw_phone, raw_name, str(exc)])
                    continue

                existing = existing_by_last10.get(last10)
                if existing:
                    dup_count += 1
                    if duplicate_policy == "SKIP":
                        error_rows.append([str(idx + 2), raw_phone, raw_name, "Duplicate skipped"])
                        continue
                    if duplicate_policy == "UPDATE":
                        if raw_name:
                            existing.name = raw_name
                        if email_col and r.get(email_col):
                            existing.email = r[email_col]
                        if city_col and r.get(city_col):
                            cf = dict(existing.custom_fields or {})
                            cf["city"] = r[city_col]
                            existing.custom_fields = cf
                        imported_count += 1
                        continue
                    # IMPORT_ANYWAY falls through to insert

                assignee = next_assignee(imported_count)
                tags = (
                    [t.strip() for t in r.get(tags_col, "").split(",") if t.strip()]
                    if tags_col and r.get(tags_col)
                    else []
                )
                custom_fields = {}
                if city_col and r.get(city_col):
                    custom_fields["city"] = r[city_col]

                lead = Lead(
                    company_id=company_id,
                    name=raw_name or f"Lead {last10}",
                    phone_e164=e164,
                    phone_last10=last10,
                    email=r.get(email_col) if email_col else None,
                    source=(r.get(source_col) if source_col and r.get(source_col) else source_tag),
                    status_id=default_status_id,
                    tags=tags,
                    custom_fields=custom_fields,
                    assigned_to=assignee,
                    import_batch_id=batch.id,
                    dpdp_consent_at=datetime.now(timezone.utc),
                    dpdp_consent_source=f"Bulk Import: {batch.batch_name}",
                )
                db.add(lead)
                await db.flush()
                existing_by_last10[last10] = lead

                if assignee:
                    assigned_counts[assignee] = assigned_counts.get(assignee, 0) + 1
                    db.add(
                        LeadAssignment(
                            company_id=company_id,
                            lead_id=lead.id,
                            from_user_id=None,
                            to_user_id=assignee,
                            assigned_by_user_id=actor_user_id,
                            reason=f"Bulk import ({batch.batch_name})",
                            transfer_type="IMPORT",
                        )
                    )

                note_txt = r.get(notes_col, "") if notes_col else ""
                await add_timeline_event(
                    db,
                    company_id=company_id,
                    lead_id=lead.id,
                    actor_user_id=actor_user_id,
                    event_type="NOTE",
                    summary=note_txt or f"Imported from {batch.original_filename}",
                )
                imported_count += 1

                if (idx + 1) % 250 == 0:
                    batch.processed_rows = idx + 1
                    batch.imported_rows = imported_count
                    await db.commit()
                    await realtime_hub.send_to_user(
                        company_id,
                        actor_user_id,
                        {
                            "type": "IMPORT_PROGRESS",
                            "batch_id": batch.id,
                            "processed": idx + 1,
                            "total": len(rows),
                        },
                    )
                    await asyncio.sleep(0)

            if len(error_rows) > 1:
                err_buf = io.StringIO()
                csv.writer(err_buf).writerows(error_rows)
                err_rel = storage_service.save_bytes(
                    f"{company_id}/imports/{batch.id}_errors.csv",
                    err_buf.getvalue().encode("utf-8"),
                )
                batch.error_report_path = err_rel

            batch.processed_rows = len(rows)
            batch.imported_rows = imported_count
            batch.duplicate_rows = dup_count
            batch.invalid_rows = invalid_count
            batch.status = "COMPLETED"

            await create_notification(
                db,
                company_id=company_id,
                user_id=actor_user_id,
                notif_type="IMPORT_COMPLETED",
                title=f"Import '{batch.batch_name}' finished",
                body=f"Imported {imported_count} leads ({dup_count} duplicates, {invalid_count} invalid).",
                entity_type="import",
                entity_id=batch.id,
            )
            for uid, cnt in assigned_counts.items():
                if uid != actor_user_id:
                    await create_notification(
                        db,
                        company_id=company_id,
                        user_id=uid,
                        notif_type="LEAD_ASSIGNED",
                        title=f"{cnt} imported leads assigned to you",
                        body=f"Batch: {batch.batch_name}",
                        entity_type="leads",
                    )

            await write_audit_log(
                db,
                company_id=company_id,
                actor_user_id=actor_user_id,
                action="BULK_IMPORT_COMPLETED",
                entity_type="import_batch",
                entity_id=batch.id,
                metadata={"imported": imported_count, "duplicates": dup_count, "invalid": invalid_count},
            )
            await db.commit()
            await realtime_hub.send_to_user(
                company_id,
                actor_user_id,
                {
                    "type": "IMPORT_COMPLETED",
                    "batch_id": batch.id,
                    "imported": imported_count,
                    "total": len(rows),
                },
            )
        except Exception as exc:
            batch.status = "FAILED"
            batch.error_summary = str(exc)
            await db.commit()


@router.post("/{batch_id}/execute")
async def execute_import(
    batch_id: str,
    body: ExecuteImportRequest,
    background_tasks: BackgroundTasks,
    ctx: TenantContext = Depends(_require_bulk_upload_perm),
    db: AsyncSession = Depends(get_db),
):
    batch = (
        await db.execute(
            select(ImportBatch).where(
                ImportBatch.id == batch_id, ImportBatch.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not batch:
        raise HTTPException(status_code=404, detail="Import batch not found")
    if not body.column_mapping.get("phone"):
        raise HTTPException(status_code=400, detail="Phone mapping is required")

    if body.batch_name:
        batch.batch_name = body.batch_name.strip()
    batch.duplicate_policy = body.duplicate_policy
    batch.column_mapping = body.column_mapping
    batch.assignment_config = {
        "mode": body.assignment_mode,
        "agent_ids": body.agent_ids,
        "custom_counts": body.custom_counts,
    }
    batch.status = "PROCESSING"
    await db.commit()

    background_tasks.add_task(
        _run_import_job, batch.id, ctx.company_id, ctx.user_id, body.model_dump()
    )
    return {"batch_id": batch.id, "status": "PROCESSING"}


@router.get("")
async def list_import_history(
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(ImportBatch).where(ImportBatch.company_id == ctx.company_id)
    if not ctx.is_admin_or_manager:
        q = q.where(ImportBatch.uploaded_by == ctx.user_id)
    batches = (await db.execute(q.order_by(desc(ImportBatch.created_at)).limit(100))).scalars().all()
    users = (await db.execute(select(User).where(User.company_id == ctx.company_id))).scalars().all()
    umap = {u.id: u.full_name for u in users}

    return [
        {
            "id": b.id,
            "batch_name": b.batch_name,
            "original_filename": b.original_filename,
            "import_type": b.import_type,
            "uploaded_by_name": umap.get(b.uploaded_by, "Unknown"),
            "duplicate_policy": b.duplicate_policy,
            "total_rows": b.total_rows,
            "valid_rows": b.valid_rows,
            "duplicate_rows": b.duplicate_rows,
            "invalid_rows": b.invalid_rows,
            "imported_rows": b.imported_rows,
            "processed_rows": b.processed_rows,
            "status": b.status,
            "has_error_report": bool(b.error_report_path),
            "created_at": b.created_at,
        }
        for b in batches
    ]


@router.get("/{batch_id}/status")
async def get_import_status(
    batch_id: str,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    b = (
        await db.execute(
            select(ImportBatch).where(
                ImportBatch.id == batch_id, ImportBatch.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not b:
        raise HTTPException(status_code=404, detail="Import batch not found")
    return {
        "id": b.id,
        "status": b.status,
        "total_rows": b.total_rows,
        "processed_rows": b.processed_rows,
        "imported_rows": b.imported_rows,
        "duplicate_rows": b.duplicate_rows,
        "invalid_rows": b.invalid_rows,
        "has_error_report": bool(b.error_report_path),
        "error_summary": b.error_summary,
    }


@router.get("/{batch_id}/download-original")
async def download_original_import(
    batch_id: str,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    b = (
        await db.execute(
            select(ImportBatch).where(
                ImportBatch.id == batch_id, ImportBatch.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not b or not b.file_path:
        raise HTTPException(status_code=404, detail="File not found")
    content, _ = storage_service.read_bytes(b.file_path)
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{b.original_filename}"'},
    )


@router.get("/{batch_id}/download-errors")
async def download_error_report(
    batch_id: str,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    b = (
        await db.execute(
            select(ImportBatch).where(
                ImportBatch.id == batch_id, ImportBatch.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not b or not b.error_report_path:
        raise HTTPException(status_code=404, detail="Error report not available")
    content, _ = storage_service.read_bytes(b.error_report_path)
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{b.batch_name}_errors.csv"'},
    )


@router.post("/{batch_id}/undo")
async def undo_import_batch(
    batch_id: str,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    b = (
        await db.execute(
            select(ImportBatch).where(
                ImportBatch.id == batch_id, ImportBatch.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not b:
        raise HTTPException(status_code=404, detail="Import batch not found")
    if b.status == "UNDONE":
        raise HTTPException(status_code=400, detail="Import batch already undone")

    now = datetime.now(timezone.utc)
    res = await db.execute(
        update(Lead)
        .where(
            and_(
                Lead.company_id == ctx.company_id,
                Lead.import_batch_id == b.id,
                Lead.deleted_at.is_(None),
            )
        )
        .values(deleted_at=now)
    )
    b.status = "UNDONE"
    b.undone_at = now
    b.undone_by = ctx.user_id
    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action="IMPORT_UNDONE",
        entity_type="import_batch",
        entity_id=b.id,
        metadata={"removed_leads": res.rowcount},
    )
    await db.commit()
    return {"ok": True, "removed_leads": res.rowcount}
