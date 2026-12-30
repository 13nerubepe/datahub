"""L'interface refuse un serveur trop ancien : les deux numéros doivent avancer ensemble."""

import re
from pathlib import Path

from app.api import VERSION


def test_meme_version_que_l_interface():
    source = (Path(__file__).parents[2] / "src/app/core/session.service.ts").read_text(encoding="utf-8")
    assert int(re.search(r"SERVER_VERSION = (\d+)", source)[1]) == VERSION
