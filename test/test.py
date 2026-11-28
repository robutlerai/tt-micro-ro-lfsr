# SPDX-FileCopyrightText: © 2026 Robutler
# SPDX-License-Identifier: Apache-2.0

import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

GL = os.environ.get("GATES") == "yes"

POLY_TAPS = (15, 13, 12, 10)  # LFSR: x^16 + x^14 + x^13 + x^11 + 1
MISR_TAPS = (7, 5, 4, 3)  # MISR: x^8 + x^6 + x^5 + x^4 + 1
SEED = 0xACE1


def fb(v, taps=POLY_TAPS):
    b = 0
    for t in taps:
        b ^= (v >> t) & 1
    return b


def model(steps):
    """Reference LFSR and MISR after `steps` steps from reset."""
    lfsr, misr = SEED, 0
    for _ in range(steps):
        lfsr, misr = (((lfsr << 1) & 0xFFFF) | fb(lfsr)), ((((misr << 1) & 0xFF) | fb(misr, MISR_TAPS)) ^ (lfsr & 0xFF) ^ (lfsr >> 8))
    return lfsr, misr


def ui(mode=0, hi=0, ro_en=0, step=0):
    return (mode & 3) | (hi << 2) | (ro_en << 3) | (step << 4)


async def read16(dut, mode):
    dut.ui_in.value = ui(mode=mode, hi=0)
    await Timer(1, unit="ns")
    lo = int(dut.uo_out.value)
    dut.ui_in.value = ui(mode=mode, hi=1)
    await Timer(1, unit="ns")
    return (int(dut.uo_out.value) << 8) | lo


async def read8(dut, mode):
    dut.ui_in.value = ui(mode=mode)
    await Timer(1, unit="ns")
    return int(dut.uo_out.value)


async def reset(dut):
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())  # 10 MHz
    dut.ui_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 1)


@cocotb.test()
async def test_id_and_reset(dut):
    await reset(dut)
    dut.ui_in.value = ui(mode=3)
    await Timer(1, unit="ns")
    assert int(dut.uo_out.value) & 0x7F == 0x2A
    assert await read16(dut, 1) == SEED
    assert await read8(dut, 2) == 0
    assert await read8(dut, 0) == 0


@cocotb.test()
async def test_lfsr_misr(dut):
    await reset(dut)
    done = 0
    for n in (1, 10, 100, 1000):
        assert n < 2 or model(n)[1] != 0, "the MISR must not cancel against the LFSR"
        dut.ui_in.value = ui(mode=1, step=1)
        await ClockCycles(dut.clk, n - done)
        dut.ui_in.value = ui(mode=1, step=0)
        await ClockCycles(dut.clk, 1)
        done = n
        lfsr, misr = model(n)
        got_l, got_m = await read16(dut, 1), await read8(dut, 2)
        dut._log.info(f"after {n} steps: LFSR {got_l:04X} (want {lfsr:04X}), MISR {got_m:02X} (want {misr:02X})")
        assert got_l == lfsr
        assert got_m == misr
    # Holding step low freezes both
    await ClockCycles(dut.clk, 20)
    assert await read16(dut, 1) == model(1000)[0]


@cocotb.test()
async def test_ring_oscillator(dut):
    await reset(dut)
    assert await read8(dut, 0) == 0
    if GL:
        # The sky130 gate models give combinational cells zero delay, so an enabled ring is a zero-delay loop that
        # never lets simulated time advance. At gate level, check only that the stopped ring and its counter rest;
        # the running ring is checked in the RTL test (delay model) and measured on silicon.
        await Timer(5, unit="us")
        assert await read8(dut, 0) == 0
        dut.ui_in.value = ui(mode=3)
        await Timer(1, unit="ns")
        assert int(dut.uo_out.value) == 0x2A  # divided output low, ID 0x2A
        return
    # Run the oscillator for 20 us, stop it, read the count of (oscillator / 64) edges
    dut.ui_in.value = ui(mode=0, ro_en=1)
    await Timer(20, unit="us")
    dut.ui_in.value = ui(mode=0, ro_en=0)
    await Timer(1, unit="us")
    c1 = await read8(dut, 0)
    dut._log.info(f"ring oscillator count after 20 us: {c1} ({'gate level' if GL else 'RTL model'})")
    assert c1 > 0
    # Stopped oscillator: the count holds
    await Timer(5, unit="us")
    assert await read8(dut, 0) == c1
    # A second run adds to it
    dut.ui_in.value = ui(mode=0, ro_en=1)
    await Timer(20, unit="us")
    dut.ui_in.value = ui(mode=0, ro_en=0)
    await Timer(1, unit="us")
    c2 = await read8(dut, 0)
    dut._log.info(f"after a second 20 us run: {c2}")
    assert c2 > c1
