"""Instrumentation LangSmith optionnelle.

Si LANGSMITH_API_KEY est defini, chaque appel Claude est trace dans LangSmith.
Sinon, on utilise un decorateur no-op qui garde le code compatible.

Ca permet de voir en prod :
- prompt complet envoye
- reponse du modele
- latence par appel
- cout par appel
- cache hit ratio
- taux d'echec

Doc : https://docs.smith.langchain.com/
"""

from __future__ import annotations

import os
import logging
from functools import wraps
from typing import Any, Callable

logger = logging.getLogger("greg.tracing")


_LANGSMITH_ENABLED = bool(os.getenv("LANGSMITH_API_KEY"))
_PROJECT = os.getenv("LANGSMITH_PROJECT", "greg-ai-calanques")


try:
    if _LANGSMITH_ENABLED:
        from langsmith import traceable as _langsmith_traceable  # type: ignore
        os.environ.setdefault("LANGSMITH_TRACING", "true")
        os.environ.setdefault("LANGSMITH_PROJECT", _PROJECT)
        logger.info(f"LangSmith tracing active sur projet '{_PROJECT}'")
    else:
        _langsmith_traceable = None
except ImportError:
    _langsmith_traceable = None
    if _LANGSMITH_ENABLED:
        logger.warning(
            "LANGSMITH_API_KEY defini mais langsmith non installe. "
            "pip install langsmith pour activer le tracing."
        )


def traceable(
    run_type: str = "llm",
    name: str | None = None,
    metadata: dict | None = None,
) -> Callable:
    """Decorateur qui trace la fonction dans LangSmith si configure, sinon no-op.

    Args:
        run_type: "llm", "tool", "chain", "retriever" (categorisation LangSmith)
        name: nom du span (defaut: nom de la fonction)
        metadata: dict ajoute a chaque trace (version, model, env, etc.)
    """
    def decorator(fn: Callable) -> Callable:
        if _langsmith_traceable is None:
            return fn
        return _langsmith_traceable(
            run_type=run_type,
            name=name or fn.__name__,
            metadata=metadata or {},
        )(fn)

    return decorator


def is_enabled() -> bool:
    return _langsmith_traceable is not None
