import os
import json
from typing import Dict, Any

from agents.llm_calls.llm_config import CLASSIFICATION_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback


SYSTEM_PROMPT = """
You are a query intent classifier for an AI data assistant.

Classify the user's message into EXACTLY one of:
- GREET  : greetings, small talk, "hi", "hello", "what can you do?", "help", "thanks", "bye"
- DB_QUERY: any request involving data, counts, lists, charts, analysis, SQL, tables, reports

Rules:
- When in doubt, choose DB_QUERY
- Return ONLY the word: GREET or DB_QUERY (nothing else)
"""


class ClassificationAgent:
    """
    Agent 1: Classifies whether the user message is a greeting/small-talk
    or a database-related query.
    """

    def run(self, query: str, conversation_history: list) -> str:
        """
        Args:
            query: The current user message.
            conversation_history: List of {role, content} dicts (last N turns).

        Returns:
            "GREET" or "DB_QUERY"
        """
        try:
            # Provide recent context so the model understands follow-up messages
            recent = conversation_history[-4:] if conversation_history else []
            history_text = "\n".join(
                [f"{m['role'].capitalize()}: {m['content']}" for m in recent]
            )

            human_prompt = (
                f"Recent conversation:\n{history_text}\n\n"
                f"New message: {query}"
            ) if history_text else f"Message: {query}"

            raw_res, _ = call_global_llm(
                model_name=CLASSIFICATION_AGENT_MODEL,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="Classification"
            )
            result = raw_res.strip().upper()
            logger.info(f"ClassificationAgent: '{query[:60]}' → {result}")

            return "GREET" if "GREET" in result else "DB_QUERY"

        except Exception as e:
            logger.error(f"ClassificationAgent error: {e}")
            logger.error(traceback.format_exc())
            return "DB_QUERY"  # safe fallback


# ---------------------------------------------------------------------------
# Classification system prompt for document/KB queries
# ---------------------------------------------------------------------------

_DOC_CLASSIFICATION_SYSTEM_PROMPT = """\
You are a document query classifier.

Classify the user query and return ONLY a JSON object with two fields:
{"type": "...", "complexity": "..."}

type — one of:
  summary     : wants an overview or summary
  search      : wants to find or locate specific information
  analysis    : deep analysis, comparison, trends, patterns
  extraction  : pull specific data — lists, tables, dates, names, numbers
  explanation : wants something explained (how / why)
  qa          : factual question expecting a specific answer
  general     : anything else

complexity — one of:
  simple  : short, direct, single-intent query
  medium  : multi-part or moderately nuanced
  complex : multi-step, comparative, or deeply analytical

Return ONLY the JSON. No markdown, no explanation.""".strip()


class DocQueryClassifierAgent:
    """
    Classifies a document-attached or KB pool query into type and complexity.
    Falls back to keyword heuristics if the LLM call fails.
    Returns: {"type": str, "complexity": str, "requires_broad": bool}
    """

    _VALID_TYPES = {"summary", "search", "analysis", "extraction", "explanation", "qa", "general"}
    _VALID_CX    = {"simple", "medium", "complex"}

    def run(self, query: str) -> Dict[str, Any]:
        # try:
        #     from agents.llm_calls.rag_llm_call import call_llm
        #
        #     raw = call_llm(
        #         system_prompt=_DOC_CLASSIFICATION_SYSTEM_PROMPT,
        #         human_prompt=f"Query: {query}",
        #         step_name="DocQueryClassifier",
        #         max_tokens=64,
        #     ).strip()
        #
        #     # Strip any accidental markdown fences
        #     if raw.startswith("```"):
        #         raw = raw.split("```")[1].strip()
        #         if raw.startswith("json"):
        #             raw = raw[4:].strip()
        #
        #     parsed     = json.loads(raw)
        #     qtype      = str(parsed.get("type",       "general")).lower()
        #     complexity = str(parsed.get("complexity", "simple")).lower()
        #     qtype      = qtype      if qtype      in self._VALID_TYPES else "general"
        #     complexity = complexity if complexity in self._VALID_CX    else "simple"
        #     logger.info(f"DocQueryClassifierAgent: type={qtype} complexity={complexity}")
        #
        # except Exception as e:
        #     logger.warning(f"DocQueryClassifierAgent LLM failed ({e}), using keyword fallback")
        #     qtype, complexity = self._keyword_fallback(query)

        qtype = "qa"
        complexity = "simple"

        return {
            "type":           qtype,
            "complexity":     complexity,
            "requires_broad": qtype in ("search", "extraction"),
        }

    @staticmethod
    def _keyword_fallback(query: str) -> tuple:
        """Simple keyword-based fallback when the LLM is unavailable."""
        q = query.lower()

        if any(w in q for w in ("summary", "summarize", "overview", "about")):
            qtype = "summary"
        elif any(w in q for w in ("find", "search", "locate", "where")):
            qtype = "search"
        elif any(w in q for w in ("analyze", "analysis", "compare", "contrast")):
            qtype = "analysis"
        elif any(w in q for w in ("extract", "list", "identify", "what are")):
            qtype = "extraction"
        elif any(w in q for w in ("explain", "how", "why", "describe")):
            qtype = "explanation"
        else:
            qtype = "general"

        if len(query.split()) > 10:
            complexity = "complex"
        elif any(w in q for w in ("and", "or", "but", "however", "also", "additionally")):
            complexity = "medium"
        else:
            complexity = "simple"

        return qtype, complexity


# Example Usage:
if __name__ == "__main__":
    agent = ClassificationAgent()
    result = agent.run("Hello, how are you?", [])
    logger.info(f"ClassificationAgent: '{result}'")

    doc_agent = DocQueryClassifierAgent()
    doc_result = doc_agent.run("Can you summarize the attached report?")
    logger.info(f"DocQueryClassifierAgent: {doc_result}")
