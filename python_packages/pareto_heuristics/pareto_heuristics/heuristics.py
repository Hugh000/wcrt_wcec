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

    return known_longest_path_tccfg_node, single_freq_schemes


def compute_two_freq_schemes(
    tccfg: tccfgtool.Tccfg,
    processor_param: wcrt_wcec_analyser.ProcessorParameters,
    sort_func: Callable[[list[tccfgtool.TCCFGNode]], list[tccfgtool.TCCFGNode]],
    known_schemes: list[dclass.HeuristicResult],
    longest_path: list[tccfgtool.TCCFGNode],
    scheme_type: dclass.SchemeType,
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
        sort_func,
        known_schemes,
        longest_path,
        False,
        scheme_type,
    )

    computed_schemes.extend(c_schemes)
    ideal_schemes.extend(i_schemes)
    ilp_calls += ilp

    # Backward on p_crit
    c_schemes, i_schemes, ilp = _compute_two_freq_schemes_one_way(
        tccfg,
        processor_param,
        sort_func,
        known_schemes,
        longest_path,
        True,
        scheme_type,
    )

    computed_schemes.extend(c_schemes)
    ideal_schemes.extend(i_schemes)
    ilp_calls += ilp

    return computed_schemes, ideal_schemes, ilp_calls


def _compute_two_freq_schemes_one_way(
    tccfg: tccfgtool.Tccfg,
    processor_param: wcrt_wcec_analyser.ProcessorParameters,
    sort_func: Callable[[list[tccfgtool.TCCFGNode]], list[tccfgtool.TCCFGNode]],
    known_schemes: list[dclass.HeuristicResult],
    longest_path: list[tccfgtool.TCCFGNode],
    p_crit_reverse: bool,
    scheme_type: dclass.SchemeType,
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

    known_schemes_check_index = 0
    if p_crit_reverse:
        f_start = f_high
        f_end = f_low

        for node in tccfg.nodes_by_id.values():
            time_model.set_node_freq(node.id, f_start)
            energy_model.set_node_freq(node.id, f_start)

        find_outlier_model = energy_model
        verification_model = time_model

        # When go from f_high to f_low, sort known schemes by WCRT from small to large,
        # then WCEC large to small.
        known_schemes.sort(
            key=lambda x: (x.t_e_pair.time, -x.t_e_pair.energy), reverse=False
        )

    else:
        f_start = f_low
        f_end = f_high
        find_outlier_model = time_model
        verification_model = energy_model

        # When go from f_low to f_high, sort known schemes by WCRT from large to small,
        # then WCEC small to large, as we want to always compare with a known scheme
        # with smaller WCRT than the WCRT and WCEC constraints.
        known_schemes.sort(
            key=lambda x: (x.t_e_pair.time, -x.t_e_pair.energy), reverse=True
        )

    # Increase frequency of the node in the longest path. Skip the last node, which make
    # a single-frequency scheme.
    next_node_in_longest_path: tccfgtool.TCCFGNode
    for longest_path_index, node_in_longest_path in enumerate(longest_path[:-1]):
        if find_outlier_model.get_node_freq(node_in_longest_path.id) == f_end:
            logger.error("Node in the longest path is already at f_end.")
            sys.exit()

        # ----- Set next node in the longest path to target frequency ----
        find_outlier_model.set_node_freq(node_in_longest_path.id, f_end)
        verification_model.set_node_freq(node_in_longest_path.id, f_end)

        # ----- Make sure there is at least one delay in p_crit -----
        #
        # Outflow of EOT, fork, and kill do not have penlaty. Inflow edges of a join do
        # not have penlaty. When going in reverse order in p_crit, check the next node
        # type.

        # longest_path_reversed = [..., len -3, len - 2, len - 1]. The index range
        # is [0, len-2].
        if node_in_longest_path.type in (
            tccfgtool.END,
            tccfgtool.EOT,
            tccfgtool.FORK,
            tccfgtool.KILL,
        ):
            continue
        if longest_path_index < len(longest_path) - 2:
            next_node_in_longest_path = longest_path[longest_path_index + 1]
            if next_node_in_longest_path.type in tccfgtool.JOIN:
                continue
            # B1 (T1) -> Join(T0, not execute) -> B2 (T2), the join is the longest path.
            # Longest path = [B1, B2]
            if node_in_longest_path.thread.id != next_node_in_longest_path.thread.id:
                continue

        # ----- Compute the WCRT and WCEC of the longest path as constraints -----
        wcrt_constr, wcec_constr = ult.compute_path_wcrt_wcec(
            longest_path, find_outlier_model, True
        )

        # ----- skip constraint pairs if it is dominated -----
        #
        # Find the first scheme that can dominate the WCRT and WCEC constraints
        if p_crit_reverse:
            while (
                known_schemes[known_schemes_check_index].t_e_pair.energy >= wcec_constr
            ):
                known_schemes_check_index += 1
                if known_schemes_check_index >= len(known_schemes):
                    known_schemes_check_index = -1
                    break
        else:
            while known_schemes[known_schemes_check_index].t_e_pair.time >= wcrt_constr:
                known_schemes_check_index += 1
                if known_schemes_check_index >= len(known_schemes):
                    known_schemes_check_index = -1
                    break

        # Check if the ET and EC of the longest path is dominated
        if (
            known_schemes_check_index >= 0
            and known_schemes[known_schemes_check_index].t_e_pair.time <= wcrt_constr
            and known_schemes[known_schemes_check_index].t_e_pair.energy <= wcec_constr
        ):
            logger.debug(f"({wcrt_constr}, {wcec_constr}) is dominated")

            wcrt_wcec_pair = dclass.TimeEnergyPair(wcrt_constr, wcec_constr)

            ideal_schemes.append(
                dclass.HeuristicResult(
                    wcrt_wcec_pair, frequencies_used, None, scheme_type
                )
            )
            computed_schemes.append(
                dclass.HeuristicResult(
                    wcrt_wcec_pair, frequencies_used, None, scheme_type
                )
            )
            continue

        # ----- Adjust frequency on other path -----
        logger.debug(f"Check for WCRT {wcrt_constr}, WCEC {wcec_constr}")
        find_outlier_model.solve()
        ilp_calls += 1

        scheme_found = True
        critical_path = find_outlier_model.get_longest_path(sort_node=True)

        while not {n.id for n in critical_path}.issubset(longest_path_node_ids):
            # Find free nodes
            free_nodes: list[tccfgtool.TCCFGNode] = []
            for n in critical_path:
                if (
                    n.id in longest_path_node_ids
                    or find_outlier_model.get_node_freq(n.id) == f_end
                ):
                    continue

                free_nodes.append(n)

            if not free_nodes:
                logger.warning("Outlier path has no free nodes.")
                scheme_found = False
                break

            free_nodes = sort_func(free_nodes)

            for n in free_nodes:
                logger.debug(f"Setting node {n.id} to {f_end}Mhz.")
                find_outlier_model.set_node_freq(n.id, f_end)
                verification_model.set_node_freq(n.id, f_end)

                verification_model.solve()
                ilp_calls += 1
                verification_path_set = {
                    n.id for n in verification_model.get_longest_path()
                }
                # TODO: improve WCEC detection.
                # NOTE: Avoid rounding issue. Instead of checking WCEC, if WCEC
                # critical path is not p_crit, revert changes.
                if not verification_path_set.issubset(longest_path_node_ids):
                    if n.id in verification_path_set:
                        logger.debug(f"Revert node {n.id} to {f_start}.")
                        find_outlier_model.set_node_freq(n.id, f_start)
                        verification_model.set_node_freq(n.id, f_start)
                        continue

                path_et, path_ec = ult.compute_path_wcrt_wcec(
                    critical_path, find_outlier_model
                )
                if (path_et <= wcrt_constr) and (path_ec <= wcec_constr):
                    find_outlier_model.solve()
                    ilp_calls += 1
                    critical_path = find_outlier_model.get_longest_path(sort_node=True)
                    break

            else:
                scheme_found = False
                logger.debug(f"Scheme not found at ({wcrt_constr}, {wcec_constr})")
                break

        # NOTE: Do not use the WCRT WCEC from the ILP model to check whether the
        # contraints are met. There are rounding errors.
        ideal_schemes.append(
            dclass.HeuristicResult(
                dclass.TimeEnergyPair(wcrt_constr, wcec_constr),
                frequencies_used,
                True,
                scheme_type,
            )
        )

        if not scheme_found:
            time_model.solve()
            wcrt = time_model.get_WCRT_WCEC()
            energy_model.solve()
            wcec = energy_model.get_WCRT_WCEC()
            wcrt_wcec_pair = dclass.TimeEnergyPair(wcrt, wcec)
            ilp_calls += 2
        else:
            wcrt_wcec_pair = dclass.TimeEnergyPair(wcrt_constr, wcec_constr)

        computed_schemes.append(
            dclass.HeuristicResult(
                wcrt_wcec_pair, frequencies_used, scheme_found, scheme_type
            )
        )

    return computed_schemes, ideal_schemes, ilp_calls


def heuristic(
    tccfg: tccfgtool.Tccfg,
    processor_param: wcrt_wcec_analyser.ProcessorParameters,
    sort_func: (
        Callable[[list[tccfgtool.TCCFGNode]], list[tccfgtool.TCCFGNode]] | None
    ) = None,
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

    if sort_func is None:
        logger.warning(
            "No sorting function is given for prioritising nodes. "
            "Use Default: by execution order."
        )
        sort_func = lambda x: x

    # --------- Compute single frequency schemes ----------
    longest_path, single_freq_schemes = compute_single_freq_schemes(
        tccfg, processor_param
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
            sort_func,
            single_freq_schemes.copy(),
            longest_path.copy(),
            dclass.SchemeType.ADJACENT_PAIR,
        )

        computed_schemes.extend(computed_adj)
        ideal_schemes.extend(ideal_adj)
        ilp_calls += ilp_calls_adj

    # ----------- Get two non-adjacent frequencies schemes ----------
    if len(processor_param.opt_pts) > 2:
        logger.info("Checking non-adjacent paris")
        for processor_param_pair in ult.divide_into_non_adjacent_freq_pair(
            processor_param
        ):
            computed_n_adj, ideal_n_adj, ilp_calls_n_adj = compute_two_freq_schemes(
                tccfg,
                processor_param_pair,
                sort_func,
                ideal_schemes.copy(),
                longest_path.copy(),
                dclass.SchemeType.NON_ADJACENT_PAIR,
            )
            if ideal_n_adj:
                logger.info("Non-dominated idea schemes with non-adjacent frequencies.")
            if computed_n_adj:
                logger.info(
                    "Non-dominated computed schemes with non-adjacent frequencies."
                )

            computed_schemes.extend(computed_n_adj)
            ideal_schemes.extend(ideal_n_adj)
            ilp_calls += ilp_calls_n_adj

    # ----- Try to recompute failed scheme with a different sorting algorithm -----
    # Find WCRT and WCEC constraints for failed scheme.
    #

    return computed_schemes, ideal_schemes, ilp_calls
