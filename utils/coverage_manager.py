#!/usr/bin/env python3
"""
CoverageManager: Lightweight coverage management utility.

Responsibilities:
- Start/stop coverage sessions
- Analyze a specified input file and export a unified JSON format
- Load existing coverage JSON for consumption by smart strategies

Output JSON schema:
{
  "files": {
    "<absolute_path_to_input.py>": {
      "executed_lines": [int, ...],
      "missing_lines": [int, ...],
      "summary": {"percent": float}
    }
  }
}
"""
from __future__ import annotations

import json
import os
import runpy
from typing import Dict, Any, Optional, Tuple


class CoverageManager:
    def __init__(self):
        self._cov = None
        self._available = self._check_available()

    @staticmethod
    def _check_available() -> bool:
        try:
            import coverage  # type: ignore
            return True
        except Exception:
            return False

    def is_available(self) -> bool:
        return self._available

    def start(self, include_path: Optional[str] = None):
        """Start a coverage session.
        include_path: measure only the specified file (absolute path).
        """
        if not self._available:
            return None
        import coverage  # type: ignore
        if include_path and os.path.isabs(include_path):
            self._cov = coverage.Coverage(data_file=None, include=[include_path])
        else:
            self._cov = coverage.Coverage(data_file=None)
        self._cov.start()
        return self._cov

    def run_file(self, input_file: str):
        """Run the specified Python file within the coverage session (via runpy.run_path)."""
        if not self._cov:
            return
        abs_path = os.path.abspath(input_file)
        try:
            runpy.run_path(abs_path, run_name="__main__")
        except SystemExit:
            # If the script calls sys.exit, do not treat it as an error
            pass
        except Exception:
            # Running the script may fail, but coverage data may still be collected
            pass

    def stop_and_analyze(self, input_file: str) -> Dict[str, Any]:
        """Stop coverage and analyze the specified file, returning standardized JSON data."""
        if not self._cov:
            return {"files": {}}
        abs_path = os.path.abspath(input_file)
        self._cov.stop()
        try:
            filename, statements, excluded, missing, executed = self._cov.analysis2(abs_path)
        except Exception:
            # When analysis fails (e.g., file not executed), return an empty structure
            return {"files": {abs_path: {"executed_lines": [], "missing_lines": [], "summary": {"percent": 0.0}}}}
        total = len(statements) if statements else 0
        exec_count = len(executed) if executed else 0
        percent = (exec_count / total * 100.0) if total > 0 else 0.0
        return {
            "files": {
                abs_path: {
                    "executed_lines": sorted(list(executed)),
                    "missing_lines": sorted(list(missing)),
                    "summary": {"percent": round(percent, 2)}
                }
            }
        }

    @staticmethod
    def save_json(data: Dict[str, Any], output_path: str):
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @staticmethod
    def load_json(path: str) -> Dict[str, Any]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {"files": {}}

    @staticmethod
    def extract_executed_lines(cov_json: Dict[str, Any], input_file: str) -> Optional[Tuple[str, set]]:
        """Extract executed_lines for the specified file from the coverage JSON.
        Returns (abs_path, executed_set) or None.
        """
        if not cov_json or "files" not in cov_json:
            return None
        abs_path = os.path.abspath(input_file)
        file_entry = cov_json["files"].get(abs_path)
        if not file_entry:
            # In some scenarios paths differ; attempt to match by basename in keys
            fname = os.path.basename(abs_path)
            for k, v in cov_json["files"].items():
                if os.path.basename(k) == fname:
                    file_entry = v
                    abs_path = k
                    break
        if not file_entry:
            return None
        executed = set(file_entry.get("executed_lines", []))
        return abs_path, executed
