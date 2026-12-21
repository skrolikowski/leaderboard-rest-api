from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, text
from db import get_session

router = APIRouter(prefix="/health", tags=["health"])

@router.get("")
def health(session: Session = Depends(get_session)):
    try:
        session.exec(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {"ok": True}
