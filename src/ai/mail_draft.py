"""Generation de drafts de relance client/fournisseur a partir d'un item.

Important : ces drafts sont uniquement PREPARES et presentes a Sabrina pour
revue. Aucun envoi reel. Confirmation humaine obligatoire avant action.
"""

import logging
import time
import html
import anthropic

from src.ai.cost import anthropic_cost, CostTracker
from src.ai.security import SECURITY_INSTRUCTIONS


logger = logging.getLogger("greg.mail_draft")


_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


DRAFT_SYSTEM = (
    "Tu rediges un draft de mail court et professionnel pour Sabrina de Calanques & Co, "
    "conciergerie de 14 logements a Marseille.\n\n"
    "Regles :\n"
    "- Francais, ton courtois mais direct.\n"
    "- Signe par 'Sabrina, Calanques & Co'.\n"
    "- 5-8 lignes maximum.\n"
    "- Ne fais AUCUN engagement sans fondement (dates, prix, promesses).\n"
    "- Si tu manques d'info, laisse un placeholder [a completer par Sabrina].\n"
    "- Objet du mail clair et concret.\n\n"
    "IMPORTANT : ce mail sera REVU et ENVOYE par Sabrina elle-meme. Jamais d'envoi automatique.\n\n"
    + SECURITY_INSTRUCTIONS
)


DRAFT_TOOL = {
    "name": "draft_email",
    "description": "Produit un draft de mail (objet + corps) pour un item donne.",
    "input_schema": {
        "type": "object",
        "properties": {
            "to_suggested": {
                "type": "string",
                "description": "Destinataire suggere (nom ou role), sinon chaine vide.",
            },
            "subject": {"type": "string", "description": "Objet du mail."},
            "body": {"type": "string", "description": "Corps du mail en texte brut."},
            "requires_confirmation": {
                "type": "boolean",
                "description": "true si le mail touche a de l'argent, un engagement contractuel, "
                               "ou une info sensible : Sabrina doit lire 2 fois avant envoi.",
            },
        },
        "required": ["subject", "body", "requires_confirmation"],
    },
}


def generate_draft(item: dict, context_sources: list[dict] | None = None,
                   model: str = "claude-haiku-5-5",
                   cost_tracker: CostTracker | None = None) -> dict:
    """Genere un draft de mail pour un item du dashboard.

    Haiku par defaut : draft de mail court, Sonnet overkill ici.
    """
    client = _get_client()

    sources_txt = ""
    if context_sources:
        lines = []
        for s in context_sources[:5]:
            txt = html.escape((s.get("text") or "")[:400])
            lines.append(
                f"<source type=\"{s.get('source_type', 'unknown')}\" "
                f"file=\"{s.get('source_file', '')}\">{txt}</source>"
            )
        sources_txt = "<sources>\n" + "\n".join(lines) + "\n</sources>"

    user_message = (
        f"Item du dashboard :\n"
        f"- Titre : {item.get('title', '')}\n"
        f"- Categorie : {item.get('category', '')}\n"
        f"- Description : {item.get('description', '')}\n"
        f"- Action a faire : {item.get('action_needed', '')}\n"
        f"- Logement : {item.get('logement', '')}\n"
        f"- Personne a contacter : {item.get('assignee', '')}\n\n"
        f"{sources_txt}\n\n"
        f"Redige un draft de mail que Sabrina pourra relire et envoyer elle-meme. "
        f"Appelle draft_email."
    )

    t0 = time.time()
    try:
        response = client.messages.create(
            model=model,
            max_tokens=1200,
            system=DRAFT_SYSTEM,
            tools=[DRAFT_TOOL],
            tool_choice={"type": "tool", "name": "draft_email"},
            messages=[{"role": "user", "content": user_message}],
        )
    except anthropic.APIError as e:
        logger.error(f"Erreur draft Anthropic : {e}")
        return {
            "subject": "[Erreur generation]",
            "body": f"Impossible de generer le draft : {e}",
            "requires_confirmation": True,
            "error": str(e),
        }

    elapsed_ms = int((time.time() - t0) * 1000)
    usage = response.usage
    cost = anthropic_cost(model, usage.input_tokens, usage.output_tokens)
    logger.info(
        f"Draft mail genere : {usage.input_tokens} in, {usage.output_tokens} out, "
        f"${cost:.4f}, {elapsed_ms}ms"
    )
    if cost_tracker:
        cost_tracker.record("anthropic_draft", cost)

    for block in response.content:
        if block.type == "tool_use" and block.name == "draft_email":
            draft = dict(block.input)
            # Jamais envoye automatiquement : on signale clairement
            draft["status"] = "pending_review"
            draft["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            return draft

    return {
        "subject": "",
        "body": "",
        "requires_confirmation": True,
        "status": "pending_review",
    }
