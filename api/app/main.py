import json
from html import escape
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .routes import router

app = FastAPI(title="Natura 2000 Greece API", version="1.0.0",
              description="Read-only API over the database built by the ETL.")
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(CORSMiddleware, allow_origins=db.cors_origins(), allow_methods=["GET"], allow_headers=["*"])
app.include_router(router)


@app.middleware("http")
async def redirect_www_to_apex(request: Request, call_next):
    if request.url.hostname == "www.natura-map.gr":
        canonical_url = request.url.replace(scheme="https", netloc="natura-map.gr")
        return RedirectResponse(str(canonical_url), status_code=301)
    return await call_next(request)


frontend_dir = Path(__file__).parent / "static"


def replace_section(html: str, name: str, content: str) -> str:
    start = f"<!-- {name}_START -->"
    end = f"<!-- {name}_END -->"
    before, marker, remainder = html.partition(start)
    if not marker:
        raise ValueError(f"Missing {start} in frontend entrypoint")
    _, marker, after = remainder.partition(end)
    if not marker:
        raise ValueError(f"Missing {end} in frontend entrypoint")
    return f"{before}{start}\n{content}\n    {end}{after}"


@app.get("/", include_in_schema=False)
@app.get("/privacy", include_in_schema=False)
@app.get("/imprint", include_in_schema=False)
async def serve_frontend_page(request: Request) -> HTMLResponse:
    index_file = frontend_dir / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=404, detail="Frontend is not built")
    html = index_file.read_text(encoding="utf-8")
    metadata = json.loads((frontend_dir / "seo-metadata.json").read_text(encoding="utf-8"))
    languages = request.query_params.getlist("lang")
    language = "en" if languages and languages[0] == "en" else "el"
    path = request.url.path
    page = path.lstrip("/") or "home"
    title = escape(metadata[language][page]["title"], quote=True)
    description = escape(metadata[language][page]["description"], quote=True)
    url = f"https://natura-map.gr{path}"
    canonical = f"{url}?lang=en" if language == "en" else url
    locale = "en_US" if language == "en" else "el_GR"
    alternate_locale = "el_GR" if language == "en" else "en_US"
    seo = f"""    <meta name="description" content="{description}" />
    <meta name="robots" content="index, follow, max-image-preview:large" />
    <link rel="canonical" href="{canonical}" />
    <link rel="alternate" hreflang="el" href="{url}" />
    <link rel="alternate" hreflang="en" href="{url}?lang=en" />
    <link rel="alternate" hreflang="x-default" href="{url}" />
    <meta property="og:type" content="website" />
    <meta property="og:site_name" content="Natura Map Greece" />
    <meta property="og:title" content="{title}" />
    <meta property="og:description" content="{description}" />
    <meta property="og:url" content="{canonical}" />
    <meta property="og:locale" content="{locale}" />
    <meta property="og:locale:alternate" content="{alternate_locale}" />
    <title>{title}</title>"""
    html = html.replace('<html lang="el">', f'<html lang="{language}">', 1)
    html = replace_section(html, "SEO", seo)
    if page != "home" or language == "en":
        fallback = f'      <main class="seo-fallback"><h1>{title}</h1><p>{description}</p></main>'
        html = replace_section(html, "FALLBACK", fallback)
    if page != "home":
        html = replace_section(html, "STRUCTURED_DATA", "")
    return HTMLResponse(html)


if frontend_dir.is_dir():
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")


@app.exception_handler(FileNotFoundError)
async def db_missing(_: Request, exc: FileNotFoundError):
    return JSONResponse({"detail": str(exc)}, status_code=503)
