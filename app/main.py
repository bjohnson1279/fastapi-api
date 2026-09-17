from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api import jobs, contracts, finance, dispatch
from app.core.config import settings

app = FastAPI(title=settings.PROJECT_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "fastapi-api"}

app.include_router(jobs.router, prefix="/api/v1/jobs", tags=["jobs"])
app.include_router(contracts.router, prefix="/api/v1/contracts", tags=["contracts"])
app.include_router(finance.router, prefix="/api/v1", tags=["finance"])
app.include_router(dispatch.router, prefix="/api/v1", tags=["dispatch"])
