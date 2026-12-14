import secrets
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.database import get_connection

router = APIRouter(prefix="/staff", tags=["Staff Membership Fees"])
templates = Jinja2Templates(directory="app/templates")

VALID_PAYMENT_STATUSES = {
    "received",
    "not_received",
    "not_applicable",
}


def get_active_staff(request: Request):
    staff_id = request.session.get("staff_user_id")

    if not staff_id:
        return None

    with get_connection() as connection:
        staff = connection.execute(
            """
            SELECT id, username
            FROM staff_users
            WHERE id = ? AND is_active = 1
            """,
            (staff_id,),
        ).fetchone()

    if not staff:
        request.session.clear()

    return staff


def private_response(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@router.get("/fees")
async def fees_list(request: Request, q: str = "", status: str = "all"):
    staff = get_active_staff(request)

    if not staff:
        return RedirectResponse("/staff/login", status_code=303)

    if status not in VALID_PAYMENT_STATUSES and status != "all":
        status = "all"

    search = q.strip()[:100]

    with get_connection() as connection:
        payments = connection.execute(
            """
            SELECT
                a.id AS application_id,
                a.reference_number,
                a.full_name,
                a.phone,
                a.email,
                a.application_status,
                COALESCE(mf.amount, 200.00) AS amount,
                COALESCE(mf.payment_status, 'not_received') AS payment_status,
                mf.payment_date,
                mf.payment_reference,
                m.membership_number
            FROM applications a
            LEFT JOIN membership_fees mf
                ON mf.application_id = a.id
            LEFT JOIN members m
                ON m.application_id = a.id
            WHERE (
                ? = ''
                OR a.full_name LIKE ?
                OR a.reference_number LIKE ?
                OR a.email LIKE ?
                OR m.membership_number LIKE ?
            )
            AND (? = 'all' OR COALESCE(mf.payment_status, 'not_received') = ?)
            ORDER BY a.id DESC
            """,
            (
                search,
                f"%{search}%",
                f"%{search}%",
                f"%{search}%",
                f"%{search}%",
                status,
                status,
            ),
        ).fetchall()

        totals = connection.execute(
            """
            SELECT
                COUNT(*) AS total_records,
                SUM(CASE WHEN payment_status = 'received' THEN 1 ELSE 0 END) AS received_count,
                SUM(CASE WHEN payment_status = 'not_received' THEN 1 ELSE 0 END) AS pending_count,
                SUM(CASE WHEN payment_status = 'not_applicable' THEN 1 ELSE 0 END) AS exempt_count,
                COALESCE(SUM(
                    CASE WHEN payment_status = 'received' THEN amount ELSE 0 END
                ), 0) AS received_amount
            FROM membership_fees
            """
        ).fetchone()

    response = templates.TemplateResponse(
        request=request,
        name="staff/fees.html",
        context={
            "username": staff["username"],
            "csrf_token": request.session["csrf_token"],
            "payments": payments,
            "totals": totals,
            "search": search,
            "status": status,
        },
    )
    return private_response(response)


@router.post("/fees/{application_id}/record")
async def record_fee(
    request: Request,
    application_id: int,
    csrf_token: str = Form(...),
    payment_status: str = Form(...),
    amount: str = Form("200.00"),
    payment_date: str = Form(""),
    payment_reference: str = Form(""),
):
    staff = get_active_staff(request)

    if not staff:
        return RedirectResponse("/staff/login", status_code=303)

    expected_token = request.session.get("csrf_token", "")
    if not expected_token or not secrets.compare_digest(
        expected_token, csrf_token
    ):
        raise HTTPException(status_code=403, detail="Invalid security token")

    if payment_status not in VALID_PAYMENT_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid payment status")

    try:
        fee_amount = Decimal(amount.strip())
        if not fee_amount.is_finite() or fee_amount < 0 or fee_amount > 1000000:
            raise ValueError
        fee_amount = fee_amount.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise HTTPException(status_code=400, detail="Invalid payment amount")

    payment_date = payment_date.strip()
    payment_reference = payment_reference.strip()

    if payment_date:
        try:
            date.fromisoformat(payment_date)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid payment date")

    if len(payment_reference) > 100:
        raise HTTPException(status_code=400, detail="Payment reference is too long")

    if payment_status != "received":
        payment_date = ""
        payment_reference = ""

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        application = connection.execute(
            """
            SELECT id, reference_number, full_name
            FROM applications
            WHERE id = ?
            """,
            (application_id,),
        ).fetchone()

        if not application:
            raise HTTPException(status_code=404, detail="Application not found")

        previous = connection.execute(
            """
            SELECT amount, payment_status, payment_reference
            FROM membership_fees
            WHERE application_id = ?
            """,
            (application_id,),
        ).fetchone()

        connection.execute(
            """
            INSERT INTO membership_fees (
                application_id,
                amount,
                payment_status,
                payment_date,
                payment_reference,
                recorded_by
            )
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(application_id) DO UPDATE SET
                amount = excluded.amount,
                payment_status = excluded.payment_status,
                payment_date = excluded.payment_date,
                payment_reference = excluded.payment_reference,
                recorded_by = excluded.recorded_by,
                recorded_at = CURRENT_TIMESTAMP
            """,
            (
                application_id,
                float(fee_amount),
                payment_status,
                payment_date or None,
                payment_reference or None,
                staff["id"],
            ),
        )

        action = "membership_fee_recorded" if not previous else "membership_fee_updated"

        connection.execute(
            """
            INSERT INTO staff_audit_log (
                staff_user_id, action, entity_type, entity_id, details
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                staff["id"],
                action,
                "membership_fee",
                application_id,
                (
                    f"{application['reference_number']}: "
                    f"KSh {fee_amount:.2f}, status {payment_status}"
                ),
            ),
        )

    return RedirectResponse("/staff/fees", status_code=303)
