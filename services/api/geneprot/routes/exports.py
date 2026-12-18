"""CSV and printable report delivery."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response

from geneprot.exports import build_csv_export, safe_export_stem
from geneprot.report import build_report_html
from geneprot.settings import Settings

router = APIRouter(prefix="/api")


def _repository(request: Request):
    return request.app.state.repository


def _require_export_stage(repository, run, stage_key: str) -> None:
    if run.source_state != "live_run":
        return
    stage = repository.get_stage(run.id, stage_key)
    if stage.status != "completed":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "results_unavailable",
                "stage": stage_key,
                "status": stage.status,
            },
        )


@router.get("/runs/{run_id}/exports/{kind}.csv")
def export_csv(
    run_id: str,
    kind: Literal["variants", "enrichment", "integrated"],
    request: Request,
) -> Response:
    repository = _repository(request)
    try:
        run = repository.get_run(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"}) from error
    required_stage = {
        "variants": "join",
        "enrichment": "enrichment",
        "integrated": "interactions",
    }[kind]
    _require_export_stage(repository, run, required_stage)
    exported = build_csv_export(repository, run, kind)
    return Response(
        exported.content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{exported.filename}"'},
    )


@router.get("/runs/{run_id}/report.html")
def report_html(run_id: str, request: Request, download: bool = False) -> Response:
    repository = _repository(request)
    try:
        run = repository.get_run(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"}) from error
    _require_export_stage(repository, run, "report")
    filename = f"{safe_export_stem(run.sample_id or run_id)}_report.html"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'} if download else None
    if run.source_state == "live_run":
        report_stage = repository.get_stage(run_id, "report")
        artifact = next(
            (
                item
                for item in repository.list_artifacts(run_id)
                if item.stage_key == "report"
                and item.logical_name == "notebook-compatible-report-html"
                and item.input_fingerprint == report_stage.input_fingerprint
            ),
            None,
        )
        if artifact is None:
            raise HTTPException(
                status_code=409,
                detail={"code": "report_artifact_unavailable", "stage": "report"},
            )
        settings: Settings = request.app.state.settings
        path = (settings.artifact_root / artifact.relative_path).resolve()
        if settings.artifact_root.resolve() not in path.parents or not path.is_file():
            raise HTTPException(status_code=404, detail={"code": "artifact_not_found"})
        return Response(path.read_bytes(), media_type="text/html; charset=utf-8", headers=headers)
    return Response(
        build_report_html(repository, run), media_type="text/html; charset=utf-8", headers=headers
    )
