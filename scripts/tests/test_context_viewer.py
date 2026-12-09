"""在合成 SQLite 与 transcript 夹具中验证 letsgo:context-viewer 脚本。"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
CV_SCRIPTS = ROOT / "plugins" / "letsgo" / "skills" / "context-viewer" / "scripts"


def _varint(value: int) -> bytes:
    if value < 0:
        value &= (1 << 64) - 1
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _field_varint(num: int, value: int) -> bytes:
    return _varint((num << 3) | 0) + _varint(value)


def _field_bytes(num: int, data: bytes | str) -> bytes:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return _varint((num << 3) | 2) + _varint(len(raw)) + raw


def _build_generation_blob(
    *,
    model_name: str = "Gemini 4 Hydrogen (High)",
    model_enum: int = 1525,
    input_tokens: int = 10000,
    output_tokens: int = 500,
    cache_read_tokens: int = 90000,
    used_tokens: int = 100000,
    max_tokens: int = 500000,
    step_indices: tuple[int, ...] = (0, 1),
    categories: tuple[tuple[str, int], ...] = (
        ("System Prompt", 5000),
        ("Tools", 10000),
        ("Chat Messages", 85000),
    ),
) -> bytes:
    breakdown = b"".join(
        _field_bytes(1, _field_bytes(1, label) + _field_varint(4, tokens))
        for label, tokens in categories
    )
    context_meta = (
        _field_varint(1, used_tokens)
        + _field_bytes(3, breakdown)
        + _field_varint(4, max_tokens)
    )
    start_meta = _field_bytes(10, context_meta)
    usage_meta = (
        _field_varint(2, input_tokens)
        + _field_varint(3, output_tokens)
        + _field_varint(5, cache_read_tokens)
    )
    chat_meta = (
        _field_varint(3, model_enum)
        + _field_bytes(4, usage_meta)
        + _field_bytes(9, start_meta)
        + _field_bytes(21, model_name)
    )
    step_bytes = b"".join(_field_varint(2, idx) for idx in step_indices)
    return _field_bytes(1, chat_meta) + step_bytes


def _build_compaction_payload(summary: str = "compacted summary") -> bytes:
    return _field_bytes(30, _field_bytes(5, summary))


def _create_conv_db(
    db_path: Path,
    generations: list[bytes],
    *,
    compaction_steps: list[tuple[int, int, bytes]] | None = None,
) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE gen_metadata (idx INTEGER, data BLOB, size INTEGER)")
        conn.execute(
            "CREATE TABLE steps (idx INTEGER, step_type INTEGER, status INTEGER, metadata BLOB, step_payload BLOB)"
        )
        for idx, blob in enumerate(generations):
            conn.execute("INSERT INTO gen_metadata (idx, data, size) VALUES (?, ?, ?)", (idx, blob, len(blob)))
        for idx, status, payload in compaction_steps or []:
            conn.execute(
                "INSERT INTO steps (idx, step_type, status, metadata, step_payload) VALUES (?, 23, ?, ?, ?)",
                (idx, status, b"", payload),
            )
        conn.commit()
    finally:
        conn.close()


class ContextViewerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="letsgo-cv-test-")
        self.addCleanup(self.temp.cleanup)
        self.app_data = Path(self.temp.name)

    def _run_cli(self, *args: str, conv_id: str = "conv-main") -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
            "ANTIGRAVITY_APP_DATA_DIR": str(self.app_data),
            "ANTIGRAVITY_CONVERSATION_ID": conv_id,
        }
        return subprocess.run(
            [sys.executable, "-B", str(CV_SCRIPTS / "context_viewer.py"), *args],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_reports_context_compactions_cache_model_and_subagent_summary(self) -> None:
        _create_conv_db(
            self.app_data / "conversations" / "conv-main.db",
            [
                _build_generation_blob(
                    model_name="Gemini 4 Hydrogen (High)",
                    input_tokens=20000,
                    cache_read_tokens=180000,
                    used_tokens=200000,
                    max_tokens=500000,
                    step_indices=(0, 1),
                ),
                _build_generation_blob(
                    model_name="Gemini 4 Hydrogen (High)",
                    input_tokens=10000,
                    cache_read_tokens=90000,
                    used_tokens=100000,
                    max_tokens=500000,
                    step_indices=(3, 4),
                ),
            ],
            compaction_steps=[(2, 3, _build_compaction_payload("summary text"))],
        )
        _create_conv_db(
            self.app_data / "conversations" / "sub-1.db",
            [
                _build_generation_blob(
                    model_name="Gemini 4 Flash",
                    input_tokens=5000,
                    cache_read_tokens=15000,
                    used_tokens=20000,
                    max_tokens=200000,
                    step_indices=(0,),
                )
            ],
        )
        transcript_dir = self.app_data / "brain" / "conv-main" / ".system_generated" / "logs"
        transcript_dir.mkdir(parents=True, exist_ok=True)
        transcript_lines = [
            {
                "step_index": 3,
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {
                        "name": "invoke_subagent",
                        "args": {"Role": '"代码库调研员"', "TypeName": '"research"'},
                    }
                ],
            },
            {
                "step_index": 4,
                "type": "GENERIC",
                "content": 'Created the following subagent:\n{"conversationId": "sub-1"}',
            },
        ]
        (transcript_dir / "transcript.jsonl").write_text(
            "\n".join(json.dumps(item, ensure_ascii=False) for item in transcript_lines) + "\n",
            encoding="utf-8",
        )

        res = self._run_cli("--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["modelName"], "Gemini 4 Hydrogen (High)")
        self.assertEqual(data["contextWindow"]["usedTokens"], 100000)
        self.assertEqual(data["contextWindow"]["maxTokens"], 500000)
        self.assertAlmostEqual(data["contextWindow"]["usedPercent"], 20.0, places=1)
        self.assertEqual(data["compactions"], 1)
        self.assertAlmostEqual(data["cache"]["latestHitPercent"], 90.0, places=1)
        self.assertAlmostEqual(data["cache"]["sessionHitPercent"], 90.0, places=1)
        self.assertEqual(len(data["subagents"]), 1)
        self.assertEqual(data["subagents"][0]["conversationId"], "sub-1")
        self.assertEqual(data["subagents"][0]["role"], "代码库调研员")
        self.assertAlmostEqual(data["subagents"][0]["usedPercent"], 10.0, places=1)

        card = self._run_cli()
        self.assertEqual(card.returncode, 0, card.stderr)
        self.assertIn("Gemini 4 Hydrogen (High)", card.stdout)
        self.assertIn("20.0%", card.stdout)
        self.assertIn("1 次", card.stdout)
        self.assertIn("90.0%", card.stdout)
        self.assertIn("1 个", card.stdout)
        self.assertNotIn("sub-1", card.stdout)

        card_all = self._run_cli("--all")
        self.assertEqual(card_all.returncode, 0, card_all.stderr)
        self.assertIn("代码库调研员", card_all.stdout)
        self.assertIn("10.0%", card_all.stdout)

    def test_transcript_fallback_when_db_missing(self) -> None:
        transcript_dir = self.app_data / "brain" / "conv-fallback" / ".system_generated" / "logs"
        transcript_dir.mkdir(parents=True, exist_ok=True)
        (transcript_dir / "transcript.jsonl").write_text(
            json.dumps(
                {
                    "step_index": 0,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-hydrogen-tiered-high",
                    "input_tokens": 10000,
                    "cache_read_tokens": 30000,
                    "output_tokens": 400,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        res = self._run_cli("--json", conv_id="conv-fallback")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["source"], "transcript")
        self.assertAlmostEqual(data["cache"]["sessionHitPercent"], 75.0, places=1)
        self.assertEqual(data["contextWindow"]["usedTokens"], 40000)


if __name__ == "__main__":
    unittest.main()
