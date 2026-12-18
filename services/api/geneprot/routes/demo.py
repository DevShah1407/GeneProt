"""Upload-to-archive demonstration without scientific attribution to arbitrary VCFs."""

from __future__ import annotations

import re
from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Request, Response, UploadFile

from geneprot.demo import DemoSessionStore, identify_demo_upload
from geneprot.domain.archive import archived_fixture_available
from geneprot.vcf import validate_vcf

router = APIRouter(prefix="/api/demo")
_SESSION_ID = re.compile(r"^[0-9a-f]{32}$")


@router.post("/uploads", status_code=201)
async def upload_demo_vcf(
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File(description="VCF for archived demonstration preview")],
) -> dict[str, object]:
    if not archived_fixture_available():
        raise HTTPException(
            status_code=503,
            detail={
                "code": "archive_unavailable",
                "message": "The archived case files are unavailable in this checkout.",
            },
        )
    settings = request.app.state.settings
    payload = await file.read(settings.max_upload_bytes + 1)
    if len(payload) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail={"code": "file_too_large"})
    validation = validate_vcf(
        BytesIO(payload),
        configured_assembly="GRCh37",
        max_records=settings.max_vcf_records,
        max_bytes=settings.max_upload_bytes,
    )
    if validation.code == "assembly_conflict":
        validation = validate_vcf(
            BytesIO(payload),
            configured_assembly="GRCh38",
            max_records=settings.max_vcf_records,
            max_bytes=settings.max_upload_bytes,
        )
    if not validation.accepted:
        raise HTTPException(
            status_code=422,
            detail={"code": validation.code, "message": validation.message},
        )
    session = identify_demo_upload(payload, validation)
    DemoSessionStore(request.app.state.repository.database).save(session)
    response.set_cookie(
        "geneprot_demo_session",
        session.id,
        max_age=24 * 60 * 60,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return session.payload()


@router.get("/session")
def current_demo_session(request: Request) -> dict[str, object]:
    session_id = request.cookies.get("geneprot_demo_session", "")
    if not _SESSION_ID.fullmatch(session_id):
        raise HTTPException(status_code=404, detail={"code": "demo_session_not_found"})
    session = DemoSessionStore(request.app.state.repository.database).get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail={"code": "demo_session_not_found"})
    return session.payload()
