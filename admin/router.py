from fastapi import APIRouter, Depends

from auth.dependencies import require_admin
from api_tokens.admin_router import AdminAPITokenRouter
from records.admin_router import AdminRecordsRouter

AdminRouter = APIRouter(
    prefix="/admin",
    dependencies=[Depends(require_admin)],
)

AdminRouter.include_router(AdminAPITokenRouter)
AdminRouter.include_router(AdminRecordsRouter)
