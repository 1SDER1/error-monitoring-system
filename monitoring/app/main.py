from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.api.v1.endpoints import router as error_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.api_json import router as api_json_router
from app.api.v1.rules import router as rules_router
from app.api.v1.heartbeat import router as heartbeat_router
from app.core.db import engine, AsyncSessionLocal
from app.models.base import Base
from app.models import *  # Import all models so metadata knows them
from app.models.application import Application
from sqlalchemy.future import select

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    # Create default application if it doesn't exist
    async with AsyncSessionLocal() as session:
        from app.models.user import User
        # Seed default user
        user_result = await session.execute(select(User).where(User.id == 1))
        if not user_result.scalar_one_or_none():
            user_obj = User(id=1, email="admin@monitoring.local", hashed_password="fakehash", is_active=True)
            session.add(user_obj)
            await session.commit()
            
        # Seed default app
        app_result = await session.execute(select(Application).where(Application.id == 1))
        if not app_result.scalar_one_or_none():
            app_obj = Application(id=1, name="Default Demo Application", api_key="default-key", owner_id=1)
            session.add(app_obj)
            await session.commit()
            
    yield

app = FastAPI(
    title="Monitoring Error Service",
    description="API для приема и агрегации ошибок от микросервисов.",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(error_router, prefix="/api/v1", tags=["Reports"])
app.include_router(dashboard_router, prefix="/api/v1", tags=["Dashboard"])
app.include_router(api_json_router, prefix="/api/v1", tags=["JSON API"])
app.include_router(rules_router, prefix="/api/v1", tags=["Rules"])
app.include_router(heartbeat_router, prefix="/api/v1", tags=["Heartbeat"])

@app.get("/health")
async def health_check():
    return {"status": "ok"}
