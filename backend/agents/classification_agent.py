import os

from agents.llm_calls.llm_config import CLASSIFICATION_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load
import traceback


SYSTEM_PROMPT = load("agents/classification/intent_classifier.txt")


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



# Example Usage:
if __name__ == "__main__":
    agent = ClassificationAgent()
    result = agent.run("Hello, how are you?", [])
    logger.info(f"ClassificationAgent: '{result}'")
