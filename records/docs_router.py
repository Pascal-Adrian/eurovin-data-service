from fastapi import APIRouter, Depends, FastAPI
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse

from auth.dependencies import require_approved_user
from records.router import RecordsRouter

_records_schema_app = FastAPI(
    title="EuroVIN - Data Platform",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
_records_schema_app.include_router(RecordsRouter)

RecordsDocsRouter = APIRouter(include_in_schema=False)


@RecordsDocsRouter.get("/records/docs", response_class=HTMLResponse)
async def records_docs(_: None = Depends(require_approved_user)):
    return get_swagger_ui_html(
        openapi_url="/records/openapi.json",
        title="EuroVIN - Data Platform",
        swagger_ui_parameters={"withCredentials": True},
    )


@RecordsDocsRouter.get("/records/openapi.json")
async def records_openapi_schema(_: None = Depends(require_approved_user)):
    return _records_schema_app.openapi()