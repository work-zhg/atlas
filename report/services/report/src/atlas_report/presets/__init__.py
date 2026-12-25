from .host_container import HOST_CONTAINER
from .installer import PresetInstaller
from .spec import PresetBoard

__all__ = ["BOARDS", "HOST_CONTAINER", "PresetBoard", "PresetInstaller"]

BOARDS: tuple[PresetBoard, ...] = (HOST_CONTAINER,)
