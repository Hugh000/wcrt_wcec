"""Heuristics for computing schemes in the (time, energy) space."""
from __future__ import absolute_import
from __future__ import annotations
from __future__ import division
from __future__ import generators
from __future__ import print_function

from pareto_heuristics.heuristics import heuristic
from pareto_heuristics.heuristics_emsoft_2016 import heuristic_emsoft_2016
from pareto_heuristics.meta.dclass import HeuristicResult
from pareto_heuristics.meta.dclass import SchemeType
from pareto_heuristics.meta.dclass import TimeEnergyPair
from pareto_heuristics.utilities import write_results_to_latex
