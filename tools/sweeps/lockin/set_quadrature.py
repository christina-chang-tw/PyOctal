"""
set_quadrature.py
=================
Set the laser to the MZI quadrature point before a lock-in run.

The laser steps across one fringe while the 7230 reads the optical head's
analog output on its rear ADC1 input. The quadrature point is where that
voltage is halfway between the fringe maximum and minimum (about 3 dB below
the peak), on the chosen side of the null: there the slope dP/dphi, and so the
lock-in signal, is largest. The script leaves the laser there.

Set the optical head to a fixed (manual) range before running, high enough
that the fringe peak does not clip the 2 V full scale (-30 dBm for chip2), and
leave it there for the lock-in run. Close the PAS IL Engine first: it holds the
8163B while it runs.

To run this script:
python -m tools.sweeps.lockin.set_quadrature
"""
import time

import numpy as np
from pyvisa import ResourceManager

from pyoctal.instruments import Agilent8163B, AmetekDSP7230


def main():
    """ Entry point. """
    config = {
        "laser_addr": "GPIB0::20::INSTR",
        "lockin_addr": "TCPIP0::169.254.150.230::50001::SOCKET",
        "power": 6,         # [dBm] laser power
        "start": 1550.0,    # [nm] scan one FSR (about 3.9 nm) around the null you want
        "stop": 1554.0,     # [nm]
        "step": 0.01,       # [nm]
        "side": "rising",   # "rising": power increases with wavelength; "falling": the other side
    }

    rm = ResourceManager()
    mm = Agilent8163B(rm=rm)
    mm.connect(addr=config["laser_addr"])
    mm.set_laser_pow(config["power"])
    mm.set_laser_state(1)
    li = AmetekDSP7230(rm=rm)
    li.connect(addr=config["lockin_addr"])

    wavelengths = np.arange(config["start"], config["stop"] + config["step"] / 2, config["step"])
    volts = []
    for wl in wavelengths:
        mm.set_laser_wav(wl)
        time.sleep(0.2)
        volts.append(li.get_adc(1))
    volts = np.array(volts)

    # halfway between the fringe maximum and minimum, on the chosen side of the null
    i_null = int(np.argmin(volts))
    half = (volts.max() + volts.min()) / 2
    side = np.arange(i_null, len(volts)) if config["side"] == "rising" else np.arange(i_null, -1, -1)
    i_q = side[np.argmax(volts[side] >= half)]
    wl_q = wavelengths[i_q]
    mm.set_laser_wav(wl_q)

    print(f"Null at {wavelengths[i_null]:.3f} nm; peak {volts.max():.3f} V, null {volts.min():.3f} V")
    print(f"Quadrature ({config['side']} side) at {wl_q:.3f} nm, V_mean {volts[i_q]:.3f} V")
    if volts.max() > 1.9:
        print("Peak is near the 2 V full scale: the head range may be clipping, use a higher range")
    rm.close()


if __name__ == "__main__":
    main()
