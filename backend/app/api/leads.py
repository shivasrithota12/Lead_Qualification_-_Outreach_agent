"""
Lead Management API
-------------------
Endpoints:
  POST   /api/leads                – Create a lead
  GET    /api/leads                – List leads (paginated, filterable)
  GET    /api/leads/{lead_id}      – Get a single lead with drafts + audit log
  PUT    /api/leads/{lead_id}      – Update a lead
  DELETE /api/leads/{lead_id}      – Soft-delete (status → "archived")
"""
import csv
import io
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session, selectinload

from app.core.deps import get_current_user, get_db
from app.models.lead import Lead
from app.models.user import User
from app.schemas.lead import (
    LeadCreate,
    LeadDetailResponse,
    LeadListResponse,
    LeadResponse,
    LeadUpdate,
)
from app.services.audit_service import AuditService

router = APIRouter(prefix="/api/leads", tags=["leads"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_lead_or_404(lead_id: uuid.UUID, owner_id: uuid.UUID, db: Session) -> Lead:
    """Return the lead if it belongs to the current user, else raise 404."""
    lead = (
        db.query(Lead)
        .filter(Lead.id == lead_id, Lead.owner_id == owner_id)
        .first()
    )
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead {lead_id} not found.",
        )
    return lead


# ═══════════════════════════════════════════════════════════════════════════════
# POST /api/leads/import  (must appear before /{lead_id} routes)
# ═══════════════════════════════════════════════════════════════════════════════

_CSV_COLUMNS = {"name", "email", "phone", "company", "job_title", "industry", "company_size"}
_MAX_ROWS = 1000


@router.post(
    "/import",
    status_code=status.HTTP_200_OK,
    summary="Bulk-import leads from a CSV file",
    response_description="Count of imported leads and a list of row-level error messages",
)
def import_leads_csv(
    file: UploadFile = File(..., description="CSV file with lead data"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """
    Upload a CSV file to bulk-create leads.

    **Expected columns** (all optional except `name`):
    `name`, `email`, `phone`, `company`, `job_title`, `industry`, `company_size`

    Rules:
    - File must have a `.csv` extension.
    - Maximum **1 000 data rows** per upload.
    - Rows missing a `name` value are skipped and reported in `errors`.
    - Returns `{"imported": <n>, "errors": [...]}`.
    """
    # ── 1. Validate file extension ─────────────────────────────────────────────
    filename = file.filename or ""
    if not filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only .csv files are accepted.",
        )

    # ── 2. Read raw bytes ──────────────────────────────────────────────────────
    raw_bytes: bytes = file.file.read()
    try:
        content = raw_bytes.decode("utf-8-sig")  # strip BOM if present
    except UnicodeDecodeError:
        try:
            content = raw_bytes.decode("latin-1")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Could not decode the CSV file. Please upload a UTF-8 encoded file.",
            )

    # ── 3. Parse CSV ───────────────────────────────────────────────────────────
    try:
        reader = csv.DictReader(io.StringIO(content))
        # DictReader raises no exception on empty files; we handle below
        rows = list(reader)
    except csv.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Failed to parse CSV: {exc}",
        )

    if not rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The CSV file is empty or has no data rows.",
        )

    # ── 4. Enforce row limit ───────────────────────────────────────────────────
    if len(rows) > _MAX_ROWS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"CSV exceeds the maximum of {_MAX_ROWS} rows (got {len(rows)}).",
        )

    # ── 5. Process rows ────────────────────────────────────────────────────────
    # Normalise header names to lowercase and strip whitespace
    imported = 0
    errors: list[str] = []

    for row_num, raw_row in enumerate(rows, start=2):  # row 1 = header
        # Normalise keys
        row = {k.strip().lower(): (v.strip() if v else "") for k, v in raw_row.items()}

        # Validate required field
        name = row.get("name", "")
        if not name:
            errors.append(f"row {row_num}: name is required")
            continue

        # Build Lead — only consume known columns, ignore extras
        lead = Lead(
            owner_id=current_user.id,
            name=name,
            email=row.get("email") or None,
            phone=row.get("phone") or None,
            company=row.get("company") or None,
            job_title=row.get("job_title") or None,
            industry=row.get("industry") or None,
            company_size=row.get("company_size") or None,
            status="new",
        )
        db.add(lead)
        db.flush()  # populate lead.id before audit log

        AuditService.log_action(
            db,
            lead_id=lead.id,
            user_id=current_user.id,
            action="lead_created",
            reason=f"Lead '{lead.name}' imported via CSV.",
            metadata={"source": "csv_import", "row": row_num},
        )
        imported += 1

    db.commit()
    return {"imported": imported, "errors": errors}


