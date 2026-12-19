from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import llm
from .prompts import CODE_QUIZ_SYSTEM

BLOCKED_TOKENS = (
    "subprocess",
    "os.system",
    "os.popen",
    "shutil",
    "socket",
    "ctypes",
    "__import__",
    "eval(",
    "exec(",
    "open(",
)


class Plugin:
    name = "plugin"
    version = "0.1.0"
    description = ""

    def manifest(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
        }

    def generate(
        self,
        topic: str,
        context: str = "",
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError

    def grade(self, exercise: Dict[str, Any], code: str) -> Dict[str, Any]:
        raise NotImplementedError


class CodeQuizPlugin(Plugin):
    name = "code_quiz"
    version = "0.1.0"
    description = "代码习题插件：生成 Python 编程题，并在本地受限子进程中执行判分"

    def generate(
        self,
        topic: str,
        context: str = "",
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        system = CODE_QUIZ_SYSTEM.replace("{topic}", topic).replace(
            "{context}", context or "（无资料片段，可基于通用 Python 知识出题）"
        )
        raw = llm.chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": f"请为主题「{topic}」生成一道代码习题，只输出 JSON。"},
            ],
            provider=provider,
            model=model,
            temperature=0.5,
            json_mode=True,
        )
        data = llm.parse_json(raw)
        exercise = data.get("exercise") if isinstance(data, dict) else None
        if not isinstance(exercise, dict):
            exercise = data if isinstance(data, dict) else {}
        stem = str(exercise.get("stem") or "").strip()
        cases = exercise.get("test_cases") or []
        cleaned_cases: List[Dict[str, str]] = []
        if isinstance(cases, list):
            for case in cases[:5]:
                if not isinstance(case, dict):
                    continue
                cleaned_cases.append(
                    {
                        "stdin": str(case.get("stdin") or ""),
                        "expected": str(case.get("expected") or ""),
                        "note": str(case.get("note") or ""),
                    }
                )
        if not stem or not cleaned_cases:
            raise llm.LLMError("代码习题生成失败：缺少题干或测试用例")
        return {
            "plugin": self.name,
            "stem": stem,
            "language": "python",
            "starter_code": str(exercise.get("starter_code") or ""),
            "test_cases": cleaned_cases,
            "hint": str(exercise.get("hint") or ""),
        }

    def grade(self, exercise: Dict[str, Any], code: str) -> Dict[str, Any]:
        if (exercise.get("language") or "python") != "python":
            raise ValueError("当前插件仅支持 Python")
        source = code or ""
        lowered = source.lower()
        for token in BLOCKED_TOKENS:
            if token in lowered:
                raise ValueError(f"代码包含受限调用：{token}")
        cases = exercise.get("test_cases") or []
        if not isinstance(cases, list) or not cases:
            raise ValueError("习题缺少测试用例")
        if not source.strip():
            raise ValueError("请先填写代码")

        results: List[Dict[str, Any]] = []
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        with tempfile.TemporaryDirectory(prefix="trae_code_") as tmp:
            script = Path(tmp) / "main.py"
            script.write_text(source, encoding="utf-8")
            for index, case in enumerate(cases, start=1):
                stdin = str(case.get("stdin") or "")
                expected = str(case.get("expected") or "").strip()
                try:
                    proc = subprocess.run(
                        [sys.executable, "-I", str(script)],
                        input=stdin,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        capture_output=True,
                        timeout=5,
                        cwd=tmp,
                        env=env,
                    )
                    actual = (proc.stdout or "").strip()
                    passed = actual == expected
                    results.append(
                        {
                            "case": index,
                            "passed": passed,
                            "expected": expected[:300],
                            "actual": actual[:300],
                            "stderr": (proc.stderr or "")[:300],
                        }
                    )
                except subprocess.TimeoutExpired:
                    results.append(
                        {
                            "case": index,
                            "passed": False,
                            "expected": expected[:300],
                            "actual": "",
                            "stderr": "运行超时（>5 秒）",
                        }
                    )
        passed_count = sum(1 for item in results if item["passed"])
        total = len(results)
        score = round(passed_count / total, 3) if total else 0.0
        return {
            "plugin": self.name,
            "score": score,
            "passed": passed_count,
            "total": total,
            "results": results,
            "feedback": f"通过 {passed_count}/{total} 个测试用例",
        }


_PLUGINS: Dict[str, Plugin] = {}


def register(plugin: Plugin) -> None:
    _PLUGINS[plugin.name] = plugin


def list_plugins() -> List[Dict[str, Any]]:
    return [plugin.manifest() for plugin in _PLUGINS.values()]


def get_plugin(name: str) -> Optional[Plugin]:
    return _PLUGINS.get(name)


register(CodeQuizPlugin())
