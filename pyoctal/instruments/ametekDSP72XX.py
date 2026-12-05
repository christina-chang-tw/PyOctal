import time
from typing import Union, List, Tuple

import numpy as np
from pyvisa import ResourceManager

from pyoctal.instruments.base import BaseInstrument
from pyoctal.utils.error import PARAM_INVALID_ERR, error_message

class AmetekDSP7230(BaseInstrument):
    """
    Ametek (Signal Recovery) DSP 7230 Lock-In Amplifier.

    The 7230 has Ethernet, USB and RS232 but no GPIB. This class uses the raw
    Ethernet socket on port 50001, so the address is
    "TCPIP0::<ip address>::50001::SOCKET" (the IP address is on the
    instrument's Configuration menu). Commands end with a null character and
    every command, including a set command, is answered with a reply that ends
    with a carriage return, so write() reads that reply back.

    The floating-point form of each output command (with a ".") is used, so
    voltages are in V rms, phase in degrees and frequency in Hz.

    In dual harmonic mode (set_ref_mode(1)) the filter, sensitivity, harmonic
    and output commands act on one channel at a time: pass chan=1 or chan=2.
    Leave chan=None in single reference mode.

    Parameters
    ----------
    rm:
        Pyvisa resource manager
    """
    # 1-2-5 sequences in the order of the TC and SEN tables of the manual
    TC_VALUES = [m * 10**e for e in range(-5, 5) for m in (1, 2, 5)] + [1e5]   # n = 0 to 30 [s]
    SEN_VALUES = [m * 10**e for e in range(-8, 0) for m in (1, 2, 5)] + [1.0]  # n = 3 to 27 [V]
    SLOPES = {6: 0, 12: 1, 18: 2, 24: 3}  # [dB/octave] : n

    def __init__(self, rm: ResourceManager):
        super().__init__(rm=rm)

    def connect(self, addr: str):
        """ Open the Ethernet socket. Socket addresses are not listed by VISA, so the base check is skipped. """
        self._addr = addr
        self._instr = self._rm.open_resource(addr, write_termination="\0", read_termination="\r")
        self._identity = self.query("ID")  # replies 7230

    def write(self, cmd: str):
        """ Send a command and read back its empty reply. """
        self._instr.query(cmd)

    # Signal channel
    def set_input_mode(self, mode: int):
        """ Voltage input: 0 grounded, 1 A only, 2 -B only, 3 A-B. """
        self.value_check(mode, (0, 1, 2, 3))
        self.write(f"VMODE {mode}")

    def set_coupling(self, coupling: int):
        """ Input coupling: 0 AC, 1 DC. """
        self.value_check(coupling, (0, 1))
        self.write(f"CP {coupling}")

    def set_float(self, state: int):
        """ Input connector shell: 0 grounded, 1 floated through 1 kOhm. """
        self.value_check(state, (0, 1))
        self.write(f"FLOAT {state}")

    def set_line_filter(self, notch: int, freq_50hz: int = 1):
        """ Line filter: notch 0 off, 1 at 50 Hz, 2 at 100 Hz, 3 both; freq_50hz 1 for 50 Hz mains, 0 for 60 Hz. """
        self.value_check(notch, (0, 1, 2, 3))
        self.write(f"LF {notch} {freq_50hz}")

    def set_ac_gain_auto(self, state: int):
        """ AC gain: 0 manual, 1 automatic (follows the sensitivity). """
        self.value_check(state, (0, 1))
        self.write(f"AUTOMATIC {state}")

    # Reference channel
    def set_ref_mode(self, mode: int):
        """ Reference mode: 0 single, 1 dual harmonic, 2 dual reference. """
        self.value_check(mode, (0, 1, 2))
        self.write(f"REFMODE {mode}")

    def set_ref_source(self, source: int):
        """ Reference: 0 internal, 1 external TTL (front REF IN), 2 external analog (front REF IN). """
        self.value_check(source, (0, 1, 2))
        self.write(f"IE {source}")

    def set_harmonic(self, harmonic: int, chan: int = None):
        """ Detect at this harmonic of the reference (1 to 127). """
        self.write(f"REFN{chan or ''} {harmonic}")

    def get_freq(self) -> float:
        """ Reference frequency [Hz]; 0 if the external reference is not locked. """
        return self.query_float("FRQ.")

    # Output filters and sensitivity
    def set_time_constant(self, tc: float, chan: int = None):
        """ Set the nearest time constant to tc [s] (10 us to 100 ks). """
        n = int(np.argmin(np.abs(np.log10(self.TC_VALUES) - np.log10(tc))))
        self.write(f"TC{chan or ''} {n}")

    def set_slope(self, slope: int, chan: int = None):
        """ Output filter slope: 6, 12, 18 or 24 dB/octave. """
        self.value_check(slope, tuple(self.SLOPES))
        self.write(f"SLOPE{chan or ''} {self.SLOPES[slope]}")

    def set_sensitivity(self, sens: float, chan: int = None):
        """ Set the nearest full-scale sensitivity to sens [V rms] (10 nV to 1 V). """
        n = 3 + int(np.argmin(np.abs(np.log10(self.SEN_VALUES) - np.log10(sens))))
        self.write(f"SEN{chan or ''} {n}")

    def auto_sensitivity(self, chan: int = None):
        """ Set the sensitivity so the magnitude sits between 30 and 90 % of full scale. """
        self.write(f"AS{chan or ''}")

    def auto_phase(self, chan: int = None):
        """ Set the reference phase so the signal is all in X. """
        self.write(f"AQN{chan or ''}")

    # Outputs
    def get_x(self, chan: int = None) -> float:
        """ X output [V rms]. """
        return self.query_float(f"X{chan or ''}.")

    def get_y(self, chan: int = None) -> float:
        """ Y output [V rms]. """
        return self.query_float(f"Y{chan or ''}.")

    def get_mag(self, chan: int = None) -> float:
        """ Magnitude [V rms]. """
        return self.query_float(f"MAG{chan or ''}.")

    def get_phase(self, chan: int = None) -> float:
        """ Signal phase [degree]. """
        return self.query_float(f"PHA{chan or ''}.")

    def get_adc(self, adc: int) -> float:
        """ Voltage on a rear-panel auxiliary ADC input [V]. """
        return self.query_float(f"ADC. {adc}")

