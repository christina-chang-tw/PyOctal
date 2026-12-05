"""
set_quadrature.py
=================
Set the laser to the MZI quadrature point before a lock-in run.

The laser steps across one fringe while the optical head reads the power. The
quadrature point is where the power is halfway between the fringe maximum and
minimum (about 3 dB below the peak), on the chosen side of the null: there the
slope dP/dphi, and so the lock-in signal, is largest. The script leaves the
laser there and puts the head on the fixed range that holds that power, so the
analog output is steady for the lock-in.

Close the PAS IL Engine first: it holds the 8163B while it runs.

To run this script:
python -m tools.sweeps.lockin.set_quadrature
"""
import time

import numpy as np
from pyvisa import ResourceManager

from pyoctal.instruments import Agilent8163B


def main():
    """ Entry point. """
    config = {
        "addr": "GPIB0::20::INSTR",
        "sens_num": 2,      # 8163B slot of the optical head
        "power": 6,         # [dBm] laser power
        "start": 1550.0,    # [nm] scan one FSR (about 3.9 nm) around the null you want
        "stop": 1554.0,     # [nm]
        "step": 0.01,       # [nm]
        "side": "rising",   # "rising": power increases with wavelength; "falling": the other side
    }

    rm = ResourceManager()
    mm = Agilent8163B(rm=rm, sens_num=config["sens_num"])
    mm.connect(addr=config["addr"])
    mm.set_unit(source="dBm", sensor="Watt")
    mm.set_laser_pow(config["power"])
    mm.set_laser_state(1)
    mm.set_detect_autorange(1)
    mm.set_detect_avgtime(0.1)

    wavelengths = np.arange(config["start"], config["stop"] + config["step"] / 2, config["step"])
    powers = []
    for wl in wavelengths:
        mm.set_wavelength(wl)
        time.sleep(0.2)
        powers.append(mm.get_detect_pow())
    powers = np.array(powers)

    # halfway between the fringe maximum and minimum, on the chosen side of the null
    i_null = int(np.argmin(powers))
    half = (powers.max() + powers.min()) / 2
    side = np.arange(i_null, len(powers)) if config["side"] == "rising" else np.arange(i_null, -1, -1)
    i_q = side[np.argmax(powers[side] >= half)]
    wl_q = wavelengths[i_q]
    p_q = 10 * np.log10(powers[i_q] * 1e3)  # [dBm]

    # fixed range: the 10 dB range that just holds the quadrature power
    prange = int(np.ceil(p_q / 10) * 10)
    mm.set_wavelength(wl_q)
    mm.set_detect_autorange(0)
    mm.set_detect_prange(prange)

    print(f"Null at {wavelengths[i_null]:.3f} nm, peak {10 * np.log10(powers.max() * 1e3):.1f} dBm")
    print(f"Quadrature ({config['side']} side) at {wl_q:.3f} nm, {p_q:.1f} dBm")
    print(f"Head range {prange} dBm: expect V_mean of about {2 * 10 ** ((p_q - prange) / 10):.2f} V")
    rm.close()


if __name__ == "__main__":
    main()