# ═══════════════════════════════════════════════════════════════════════════════
# POST /api/leads
# ═══════════════════════════════════════════════════════════════════════════════

@router.post(
    "",
    response_model=LeadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new lead",
)
def create_lead(
    payload: LeadCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Lead:
    """
    Create a new lead owned by the authenticated user.

    All fields except **name** are optional at creation time.
    The lead is created with status ``new`` and no AI score.
    """
    lead = Lead(
        owner_id=current_user.id,
        **payload.model_dump(exclude_none=False),
    )
    db.add(lead)
    db.flush()

    AuditService.log_action(
        db,
        lead_id=lead.id,
        user_id=current_user.id,
        action="lead_created",
        reason=f"Lead '{lead.name}' added manually.",
        metadata={"source": "api"},
    )
    db.commit()
    db.refresh(lead)
    return lead


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/leads
# ═══════════════════════════════════════════════════════════════════════════════

@router.get(
    "",
    response_model=LeadListResponse,
    summary="List leads",
)
def list_leads(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=20, ge=1, le=200, description="Max records to return"),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        description="Filter by lifecycle status",
    ),
    classification: str | None = Query(
        default=None,
        description="Filter by AI classification (hot | warm | cold)",
    ),
    company: str | None = Query(
        default=None,
        description="Case-insensitive substring match on company name",
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> LeadListResponse:
    query = db.query(Lead).filter(Lead.owner_id == current_user.id)

    if status_filter:
        query = query.filter(Lead.status == status_filter)
    if classification:
        query = query.filter(Lead.classification == classification)
    if company:
        query = query.filter(Lead.company.ilike(f"%{company}%"))

    total: int = query.count()
    leads: list[Lead] = (
        query
        .order_by(Lead.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    return LeadListResponse(total=total, skip=skip, limit=limit, items=leads)  # type: ignore[arg-type]


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/leads/{lead_id}
# ═══════════════════════════════════════════════════════════════════════════════

@router.get(
    "/{lead_id}",
    response_model=LeadDetailResponse,
    summary="Get a single lead with drafts and audit log",
)
def get_lead(
    lead_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Lead:
    lead = (
        db.query(Lead)
        .options(
            selectinload(Lead.email_drafts),
            selectinload(Lead.audit_logs),
        )
        .filter(Lead.id == lead_id, Lead.owner_id == current_user.id)
        .first()
    )
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead {lead_id} not found.",
        )
    return lead


# ═══════════════════════════════════════════════════════════════════════════════
# PUT /api/leads/{lead_id}
# ═══════════════════════════════════════════════════════════════════════════════

@router.put(
    "/{lead_id}",
    response_model=LeadResponse,
    summary="Update a lead",
)
def update_lead(
    lead_id: uuid.UUID,
    payload: LeadUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Lead:
    lead = _get_lead_or_404(lead_id, current_user.id, db)

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Request body must contain at least one field to update.",
        )

    for field, value in updates.items():
        setattr(lead, field, value)

    AuditService.log_action(
        db,
        lead_id=lead.id,
        user_id=current_user.id,
        action="lead_updated",
        reason=f"Fields updated: {', '.join(updates.keys())}.",
        metadata={"updated_fields": list(updates.keys())},
    )
    db.commit()
    db.refresh(lead)
    return lead


# ═══════════════════════════════════════════════════════════════════════════════
# DELETE /api/leads/{lead_id}  (soft delete)
# ═══════════════════════════════════════════════════════════════════════════════

@router.delete(
    "/{lead_id}",
    status_code=status.HTTP_200_OK,
    summary="Archive a lead (soft delete)",
    response_model=LeadResponse,
)
def archive_lead(
    lead_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Lead:
    lead = _get_lead_or_404(lead_id, current_user.id, db)

    if lead.status == "archived":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Lead is already archived.",
        )

    lead.status = "archived"
    AuditService.log_action(
        db,
        lead_id=lead.id,
        user_id=current_user.id,
        action="lead_archived",
        reason="Lead soft-deleted by user.",
    )
    db.commit()
    db.refresh(lead)
    return lead
