from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, text
from db import get_session

router = APIRouter(tags=["health"])

@router.get("/health")
def health(session: Session = Depends(get_session)):
    try:
        session.exec(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {"ok": True}
