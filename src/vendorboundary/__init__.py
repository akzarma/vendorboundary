"""Third-party inventory and attestation review."""

from ._input import InputError
from .core import assess

__all__ = ["InputError", "assess"]
