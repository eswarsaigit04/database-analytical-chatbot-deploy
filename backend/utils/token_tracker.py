import os
import json
import threading
from datetime import datetime

# Thread-local storage for the active tracker
_thread_local = threading.local()

def get_token_tracker():
    """Returns the active TokenTracker for the current thread, if any."""
    return getattr(_thread_local, 'token_tracker', None)

class TokenTracker:
    """
    Utility to accumulate token usage data for a single query/session.
    """
    def __init__(self, session_id, query):
        self.session_id = session_id
        self.query = query
        self.start_time = datetime.now()
        self.steps = []
        self.total_input_tokens = 0
        self.total_output_tokens = 0

    def add_step(self, step_name, input_tokens, output_tokens, model):
        """Records token usage for a single step/agent call."""
        self.steps.append({
            "step": step_name,
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "timestamp": datetime.now().isoformat()
        })
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens

        try:
            from utils.token_log import log_tokens
            log_tokens(
                step_name=step_name,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                session_id=self.session_id,
            )
        except Exception:
            pass

    def save(self, folder="token_traces"):
        """Saves the accumulated trace to a JSON file."""
        if not os.path.exists(folder):
            os.makedirs(folder)

        # Create a safe filename using timestamp and session ID
        timestamp = self.start_time.strftime('%Y%m%d_%H%M%S')
        filename = f"trace_{self.session_id}_{timestamp}.json"
        filepath = os.path.join(folder, filename)

        data = {
            "session_id": self.session_id,
            "query": self.query,
            "start_time": self.start_time.isoformat(),
            "end_time": datetime.now().isoformat(),
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "steps": self.steps
        }

        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            return filepath
        except Exception as e:
            from utils.logger import logger
            logger.error(f"TokenTracker: Failed to save trace to {filepath}: {e}")
            return None

    def __enter__(self):
        _thread_local.token_tracker = self
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        _thread_local.token_tracker = None
