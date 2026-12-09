"""共享遥测解码模块 telemetry_pb.py 的双模式单元测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
SHARED_SCRIPTS = ROOT / "plugins" / "letsgo" / "skills" / "letsgo" / "scripts"
if str(SHARED_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SHARED_SCRIPTS))

import telemetry_pb  # noqa: E402


def _varint(val: int) -> bytes:
    out = bytearray()
    while True:
        b = val & 0x7F
        val >>= 7
        if val:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _fvar(num: int, val: int) -> bytes:
    return _varint((num << 3) | 0) + _varint(val)


def _fbytes(num: int, data: bytes | str) -> bytes:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return _varint((num << 3) | 2) + _varint(len(raw)) + raw


class TelemetryPbTests(unittest.TestCase):
    def _sample_blob(self) -> bytes:
        sys_prompt_grp = _fbytes(1, "System Prompt") + _fvar(4, 1500) + _fbytes(
            5, _fbytes(1, "skills") + _fvar(3, 400)
        )
        tools_grp = _fbytes(1, "Tools") + _fvar(4, 2500)
        breakdown = _fbytes(1, sys_prompt_grp) + _fbytes(1, tools_grp)
        ctx = _fvar(1, 4000) + _fvar(4, 100000) + _fbytes(3, breakdown)
        start = _fbytes(10, ctx)
        usage = _fvar(2, 1200) + _fvar(3, 300) + _fvar(5, 2800)
        chat = _fvar(3, 1525) + _fbytes(4, usage) + _fbytes(9, start)
        return _fbytes(1, chat) + _fvar(2, 7)

    def test_decode_generation_split_system_skills_and_enum_fallback(self) -> None:
        blob = self._sample_blob()
        cv = telemetry_pb.decode_generation(blob, split_system_skills=True)
        self.assertEqual(cv["modelEnum"], 1525)
        self.assertEqual(cv["modelName"], telemetry_pb.KNOWN_MODEL_ENUMS[1525])
        self.assertEqual(cv["providerInputTokens"], 4000)
        self.assertEqual(cv["stepIndices"], [7])
        self.assertEqual(
            cv["context"]["categories"],
            [
                {"label": "System Prompt", "tokens": 1100},
                {"label": "Skills", "tokens": 400},
                {"label": "Tools", "tokens": 2500},
            ],
        )

    def test_decode_generation_compact_map_for_tune_ai(self) -> None:
        blob = self._sample_blob()
        ta = telemetry_pb.decode_generation(blob, split_system_skills=False)
        self.assertEqual(ta["modelName"], telemetry_pb.KNOWN_MODEL_ENUMS[1525])
        self.assertEqual(ta["usedTokens"], 4000)
        self.assertEqual(ta["maxTokens"], 100000)
        self.assertEqual(ta["categories"], {"System Prompt": 1500, "Tools": 2500})


if __name__ == "__main__":
    unittest.main()
