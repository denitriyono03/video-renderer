"""Package renderer berlapis story-video-render v0.07.

Lapisan: state -> util/config/timeline/layout/process ->
core/video/audio/subtitle/pipeline -> cli. Facade `Renderer`
menyatukan mixin lapisan; `scripts/render_v5.py` tetap pintu
masuk kompatibel untuk CLI dan import lama.
"""
from .facade import Renderer

__all__ = ["Renderer"]
