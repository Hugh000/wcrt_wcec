"""Heuristics for computing schemes in the (time, energy) space."""

import logging
import sys
from collections.abc import Callable

import tccfgtool
import wcrt_wcec_analyser
import wcrt_wcec_analyser.utilities
from pareto_heuristics import utilities as ult
from pareto_heuristics.meta import dclass

logger: logging.Logger = logging.getLogger(__name__)

WCRT_INCREMENT_PERCENTAGE = 0.1


def compute_single_freq_schemes(
    tccfg: tccfgtool.Tccfg, processor_param: wcrt_wcec_analyser.ProcessorParameters
) -> tuple[list[tccfgtool.TCCFGNode], list[dclass.HeuristicResult]]:
    """Compute the Pareto points for all single frequency schemes.

    Return longest path of the TCCFG in term of processor cycle, and the Pareto points
    for all the single frequency schemes.

    Args:
        tccfg (tccfgtool.Tccfg): TCCFG
        processor_param (wcrt_wcec_analyser.ProcessorParameters): Processor parameters

    Returns:
        Tuple[List[tccfgtool.TCCFGNode], List[dclass.HeuristicResult]]: [longest_path,
            single_freq_schemes].

    """
    single_freq_schemes: list[dclass.HeuristicResult] = []
    known_longest_path: list[str] = []
    known_longest_path_tccfg_node: list[tccfgtool.TCCFGNode] = []
    wcrt_values_fix_freq = []

    # For some reason, the ILP solver cashes if given one frequency, and two identical
    # frequency. As a hack, compute WCRT and WCEC of single frequency schemes by giving
    # a pair of adjacent frequencies.
    for processor_param_pair in ult.divide_into_adjacent_freq_pair(processor_param):
        # For every pair of adjacent frequency, get the WCRT and WCEC for the f_low. ILP
        # model defaults all nodes to f_low on creation.
        time_model = wcrt_wcec_analyser.IlpModel(tccfg, processor_param_pair)
        energy_model = wcrt_wcec_analyser.IlpModel(tccfg, processor_param_pair)
        energy_model.convert_cost_to_energy()

        time_model.solve()
        energy_model.solve()

        wcrt = time_model.get_WCRT_WCEC()
        wcec = energy_model.get_WCRT_WCEC()

        wcrt_values_fix_freq.append(wcrt)

        if not known_longest_path_tccfg_node:
            known_longest_path_tccfg_node = time_model.get_longest_path(sort_node=True)
            known_longest_path = [n.id for n in known_longest_path_tccfg_node]

        wcrt_path = [n.id for n in time_model.get_longest_path(sort_node=True)]
        wcec_path = [n.id for n in energy_model.get_longest_path(sort_node=True)]

        if wcrt_path != known_longest_path or wcec_path != known_longest_path:
            logger.critical(
                "The Longest path between single-ferquency schemes are different"
            )

        wcrt_wcec_pair = dclass.TimeEnergyPair(wcrt, wcec)
        single_freq_schemes.append(
            dclass.HeuristicResult(
                wcrt_wcec_pair,
                (
                    processor_param_pair.opt_pts[0].freq,
                    processor_param_pair.opt_pts[0].freq,
                ),
                True,
                dclass.SchemeType.SINGLE,
            )
        )

    # Set frequency to f_high to compute the last single frequency scheme
    f_high = max(time_model.available_freq)
    for node in tccfg.get_all_nodes():
        time_model.set_node_freq(node.id, f_high)
        energy_model.set_node_freq(node.id, f_high)

    time_model.solve()
    energy_model.solve()

    wcrt = time_model.get_WCRT_WCEC()
    wcec = energy_model.get_WCRT_WCEC()
    wcrt_path = [n.id for n in time_model.get_longest_path(sort_node=True)]
    wcec_path = [n.id for n in energy_model.get_longest_path(sort_node=True)]

    wcrt_values_fix_freq.append(wcrt)

    if wcrt_path != known_longest_path or wcec_path != known_longest_path:
        logger.critical(
            "The Longest path between single-ferquency schemes are different"
        )

    wcrt_wcec_pair = dclass.TimeEnergyPair(wcrt, wcec)
    single_freq_schemes.append(
        dclass.HeuristicResult(
            wcrt_wcec_pair,
            (
                processor_param_pair.opt_pts[1].freq,
                processor_param_pair.opt_pts[1].freq,
            ),
            True,
            dclass.SchemeType.SINGLE,
        )
    )

    return known_longest_path_tccfg_node, single_freq_schemes, wcrt_values_fix_freq


