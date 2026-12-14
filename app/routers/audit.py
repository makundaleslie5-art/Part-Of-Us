from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.database import get_connection

router = APIRouter(prefix="/staff", tags=["Staff Audit Trail"])
templates = Jinja2Templates(directory="app/templates")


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


@router.get("/audit")
async def audit_trail(
    request: Request,
    q: str = "",
    entity: str = "all",
):
    staff = get_active_staff(request)

    if not staff:
        return RedirectResponse("/staff/login", status_code=303)

    valid_entities = {
        "application",
        "membership_fee",
        "member",
        "staff",
    }

    if entity not in valid_entities and entity != "all":
        entity = "all"

    search = q.strip()[:100]

    with get_connection() as connection:
        records = connection.execute(
            """
            SELECT
                l.id,
                l.action,
                l.entity_type,
                l.entity_id,
                l.details,
                l.created_at,
                s.username
            FROM staff_audit_log l
            LEFT JOIN staff_users s
                ON s.id = l.staff_user_id
            WHERE (
                ? = ''
                OR s.username LIKE ?
                OR l.action LIKE ?
                OR l.entity_type LIKE ?
                OR l.details LIKE ?
            )
            AND (? = 'all' OR l.entity_type = ?)
            ORDER BY l.id DESC
            LIMIT 200
            """,
            (
                search,
                f"%{search}%",
                f"%{search}%",
                f"%{search}%",
                f"%{search}%",
                entity,
                entity,
            ),
        ).fetchall()

        totals = connection.execute(
            """
            SELECT
                COUNT(*) AS total_records,
                COUNT(DISTINCT staff_user_id) AS staff_count
            FROM staff_audit_log
            """
        ).fetchone()

    response = templates.TemplateResponse(
        request=request,
        name="staff/audit.html",
        context={
            "username": staff["username"],
            "records": records,
            "totals": totals,
            "search": search,
            "entity": entity,
        },
    )

    return private_response(response)
