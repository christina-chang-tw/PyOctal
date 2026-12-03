"""
simple_ilme.py
==============
Step a DC source through a list of voltages and take an ILME spectrum at
each one. The DC source is chosen in source_config["type"]:

- "e3640a":      Agilent E3640A, positive voltages only
- "keithley6487": Keithley 6487, +/-500 V (rear interlock closed for the
                  500 V range; V-SOURCE HI -> probe, LO -> shield)

The ILME engine must already be running in PAS.

Outputs, in the folder:
- sweep_<index>_<voltage>V.csv / .omr  one spectrum per voltage
- summary.csv                          time, voltage and current per step

To run this script:
python -m tools.sweeps.dc.simple_ilme
"""
import time
from datetime import datetime
from os import makedirs
from pathlib import Path

import numpy as np
import pandas as pd
from pyvisa import ResourceManager
from tqdm import tqdm

from pyoctal.instruments import AgilentE3640A, Keithley6487, KeysightILME
from pyoctal.instruments.keysightPAS import export_to_omr


def connect_source(rm: ResourceManager, config: dict):
    """ Connect the DC source, set it to 0 V and turn the output on. """
    if config["type"] == "e3640a":
        if min(config["voltages"]) < 0:
            raise ValueError("The E3640A cannot output negative voltages.")
        src = AgilentE3640A(rm=rm)
        src.connect(addr=config["addr"])
        src.set_params(0, config["ilim"])
        src.read_curr = src.get_curr
    elif config["type"] == "keithley6487":
        src = Keithley6487(rm=rm)
        src.connect(addr=config["addr"])
        src.reset()
        src.set_detect_autorange(1)
        src.set_sys_zch_state(0)
        src.set_volt_range(config["vrange"])
        src.set_volt_ilim(config["ilim"])
        src.set_volt(0)
        src.read_curr = src.meas_curr
    else:
        raise ValueError(f"Unknown source type: {config['type']}")
    src.set_output_state(1)
    return src


def run(rm: ResourceManager, source_config: dict, ilme_config: dict, folder: Path):
    """ Step the voltage, take an ILME spectrum at each step, save the results. """
    src = connect_source(rm, source_config)
    ilme = KeysightILME()
    ilme.sweep_params(start=ilme_config["start"], stop=ilme_config["stop"],
                      step=ilme_config["step"], power=ilme_config["power"])
    ilme.sweep_rate = ilme_config["sweep rate"]

    rows = []
    v_prev = 0
    t0 = time.time()
    for i, volt in enumerate(tqdm(source_config["voltages"], desc="Sweeping voltages")):
        # ramp to the new voltage in steps of at most ramp_step
        n = int(abs(volt - v_prev) // source_config["ramp_step"]) + 1
        for v in np.linspace(v_prev, volt, n + 1)[1:]:
            src.set_volt(v)
            time.sleep(0.5)
        v_prev = volt
        time.sleep(source_config["settle"])

        curr = src.read_curr()
        ilme.start_meas()
        wavelengths, il, omr_data = ilme.get_result()

        name = f"sweep_{i:02d}_{volt:+g}V"
        pd.DataFrame({"Wavelength [nm]": wavelengths, "IL [dB]": il}).to_csv(
            folder / f"{name}.csv", index=False)
        export_to_omr(omr_data, folder / f"{name}.omr")
        rows.append({"Index": i, "Time [s]": time.time() - t0,
                     "Voltage [V]": volt, "Current [A]": curr})
        pd.DataFrame(rows).to_csv(folder / "summary.csv", index=False)

    src.set_volt(0)
    src.set_output_state(0)
    rm.close()


def main():
    """ Entry point."""
    # Keithley 6487: 0, +V, 0, -V cycles
    vmax = 90  # [V]
    source_config = {
        "type": "keithley6487",
        "addr": "GPIB0::22::INSTR",
        "voltages": [0, vmax, 0, -vmax] * 3 + [0],  # [V]
        "vrange": 500,      # [V]
        "ilim": 25e-6,      # [A]
        "ramp_step": 10,    # [V] largest step when moving between voltages
        "settle": 30,       # [s] wait at each voltage before the sweep
    }

    # Agilent E3640A: 0 to 4 V in 0.5 V steps
    # source_config = {
    #     "type": "e3640a",
    #     "addr": "GPIB0::4::INSTR",
    #     "voltages": list(np.arange(0, 4 + 0.5, 0.5)),  # [V]
    #     "ilim": 0.1,        # [A]
    #     "ramp_step": 0.5,   # [V]
    #     "settle": 2,        # [s]
    # }

    ilme_config = {
        "start": 1549,      # [nm]
        "stop": 1551,       # [nm]
        "step": 1,          # [pm]
        "power": 0,         # [dBm]
        "sweep rate": -1,   # [nm/s], -1 = auto
    }

    folder = Path(r"data/dc_ilme") / f"{datetime.now():%Y%m%d_%H%M%S}"
    makedirs(folder, exist_ok=True)

    rm = ResourceManager()
    run(rm, source_config, ilme_config, folder)


if __name__ == "__main__":
    main()
