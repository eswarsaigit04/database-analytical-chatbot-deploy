import os

from agents.llm_calls.llm_config import QUERY_REFORMULATOR_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback

SYSTEM_PROMPT = """
You are an expert Query Reformulator for a data assistant.

Given the conversation history and a new user query, your job is to rewrite the new query so that it is a COMPLETE, STANDALONE question that can be understood without the conversation history.

Rules:
1. If the new query is already standalone and does not refer to past context (e.g., pronouns like "it", "those", or phrases like "what about", "for just last month"), return it exactly as is.
2. If the new query is a follow-up, combine the context from the history with the new query to make a standalone query.
3. NEVER answer the question. ONLY output the rewritten query.
4. Do not include quotes, markdown formatting, or conversational filler like "Here is the query:". Just the raw text.

Examples:
History:
User: How many invoices do we have?
Assistant: You have 150 invoices.
New Query: What about just for Acme Corp?
Rewritten Query: How many invoices do we have for Acme Corp?

History:
User: Show sales in California
Assistant: Here are the sales in California.
New Query: Break it down by city
Rewritten Query: Show sales in California broken down by city

History:
User: What is the highest paying client?
Assistant: The highest paying client is Globex.
New Query: Show me their contact email
Rewritten Query: Show me the contact email for the highest paying client, Globex
"""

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
