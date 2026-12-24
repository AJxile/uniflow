from fastapi import FastAPI

from app.routes.events import router as events_router


app = FastAPI(
    title="UniFlow Event Management Service",
    description="Microservice responsible for managing campus events.",
    version="1.0.0"
)


app.include_router(events_router)


@app.get("/")
def root():
    return {
        "service": "Event Management Service",
        "status": "running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "event-management"
    }