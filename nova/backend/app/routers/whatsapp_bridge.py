import base64
import hmac
import os
import uuid
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import settings
from app.db.database import get_db
from app.services.bravo_gemini_ai import is_gemini_configured
from app.services.bravo_whatsapp_agent import (
    handle_bravo_whatsapp_message,
    register_human_takeover,
)

router = APIRouter(prefix="/whatsapp/bridge", tags=["whatsapp-bridge"])

ALLOWED_IMAGE_MIME_TYPES = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
ALLOWED_AUDIO_MIME_TYPES = {
    "audio/ogg",
    "audio/opus",
    "audio/mpeg",
    "audio/mp3",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/wav",
    "audio/x-wav",
    "audio/webm",
    "audio/aac",
}
ALLOWED_VIDEO_MIME_TYPES = {
    "video/mp4",
    "video/webm",
    "video/3gpp",
    "video/quicktime",
}
MAX_MEDIA_BYTES = 8 * 1024 * 1024   # 8 MB para imágenes
MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB para notas de voz
MAX_VIDEO_BYTES = 12 * 1024 * 1024  # 12 MB para videos cortos


def verify_bridge_secret(
    x_whatsapp_bridge_secret: str | None = Header(default=None),
) -> None:
    expected = (settings.WHATSAPP_BRIDGE_SECRET or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="WHATSAPP_BRIDGE_SECRET no está configurado en el servidor.",
        )
    provided = (x_whatsapp_bridge_secret or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credencial de puente WhatsApp inválida.",
        )


class BridgeMediaAttachment(BaseModel):
    base64: str
    mimetype: str | None = Field(default=None, max_length=80)


class BridgeIncomingRequest(BaseModel):
    phone: str = Field(..., min_length=6, max_length=64)
    text: str = Field(default="", max_length=8000)
    contact_name: str | None = Field(default=None, max_length=120)
    media_base64: str | None = Field(default=None)
    media_mimetype: str | None = Field(default=None, max_length=80)
    audio_base64: str | None = Field(default=None)
    audio_mimetype: str | None = Field(default=None, max_length=80)
    video_base64: str | None = Field(default=None)
    video_mimetype: str | None = Field(default=None, max_length=80)
    images: list[BridgeMediaAttachment] = Field(default_factory=list, max_length=6)
    audios: list[BridgeMediaAttachment] = Field(default_factory=list, max_length=4)
    videos: list[BridgeMediaAttachment] = Field(default_factory=list, max_length=2)
    is_self_chat: bool = Field(default=False)
    system: str = Field(default="bravo", pattern="^(bravo)$")


class BridgeIncomingResponse(BaseModel):
    reply: str | None
    paused: bool
    stage: str
    order_number: str | None = None
    order_id: int | None = None


class BridgeHumanTakeoverRequest(BaseModel):
    phone: str = Field(..., min_length=6, max_length=64)
    text: str = Field(default="", max_length=1000)
    system: str = Field(default="bravo", pattern="^(bravo)$")


def save_incoming_media(media_base64: str, mimetype: str | None) -> tuple[str | None, str | None]:
    mime = (mimetype or "").split(";", 1)[0].strip().lower()
    ext = ALLOWED_IMAGE_MIME_TYPES.get(mime)
    if not ext:
        return None, None
    try:
        raw_bytes = base64.b64decode(media_base64, validate=True)
    except Exception:
        return None, None
    if not raw_bytes or len(raw_bytes) > MAX_MEDIA_BYTES:
        return None, None

    os.makedirs("uploads", exist_ok=True)
    filename = f"wa_{uuid.uuid4().hex}{ext}"
    filepath = os.path.join("uploads", filename)
    with open(filepath, "wb") as fh:
        fh.write(raw_bytes)
    normalized_mime = "image/jpeg" if mime == "image/jpg" else mime
    return f"/uploads/{filename}", normalized_mime


def validate_incoming_audio(audio_base64: str, mimetype: str | None) -> tuple[str | None, str | None]:
    mime = (mimetype or "").split(";", 1)[0].strip().lower()
    if mime not in ALLOWED_AUDIO_MIME_TYPES:
        return None, None
    try:
        raw_bytes = base64.b64decode(audio_base64, validate=True)
    except Exception:
        return None, None
    if not raw_bytes or len(raw_bytes) > MAX_AUDIO_BYTES:
        return None, None
    mime_normalization = {
        "audio/mp3": "audio/mpeg",
        "audio/m4a": "audio/mp4",
        "audio/x-m4a": "audio/mp4",
        "audio/x-wav": "audio/wav",
        "audio/opus": "audio/ogg",
    }
    normalized_mime = mime_normalization.get(mime, mime)
    return audio_base64, normalized_mime


