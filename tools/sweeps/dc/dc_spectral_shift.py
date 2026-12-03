"""
dc_spectral_shift.py
====================
Test 2b of the KTN MZI test procedure: DC spectral shift.

The Keithley 6487 source applies 0, +Vmax, 0, -Vmax, 0 V (repeated) to S1
through Probe A. At each voltage the 8164B sweeps one fringe minimum. The
minimum position is found with a parabola fit, and the drift is removed by
interpolating the 0 V positions over time.

A shift in the same direction at +Vmax and -Vmax is quadratic in V (Kerr or
heating); opposite directions mean a linear effect.

Wiring: 6487 V-SOURCE HI -> Probe A SMA centre pin, V-SOURCE LO -> shield.
Rear interlock closed for the 500 V range.

To run this script:
python -m tools.sweeps.dc.dc_spectral_shift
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

from pyoctal.instruments import Keithley6487, Agilent8164B


def run(rm: ResourceManager, vs_config: dict, mm_config: dict, folder: Path):
    """ Step the DC bias, sweep the fringe at each voltage, save the results. """
    vs = Keithley6487(rm=rm)
    vs.connect(addr=vs_config["addr"])
    mm = Agilent8164B(rm=rm)
    mm.connect(addr=mm_config["addr"])

    # 6487 source: 500 V range, 25 uA limit, current readback on autorange
    vs.reset()
    vs.set_detect_autorange(1)
    vs.set_sys_zch_state(0)
    vs.set_volt_range(500)
    vs.set_volt_ilim(25e-6)
    vs.set_volt(0)
    vs.set_output_state(1)

    vmax = vs_config["vmax"]
    voltages = [0, vmax, 0, -vmax] * vs_config["repeats"] + [0]
    start = mm_config["centre"] - mm_config["span"] / 2
    stop = mm_config["centre"] + mm_config["span"] / 2

    rows = []
    v_prev = 0
    t0 = time.time()
    for i, volt in enumerate(tqdm(voltages, desc="DC spectral shift")):
        # ramp to the new voltage in steps
        for v in np.linspace(v_prev, volt, int(abs(volt - v_prev) // vs_config["ramp_step"]) + 2)[1:]:
            vs.set_volt(v)
            time.sleep(0.5)
        v_prev = volt
        time.sleep(vs_config["settle"])

        curr = vs.meas_curr()
        wavelengths, powers = mm.run_laser_sweep_auto(
            power=mm_config["power"], start=start, stop=stop,
            step=mm_config["step"], speed=mm_config["speed"])
        wavelengths = np.array(wavelengths) * 1e9  # [m] -> [nm]
        powers = np.array(powers)

        # fringe minimum: parabola through the points near the lowest one
        near = np.abs(wavelengths - wavelengths[np.argmin(powers)]) < mm_config["fit_halfwidth"]
        a, b, _ = np.polyfit(wavelengths[near], powers[near], 2)

        rows.append({"Index": i, "Time [s]": time.time() - t0, "Voltage [V]": volt,
                     "Current [A]": curr, "Minimum [nm]": -b / (2 * a)})
        pd.DataFrame({"Wavelength [nm]": wavelengths, "Power [W]": powers}).to_csv(
            folder / f"sweep_{i:02d}_{volt:+.0f}V.csv", index=False)

    vs.set_volt(0)
    vs.set_output_state(0)
    rm.close()

    # drift correction: subtract the 0 V minimum interpolated in time
    data = pd.DataFrame(rows)
    zero = data[data["Voltage [V]"] == 0]
    data["Drift [nm]"] = np.interp(data["Time [s]"], zero["Time [s]"], zero["Minimum [nm]"])
    data["Shift [pm]"] = (data["Minimum [nm]"] - data["Drift [nm]"]) * 1e3
    data.to_csv(folder / "summary.csv", index=False)

    scatter = (zero["Minimum [nm]"] - zero["Minimum [nm]"].mean()).std() * 1e3
    for v in (vmax, -vmax):
        shifts = data.loc[data["Voltage [V]"] == v, "Shift [pm]"]
        print(f"{v:+.0f} V: shift = {shifts.mean():+.2f} +/- {shifts.std():.2f} pm")
    print(f"0 V scatter (drift): {scatter:.2f} pm")

    # plot: raw minimum position over time, and drift-corrected shift
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
    for v, colour in ((0, "grey"), (vmax, "tab:red"), (-vmax, "tab:blue")):
        sel = data["Voltage [V]"] == v
        ax1.plot(data.loc[sel, "Time [s]"], data.loc[sel, "Minimum [nm]"], "o", c=colour, label=f"{v:+.0f} V")
        ax2.plot(data.loc[sel, "Time [s]"], data.loc[sel, "Shift [pm]"], "o", c=colour, label=f"{v:+.0f} V")
    ax1.plot(data["Time [s]"], data["Drift [nm]"], "k--", lw=0.8, label="0 V drift")
    ax1.set(xlabel="Time (s)", ylabel="Fringe minimum (nm)", title="Raw minimum position")
    ax2.axhline(0, c="k", lw=0.6)
    ax2.set(xlabel="Time (s)", ylabel="Shift (pm)", title="Drift-corrected shift")
    ax1.legend(); ax2.legend()
    fig.tight_layout()
    fig.savefig(folder / "summary.png", dpi=200)


def main():
    """ Entry point."""
    vs_config = {
        "addr": "GPIB0::22::INSTR",  # Keithley 6487
        "vmax": 90,         # [V]
        "repeats": 3,       # number of 0, +V, 0, -V cycles
        "ramp_step": 10,    # [V] ramp step between voltages
        "settle": 30,       # [s] wait at each voltage before the sweep
    }

    mm_config = {
        "addr": "GPIB0::20::INSTR",  # Agilent 8164B
        "power": 0,               # [dBm]
        "centre": 1550,           # [nm] a fringe minimum from Test 1
        "span": 2,                # [nm] about a quarter of the FSR
        "step": 1,                # [pm]
        "speed": 0.5,             # [nm/s]
        "fit_halfwidth": 0.1,     # [nm] points either side of the minimum used in the fit
    }

    folder = Path(r"data/ktn_tests/dc_spectral_shift") / f"{datetime.now():%Y%m%d_%H%M%S}"
    makedirs(folder, exist_ok=True)

    rm = ResourceManager()
    run(rm, vs_config, mm_config, folder)


if __name__ == "__main__":
    main()
