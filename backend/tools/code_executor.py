import sys
import subprocess
import importlib.metadata
from pathlib import Path
from typing import List, Tuple
import traceback
from utils.logger import logger

class CodeExecutor:
    """
    Utility for installing dependencies and executing generated Python code in an isolated environment.
    """
    @staticmethod
    def install_missing_modules(packages: List[str]) -> Tuple[bool, str]:
        messages = []
        all_success = True
        for pkg in packages:
            if not pkg: continue
            try:
                importlib.metadata.version(pkg)
                messages.append(f"Module {pkg} already installed.")
                logger.debug(f"Module {pkg} already installed.")
            except importlib.metadata.PackageNotFoundError:
                try:
                    logger.info(f"Installing missing module: {pkg}")
                    result = subprocess.run(
                        [sys.executable, "-m", "pip", "install", pkg],
                        capture_output=True,
                        text=True,
                        timeout=300
                    )
                    if result.returncode == 0:
                        messages.append(f"Successfully installed {pkg}")
                        logger.info(f"Successfully installed {pkg}")
                    else:
                        all_success = False
                        messages.append(f"Failed to install {pkg}: {result.stderr}")
                        logger.error(f"Failed to install {pkg}: {result.stderr}")
                except Exception as e:
                    all_success = False
                    messages.append(f"Error installing {pkg}: {str(e)}")
                    logger.error(f"Error installing {pkg}: {str(e)}")
                    logger.error(traceback.format_exc())
        return all_success, "\n".join(messages)

    @staticmethod
    def execute(code: str, packages: List[str], working_dir: str) -> Tuple[bool, str, str]:
        """
        Executes the provided Python code in the specified working directory.
        """
        working_path = Path(working_dir).resolve()
        working_path.mkdir(parents=True, exist_ok=True)

        # Install dependencies
        if packages:
            success, msg = CodeExecutor.install_missing_modules(packages)
            if not success:
                return False, f"Dependency installation failed:\n{msg}", ""

        # Write code to file
        code_file = working_path / "analysis_script.py"
        code_file.write_text(code, encoding="utf-8")

        # Execute with absolute path + cwd parameter — no os.chdir() so concurrent calls are thread-safe
        try:
            logger.debug(f"Running script: {code_file}")
            result = subprocess.run(
                [sys.executable, str(code_file)],
                capture_output=True,
                text=True,
                timeout=600,
                cwd=str(working_path),
            )
            if result.returncode == 0:
                logger.info(f"Code executed successfully: {code_file.name}")
                return True, "Code executed successfully!", result.stdout
            else:
                stderr_snippet = (result.stderr or "")[:600]
                logger.error(
                    f"Code execution failed (rc={result.returncode}): {code_file}\n"
                    f"STDERR: {stderr_snippet}"
                )
                return False, f"Execution failed:\n{result.stderr}\n{result.stdout}", result.stdout
        except Exception as e:
            logger.error(f"Unexpected error during code execution: {str(e)}")
            logger.error(traceback.format_exc())
            return False, f"Unexpected error during execution: {str(e)}", ""
