from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.analyses import analysis_session, get_analysis_file, get_analysis_graph
from app.db.models import Analysis
from app.schemas.graph import FileDetail, GalleryEntry, RepoGraph
from app.services import gallery

router = APIRouter(prefix="/api/v1/gallery", tags=["gallery"])


@router.get("", response_model=list[GalleryEntry])
async def list_gallery(
    response: Response,
    session: Annotated[AsyncSession, Depends(analysis_session)],
) -> list[GalleryEntry]:
    response.headers["Cache-Control"] = "public, max-age=30"
    analyses = await gallery.gallery_analyses(session)
    return [
        GalleryEntry(
            analysis_id=analyses[repo.key].id,
            owner=repo.owner,
            name=repo.name,
            commit_sha=repo.sha,
            description=repo.description,
            language=repo.language,
        )
        for repo in gallery.GALLERY
        if repo.key in analyses
    ]


async def public_analysis(
    analysis_id: UUID,
    session: Annotated[AsyncSession, Depends(analysis_session)],
) -> Analysis:
    analyses = await gallery.gallery_analyses(session, analysis_id)
    if len(analyses) != 1:
        raise HTTPException(status_code=404, detail="Gallery snapshot not found")
    return next(iter(analyses.values()))


@router.get("/{analysis_id}/graph", response_model=RepoGraph, responses={304: {}})
async def gallery_graph(
    request: Request,
    response: Response,
    analysis: Annotated[Analysis, Depends(public_analysis)],
    session: Annotated[AsyncSession, Depends(analysis_session)],
) -> RepoGraph | Response:
    return await get_analysis_graph(request, response, analysis, session)


@router.get("/{analysis_id}/files/{file_id}", response_model=FileDetail)
async def gallery_file(
    file_id: UUID,
    analysis: Annotated[Analysis, Depends(public_analysis)],
    session: Annotated[AsyncSession, Depends(analysis_session)],
) -> FileDetail:
    return await get_analysis_file(file_id, analysis, session)
