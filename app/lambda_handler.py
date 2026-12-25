import os

os.environ.setdefault("RUNTIME_MODE", "lambda")
os.environ.setdefault("ENABLE_BACKGROUND_JOBS", "false")

from mangum import Mangum
from app.main import app

handler = Mangum(app, lifespan="off")
