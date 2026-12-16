from contextlib import asynccontextmanager
from pathlib import Path
import os
from dotenv import load_dotenv
from starlette.middleware.sessions import SessionMiddleware
from fastapi import FastAPI, Request, Form
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import secrets
from datetime import datetime
from app.core.database import get_connection, initialize_database

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=PROJECT_ROOT / '.env')
SESSION_SECRET = os.getenv('SESSION_SECRET', '')
if len(SESSION_SECRET) < 40:
    raise RuntimeError('SESSION_SECRET must be configured with at least 40 characters.')
SESSION_HTTPS_ONLY = os.getenv('SESSION_HTTPS_ONLY', 'false').lower() in {'1', 'true', 'yes', 'on'}

@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="Part Of Us",
    description="Together We Grow",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie='pou_staff_session',
    max_age=28800,
    same_site='lax',
    https_only=SESSION_HTTPS_ONLY,
)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="app/templates")


@app.get("/")
async def home(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"active_page": "home"}
    )


@app.get("/about")
async def about(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="about.html",
        context={"active_page": "about"}
    )


@app.get("/programmes")
async def programmes(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="programmes.html",
        context={"active_page": "programmes"}
    )


@app.get("/impact")
async def impact(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="impact.html",
        context={"active_page": "impact"}
    )


@app.get("/get-involved")
async def get_involved(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="get_involved.html",
        context={"active_page": "involved"}
    )


@app.get("/contact")
async def contact(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="contact.html",
        context={"active_page": "contact"}
    )


@app.get("/membership-application")
async def membership_application(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="membership/application.html",
        context={"active_page": "membership"}
    )


@app.post("/membership-application")
async def submit_membership_application(
    request: Request,
    full_name: str = Form(...),
    preferred_name: str = Form(default=""),
    date_of_birth: str = Form(default=""),
    age: str = Form(default=""),
    phone: str = Form(default=""),
    email: str = Form(default=""),
    county: str = Form(default=""),
    subcounty: str = Form(default=""),
    ward: str = Form(default=""),
    residence: str = Form(default=""),
    occupation: str = Form(default=""),
    membership_category: str = Form(...),
    other_category: str = Form(default=""),
    interests: list[str] | None = Form(default=None),
    skills: str = Form(default=""),
    participation_areas: str = Form(default=""),
    accessibility_support: str = Form(default=""),
    declaration_accepted: str = Form(default=""),
    declaration_name: str = Form(...),
    declaration_date: str = Form(...),
    communication_consent: str = Form(default=""),
    media_consent: str = Form(default="")
):
    allowed_categories = {"ordinary", "associate", "honorary", "other"}
    allowed_interests = {
        "Mental health awareness and advocacy",
        "Community outreach and engagement",
        "Art, creativity and storytelling",
        "Peer connection and community activities",
        "Education, research or digital innovation",
        "Volunteering and programme support",
        "Partnerships and resource mobilisation",
        "Other"
    }

    full_name = full_name.strip()
    declaration_name = declaration_name.strip()

    if not full_name or not declaration_name:
        return templates.TemplateResponse(
            request=request,
            name="membership/application.html",
            context={
                "active_page": "membership",
                "submission_error": "Please provide your full name and declaration signature."
            },
            status_code=400
        )

    if membership_category not in allowed_categories:
        return templates.TemplateResponse(
            request=request,
            name="membership/application.html",
            context={
                "active_page": "membership",
                "submission_error": "Please select a valid membership category."
            },
            status_code=400
        )

    if declaration_accepted != "yes":
        return templates.TemplateResponse(
            request=request,
            name="membership/application.html",
            context={
                "active_page": "membership",
                "submission_error": "You must accept the applicant declaration before submitting."
            },
            status_code=400
        )

    if communication_consent not in {"", "yes", "no"}:
        communication_consent = ""

    if media_consent not in {"", "yes", "no"}:
        media_consent = ""

    def consent_value(value):
        if value == "yes":
            return 1
        if value == "no":
            return 0
        return None

    selected_interests = [
        item for item in (interests or []) if item in allowed_interests
    ]

    try:
        if age.strip():
            age_value = int(age)
            if not 1 <= age_value <= 120:
                raise ValueError
        else:
            age_value = None
    except ValueError:
        return templates.TemplateResponse(
            request=request,
            name="membership/application.html",
            context={
                "active_page": "membership",
                "submission_error": "Please enter a valid age."
            },
            status_code=400
        )

    reference_number = (
        "POU-" + datetime.now().strftime("%Y%m%d") + "-"
        + secrets.token_hex(3).upper()
    )

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO applications (
                reference_number, full_name, preferred_name,
                date_of_birth, age, phone, email, county,
                subcounty, ward, residence, occupation,
                membership_category, other_category, interests,
                skills, participation_areas, accessibility_support,
                declaration_accepted, declaration_name,
                declaration_date, communication_consent,
                media_consent, application_status
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, 1, ?, ?, ?, ?, 'pending'
            )
            """,
            (
                reference_number, full_name, preferred_name.strip(),
                date_of_birth or None, age_value, phone.strip(),
                email.strip(), county.strip(), subcounty.strip(),
                ward.strip(), residence.strip(), occupation.strip(),
                membership_category, other_category.strip(),
                "\n".join(selected_interests), skills.strip(),
                participation_areas.strip(), accessibility_support.strip(),
                declaration_name, declaration_date,
                consent_value(communication_consent),
                consent_value(media_consent)
            )
        )

    return templates.TemplateResponse(
        request=request,
        name="membership/application_success.html",
        context={
            "active_page": "membership",
            "reference_number": reference_number
        }
    )


@app.get("/health")
async def health():
    return {"status": "Part Of Us is running"}


from app.routers.staff import router as staff_router
app.include_router(staff_router)

from app.routers.production_export import router as production_export_router
app.include_router(production_export_router)

from app.routers.applications import router as applications_router
app.include_router(applications_router)

from app.routers.members import router as members_router
app.include_router(members_router)

from app.routers.fees import router as fees_router
app.include_router(fees_router)

from app.routers.audit import router as audit_router
app.include_router(audit_router)
