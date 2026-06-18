import os
import json
from typing import Dict, Any

from agents.llm_calls.llm_config import CLASSIFICATION_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load
import traceback


SYSTEM_PROMPT = load("agent_prompts/routing/classify.txt")


class ClassificationAgent:
    """
    Agent 1: Classifies whether the user message is a greeting/small-talk
    or a database-related query.
    """

    @staticmethod
    def _is_gibberish(query: str) -> bool:
        """
        Returns True for gibberish or random character sequences.

        Three independent checks — any one triggers OUT_OF_SCOPE:
          1. No alphabetic characters at all.
          2. Vowel ratio < 20% for a single token, or < 10% for multi-word input.
             (Normal English prose sits around 35-40%.)
          3. A consecutive-consonant run of 6+ letters (impossible in any real word).
        """
        text = query.strip()
        if not text:
            return True

        letters = [c.lower() for c in text if c.isalpha()]
        if not letters:
            return True

        VOWELS = set("aeiou")
        vowel_ratio = sum(1 for c in letters if c in VOWELS) / len(letters)
        single_word = len(text.split()) == 1

        if single_word and vowel_ratio < 0.20:
            return True
        if not single_word and vowel_ratio < 0.10:
            return True

        # Consecutive consonant run ≥ 6 → impossible in any real word
        max_run = run = 0
        for c in text.lower():
            if c.isalpha() and c not in VOWELS:
                run += 1
                max_run = max(max_run, run)
            else:
                run = 0
        if max_run >= 6:
            return True

        return False

    def run(self, query: str, conversation_history: list) -> str:
        """
        Args:
            query: The current user message.
            conversation_history: List of {role, content} dicts (last N turns).

        Returns:
            "GREET", "DB_QUERY", or "OUT_OF_SCOPE"
        """
        if self._is_gibberish(query):
            logger.info(f"ClassificationAgent: '{query[:60]}' → OUT_OF_SCOPE (gibberish)")
            return "OUT_OF_SCOPE"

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

            if "GREET" in result:
                return "GREET"
            if "OUT_OF_SCOPE" in result:
                return "OUT_OF_SCOPE"
            return "DB_QUERY"

        except Exception as e:
            logger.error(f"ClassificationAgent error: {e}")
            logger.error(traceback.format_exc())
            return "DB_QUERY"  # safe fallback


# ---------------------------------------------------------------------------
# Classification system prompt for document/KB queries
# ---------------------------------------------------------------------------

_DOC_CLASSIFICATION_SYSTEM_PROMPT = load("agent_prompts/routing/classify_doc.txt").strip()


class DocQueryClassifierAgent:
    """
    Classifies a document-attached or KB pool query into type and complexity.
    Falls back to keyword heuristics if the LLM call fails.
    Returns: {"type": str, "complexity": str, "requires_broad": bool}
    """

    _VALID_TYPES = {"summary", "search", "analysis", "extraction", "explanation", "qa", "general"}
    _VALID_CX    = {"simple", "medium", "complex"}

    def run(self, query: str) -> Dict[str, Any]:
        try:
            # pyrefly: ignore [missing-import]
            from agents.llm_calls.rag_llm_call import call_llm
        
            raw = call_llm(
                system_prompt=_DOC_CLASSIFICATION_SYSTEM_PROMPT,
                human_prompt=f"Query: {query}",
                step_name="DocQueryClassifier",
                max_tokens=64,
            ).strip()
        
            # Strip any accidental markdown fences
            if raw.startswith("```"):
                raw = raw.split("```")[1].strip()
                if raw.startswith("json"):
                    raw = raw[4:].strip()
        
            parsed     = json.loads(raw)
            qtype      = str(parsed.get("type",       "general")).lower()
            complexity = str(parsed.get("complexity", "simple")).lower()
            qtype      = qtype      if qtype      in self._VALID_TYPES else "general"
            complexity = complexity if complexity in self._VALID_CX    else "simple"
            logger.info(f"DocQueryClassifierAgent: type={qtype} complexity={complexity}")
        
        except Exception as e:
            logger.warning(f"DocQueryClassifierAgent LLM failed ({e}), using keyword fallback")
            qtype, complexity = self._keyword_fallback(query)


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
