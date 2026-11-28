## How it works

Two small test structures share this micro tile.

**Ring oscillator.** A NAND2 gate and 30 inverters form a 31-stage ring. `RO_EN` (ui[3]) is the NAND's second input, so the ring runs only while it is high and rests with its output high. The ring output drives a 6-stage ripple divider (frequency / 64), and the divider output clocks an 8-bit counter. The counter is not synchronised to `clk`, so stop the ring before reading it. The count over a known enable time gives the ring frequency, which tracks process, voltage and temperature on this die.

**Pattern generator and signature.** A 16-bit LFSR (polynomial x^16 + x^14 + x^13 + x^11 + 1, reset value 0xACE1) steps once per clock while `STEP` (ui[4]) is high. Each step, an 8-bit MISR (polynomial x^8 + x^6 + x^5 + x^4 + 1, reset value 0x00) shifts and XORs in both LFSR bytes. After a known number of steps from reset, both registers hold known values, which checks the logic and the clock.

`MODE` (ui[1:0]) selects what `uo_out` shows:

| MODE | uo_out |
|---|---|
| 0 | ring oscillator counter |
| 1 | LFSR, low byte (ui[2] = 0) or high byte (ui[2] = 1) |
| 2 | MISR |
| 3 | uo[7] = divided ring output (frequency / 64), uo[6:0] = 0x2A |

## How to test

1. Hold `rst_n` low for a few clocks, then release it. Set ui[1:0] = 3: uo[6:0] reads 0x2A. In modes 0 and 2, `uo_out` reads 0; the LFSR reads 0xACE1.
2. **Signature.** Set `STEP` high for exactly N clocks, then low, and read the LFSR (mode 1) and MISR (mode 2). Expected values from reset:

   | Steps | LFSR | MISR |
   |---|---|---|
   | 1 | 0x59C3 | 0x4D |
   | 10 | 0x8791 | 0x1D |
   | 100 | 0x4753 | 0x0B |
   | 1000 | 0x8A87 | 0x86 |

   The values do not depend on the clock frequency.
3. **Ring frequency.** Reset, set mode 0, raise `RO_EN` for a measured time T, lower it, and read the counter C. The ring frequency is about 64 x C / T. Keep T short enough that C stays below 256 (the counter wraps). As a starting point, try T = 10 us and adjust. Alternatively, set mode 3 with `RO_EN` high and measure uo[7] with a frequency counter or oscilloscope: it runs at the ring frequency / 64.

## External hardware

None required. A frequency counter or oscilloscope on uo[7] is optional for the ring oscillator.
