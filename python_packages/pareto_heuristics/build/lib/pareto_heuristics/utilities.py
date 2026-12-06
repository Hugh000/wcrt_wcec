"""Utilities used by the heuristics."""
import logging
import os
from collections.abc import Generator
from collections.abc import Iterable

import tccfgtool
import wcrt_wcec_analyser
from pareto_heuristics.meta import dclass

logger: logging.Logger = logging.getLogger(__name__)

LATEX_PLOT_STYLES = {
    "Dominated": "    \\addplot [only marks, draw opacity=0, fill={red!60!white}, "
    "mark=*, mark size={{0.25mm}}] coordinates{%\n"
    "        $$COORDINATES$$\n"
    "    };",
    #
    # "Potential optima": "    \\addplot [only marks, draw opacity=0, "
    # "fill={red!60!white},  mark=*, mark size={{0.25mm}}] coordinates{%\n"
    # "        $$COORDINATES$$\n"
    # "    };",
    #
    # "Ideal": "    \\addplot [only marks, draw opacity=0, "
    # "fill={brown!60!white},  mark=*, mark size={{0.25mm}}] coordinates{%\n"
    # "        $$COORDINATES$$\n"
    # "    };",
    #
    "Non-domiated in set": "    \\addplot [only marks, draw opacity=0, "
    "fill={yellow!60!white},  mark=*, mark size={{0.25mm}}] coordinates{%\n"
    "        $$COORDINATES$$\n"
    "    };",
    #
    "Pareto optima": "    \\addplot [only marks, draw opacity=0, "
    "fill={green!60!white},  mark=*, mark size={{0.25mm}}] coordinates{%\n"
    "        $$COORDINATES$$\n"
    "    };",
    #
    "Single-frequency": "    \\addplot [only marks, draw opacity=0, "
    "fill={blue!60!white} , mark=*, mark size={{0.25mm}}] coordinates{%\n"
    "        $$COORDINATES$$\n"
    "    };",
}


def compute_path_wcrt_wcec(
    path: list[tccfgtool.TCCFGNode], model: wcrt_wcec_analyser.IlpModel, p_crit=False,
) -> tuple[float, float]:
    """Compute the time and energy consumption of a path.

    TODO: Update input
    Args:
        path (List[tccfgtool.TCCFGNode]): Execution path with nodes in their
            execution order.

        model (wcrt_wcec_analyser.IlpModel): ILP model for computing WCRT or WCEC. Use
            for accessing the frequencies of nodes, and the node_cost_calculator.

    Returns:
        Tuple[float, float]: Description.

    """
    node_cal = model.node_cost_calculator
    wcrt = 0.0
    wcec = 0.0
    prev_freq = None
    prev_node_type = None

    num_delay = 0

    for node in path:
        freq = model.get_node_freq(node.id)
        if freq is None:
            logger.error(
                "Nodes with node DVFS points is not supported yet.\n"
                f"Ignoring node {node.id}."
            )
            continue

        # Outflow edge of an EOT, FORK, KILL has no delay. Inflow edges of a Join has no
        # delay.
        if (
            prev_freq is not None
            and prev_freq != freq
            and prev_node_type not in (tccfgtool.EOT, tccfgtool.FORK, tccfgtool.KILL)
            and node.type != tccfgtool.JOIN
        ):
            num_delay += 1
            wcrt += node_cal.get_node_time_cost(node.id, freq, True)
            wcec += node_cal.get_node_energy_cost(node.id, freq, True)
        else:
            wcrt += node_cal.get_node_time_cost(node.id, freq, False)
            wcec += node_cal.get_node_energy_cost(node.id, freq, False)

        prev_freq = freq
        prev_node_type = node.type

    if p_crit and num_delay != 1:
        logger.error(f"P_crit has {num_delay} switch penalty (should always be 1)")

    return wcrt, wcec


def divide_into_adjacent_freq_pair(
    processor_param: wcrt_wcec_analyser.ProcessorParameters,
) -> Generator[wcrt_wcec_analyser.ProcessorParameters, None, None]:
    """Divide operating points into pairs of adjacent frequencies.

    Yields:
        Generates[wcrt_wcec_analyser.ProcessorParameters]: Processor parameter with two
            adjacent frequencies.

    """
    freq: list[wcrt_wcec_analyser.OperationPoint] = list(processor_param.opt_pts)
    freq.sort(key=lambda x: x.freq)

    for i in range(len(freq) - 1):
        processor_param_pair = wcrt_wcec_analyser.ProcessorParameters(
            opt_pts=(freq[i], freq[i + 1]),
            A=processor_param.A,
            C=processor_param.C,
            E=processor_param.E,
            I_leak=processor_param.I_leak,
            dvfs_time_penalty=processor_param.dvfs_time_penalty,
            cell_count=processor_param.cell_count,
        )
        yield processor_param_pair