def compute_two_freq_schemes(
    tccfg: tccfgtool.Tccfg,
    processor_param: wcrt_wcec_analyser.ProcessorParameters,
    known_schemes: list[dclass.HeuristicResult],
    longest_path: list[tccfgtool.TCCFGNode],
    scheme_type: dclass.SchemeType,
    sort_func,
    wcrt_values_fix_freq,
) -> tuple[list[dclass.HeuristicResult], list[dclass.HeuristicResult], int]:
    """Produce points between two adjacent frequencies in the (WCRT, WCEC) space.

    TODO: Update doc string
    If `f_low_to_high` is True, all nodes start at f_low. The frequency of nodes in
    the longest path is increased based on the reverse execution order. Outliers are
    detected by WCRT analysis.

    If `f_low_to_high` is False. All nodes start at f_high. The frequency of nodes
    in the longest path is decreased based on their execution order. Outliers are
    detected by WCEC analysis.

    Both value of `f_low_to_high` produce the same set of (WCRT, WCEC) constraints.

    Args:
        tccfg (tccfgtool.Tccfg): TCCFG.
        processor_param (wcrt_wcec_analyser.ProcessorParameters): A processor parameter.
        sort_func (Callable[[List[tccfgtool.TCCFGNode]], List[tccfgtool.TCCFGNode]]):
            Function for sorting nodes. Default is None, sort by execution order.

        known_schemes (List[dclass.HeuristicResult]): Known schemes. If the execution
            time and energy consumption of p_crit is dominated by a known scheme, skip
            its analysis.

        longest_path (List[tccfgtool.TCCFGNode]): Longest path in the TCCFG in terms
            processor cycles.

    Returns:
        Tuple[List[dclass.HeuristicResult], List[dclass.HeuristicResult],
            List[dclass.HeuristicResult]]: [single_freq_schemes,
            two_adjacent_freq_schemes, two_non_adjacent_freq_schemes]:

    Todo:
        * Skip shared node when modifying frequencies (Nodes with the same address).

    """
    ilp_calls = 0
    computed_schemes: list[dclass.HeuristicResult] = []
    ideal_schemes: list[dclass.HeuristicResult] = []

    # Forward on p_crit
    c_schemes, i_schemes, ilp = _compute_two_freq_schemes_one_way(
        tccfg,
        processor_param,
        known_schemes,
        longest_path,
        False,
        scheme_type,
        sort_func,
        wcrt_values_fix_freq,
    )

    computed_schemes.extend(c_schemes)
    ideal_schemes.extend(i_schemes)
    ilp_calls += ilp

    return computed_schemes, ideal_schemes, ilp_calls


def _compute_two_freq_schemes_one_way(
    tccfg: tccfgtool.Tccfg,
    processor_param: wcrt_wcec_analyser.ProcessorParameters,
    known_schemes: list[dclass.HeuristicResult],
    longest_path: list[tccfgtool.TCCFGNode],
    p_crit_reverse: bool,
    scheme_type: dclass.SchemeType,
    sort_func,
    wcrt_values_fix_freq,
) -> tuple[list[dclass.HeuristicResult], list[dclass.HeuristicResult], int]:
    """TODO:docstring

    Args:
        tccfg (tccfgtool.Tccfg): [description]
        processor_param (wcrt_wcec_analyser.ProcessorParameters): [description]
        sort_func (Callable[[List[tccfgtool.TCCFGNode]], List[tccfgtool.TCCFGNode]]): [description]
        known_schemes (List[dclass.HeuristicResult]): [description]
        longest_path (List[tccfgtool.TCCFGNode]): [description]
        p_crit_reverse (bool): [description]

    Returns:
        Tuple[List[dclass.HeuristicResult], List[dclass.HeuristicResult], int]: [description]
    """
    ilp_calls = 0
    computed_schemes: list[dclass.HeuristicResult] = []
    ideal_schemes: list[dclass.HeuristicResult] = []

    longest_path_node_ids: set[str] = {n.id for n in longest_path}

    frequencies_used = (
        processor_param.opt_pts[0].freq,
        processor_param.opt_pts[1].freq,
    )

    time_model = wcrt_wcec_analyser.IlpModel(tccfg, processor_param)
    energy_model = wcrt_wcec_analyser.IlpModel(tccfg, processor_param)
    energy_model.convert_cost_to_energy()

    f_low = min(time_model.available_freq)
    f_high = max(time_model.available_freq)

    wcrt_start = max(wcrt_values_fix_freq)
    wcrt_end = min(wcrt_values_fix_freq)
    delta = (wcrt_start - wcrt_end) * WCRT_INCREMENT_PERCENTAGE
    wcrt_constr = wcrt_start

    wcrt = None
    while True:
        wcrt_constr -= delta
        logger.info("WCRT_constraint:" + str(wcrt_constr))
        if wcrt_constr <= wcrt_end:
            break

        # ----- skip wcrt constraint pairs if it is dominated -----
        if wcrt is not None and wcrt <= wcrt_constr:
            continue

        # ----- Adjust frequency on other path -----
        logger.debug(f"Check for WCRT {wcrt_constr}")
        time_model.solve()
        ilp_calls += 1

        scheme_found = True
        critical_path = time_model.get_longest_path(sort_node=True)

        while wcrt is None or wcrt > wcrt_constr:
            # Find free nodes
            free_nodes: list[tccfgtool.TCCFGNode] = []
            for n in critical_path:
                if time_model.get_node_freq(n.id) == f_high:
                    continue
                free_nodes.append(n)

            if not free_nodes:
                logger.warning("Outlier path has no free nodes.")
                scheme_found = False
                break

            free_nodes = sort_func(free_nodes)

            for n in free_nodes:
                logger.debug(f"Setting node {n.id} to {f_high}Mhz.")
                time_model.set_node_freq(n.id, f_high)
                energy_model.set_node_freq(n.id, f_high)

                path_et, path_ec = ult.compute_path_wcrt_wcec(critical_path, time_model)
                if path_et <= wcrt_constr:
                    time_model.solve()
                    ilp_calls += 1
                    wcrt = time_model.get_WCRT_WCEC()
                    break

            else:
                scheme_found = False
                logger.debug(f"Scheme not found at for wcrt constraint {wcrt_constr}")
                break

        energy_model.solve()
        wcec = energy_model.get_WCRT_WCEC()
        wcrt_wcec_pair = dclass.TimeEnergyPair(wcrt, wcec)
        ilp_calls += 1

        computed_schemes.append(
            dclass.HeuristicResult(
                wcrt_wcec_pair, frequencies_used, scheme_found, scheme_type
            )
        )

    return computed_schemes, ideal_schemes, ilp_calls


