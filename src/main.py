from fastapi import FastAPI

from routers.admin import admin_router
from routers.protected import protected_router
from routers.public import public_router

app = FastAPI(title="augment-take-home")

app.include_router(admin_router)
app.include_router(protected_router)
app.include_router(public_router)