def divide_into_non_adjacent_freq_pair(
    processor_param: wcrt_wcec_analyser.ProcessorParameters,
) -> Generator[wcrt_wcec_analyser.ProcessorParameters, None, None]:
    """Divide operating points into pairs of adjacent frequencies.

    Yields:
        Generates[wcrt_wcec_analyser.ProcessorParameters]: Processor parameter with two
            adjacent frequencies.

    """
    freq: list[wcrt_wcec_analyser.OperationPoint] = list(processor_param.opt_pts)
    freq.sort(key=lambda x: x.freq)

    for i in range(0, len(freq) - 2):
        for j in range(i + 2, len(freq)):
            processor_param_pair = wcrt_wcec_analyser.ProcessorParameters(
                opt_pts=(freq[i], freq[j]),
                A=processor_param.A,
                C=processor_param.C,
                E=processor_param.E,
                I_leak=processor_param.I_leak,
                dvfs_time_penalty=processor_param.dvfs_time_penalty,
                cell_count=processor_param.cell_count,
            )
            yield processor_param_pair


def generate_te_pairs(
    te_points: list[dclass.TimeEnergyPair],
) -> Generator[tuple[dclass.TimeEnergyPair, dclass.TimeEnergyPair], None, None]:
    """Return pairs of adjacent points.

    Point are first ordered by execution time from short to long, then by energy
    consumption from more to less if the execution times are equal. Then the function
    returns every pairs of adjacent points.

    For a list (after sorting) [pt1, pt2, pt3], return (pt1, pt2) then (pt2, pt3).

    Args:
        te_points (List[dclass.TimeEnergyPair]): List of coordinates in the (Time, Energy) space.

    Yields:
        Generator[Tuple[dclass.TimeEnergyPair, dclass.TimeEnergyPair], None, None]: A
        pair of adjacent points.

    """
    sorted_list = sorted(te_points, key=lambda pt: (pt.time, -pt.energy))
    for index in range(len(sorted_list) - 1):
        yield (sorted_list[index], sorted_list[index + 1])


