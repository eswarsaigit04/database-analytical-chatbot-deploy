import pandas as pd
from pathlib import Path
from utils.logger import logger
import traceback
from typing import List, Dict


class CSVWriterTool:
    """
    Tool: Writes SQL result rows to a CSV file in the session working directory.
    Used before Python analysis code generation so the LLM knows the exact file path.
    """

    def run(
        self,
        results: List[Dict],
        working_dir: str,
        filename: str = "raw_data.csv"
    ) -> str:
        """
        Args:
            results: List of row dicts from SQL execution.
            working_dir: Session-scoped directory path.
            filename: Output filename (default: raw_data.csv).

        Returns:
            Absolute path string to the written CSV file.

        Raises:
            Exception if writing fails.
        """
        try:
            path = Path(working_dir).resolve()
            path.mkdir(parents=True, exist_ok=True)

            csv_path = path / filename
            df = pd.DataFrame(results)
            df.to_csv(csv_path, index=False)

            logger.info(f"CSVWriterTool: Wrote {len(df)} rows to {csv_path}")
            return str(csv_path)

        except Exception as e:
            logger.error(f"CSVWriterTool error: {e}")
            logger.error(traceback.format_exc())
            raise
