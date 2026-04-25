from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from auth.router import AuthRouter
from health.router import HealthRouter
from settings import get_settings

_settings = get_settings()

app = FastAPI(swagger_ui_parameters={"withCredentials": True})

app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Strict-Transport-Security"] = (
        "max-age=31536000; includeSubDomains"
    )
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-XSS-Protection"] = "0"
    return response


app.include_router(HealthRouter)
app.include_router(AuthRouter)