def write_results_to_latex(
    computed_schemes: list[dclass.HeuristicResult],
    ideal_schemes: list[dclass.HeuristicResult],
    output_file: str,
    width: str = "6.95cm",
    height: str = "5.25cm",
) -> None:
    """Write the heuristic results to a Tikz figure.

    Args:
        computed_schemes (Iterable[dclass.HeuristicResult]): Computed results.
        ideal_schemes (Iterable[dclass.HeuristicResult]): Ideal case.
        penalty (dclass.TimeEnergyPair): A pair of Time(μs) and energy penaltys (μJ).
        output_file (str): Path of the output file.
        width (str, optional): Width of the Tikz figure. Defaults to "6.95cm".
        height (str, optional): Height of the Tikz figure. Defaults to "5.25cm".
    """

    def _generate_plot_commands() -> str:
        """
        Generates PGFplots commands to plot the heuristic results as a scatter figure.

        The commands should be enclosed in a axis environment in the latex file.

        Args:
            results (Iterable[dclass.HeuristicResult]): Heuristic results.

        Returns:
            str: PGFplots commands.

        """
        results_by_type: dict[str, list[tuple[float, float]]] = {}
        results_by_type["Single-frequency"] = []
        results_by_type["Dominated"] = []
        results_by_type["Non-domiated in set"] = []
        results_by_type["Pareto optima"] = []
        results_by_type["Ideal"] = []
        results_by_type["Potential optima"] = []

        # --- Extract Pareto optima, and put the others in to a list ---
        non_optima_schemes = []
        for res in computed_schemes:
            if res.scheme_type == dclass.SchemeType.SINGLE:
                results_by_type["Single-frequency"].append(
                    (res.t_e_pair.time, res.t_e_pair.energy)
                )
            elif res.pcrit_dominated_by_all_paths:
                results_by_type["Pareto optima"].append(
                    (res.t_e_pair.time, res.t_e_pair.energy)
                )
            else:
                non_optima_schemes.append(res)

        # --- Extract non-dominated schemes in the set from the non-optima schemes ---
        for res in non_optima_schemes:
            for res2 in computed_schemes:
                if (
                    res2.t_e_pair.time < res.t_e_pair.time
                    and res2.t_e_pair.energy < res.t_e_pair.energy
                ):
                    results_by_type["Dominated"].append(
                        (res.t_e_pair.time, res.t_e_pair.energy)
                    )
                    break
            else:
                results_by_type["Non-domiated in set"].append(
                    (res.t_e_pair.time, res.t_e_pair.energy)
                )
        # --- Add the cooresponding ideal schemes for all dominated schemes ---
        if len(computed_schemes) == len(ideal_schemes):
            for index, res in enumerate(computed_schemes):
                if res.pcrit_dominated_by_all_paths:
                    continue
                else:
                    t_e_pair = (res.t_e_pair.time, res.t_e_pair.energy)
                    if t_e_pair not in results_by_type["Non-domiated in set"]:
                        ideal_res = ideal_schemes[index]
                        t_e_pair = (ideal_res.t_e_pair.time, ideal_res.t_e_pair.energy)
                        results_by_type["Potential optima"].append(t_e_pair)
        else:
            logger.critical(
                "The number of computed schemes does not equal to the number of ideal "
                "schemes. Skip finding 'Potential optima'."
            )

        # for index, res in enumerate(computed_schemes)

        # --- Add all the ideal schemes ---
        for res in ideal_schemes:
            results_by_type["Ideal"].append((res.t_e_pair.time, res.t_e_pair.energy))

        plot_commands: list[str] = []

        types_of_points = 0
        for type_name in LATEX_PLOT_STYLES:
            if type_name in results_by_type and results_by_type[type_name]:
                types_of_points += 1

        for type_name in LATEX_PLOT_STYLES:
            if type_name not in results_by_type or not results_by_type[type_name]:
                continue

            str_coordinates = [f"({r[0]},{r[1]})" for r in results_by_type[type_name]]
            coordinates = "\n        ".join(str_coordinates)
            cmd = LATEX_PLOT_STYLES[type_name].replace("$$COORDINATES$$", coordinates)
            # Plot legend if more than one data set
            if types_of_points > 1:
                cmd = cmd + f"\n    \\addlegendentry{{{type_name}}}"
            plot_commands.append(cmd)

        pareto_front_points = (
            results_by_type["Pareto optima"]
            + results_by_type["Single-frequency"]
            + results_by_type["Non-domiated in set"]
        )
        # Sort by time, small to large, then energy, large to small
        pareto_front_points.sort(key=lambda r: (r[0], -r[1]))
        str_coordinates = [f"(axis cs: {r[0]},{r[1]})" for r in pareto_front_points]
        cmd = "\n    \\draw[blue]\n        "
        cmd = cmd + " -|\n        ".join(str_coordinates)
        cmd = cmd + ";"
        plot_commands.append(cmd)

        return "\n\n".join(plot_commands)

    output_file = os.path.abspath(output_file)
    output_folder = os.path.dirname(output_file)
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    min_wcrt = min(computed_schemes, key=lambda res: res.t_e_pair.time).t_e_pair.time
    max_wcrt = max(computed_schemes, key=lambda res: res.t_e_pair.time).t_e_pair.time
    min_wcec = min(
        computed_schemes, key=lambda res: res.t_e_pair.energy
    ).t_e_pair.energy
    max_wcec = max(
        computed_schemes, key=lambda res: res.t_e_pair.energy
    ).t_e_pair.energy

    plot_command = _generate_plot_commands()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    with open(script_dir + "/resource/plot_pareto_front_template.tex", "r") as file:
        latex_file: str = file.read()

    file_name = os.path.splitext(os.path.basename(output_file))[0]

    latex_file = latex_file.replace("$$FILENAME$$", file_name)
    latex_file = latex_file.replace("$$WIDTH$$", width)
    latex_file = latex_file.replace("$$HEIGHT$$", height)
    latex_file = latex_file.replace("$$X_MIN$$", str(min_wcrt * 0.9))
    latex_file = latex_file.replace("$$X_MAX$$", str(max_wcrt * 1.1))
    latex_file = latex_file.replace("$$Y_MIN$$", str(min_wcec * 0.9))
    latex_file = latex_file.replace("$$Y_MAX$$", str(max_wcec * 1.1))
    latex_file = latex_file.replace("$$PLOT$$", plot_command)

    with open(output_file, "w") as file:
        file.write(latex_file)
