import uvicorn

from app.config import PORT

uvicorn.run("app.main:app", host="127.0.0.1", port=PORT)
