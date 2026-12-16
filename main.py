from fastapi import Depends, FastAPI, HTTPException, Query
from sqlmodel import Session, select, text
from db import db_init, get_session
from model import Score, ScorePublic, ScoreCreate, ScoreUpdate

app = FastAPI(dependencies=[Depends(db_init, scope="lifespan")])

@app.get("/health")
def health(session: Session = Depends(get_session)):
    try:
        session.exec(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {"ok": True}

@app.get("/score", response_model=list[ScorePublic])
def read_scores(session: Session = Depends(get_session), limit = 100, offset=0):
    scores = session.exec(select(Score).offset(offset).limit(limit)).all()
    return scores

@app.get("/score/{score_id}", response_model=ScorePublic)
def read_score(score_id: int, session: Session = Depends(get_session)):
    score = session.get(Score, score_id)
    if not score:
        raise HTTPException(status_code=404, detail="Score not found")
    return score

@app.post("/score", response_model=ScorePublic)
def create_score(score: ScoreCreate, session: Session = Depends(get_session)) -> Score:
    db_score = Score.model_validate(score)
    session.add(db_score)
    session.commit()
    session.refresh(db_score)
    return db_score

@app.patch("/score/{score_id}", response_model=ScorePublic)
def update_score(score_id: int, score: ScoreUpdate, session: Session = Depends(get_session)):
    score_db = session.get(Score, score_id)
    if not score_db:
        raise HTTPException(status_code=404, detail="Score not found")
    score_data = score.model_dump(exclude_unset=True)
    score_db.sqlmodel_update(score_data)
    session.add(score_db)
    session.commit()
    session.refresh(score_db)
    return score_db

@app.delete("/score/{score_id}")
def delete_score(score_id: int, session: Session = Depends(get_session)):
    score = session.get(Score, score_id)
    if not score:
        raise HTTPException(status_code=404, detail="Score not found")
    session.delete(score)
    session.commit()
    return {"ok": True}