class AmetekDSP7265(BaseInstrument):
    """
    Ametek DSP7265 DSP Lock-In VISA Library.

    Parameters
    ----------
    addr: str
        The address of the instrument
    rm:
        Pyvisa resource manager
    """

    def __init__(self, addr: str, rm):
        super().__init__(rsc_addr=addr, rm=rm)

    # Set
    def set_mag(self, mag: float):
        """ Get the magnitude. """
        self.write(f"mag {mag}")

    def set_mag1(self, mag: float):
        """ Get the magnitude of module 1. """
        self.write(f"mag1 {mag}")

    def set_mag2(self, mag: float):
        """ Get the magnitude of module 2. """
        self.write(f"mag2 {mag}")

    def set_osc(self, freq: float):
        """ Set the frequency. """
        self.write(f"of {freq}")

    def set_user_eq(self, eq: str):
        """ Set the equation. """
        if not isinstance(eq, Union[List, Tuple]):
            raise ValueError(
                f"Error code {PARAM_INVALID_ERR:x}: \
                {error_message[PARAM_INVALID_ERR]}. Param should be a list"
            )
        self.write(f'defequ {" ".join(eq)}')

    def set_dual_tc(self, tc: int):
        tconst_dict = {
        #   time constant (ms) : n
            5: 7,
            10: 8,
            20: 9,
            50: 10,
            1e+2: 11, # 100
            2e+2: 12,
            5e+2: 13,
            1e+3: 14, # 1000
            2e+3: 15,
            5e+3: 16,
            1e+4: 17, # 10000
            2e+4: 18,
        }

        n = tconst_dict[tc]
        # set both channels to the same time constant
        self.write(f"tc1 {n}")
        self.write(f"tc2 {n}")

    def set_dual_sensitivity(self, sens: int):
        sens_dict = {
        #   sensitivity [mV] : n
            1: 18,
            2: 19,
            5: 20,
            10: 21,
            20: 22,
            50: 23,
            1e+2: 24, # 100
            2e+2: 25,
            5e+2: 26,
            1e+3: 27, # 1000
        }

        n = sens_dict[sens]
        # set both channels to the same sensitivity
        self.write(f"sen1 {n}")
        self.write(f"sen2 {n}")

    def set_dual_slope(self, slope: int):
        slope_dict = {
        #   slope : n
            6: 0,
            12: 1,
            18: 2,
            24: 3,
        }

        n = slope_dict[slope]
        self.write(f"sen1 {n}")
        self.write(f"sen2 {n}")


    # get
    def get_mag(self) -> float:
        """ Get the magnitude. """
        return self.query_float("mag.?")

    def get_mag1(self) -> float:
        """ Get the magnitude of module 1. """
        return self.query_float("mag1.?")

    def get_mag2(self) -> float:
        """ Get the magnitude of module 2. """
        return self.query_float("mag2.?")

    def get_eq1(self) -> float:
        """ Get the equation 1. """
        return self.query_float("equ1.?")

    def get_avgv_ch(self, chan: int, duration: float, wait: float) -> float:
        """ Obtain the averaged voltage value of a channel """
        points = int(duration/wait)
        v_sum = 0
        func = None

        # get the correct function to call
        if chan == 1:
            func = self.get_mag1
        elif chan == 2:
            func = self.get_mag2

        for _ in range(points):
            time.sleep(wait)
            volt = func()
            v_sum = v_sum + volt

        return v_sum/points
