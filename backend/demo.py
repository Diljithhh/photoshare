"""Local PhotoShare demo API. Use with sample images on loopback only."""

from dataclasses import dataclass
from hashlib import pbkdf2_hmac
from pathlib import Path
from secrets import compare_digest, token_bytes, token_hex, token_urlsafe
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.models.imageview import PasswordAuth, PhotoList, SelectionResponse, Token
from app.models.session import CreateSessionRequest, SessionResponse

FRONTEND = "http://localhost:3000"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


@dataclass
class DemoSession:
    salt: bytes
    password_hash: bytes
    photo_urls: List[str]
    selection: List[str]


def password_hash(password: str, salt: bytes) -> bytes:
    return pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def create_app() -> FastAPI:
    app = FastAPI(title="PhotoShare local demo")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[FRONTEND],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    images = {}
    sessions = {}
    tokens = {}
    bearer = HTTPBearer(auto_error=False)

    def authorized_session(
        session_id: str,
        credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    ) -> DemoSession:
        token_session = tokens.get(credentials.credentials) if credentials else None
        if token_session is None:
            raise HTTPException(401, "Session authentication required")
        if token_session != session_id:
            raise HTTPException(403, "Access denied to this session")
        return sessions[session_id]

    @app.get("/")
    def health():
        return {"message": "PhotoShare local demo"}

    @app.post("/api/v1/upload-multiple-photos")
    async def upload(
        request: Request,
        event_id: str = Form(...),
        files: List[UploadFile] = File(...),
    ):
        if not 1 <= len(files) <= 6:
            raise HTTPException(400, "Choose between one and six sample images")

        batch = {}
        uploaded = []
        for file in files:
            media_type = IMAGE_TYPES.get(Path(file.filename or "").suffix.lower())
            if media_type is None:
                raise HTTPException(415, "Use JPG, PNG, or WebP sample images")
            data = await file.read(MAX_IMAGE_BYTES + 1)
            if not data:
                raise HTTPException(400, "Sample image is empty")
            if len(data) > MAX_IMAGE_BYTES:
                raise HTTPException(413, "Sample images must be 5 MB or smaller")

            image_id = token_urlsafe(24)
            batch[image_id] = (event_id, data, media_type)
            uploaded.append({
                "filename": file.filename,
                "file_url": str(request.url_for("demo_image", image_id=image_id)),
            })

        images.update(batch)
        return {"uploaded_files": uploaded}

    @app.get("/demo-images/{image_id}", name="demo_image")
    def image(image_id: str):
        record = images.get(image_id)
        if record is None:
            raise HTTPException(404, "Image not found")
        _, data, media_type = record
        return Response(data, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})

    @app.post("/api/v1/session/create", response_model=SessionResponse)
    def create_session(payload: CreateSessionRequest, request: Request):
        available = {
            str(request.url_for("demo_image", image_id=image_id))
            for image_id, (event_id, _, _) in images.items()
            if event_id == payload.event_id
        }
        if not payload.photo_urls or not set(payload.photo_urls).issubset(available):
            raise HTTPException(400, "Upload photos for this event before creating a session")

        session_id = token_urlsafe(12)
        password = token_hex(4)
        salt = token_bytes(16)
        sessions[session_id] = DemoSession(salt, password_hash(password, salt), payload.photo_urls, [])
        return SessionResponse(
            session_id=session_id,
            session_link=f"{FRONTEND}/session/{session_id}",
            password=password,
        )

    @app.post("/api/v1/session/{session_id}/auth", response_model=Token)
    def authenticate(session_id: str, payload: PasswordAuth):
        session = sessions.get(session_id)
        if session is None:
            raise HTTPException(404, "Session not found")
        if not compare_digest(password_hash(payload.password, session.salt), session.password_hash):
            raise HTTPException(401, "Incorrect password")
        access_token = token_urlsafe(32)
        tokens[access_token] = session_id
        return Token(access_token=access_token, token_type="bearer")

    @app.get("/api/v1/session/{session_id}/photos", response_model=PhotoList)
    def photos(session: DemoSession = Depends(authorized_session)):
        return PhotoList(photos=session.photo_urls)

    @app.post("/api/v1/session/{session_id}/select", response_model=SelectionResponse)
    def save_selection(payload: PhotoList, session: DemoSession = Depends(authorized_session)):
        if not set(payload.photos).issubset(session.photo_urls):
            raise HTTPException(400, "Select photos from this session")
        session.selection = list(dict.fromkeys(payload.photos))
        return SelectionResponse(
            success=True, message=f"Successfully selected {len(session.selection)} photos"
        )

    return app


app = create_app()
