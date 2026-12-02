from typing import List, Optional

from ..providers import VisionProvider
from .base import HealContext, HealOutcome
from .dom import DomHealer
from .visual import VisualHealer
from .vision import VisionHealer


def default_healers(vision: Optional[VisionProvider] = None) -> List:
    """DOM first (free, ~ms), then appearance (OpenCV, ~tens of ms), then the vision model if one is given."""
    healers = [DomHealer(), VisualHealer()]
    if vision is not None:
        healers.append(VisionHealer(vision))
    return healers


__all__ = ["DomHealer", "VisualHealer", "VisionHealer", "HealContext", "HealOutcome", "default_healers"]
