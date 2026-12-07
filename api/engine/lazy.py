"""Deferred imports for heavy optional libraries.

Several dependencies take seconds to import (the provider SDKs, MoviePy, which also
probes for ffplay on import). Importing them at module level made every API start,
management command and test run pay for them, even when nothing rendered or called a
provider. Modules hold a :class:`LazyModule` instead and the library loads on first use.
"""

from __future__ import annotations

import importlib
import types
from typing import Any


class LazyModule(types.ModuleType):
    """Imports ``name`` on first attribute access."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self._module: types.ModuleType | None = None

    def _load(self) -> types.ModuleType:
        if self._module is None:
            self._module = importlib.import_module(self.__name__)
        return self._module

    def __getattr__(self, attr: str) -> Any:
        return getattr(self._load(), attr)
