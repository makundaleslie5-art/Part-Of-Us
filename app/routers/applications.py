import secrets
from datetime import datetime

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.database import get_connection

router = APIRouter(prefix="/staff", tags=["Staff Applications"])
templates = Jinja2Templates(directory="app/templates")

VALID_STATUSES = {
    "pending",
    "approved",
    "more_information",
    "not_approved",
}

VALID_DECISIONS = {
    "approved",
    "more_information",
    "not_approved",
}


def private_response(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def valid_csrf(request: Request, submitted_token: str) -> bool:
    expected = request.session.get("csrf_token", "")
    return bool(
        expected
        and submitted_token
        and secrets.compare_digest(expected, submitted_token)
    )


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


@router.get("/applications")
async def applications_list(
    request: Request,
    status: str = "all",
    q: str = "",
):
    staff = get_active_staff(request)
    if not staff:
        return RedirectResponse("/staff/login", status_code=303)

    if status != "all" and status not in VALID_STATUSES:
        status = "all"

    search = q.strip()[:100]
    conditions = []
    parameters = []

    if status != "all":
        conditions.append("a.application_status = ?")
        parameters.append(status)

    if search:
        conditions.append(
            "(a.full_name LIKE ? OR a.reference_number LIKE ? OR a.email LIKE ?)"
        )
        term = f"%{search}%"
        parameters.extend([term, term, term])

    where_clause = (
        "WHERE " + " AND ".join(conditions) if conditions else ""
    )

    with get_connection() as connection:
        applications = connection.execute(
            f"""
            SELECT
                a.id,
                a.reference_number,
                a.full_name,
                a.email,
                a.phone,
                a.membership_category,
                a.application_status,
                a.submitted_at,
                mf.payment_status,
                m.membership_number
            FROM applications a
            LEFT JOIN membership_fees mf
                ON mf.application_id = a.id
            LEFT JOIN members m
                ON m.application_id = a.id
            {where_clause}
            ORDER BY a.submitted_at DESC, a.id DESC
            """,
            parameters,
        ).fetchall()

        counts = connection.execute(
            """
            SELECT application_status, COUNT(*) AS total
            FROM applications
            GROUP BY application_status
            """
        ).fetchall()

    status_counts = {row["application_status"]: row["total"] for row in counts}

    response = templates.TemplateResponse(
        request=request,
        name="staff/applications.html",
        context={
            "username": staff["username"],
            "applications": applications,
            "status": status,
            "q": search,
            "status_counts": status_counts,
            "csrf_token": request.session["csrf_token"],
        },
    )
    return private_response(response)


@router.get("/applications/{application_id}")
async def application_detail(request: Request, application_id: int):
    staff = get_active_staff(request)
    if not staff:
        return RedirectResponse("/staff/login", status_code=303)

    with get_connection() as connection:
        application = connection.execute(
            """
            SELECT
                a.*,
                mf.amount AS fee_amount,
                mf.payment_status,
                mf.payment_date,
                mf.payment_reference,
                m.membership_number,
                m.date_registered
            FROM applications a
            LEFT JOIN membership_fees mf
                ON mf.application_id = a.id
            LEFT JOIN members m
                ON m.application_id = a.id
            WHERE a.id = ?
            """,
            (application_id,),
        ).fetchone()

        if not application:
            raise HTTPException(status_code=404, detail="Application not found")

        reviews = connection.execute(
            """
            SELECT r.*, s.username AS reviewer
            FROM application_reviews r
            JOIN staff_users s ON s.id = r.reviewed_by
            WHERE r.application_id = ?
            ORDER BY r.reviewed_at DESC, r.id DESC
            """,
            (application_id,),
        ).fetchall()

    response = templates.TemplateResponse(
        request=request,
        name="staff/application_detail.html",
        context={
            "username": staff["username"],
            "application": application,
            "reviews": reviews,
            "csrf_token": request.session["csrf_token"],
        },
    )
    return private_response(response)


@router.post("/applications/{application_id}/review")
async def review_application(
    request: Request,
    application_id: int,
    decision: str = Form(...),
    remarks: str = Form(""),
    csrf_token: str = Form(...),
):
    staff = get_active_staff(request)
    if not staff:
        return RedirectResponse("/staff/login", status_code=303)

    if not valid_csrf(request, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid security token")

    if decision not in VALID_DECISIONS:
        raise HTTPException(status_code=400, detail="Invalid review decision")

    remarks = remarks.strip()
    if len(remarks) > 2000:
        raise HTTPException(status_code=400, detail="Remarks are too long")

    with get_connection() as connection:
        # Serialise approvals so two requests cannot allocate the same number.
        connection.execute("BEGIN IMMEDIATE")

        application = connection.execute(
            """
            SELECT id, reference_number, application_status, membership_category
            FROM applications
            WHERE id = ?
            """,
            (application_id,),
        ).fetchone()

        if not application:
            raise HTTPException(status_code=404, detail="Application not found")

        if application["application_status"] == "approved":
            raise HTTPException(
                status_code=409,
                detail="This application has already been approved.",
            )

        connection.execute(
            """
            INSERT INTO application_reviews (
                application_id, reviewed_by, decision, remarks
            )
            VALUES (?, ?, ?, ?)
            """,
            (application_id, staff["id"], decision, remarks or None),
        )

        connection.execute(
            """
            UPDATE applications
            SET application_status = ?
            WHERE id = ?
            """,
            (decision, application_id),
        )

        if decision == "approved":
            existing_member = connection.execute(
                """
                SELECT membership_number
                FROM members
                WHERE application_id = ?
                """,
                (application_id,),
            ).fetchone()

            if not existing_member:
                year = datetime.now().year
                prefix = f"POU-{year}-"

                latest = connection.execute(
                    """
                    SELECT membership_number
                    FROM members
                    WHERE membership_number LIKE ?
                    ORDER BY membership_number DESC
                    LIMIT 1
                    """,
                    (prefix + "%",),
                ).fetchone()

                sequence = 1
                if latest:
                    try:
                        sequence = int(latest["membership_number"].rsplit("-", 1)[1]) + 1
                    except (ValueError, IndexError):
                        raise HTTPException(
                            status_code=500,
                            detail="Could not safely determine the next membership number.",
                        )

                membership_number = f"{prefix}{sequence:05d}"

                connection.execute(
                    """
                    INSERT INTO members (
                        application_id,
                        membership_number,
                        membership_category
                    )
                    VALUES (?, ?, ?)
                    """,
                    (
                        application_id,
                        membership_number,
                        application["membership_category"],
                    ),
                )

        connection.execute(
            """
            INSERT INTO staff_audit_log (
                staff_user_id, action, entity_type, entity_id, details
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                staff["id"],
                "application_reviewed",
                "application",
                application_id,
                f"{application['reference_number']}: {decision}",
            ),
        )

    return RedirectResponse(
        f"/staff/applications/{application_id}",
        status_code=303,
    )
