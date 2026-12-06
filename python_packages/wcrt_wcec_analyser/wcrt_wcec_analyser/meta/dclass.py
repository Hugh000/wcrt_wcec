"""Data classes, enums and named tuples used by the WCRT and WCEC analyser."""
import enum
from typing import NamedTuple

import pulp

# For mypy type checking
LpTerm = pulp.LpAffineExpression | pulp.LpVariable | int | float


class OperationPoint(NamedTuple):
    """Named tuple of a processor operation point.

    Attributes:
        freq (int): Processor frequency (MHz).
        voltage (float): Voltage (V).

    """

    freq: int
    voltage: float


class EdgeFreqPair(NamedTuple):
    """Named tuple for a (edge ID, frequency) pair.

    Attributes:
        id (str): Edge ID.
        freq (int): Processor frequency (MHz).

    """

    id: str
    freq: int


class NodeFreqPair(NamedTuple):
    """Named tuple for a (node ID, frequency) pair.

    Attributes:
        id (str): Node ID.
        freq (int): Processor frequency (MHz).

    """

    id: str
    freq: int


class CostType(enum.Enum):
    """Enum for representing the type of cost in ILP.

    Attributes:
        ENERGY: The ILP is computing WCEC.
        TIME: The ILP is computing WCRT.

    """

    ENERGY = enum.auto()
    TIME = enum.auto()


class ProcessorParameters(NamedTuple):
    """Named tuple that holds the DVFS related parameters of a processor.

    Used for computing power consumption.

    Attributes:
        opt_pts (Tuple[OperationPoint]): Tuple of processor operation points.
        A (float, optional): Activity factor (1 / toggles per clock). Default is
            0.5.

        C (float, optional): Switching capacitance (pF). Default is 0.081616.
        E (float, optional): Internal power consumption per toggle (μW/MHz).
            Default is 0.0637.

        I_leak (float, optional): Leakage current (μA). Default is 1.0.
        dvfs_time_penalty (float, optional): Frequency switching time (μs). Default is
            0.

        cell_count (int, optional): Synthesized logic elements on FPGA. Default is
            600.

    """

    opt_pts: tuple[OperationPoint, ...]
    A: float = 0.5
    C: float = 0.081616
    E: float = 0.0637
    I_leak: float = 1
    dvfs_time_penalty: float = 0.0
    cell_count: int = 600
