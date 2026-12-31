from ..i18n import t
from ..naming import PRESETS
from .host_container import HOST_CONTAINER
from .installer import PresetInstaller
from .job import PresetJob
from .spec import PresetBoard

__all__ = ["BOARDS", "HOST_CONTAINER", "PresetBoard", "PresetInstaller", "PresetJob"]

BOARDS: tuple[PresetBoard, ...] = (HOST_CONTAINER,)
PRESETS.learn(BOARDS)
PRESETS.learn([t("preset.renamed", name=d.name) for board in BOARDS for d in board.datasets])
