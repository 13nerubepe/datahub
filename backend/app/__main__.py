import os
import sys

import uvicorn

from .config import ConfigError
from .planification import demarrer
from .securite import en_ligne, verifier_configuration

try:
    verifier_configuration()
except ConfigError as erreur:
    sys.exit(f"DataHub ne peut pas démarrer. {erreur}")

demarrer()
if en_ligne():
    uvicorn.run("app.api:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), server_header=False)
else:
    uvicorn.run("app.api:app", host="127.0.0.1", port=8000)
