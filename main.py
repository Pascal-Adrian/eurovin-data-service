from fastapi import FastAPI
from routers.auth import AuthRouter
from routers.health import HealthRouter

app = FastAPI()

app.include_router(HealthRouter)
app.include_router(AuthRouter)
