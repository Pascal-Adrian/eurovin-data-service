from fastapi import APIRouter, Depends

from auth.dependencies import require_admin
from admin.users_router import AdminUsersRouter
from api_keys.admin_router import AdminAPIKeysRouter
from records.admin_router import AdminRecordsRouter

AdminRouter = APIRouter(
    prefix="/admin",
    dependencies=[Depends(require_admin)],
)

AdminRouter.include_router(AdminUsersRouter)
AdminRouter.include_router(AdminAPIKeysRouter)
AdminRouter.include_router(AdminRecordsRouter)
