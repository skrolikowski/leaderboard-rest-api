from fastapi import Depends, FastAPI
from db import db_init
from routes import health, score, player, leaderboard

app = FastAPI(dependencies=[Depends(db_init, scope="lifespan")])

app.include_router(health.router)
app.include_router(player.router)
app.include_router(score.router)
app.include_router(leaderboard.router)
