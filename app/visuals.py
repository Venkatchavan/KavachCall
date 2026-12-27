"""Bundle the interface artwork with the app. Never load remote assets for a check."""

from base64 import b64encode
from functools import cache
from pathlib import Path

_ROOT = Path(__file__).parent


@cache
def stylesheet() -> str:
    """Expose the local SVGs as CSS images, including in a hosted Streamlit iframe."""
    images = []
    for file in sorted((_ROOT / "assets").glob("*.svg")):
        data = b64encode(file.read_bytes()).decode("ascii")
        images.append(f'--art-{file.stem}:url("data:image/svg+xml;base64,{data}");')
    css = (_ROOT / "ui.css").read_text(encoding="utf-8")
    return "<style>:root{" + "".join(images) + "}" + css + "</style>"
