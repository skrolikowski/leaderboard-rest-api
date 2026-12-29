# Leaderboard REST Service [Practice Project]
A leaderboard API is needed for coaches to input scores for players and view player scores and see how they rank amongst their peers.

## Technology Used
- [Python](https://www.python.org/) - a high level programming language with a vast ecosystem
- [uv](https://docs.astral.sh/uv/) - A Python package manager
- [Docker](https://wdocker.com/) - service for running self contained apps
    - [Compose](https://docs.docker.com/compose/) - tool for defining said Docker container
- [Postgres](https://www.postgresql.org/) - open source relational database
- [FastAPI](https://fastapi.tiangolo.com/) - a web framework for creating APIs
- [SQLModel](https://sqlmodel.tiangolo.com/) - a wrapper for SQLAlchemy and Pydantic, two power tools for writing elegant SQL
- [pytest](https://docs.pytest.org/en/stable/) - a python testing suite
- [REST Client](https://marketplace.visualstudio.com/items?itemName=humao.rest-client) - a useful VS Code extension for running API REST requests within your IDE

## How to Run
```bash
git clone git@github.com:skrolikowski/leaderboard-rest-api.git {project name}
cd {project name}

# Copy your own .env for environmental variables
cp .env.example .env

uv sync
docker compose up --build
docker compose down
```

### View the API docs
http://localhost:8000/docs


## Running Tests
```bash
uv run pytest   # Runs all tests
```

Also, `.vscode/settings.json` is setup to make it possible to run tests directly in the IDE.

## Design Choices
See [DECISIONS.md](/docs/DECISIONS.md)