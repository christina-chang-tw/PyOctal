"""
probe_isolation.py
==================
Test 0 of the KTN MZI test procedure: probe isolation check.

The Keithley 6487 source steps 0 -> +Vmax -> 0 -> -Vmax -> 0 V between the
signal and ground tips of a lifted probe, and its ammeter measures the leakage.
The probe passes if |I| stays below the pass limit at every step.

Wiring: V-SOURCE HI -> probe SMA centre pin; probe SMA shield -> 6487 INPUT
centre; V-SOURCE LO linked to INPUT LO. Above 10 V the rear-panel interlock
must be closed.

To run this script:
python -m tools.sweeps.leakage.probe_isolation
"""
import time
from datetime import datetime
from os import makedirs
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pyvisa import ResourceManager
from tqdm import tqdm

from pyoctal.instruments import Keithley6487


def run(rm: ResourceManager, config: dict, folder: Path):
    """ Sweep the voltage, measure the leakage, save CSV and plot. """
    pa = Keithley6487(rm=rm)
    pa.connect(addr=config["addr"])

    # ammeter: zero-correct on the 2 nA range, then autorange
    pa.reset()
    pa.set_sys_zch_state(1)
    pa.set_detect_curr_range(crange=2e-9)
    pa.initiate()
    pa.set_sys_zcor_acq()
    pa.set_sys_zcor_state(1)
    pa.set_detect_autorange(1)
    pa.set_sys_zch_state(0)

    # source: 500 V range, lowest current limit, start at 0 V
    pa.set_volt_range(500)
    pa.set_volt_ilim(25e-6)
    pa.set_volt(0)
    pa.set_output_state(1)

    # 0 -> +vmax -> 0 -> -vmax -> 0
    up = np.arange(0, config["vmax"] + config["step"] / 2, config["step"])
    voltages = np.concatenate([up, up[-2::-1], -up[1:], -up[-2::-1]])

    currents = []
    for volt in tqdm(voltages, desc="Probe isolation"):
        pa.set_volt(volt)
        time.sleep(config["dwell"])  # let the charging current decay
        curr = np.mean([pa.meas_curr() for _ in range(config["n_avg"])])
        currents.append(curr)
        if abs(curr) > config["abort"]:  # breakdown: stop the sweep
            print(f"|I| = {abs(curr):.2e} A at {volt:+.0f} V, sweep stopped")
            break

    # step back down to 0 V in the same steps, then switch the output off
    for v in np.sign(volt) * np.arange(abs(volt) - config["step"], 0, -config["step"]):
        pa.set_volt(v)
        time.sleep(config["dwell"])
    pa.set_volt(0)
    pa.set_output_state(0)
    rm.close()

    # results
    data = pd.DataFrame({"Voltage [V]": voltages[:len(currents)],
                         "Current [A]": currents})
    passed = (len(currents) == len(voltages)
              and (data["Current [A]"].abs() < config["limit"]).all())
    print(f"Largest |I| = {data['Current [A]'].abs().max():.2e} A")
    print("PASS" if passed else "FAIL")

    stem = folder / f"{datetime.now():%Y%m%d_%H%M%S}_{config['label']}"
    data.to_csv(stem.with_suffix(".csv"), index=False)

    plt.semilogy(data["Voltage [V]"], data["Current [A]"].abs(), "o-")
    plt.axhline(config["limit"], color="tab:red", linestyle="--",
                label="Pass limit")
    plt.xlabel("Voltage (V)")
    plt.ylabel("|Current| (A)")
    plt.title(f"Probe isolation: {config['label']}")
    plt.legend()
    plt.grid(True, which="both", alpha=0.3)
    plt.savefig(stem.with_suffix(".png"), dpi=200)


def main():
    """ Entry point."""
    config = {
        "addr": "GPIB0::22::INSTR",
        "label": "probe_A_4CD63",
        "vmax": 70,      # [V]
        "step": 10,      # [V]
        "dwell": 2,      # [s] wait after each step
        "n_avg": 5,      # readings averaged per step
        "limit": 1e-9,   # [A] pass limit
        "abort": 1e-7,   # [A] stop the sweep above this
    }

    folder = Path(r"data/ktn_tests/probe_isolation")
    makedirs(folder, exist_ok=True)

    rm = ResourceManager()
    run(rm, config, folder)


if __name__ == "__main__":
    main()
