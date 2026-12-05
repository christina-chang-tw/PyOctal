"""
lockin_sweep.py
===============
Tests 4 and 5 of the KTN MZI test procedure: lock-in measurement of the
electro-optic response at 1F and 2F.

The Keithley 6487 sets V_DC through the 1 MOhm resistor into the bias tee's DC
port. The TTi TGF3162 is set by hand (sine, High-Z, frequency and amplitude as
in the config below) and drives the bias tee's RF port; its SYNC output is the
7230 reference (front REF IN, TTL). The optical head's analog output goes to the
7230 input A and, through a BNC tee, to the 7230 rear ADC1 input, which gives
the mean level V_mean.

The 7230 runs in dual harmonic mode: channel 1 detects 1F and channel 2 detects
2F. The reference phase is left alone so that the sign of X keeps its meaning
from point to point: set it once by hand before the run.

The script steps V_DC through the list in main() and records the lock-in at
each step. For a different drive frequency or amplitude, change the generator
by hand, update "f" and "vac" in the config to match, and run again.
results.csv is rewritten after every point.

To run this script:
python -m tools.sweeps.lockin.lockin_sweep
"""
import time
from datetime import datetime
from os import makedirs
from pathlib import Path

import numpy as np
import pandas as pd
from pyvisa import ResourceManager
from tqdm import tqdm

from pyoctal.instruments import AmetekDSP7230, Keithley6487


def ramp(pa: Keithley6487, v_from: float, v_to: float, step: float):
    """ Step the 6487 from v_from to v_to in steps of at most step. """
    n = int(np.ceil(abs(v_to - v_from) / step))
    for v in np.linspace(v_from, v_to, n + 1)[1:]:
        pa.set_volt(v)
        time.sleep(0.5)


def run(rm: ResourceManager, config: dict, vdcs: list, folder: Path):
    """ Measure 1F and 2F at every V_DC and save the results. """
    li = AmetekDSP7230(rm=rm)
    li.connect(addr=config["lockin_addr"])
    li.set_ref_mode(1)              # dual harmonic
    li.set_ref_source(1)            # external TTL reference on the front REF IN
    li.set_input_mode(1)            # input A, single-ended
    li.set_coupling(config["coupling"])
    li.set_line_filter(1, 1)        # 50 Hz notch
    li.set_ac_gain_auto(1)
    tc = max(config["tc_periods"] / config["f"], config["tc_min"])
    for chan in (1, 2):
        li.set_harmonic(chan, chan)  # channel 1 at 1F, channel 2 at 2F
        li.set_slope(24, chan)
        li.set_time_constant(tc, chan)

    pa = Keithley6487(rm=rm)
    pa.connect(addr=config["source_addr"])
    pa.reset()
    pa.set_sys_zch_state(0)
    pa.set_volt_range(500)
    pa.set_volt_ilim(25e-6)
    pa.set_volt(0)
    pa.set_output_state(1)

    rows = []
    v_prev = 0
    for vdc in tqdm(vdcs, desc="Lock-in points"):
        ramp(pa, v_prev, vdc, config["ramp_step"])
        v_prev = vdc
        time.sleep(max(5 * tc, config["settle"]))
        for chan in (1, 2):
            li.auto_sensitivity(chan)
        time.sleep(5 * tc)

        reads = []
        for _ in range(config["n_avg"]):
            reads.append([li.get_x(1), li.get_y(1), li.get_x(2), li.get_y(2), li.get_adc(1)])
            time.sleep(tc)
        mean, std = np.mean(reads, axis=0), np.std(reads, axis=0)

        rows.append({
            "Time [s]": time.time(), "f set [Hz]": config["f"], "f meas [Hz]": li.get_freq(),
            "V_DC [V]": vdc, "V_AC [V peak]": config["vac"], "TC [s]": tc,
            "X1 [V]": mean[0], "Y1 [V]": mean[1], "X2 [V]": mean[2], "Y2 [V]": mean[3],
            "X1 std [V]": std[0], "Y1 std [V]": std[1], "X2 std [V]": std[2], "Y2 std [V]": std[3],
            "V_mean [V]": mean[4],
            # peak modulation depth: the lock-in reads rms
            "dP/P 1F": np.sqrt(2) * mean[0] / mean[4], "dP/P 2F": np.sqrt(2) * mean[2] / mean[4],
        })
        pd.DataFrame(rows).to_csv(folder / "results.csv", index=False)

    ramp(pa, v_prev, 0, config["ramp_step"])
    pa.set_output_state(0)
    rm.close()


def main():
    """ Entry point. """
    config = {
        "lockin_addr": "TCPIP0::169.254.150.230::50001::SOCKET",  # IP from the 7230 Configuration menu
        "source_addr": "GPIB0::22::INSTR",
        "f": 173,           # [Hz] drive frequency set on the TGF3162 (recorded, and sets the time constant)
        "vac": 2,           # [V peak] drive amplitude set on the TGF3162 (recorded only)
        "coupling": 0,      # 0 AC (f >= 173 Hz), 1 DC (11 Hz and below)
        "ramp_step": 10,    # [V] largest V_DC step
        "tc_periods": 10,   # time constant of at least this many periods of f
        "tc_min": 1,        # [s] and at least this long
        "settle": 60,       # [s] wait after each V_DC step (the dwell in Test 2b)
        "n_avg": 10,        # readings averaged per point, one per time constant
    }

    # Sweep A (bias): positive branch first because the device remembers the bias
    vdcs = [0, 20, 40, 60, 80, 0, -20, -30, -40, -50, -60, -70, -80, 0]

    # Sweep B (drive amplitude): set V_AC by hand, update "vac", run with
    # vdcs = [-70]

    folder = Path(r"data/ktn_tests/lockin") / f"{datetime.now():%Y%m%d_%H%M%S}"
    makedirs(folder, exist_ok=True)

    rm = ResourceManager()
    run(rm, config, vdcs, folder)


if __name__ == "__main__":
    main()
