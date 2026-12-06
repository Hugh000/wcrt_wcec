"""Data classes for storing information of schemes in (time, energy) space."""
import dataclasses
import enum


class SchemeType(enum.Enum):
    """Enum for representing the type of a scheme.

    Attributes:
        SINGLE: Single-frequency scheme
        ADJACENT_PAIR: Two adjacent frequencies scheme
        NON_ADJACENT_PAIR: Two non adjacent frequencies scheme

    """
    SINGLE = enum.auto()
    ADJACENT_PAIR = enum.auto()
    NON_ADJACENT_PAIR = enum.auto()


@dataclasses.dataclass
class TimeEnergyPair:
    """Data class for storing a pair of time and energy consumption values.

    For example, (WCRT, WCEC) or (time_penalty, energy_penalty).

    Attributes:
        time (float): Time in μs.
        energy (float): Energy consumption in μJ.

    """

    time: float
    energy: float


@dataclasses.dataclass
class HeuristicResult:
    """Data class for holding an output of a DVFS heuristic.

    Attributes:
        t_e_pair (TimeEnergyPair): A point in the (Time, Energy) space.

        p_crit_dominated_by_all_paths (Optional[bool]): The longest path p_crit is
            dominated by all the other paths. Essential condition for a pareto optimum.
            'None' denotes unexplored partial scheme, with WCRT and WCEC of p_crit.
            Default to False.

        scheme_type (SchemeType): "SINGLE", "ADJACENT_PAIR" or "NON_ADJACENT_PAIR".
    """

    t_e_pair: TimeEnergyPair
    frequencies_used: tuple[int, ...]
    p_crit_dominated_by_all_paths: bool | None = False
    scheme_type: SchemeType = SchemeType.SINGLE

    def __str__(self):
        """Pretty print"""
        return ", ".join(
            [
                f"Time: {self.t_e_pair.time:.4f} μs",
                f"Energy: {self.t_e_pair.energy:.4f} μJ",
                f"Frequencies used: {self.frequencies_used} Mhz",
                f"p_crit dominated by all paths: {self.p_crit_dominated_by_all_paths}",
                f"Scheme type: {self.scheme_type}",
            ]
        )
