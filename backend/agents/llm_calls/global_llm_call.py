import sys
import os
import time
import traceback
from typing import Tuple
from dotenv import load_dotenv

_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from agents.llm_calls.llm_config import client, _DEFAULT_MODEL_1, _DEFAULT_MODEL_2
from utils.logger import logger
from utils.token_tracker import get_token_tracker
from utils.token_log import log_tokens, log_llm_call

load_dotenv(dotenv_path=os.path.join(_BACKEND_ROOT, ".env"))

MODELS_CASCADE = [
    _DEFAULT_MODEL_1,
    _DEFAULT_MODEL_2,
]


def call_global_llm(
    model_name: str,
    system_prompt: str,
    human_prompt: str,
    step_name: str = None,
    **kwargs,
) -> Tuple[str, dict]:
    """Execute a global LLM call with token tracking, logging, and a fallback cascade.

    Args:
        model_name: The target LLM model name.
        system_prompt: System context/instructions.
        human_prompt: The user prompt.
        step_name: Name of the pipeline step for logging/tracing.
        **kwargs: Dynamic arguments to be forwarded directly to the client inference body
                  (e.g., temperature, max_tokens, top_p, stream).

    Returns:
        A tuple of (response_content, usage_dict).
    """
    models = []
    if model_name:
        models.append(model_name)
    for m in MODELS_CASCADE:
        if m not in models:
            models.append(m)

    last_error = None
    for current_model in models:
        try:
            logger.info(f"---LLM for step--->>> {step_name} <<< (model: {current_model})")

            sys_chars = len(system_prompt)
            hum_chars = len(human_prompt)
            logger.info(
                f"[llm-send] step={step_name} model={current_model} | "
                f"system_prompt={sys_chars} chars | user_prompt={hum_chars} chars | "
                f"estimated_input≈{(sys_chars + hum_chars) // 4} tokens"
            )

            body = {
                "model": current_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": human_prompt}
                ]
            }

            # Set defaults if not provided by the agent
            temp_kwargs = kwargs.copy()
            temp_kwargs.setdefault("max_tokens", 512)
            temp_kwargs.setdefault("temperature", 1.0)

            body.update(temp_kwargs)

            llm_start_time = time.perf_counter()
            data = client.inference.create_chat_completion(body=body)
            llm_elapsed = time.perf_counter() - llm_start_time
            output = data.get("choices", [{}])[0].get("message", {}).get("content") or ""

            # Check if empty, fallback to reasoning
            if not output.strip():
                reasoning = data.get("choices", [{}])[0].get("message", {}).get("reasoning")
                if reasoning:
                    output = reasoning

            output = output.strip()
            if not output:
                raise Exception("Empty response or reasoning received from model")

            logger.debug(f"---Raw Response---\n{output}")

            raw_usage        = data.get("usage", {}) or {}
            prompt_tokens    = int(raw_usage.get("prompt_tokens",    0) or 0)
            completion_tokens = int(raw_usage.get("completion_tokens", 0) or 0)
            total_tokens     = prompt_tokens + completion_tokens

            # Calculate system and user tokens proportionally based on character length
            total_chars = len(system_prompt) + len(human_prompt)
            if total_chars > 0:
                system_tokens = int(prompt_tokens * len(system_prompt) / total_chars)
                user_tokens   = prompt_tokens - system_tokens
            else:
                system_tokens = 0
                user_tokens   = 0

            usage = {
                "input_tokens":  prompt_tokens,
                "output_tokens": completion_tokens,
                "total_tokens":  total_tokens,
                "model":         current_model,
            }

            # --- Always log token counts and elapsed time (unconditional) ---
            logger.info(
                f"[TOKEN_COUNT] step={step_name!r} | model={current_model} | "
                f"system={system_tokens} | user={user_tokens} | "
                f"input={prompt_tokens} | output={completion_tokens} | total={total_tokens} | "
                f"elapsed={llm_elapsed:.2f}s"
            )

            # --- Always write to persistent CSV + summary ---
            log_tokens(
                step_name=step_name or "unknown",
                model=current_model,
                input_tokens=prompt_tokens,
                output_tokens=completion_tokens,
                system_tokens=system_tokens,
                user_tokens=user_tokens,
            )

            # --- Write full input/output record to llm_calls.log ---
            log_llm_call(
                step_name=step_name or "unknown",
                model=current_model,
                system_prompt=system_prompt,
                human_prompt=human_prompt,
                output=output,
                input_tokens=prompt_tokens,
                output_tokens=completion_tokens,
                system_tokens=system_tokens,
                user_tokens=user_tokens,
            )

            # --- Update thread-local tracker if one is active ---
            try:
                tracker = get_token_tracker()
                if tracker:
                    tracker.add_step(
                        step_name=step_name or "unknown",
                        input_tokens=prompt_tokens,
                        output_tokens=completion_tokens,
                        model=current_model,
                    )
            except Exception as te:
                logger.warning(f"TokenTracker update failed: {te}")

            return output, usage

        except Exception as e:
            logger.warning(f"LLM call failed for model {current_model}: {e}")
            last_error = e

    logger.error("All models in cascade failed.")
    if last_error:
        logger.error(traceback.format_exc())
        raise last_error
    raise Exception("All models in cascade failed.")


def call_llm(
    system_prompt: str,
    human_prompt: str,
    step_name: str = None,
    temperature: float = 1.0,
    max_tokens: int = 512,
    model_name: str = None,
    _usage_out: dict = None,
) -> str:
    """Compatibility wrapper that matches the signature of services/llm_call.py,
    delegating the call directly to call_global_llm.
    """
    from agents.llm_calls.llm_config import _DEFAULT_MODEL_1
    resolved_model = model_name or _DEFAULT_MODEL_1

    output, usage = call_global_llm(
        model_name=resolved_model,
        system_prompt=system_prompt,
        human_prompt=human_prompt,
        step_name=step_name,
        temperature=temperature,
        max_tokens=max_tokens,
    )

    if _usage_out is not None:
        _usage_out.update(usage)

    return output
