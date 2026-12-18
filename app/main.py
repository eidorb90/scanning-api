import asyncio
import os
import shutil
from app.auth.database import Base, engine
from contextlib import asynccontextmanager
from fastapi.middleware.cors import CORSMiddleware
from fastapi import (FastAPI, File, Form, HTTPException, Request, UploadFile,
                     status, Depends)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from fastapi.responses import RedirectResponse, HTMLResponse

from app.scanning.DogColmap import DogColmap
from app.basics.Queue import ScanQueue
from app.workers.Workers import ScanJob, ScanWorker


Base.metadata.create_all(bind=engine)

from app.auth.routes import router as auth_router
from app.users.routes import router as users_router
from app.scanning.routes import router as scanning_router
from app.clinics.routes import router as clinic_router
from app.ui.routes import router as ui_router
from app.users.models import User

from app.auth.dependencies import get_current_user
from app.scanning.routes import UPLOAD_DIR, SCANJOB_QUEUE, NON_PRIORITY_QUEUE
# ========== Globals =============


# ========== Work Manager =========
@asynccontextmanager
async def lifespan(app: FastAPI):
    scan_worker_instance = ScanWorker(SCANJOB_QUEUE, NON_PRIORITY_QUEUE)
    scan_worker = asyncio.create_task(scan_worker_instance.work())
    print("Scan Worker created:", scan_worker)

    yield

    scan_worker.cancel()
    await asyncio.gather(scan_worker, return_exceptions=True)


# =========== Setup ==============

app = FastAPI(lifespan=lifespan)

app.include_router(auth_router, prefix="/auth", tags=["auth"])
app.include_router(users_router, prefix="/users", tags=["users"])
app.include_router(scanning_router, prefix="/scanning", tags=["scanning"])
app.include_router(ui_router, prefix="", tags=["ui"])
app.include_router(clinic_router, prefix="/clinics", tags=["clinics"])

app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.mount(
    "/view-scan/uploaded_videos",
    StaticFiles(directory="uploaded_videos/users"),
    name="uploaded_videos"
)
app.mount(
    "/view-mesh/uploaded_videos",
    StaticFiles(directory="uploaded_videos/users"),
    name="uploaded_videos"
)

app.mount(
    "/uploaded_videos",
    StaticFiles(directory="uploaded_videos"),
    name="uploaded_videos_root"
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://bigman.tailc9dd83.ts.net:8000/"], 
    allow_credentials=True,                 
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs(UPLOAD_DIR, exist_ok=True)


class UserRegistration(BaseModel):
    username: str

@app.exception_handler(HTTPException)
async def redirect_unauthorized_to_login(request: Request, exc: HTTPException):
    # A full page navigation should land on the login screen. An HTMX request
    # must not follow that redirect, or the login document is swapped into the panel.
    if exc.status_code == 401:
        if request.headers.get("hx-request"):
            response = HTMLResponse(status_code=401)
            response.headers["HX-Redirect"] = "/login/"
            return response
        return RedirectResponse(url="/login/", status_code=303)
    return HTMLResponse(content=exc.detail, status_code=exc.status_code)


