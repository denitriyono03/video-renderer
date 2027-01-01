"""Facade kompatibel: satu Renderer dari lapisan-lapisan package ini.

Programmer mulai membaca dari sini, lalu turun ke modul lapisan
yang relevan. Urutan mixin tidak mengubah perilaku: tiap method
hanya ada di satu lapisan.
"""
from .core import CoreMixin
from .video import VideoMixin
from .audio import AudioMixin
from .subtitle import SubtitleMixin
from .pipeline import PipelineMixin


class Renderer(CoreMixin, VideoMixin, AudioMixin, SubtitleMixin,
               PipelineMixin):
    """Renderer video cerita (API publik sama seperti v0.06)."""
