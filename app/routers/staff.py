import secrets

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.database import get_connection
from app.core.security import verify_password

router = APIRouter(prefix="/staff", tags=["Staff"])
templates = Jinja2Templates(directory="app/templates")


def valid_csrf(request: Request, submitted_token: str) -> bool:
    expected = request.session.get("csrf_token", "")
    return bool(
        expected
        and submitted_token
        and secrets.compare_digest(expected, submitted_token)
    )


def private_response(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@router.get("/login")
async def staff_login_page(request: Request):
    if request.session.get("staff_user_id"):
        return RedirectResponse("/staff/dashboard", status_code=303)

    token = secrets.token_urlsafe(32)
    request.session["csrf_token"] = token

    response = templates.TemplateResponse(
        request=request,
        name="staff/login.html",
        context={"csrf_token": token, "error": None},
    )
    return private_response(response)


@router.post("/login")
async def staff_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(...),
):
    if not valid_csrf(request, csrf_token):
        return private_response(
            templates.TemplateResponse(
                request=request,
                name="staff/login.html",
                context={
                    "csrf_token": request.session.get("csrf_token", ""),
                    "error": "Your session expired. Please refresh and try again.",
                },
                status_code=403,
            )
        )

    with get_connection() as connection:
        staff = connection.execute(
            """
            SELECT id, username, password_hash
            FROM staff_users
            WHERE username = ? AND is_active = 1
            """,
            (username.strip(),),
        ).fetchone()

    if not staff or not verify_password(password, staff["password_hash"]):
        return private_response(
            templates.TemplateResponse(
                request=request,
                name="staff/login.html",
                context={
                    "csrf_token": request.session["csrf_token"],
                    "error": "Invalid username or password.",
                },
                status_code=401,
            )
        )

    request.session.clear()
    request.session["staff_user_id"] = staff["id"]
    request.session["staff_username"] = staff["username"]
    request.session["csrf_token"] = secrets.token_urlsafe(32)

    return RedirectResponse("/staff/dashboard", status_code=303)


@router.get("/dashboard")
async def staff_dashboard(request: Request):
    staff_id = request.session.get("staff_user_id")

    if not staff_id:
        return RedirectResponse("/staff/login", status_code=303)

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
            return RedirectResponse("/staff/login", status_code=303)

        stats = {
            "total_applications": connection.execute(
                "SELECT COUNT(*) FROM applications"
            ).fetchone()[0],
            "pending_applications": connection.execute(
                "SELECT COUNT(*) FROM applications WHERE application_status = 'pending'"
            ).fetchone()[0],
            "approved_applications": connection.execute(
                "SELECT COUNT(*) FROM applications WHERE application_status = 'approved'"
            ).fetchone()[0],
            "total_members": connection.execute(
                "SELECT COUNT(*) FROM members"
            ).fetchone()[0],
            "payments_received": connection.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM membership_fees WHERE payment_status = 'received'"
            ).fetchone()[0],
        }

    response = templates.TemplateResponse(
        request=request,
        name="staff/dashboard.html",
        context={
            "username": staff["username"],
            "csrf_token": request.session["csrf_token"],
            "stats": stats,
        },
    )
    return private_response(response)


@router.post("/logout")
async def staff_logout(
    request: Request,
    csrf_token: str = Form(...),
):
    if not valid_csrf(request, csrf_token):
        return private_response(
            templates.TemplateResponse(
                request=request,
                name="staff/error.html",
                context={"message": "Invalid security token. Refresh and try again."},
                status_code=403,
            )
        )

    request.session.clear()
    return RedirectResponse("/staff/login", status_code=303)
