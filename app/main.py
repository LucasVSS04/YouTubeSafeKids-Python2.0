"""Aplicação de demonstração com somente o filtro educacional habilitado."""

import os

from fastapi import FastAPI
from fastapi.requests import Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .api.endpoints import videos
from .core.config import get_settings
from .core.logging import setup_logging
from .filters import EducationalFilter, filter_manager


logger = setup_logging()
settings = get_settings()

app = FastAPI(title=settings.PROJECT_NAME, version=settings.VERSION)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")
static = Jinja2Templates(directory="app/static")
app.include_router(
    videos.router,
    prefix=settings.API_V1_STR + "/videos",
    tags=["videos"],
)


@app.get("/sobre", response_class=HTMLResponse)
async def sobre(request: Request):
    return static.TemplateResponse("sobre.html", {"request": request})


# O classificador permanece preguiçoso: registrar o filtro não carrega o modelo.
filter_manager.register_filter("Educacional", EducationalFilter())


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "filters": filter_manager.get_filter_info(),
            "evidence_export_enabled": settings.EVIDENCE_EXPORT_ENABLED,
        },
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", 10000))
    uvicorn.run(app, host="0.0.0.0", port=port, reload=False)
