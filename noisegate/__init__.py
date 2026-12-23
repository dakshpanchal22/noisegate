"""noisegate - a regression gate for LLM apps that knows what it cannot see."""
from .gate import GateResult, compare
from .report import VERSION

__version__ = VERSION
__all__ = ["compare", "GateResult", "__version__"]
