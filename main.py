"""
Root entrypoint for IRON 1 Backend
Enables running with either:
  uvicorn main:app
or
  uvicorn app.main:app
"""
import os
import uvicorn
from app.main import app

if __name__ == "__main__":
    port = int(os.environ.get("PORT") or 8000)
    uvicorn.run("app.main:app", host="0.0.0.0", port=port)
