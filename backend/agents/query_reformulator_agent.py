import os

from agents.llm_calls.llm_config import QUERY_REFORMULATOR_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load
import traceback

SYSTEM_PROMPT = load("agent_prompts/query/reformulate.txt")

class QueryReformulationAgent:
    """
    Agent 1.5: Rewrites a follow-up query into a standalone query using conversation history.
    """

    def run(self, query: str, conversation_history: list) -> str:
        """
        Args:
            query: The original user question.
            conversation_history: List of {role, content} dicts.

        Returns:
            The reformulated standalone query.
        """
        try:
            if not conversation_history:
                return query.strip()

            # Provide recent context (last 6 messages)
            recent = conversation_history[-6:]
            history_text = "\n".join(
                [f"{m['role'].capitalize()}: {m['content']}" for m in recent]
            )

            human_prompt = (
                f"Conversation History:\n{history_text}\n\n"
                f"New Query: {query}\n\n"
                f"Rewritten Query:"
            )

            raw_res, _ = call_global_llm(
                model_name=QUERY_REFORMULATOR_AGENT_MODEL,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="Query Reformulation"
            )
            result = raw_res.strip()

            # Fallback if the LLM fails to return something reasonable
            if not result or len(result) < 2:
                logger.warning(f"QueryReformulatorAgent: LLM returned empty/short result. Falling back to original query.")
                return query.strip()

            logger.info(f"QueryReformulatorAgent:\nOriginal: '{query}'\nRewritten: '{result}'")
            return result

        except Exception as e:
            logger.error(f"QueryReformulatorAgent error: {e}")
            logger.error(traceback.format_exc())
            return query.strip()  # Safe fallback

# Example Usage:
if __name__ == "__main__":
    agent = QueryReformulationAgent()
    history = [
        {"role": "user", "content": "How many open matters do we have?"},
        {"role": "assistant", "content": "There are 42 open matters."}
    ]
    res = agent.run("What about closed ones?", history)
    print("Rewritten:", res)