def heuristic_emsoft_2016(
    tccfg: tccfgtool.Tccfg,
    processor_param: wcrt_wcec_analyser.ProcessorParameters,
    sort_func,
) -> tuple[list[dclass.HeuristicResult], list[dclass.HeuristicResult], int]:
    """Produce Pareto points for a TCCFG in the (WCRT, WCEC) space.

    Args:
        tccfg (tccfgtool.Tccfg): Input TCCFG.
        processor_param (wcrt_wcec_analyser.ProcessorParameters): Processor paramenter.

        sort_func (Callable[[List[tccfgtool.TCCFGNode]], List[tccfgtool.TCCFGNode]],
            optional): Function for prioritising node in a path. Used to determine
            the order for frequency changing. Defaults to their execution order.

    Returns:
        Tuple[List[dclass.HeuristicResult], List[dclass.HeuristicResult]]:
            computed_schemes, ideal_schemes

    """

    computed_schemes: list[dclass.HeuristicResult] = []
    ideal_schemes: list[dclass.HeuristicResult] = []
    ilp_calls = 0

    # --------- Compute single frequency schemes ----------
    longest_path, single_freq_schemes, wcrt_values_fix_freq = (
        compute_single_freq_schemes(tccfg, processor_param)
    )
    computed_schemes.extend(single_freq_schemes)
    ideal_schemes.extend(single_freq_schemes)
    # One WCRT and one WCEC analysis for each frequency
    ilp_calls += len(processor_param.opt_pts) * 2

    # ----------- Get two adjacent frequencies schemes ----------
    processor_param_pair: wcrt_wcec_analyser.ProcessorParameters
    for processor_param_pair in ult.divide_into_adjacent_freq_pair(processor_param):
        computed_adj, ideal_adj, ilp_calls_adj = compute_two_freq_schemes(
            tccfg,
            processor_param_pair,
            single_freq_schemes.copy(),
            longest_path.copy(),
            dclass.SchemeType.ADJACENT_PAIR,
            sort_func,
            wcrt_values_fix_freq,
        )

        computed_schemes.extend(computed_adj)
        ideal_schemes.extend(ideal_adj)
        ilp_calls += ilp_calls_adj

    # ----------- Get two non-adjacent frequencies schemes ----------
    # if len(processor_param.opt_pts) > 2:
    #     logger.info("Checking non-adjacent paris")
    #     for processor_param_pair in ult.divide_into_non_adjacent_freq_pair(
    #         processor_param
    #     ):
    #         computed_n_adj, ideal_n_adj, ilp_calls_n_adj = compute_two_freq_schemes(
    #             tccfg,
    #             processor_param_pair,
    #             sort_func,
    #             ideal_schemes.copy(),
    #             longest_path.copy(),
    #             dclass.SchemeType.NON_ADJACENT_PAIR,
    #         )
    #         if ideal_n_adj:
    #             logger.info("Non-dominated idea schemes with non-adjacent frequencies.")
    #         if computed_n_adj:
    #             logger.info(
    #                 "Non-dominated computed schemes with non-adjacent frequencies."
    #             )
    #
    #         computed_schemes.extend(computed_n_adj)
    #         ideal_schemes.extend(ideal_n_adj)
    #         ilp_calls += ilp_calls_n_adj

    # ----- Try to recompute failed scheme with a different sorting algorithm -----
    # Find WCRT and WCEC constraints for failed scheme.
    #

    return computed_schemes, ideal_schemes, ilp_calls
