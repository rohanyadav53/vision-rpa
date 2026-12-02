"""vrpa: self-healing browser automation on top of Playwright.

When a selector breaks, vrpa looks for the element by its recorded attributes
and context, then by appearance (OpenCV), then optionally with a vision model,
checks the step's outcome, and queues the new selector for review.
"""
from . import expect
from .engine import Engine, HealFailed, Policy, StepFailed, StepResult
from .healers import DomHealer, VisionHealer, VisualHealer, default_healers
from .providers import ClaudeProvider, MockProvider, OllamaProvider, VisionChoice, VisionRequest
from .store import LocatorStore

__version__ = "0.1.0"

__all__ = [
    "Engine", "Policy", "StepResult", "StepFailed", "HealFailed", "LocatorStore", "expect",
    "DomHealer", "VisualHealer", "VisionHealer", "default_healers",
    "ClaudeProvider", "OllamaProvider", "MockProvider", "VisionChoice", "VisionRequest",
]
