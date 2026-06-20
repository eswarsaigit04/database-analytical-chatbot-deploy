import os

from agents.llm_calls.llm_config import GREET_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load
import traceback


SYSTEM_PROMPT = load("agents/classification/greeting.txt")


class GreetAgent:
    """
    Agent 2: Handles greetings, small-talk, and capability questions.
    Never touches the database pipeline.
    """

    def run(self, query: str, conversation_history: list) -> str:
        """
        Args:
            query: The user's greeting or small-talk message.
            conversation_history: Multi-turn history for contextual responses.

        Returns:
            A friendly natural-language response string.
        """
        try:
            history_text = "\n".join(
                [f"{m['role'].capitalize()}: {m['content']}" for m in conversation_history[-6:]]
            )
            human_prompt = (
                f"Conversation so far:\n{history_text}\n\nUser: {query}"
                if history_text else f"User: {query}"
            )
            raw_res, _ = call_global_llm(
                model_name=GREET_AGENT_MODEL,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="Greeting"
            )
            response = raw_res.strip()
            logger.info("GreetAgent: Responded to greeting.")
            return response.strip()

        except Exception as e:
            logger.error(f"GreetAgent error: {e}")
            logger.error(traceback.format_exc())
            return "Hello! I'm your AI data assistant. How can I help you today?"
