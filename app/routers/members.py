from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.database import get_connection

router = APIRouter(prefix="/staff", tags=["Staff Members"])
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


@router.get("/members")
async def members_list(request: Request, q: str = ""):
    staff = get_active_staff(request)

    if not staff:
        return RedirectResponse("/staff/login", status_code=303)

    search = q.strip()[:100]

    with get_connection() as connection:
        members = connection.execute(
            """
            SELECT
                m.id,
                m.membership_number,
                m.membership_category,
                m.date_registered,
                m.member_notified,
                a.full_name,
                a.phone,
                a.email
            FROM members m
            JOIN applications a ON a.id = m.application_id
            WHERE (
                ? = ''
                OR a.full_name LIKE ?
                OR m.membership_number LIKE ?
                OR a.email LIKE ?
            )
            ORDER BY m.id DESC
            """,
            (search, f"%{search}%", f"%{search}%", f"%{search}%"),
        ).fetchall()

        total_members = connection.execute(
            "SELECT COUNT(*) FROM members"
        ).fetchone()[0]

    response = templates.TemplateResponse(
        request=request,
        name="staff/members.html",
        context={
            "username": staff["username"],
            "members": members,
            "total_members": total_members,
            "search": search,
        },
    )
    return private_response(response)


@router.get("/members/{member_id}")
async def member_detail(request: Request, member_id: int):
    staff = get_active_staff(request)

    if not staff:
        return RedirectResponse("/staff/login", status_code=303)

    with get_connection() as connection:
        member = connection.execute(
            """
            SELECT
                m.*,
                a.reference_number,
                a.full_name,
                a.preferred_name,
                a.date_of_birth,
                a.age,
                a.phone,
                a.email,
                a.county,
                a.subcounty,
                a.ward,
                a.residence,
                a.occupation,
                a.interests,
                a.skills,
                a.participation_areas,
                a.accessibility_support
            FROM members m
            JOIN applications a ON a.id = m.application_id
            WHERE m.id = ?
            """,
            (member_id,),
        ).fetchone()

    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    response = templates.TemplateResponse(
        request=request,
        name="staff/member_detail.html",
        context={
            "username": staff["username"],
            "member": member,
        },
    )
    return private_response(response)
