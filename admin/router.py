from fastapi import APIRouter, Depends

from auth.dependencies import require_admin
from api_tokens.admin_router import AdminAPITokenRouter

AdminRouter = APIRouter(
    prefix="/admin",
    dependencies=[Depends(require_admin)],
)

AdminRouter.include_router(AdminAPITokenRouter)
