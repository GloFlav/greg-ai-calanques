"""Fallback LangChain : si l'appel direct Anthropic SDK plante, on passe par LangChain
avec Claude Haiku 5.5 (20x moins cher, plus rapide, qualite acceptable pour un fallback).

Contrat :
- Meme input (list[Observation]) et meme output (dict{briefing, items, security_report})
- Plus simple : pas de prompt caching, pas de function calling natif, on force JSON mode
- Visible dans LangSmith avec `@traceable`

Si ChatAnthropic n'est pas installe (langchain-anthropic manquant), on retourne None
et le pipeline tombera sur le mock dynamique.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import asdict

from src.sources.normalization import Observation
from src.ai.security import sanitize_observation, format_observations_xml, SECURITY_INSTRUCTIONS
from src.ai.validation import validate_analysis
from src.ai.cost import anthropic_cost, CostTracker
from src.ai.tracing import traceable

logger = logging.getLogger("greg.analysis_langchain")


_LANGCHAIN_AVAILABLE = False
try:
    from langchain_anthropic import ChatAnthropic  # type: ignore
    from langchain_core.messages import HumanMessage, SystemMessage  # type: ignore
    _LANGCHAIN_AVAILABLE = True
except ImportError:
    logger.info("langchain-anthropic non installe, fallback LangChain desactive")


FALLBACK_SYSTEM = """Tu es l'assistant IA de Sabrina, responsable de Calanques & Co (conciergerie Marseille, 14 logements).

Produis un dashboard matinal : 8-12 items categorises (urgent/action_jour/suivi/info), tries par urgency_score, avec source_ids obligatoires.

""" + SECURITY_INSTRUCTIONS + """

Reponds UNIQUEMENT en JSON valide avec cette structure stricte :
{
  "briefing": "1-2 phrases pour Sabrina",
  "items": [
    {
      "title": "titre court",
      "category": "urgent|action_jour|suivi|info",
      "urgency_score": 0-100,
      "description": "explication",
      "action_needed": "QUI fait QUOI dans quel delai",
      "logement": "nom logement si pertinent",
      "assignee": "nom personne",
      "source_ids": ["obs_id_1", "obs_id_2"]
    }
  ]
}

Pas de texte hors JSON. Pas de markdown. Debut de reponse = '{', fin = '}'."""


@traceable(run_type="llm", name="greg_analyze_fallback_langchain", metadata={"provider": "langchain", "model": "haiku"})
def analyze_fallback(
    observations: list[Observation],
    cost_tracker: CostTracker | None = None,
) -> dict | None:
    """Fallback LangChain -> Claude Haiku si l'appel principal Sonnet plante.
    Retourne None si LangChain n'est pas dispo (le pipeline bascule sur le mock)."""
    if not _LANGCHAIN_AVAILABLE:
        return None

    sanitized = [sanitize_observation(asdict(o)) for o in observations]
    total_injection = sum(s.injection_signals for s in sanitized)
    total_secrets = sum(s.secrets_redacted for s in sanitized)
    observations_xml = format_observations_xml(sanitized)

    user_prompt = (
        "Observations des 48 dernieres heures de Calanques & Co. "
        "Analyse et produis le dashboard en JSON strict.\n\n" + observations_xml
    )

    llm = ChatAnthropic(
        model="claude-haiku-5-5",
        max_tokens=4000,
        temperature=0,
    )

    t0 = time.time()
    try:
        response = llm.invoke([
            SystemMessage(content=FALLBACK_SYSTEM),
            HumanMessage(content=user_prompt),
        ])
    except Exception as e:
        logger.error(f"Fallback LangChain echoue : {e}")
        return None

    elapsed_ms = int((time.time() - t0) * 1000)
    raw_text = response.content if isinstance(response.content, str) else str(response.content)

    # Extraire le JSON (le modele peut encapsuler dans markdown malgre les instructions)
    m = re.search(r"\{[\s\S]*\}", raw_text)
    if not m:
        logger.error(f"Pas de JSON trouve dans la reponse fallback : {raw_text[:200]}")
        return None
    try:
        raw_result = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        logger.error(f"JSON invalide dans la reponse fallback : {e}")
        return None

    # Cout approximatif (LangChain ne nous donne pas toujours les tokens)
    usage = getattr(response, "usage_metadata", None) or {}
    input_tokens = int(usage.get("input_tokens", 0))
    output_tokens = int(usage.get("output_tokens", 0))
    cost = anthropic_cost("claude-haiku-5-5", input_tokens, output_tokens, 0, 0) if input_tokens else 0

    logger.info(
        f"LangChain fallback Haiku : {input_tokens} in, {output_tokens} out, "
        f"${cost:.4f} USD, {elapsed_ms}ms"
    )
    if cost_tracker and cost:
        cost_tracker.record("langchain_haiku", cost)

    known_source_ids = {o.obs_id for o in observations}
    validated = validate_analysis(raw_result, known_source_ids)
    validated["security_report"] = {
        "injection_signals": total_injection,
        "flagged_sources": [s.obs_id for s in sanitized if s.injection_signals > 0][:10],
        "secrets_redacted": total_secrets,
        "total_observations_scanned": len(sanitized),
    }
    validated["briefing"] = f"[Fallback LangChain Haiku] {validated.get('briefing', '')}"
    return validated
