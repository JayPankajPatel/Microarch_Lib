"""cpu_fuzz.py: the list of tests in the chip's memory, and what a log says."""

from __future__ import annotations

import pytest
from cpu_fuzz import TESTS, Fuzzer, findings, fuzz_image


def test_the_list_fills_the_memory_exactly() -> None:
    image = fuzz_image()
    assert len(TESTS) == 24 and len(image) == 512
    # The first test: x3 loaded, lui x1 with 20 random bits, x1 stored, x2 loaded and the end, room for the
    # log. A mask is in front of every 4 half bytes.
    want = "0000002183" + "f000080" + "0b7" + "0001002023" + "0000012103" + "000000"
    assert image.hex()[:46] == want


def test_nothing_uses_x2_before_it_is_loaded() -> None:
    assert TESTS[0].name == "lui" and not TESTS[0].instruction >> 15 & 31


def test_random_parts_are_where_the_masks_say() -> None:
    fuzzer = Fuzzer()
    seen = [next(fuzzer) for _ in range(24 * 200)]
    addi = [t.instruction for t in seen if t.name == "addi"]
    assert len(addi) == 200 and len(set(addi)) > 190
    assert {i & 0xFFFFF for i in addi} == {0x10093}  # addi x1, x2 and any immediate
    assert {i & 0xF for i in (t.instruction for t in seen)} >= {0x3, 0x7, 0xF}
    assert all(t.name != "sub" or t.instruction == 0x403100B3 for t in seen)
    assert len({t.x2 for t in seen}) > 4000


def test_a_log_is_found_again_with_its_time() -> None:
    fuzzer = Fuzzer()
    tests = [next(fuzzer) for _ in range(24 * 40)]
    late = tests[24 * 39 + 3]
    text = bytearray(fuzz_image().hex(), "ascii")
    at = TESTS[3].log_at
    text[at : at + 6] = late.log.encode()
    assert findings(bytes.fromhex(text.decode())) == [late]
    assert late.clocks == pytest.approx(39 * 25_600, abs=6000)


def test_an_untouched_memory_has_no_findings() -> None:
    assert findings(fuzz_image()) == []