def validate_incoming_video(video_base64: str, mimetype: str | None) -> tuple[str | None, str | None]:
    mime = (mimetype or "").split(";", 1)[0].strip().lower()
    if mime not in ALLOWED_VIDEO_MIME_TYPES:
        return None, None
    try:
        raw_bytes = base64.b64decode(video_base64, validate=True)
    except Exception:
        return None, None
    if not raw_bytes or len(raw_bytes) > MAX_VIDEO_BYTES:
        return None, None
    return video_base64, mime


@router.get("/health", dependencies=[Depends(verify_bridge_secret)])
async def bridge_health():
    return {
        "status": "ok",
        "system": "bravo",
        "ai_enabled": is_gemini_configured(),
        "gemini_model": settings.GEMINI_MODEL if is_gemini_configured() else None,
    }


@router.post(
    "/incoming",
    response_model=BridgeIncomingResponse,
    dependencies=[Depends(verify_bridge_secret)],
)
async def bridge_incoming_message(
    payload: BridgeIncomingRequest,
    db: AsyncSession = Depends(get_db),
):
    media_url: str | None = None
    valid_image_b64: str | None = None
    valid_image_mime: str | None = None
    extra_images: list[tuple[str, str]] = []
    if payload.media_base64:
        media_url, valid_image_mime = save_incoming_media(payload.media_base64, payload.media_mimetype)
        if media_url:
            valid_image_b64 = payload.media_base64
    for img_att in payload.images:
        if payload.media_base64 and img_att.base64 == payload.media_base64:
            continue
        saved_url, norm_mime = save_incoming_media(img_att.base64, img_att.mimetype)
        if saved_url and norm_mime:
            if not media_url:
                media_url = saved_url
                valid_image_b64 = img_att.base64
                valid_image_mime = norm_mime
            else:
                extra_images.append((img_att.base64, norm_mime))

    valid_audio_b64: str | None = None
    valid_audio_mime: str | None = None
    extra_audios: list[tuple[str, str]] = []
    if payload.audio_base64:
        valid_audio_b64, valid_audio_mime = validate_incoming_audio(
            payload.audio_base64, payload.audio_mimetype
        )
    for aud_att in payload.audios:
        if payload.audio_base64 and aud_att.base64 == payload.audio_base64:
            continue
        a_b64, a_mime = validate_incoming_audio(aud_att.base64, aud_att.mimetype)
        if a_b64 and a_mime:
            if not valid_audio_b64:
                valid_audio_b64, valid_audio_mime = a_b64, a_mime
            else:
                extra_audios.append((a_b64, a_mime))

    valid_video_b64: str | None = None
    valid_video_mime: str | None = None
    extra_videos: list[tuple[str, str]] = []
    if payload.video_base64:
        valid_video_b64, valid_video_mime = validate_incoming_video(
            payload.video_base64, payload.video_mimetype
        )
    for vid_att in payload.videos:
        if payload.video_base64 and vid_att.base64 == payload.video_base64:
            continue
        v_b64, v_mime = validate_incoming_video(vid_att.base64, vid_att.mimetype)
        if v_b64 and v_mime:
            if not valid_video_b64:
                valid_video_b64, valid_video_mime = v_b64, v_mime
            else:
                extra_videos.append((v_b64, v_mime))

    result = await handle_bravo_whatsapp_message(
        db=db,
        raw_phone=payload.phone,
        text=payload.text,
        contact_name=payload.contact_name,
        media_url=media_url,
        audio_base64=valid_audio_b64,
        audio_mimetype=valid_audio_mime,
        image_base64=valid_image_b64,
        image_mimetype=valid_image_mime,
        video_base64=valid_video_b64,
        video_mimetype=valid_video_mime,
        extra_images=extra_images or None,
        extra_audios=extra_audios or None,
        extra_videos=extra_videos or None,
        is_self_chat=payload.is_self_chat,
        system=payload.system,
    )
    return BridgeIncomingResponse(
        reply=result.reply,
        paused=result.paused,
        stage=result.stage,
        order_number=result.order_number,
        order_id=result.order_id,
    )


@router.post(
    "/human-takeover",
    dependencies=[Depends(verify_bridge_secret)],
)
async def bridge_human_takeover(
    payload: BridgeHumanTakeoverRequest,
    db: AsyncSession = Depends(get_db),
):
    return await register_human_takeover(
        db=db,
        raw_phone=payload.phone,
        owner_text=payload.text,
        system=payload.system,
    )
