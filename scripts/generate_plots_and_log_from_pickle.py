"""Generate latex plots and analysis log for the Pareto fronts."""

import glob
import os
import pickle
import subprocess

import pareto_heuristics
import wcrt_wcec_analyser
import tccfgtool

script_path = os.path.dirname(os.path.realpath(__file__))
result_dir_path = os.path.dirname(script_path)
result_dirs = glob.glob(f"{result_dir_path}/results_*")
benchmark_path = f"{result_dir_path}/benchmarks/compressed"

# Maybe due to a percentage calculation error. The energy is many times smaller.
# The final plot will multiple the energy by this energy_correction_factor
# For the v1, based on 'Flasher' example offset, the factor is 10000
energy_correction_factor = 10000

LATEX_FIGURES_TEMPLATE = r"""\documentclass[tikz]{standalone}
\usepackage{pgfplots}
\usepackage{upgreek}
\pagestyle{empty}

\begin{document}
\IfStandalone{}{
    \tikzsetnextfilename{CruiseControlIEEE.exe}
    \tikzsetexternalprefix{./output/}
}
\begin{tikzpicture}
    \begin{axis}[%
        width=6.95cm,%
        height=5.25cm,%
        legend cell align={left},%pareto_heuristics.
        legend style={draw=white!80.0!black},%
        tick align=outside,%
        tick pos=left,%pareto_heuristics.
        axis lines=left,%
        separate axis lines,%
        xmin=$$XMIN$$, xmax=$$XMAX$$,%
        ymin=$$YMIN$$, ymax=$$YMAX$$,%
        xlabel={Execution Time~($\upmu$s)},%
        ylabel={Energy Consumption~($\upmu$J)},%
        clip mode=individual,%Draw marker on the same layer of line. Otherwise markers will cover the Pareto front staircase line.
    ]
    $$FIGURES$$
    \end{axis}
\end{tikzpicture}
\end{document}
"""

LATEX_ALL_FIGURES_TEMPLATE = r"""\documentclass{article}
\usepackage{standalone}  % Trim standalone environment when importing.
\usepackage{caption} % `'captionof` command
\usepackage{pgfplots} % Draw 2-D scatter figures
\usepackage{tikz}    % Drawing figures
\usepackage{upgreek}
\usetikzlibrary{external}
\newcommand{\showfig}[1]{
\begin{center}%
    \input{#1.tex}%
    \captionof{figure}{#1}%
\end{center}%
}
% Externalise tikz file if shell-escape is enabled
% (Compile each tikz figure into a PDF)
\makeatletter
\ifcase\pdf@shellescape
    \message{No shell escape}
    \or
    \message{Unrestricted shell escape}
    \tikzexternalize
    % Uncomment if needed. Force regenerating all figures.
    % \tikzset{external/force remake}
    \or
    \message{Restricted shell escape}\fi
\makeatother

\begin{document}
$$FIGURES$$
\end{document}

"""


def compute_scheme_area(
    schemes: list[pareto_heuristics.HeuristicResult],
) -> float:
    ## Due to rounding error, some adjacent frequency scheme is actually dominated by
    ## another adjacent frequency scheme, as they are being too close.
    ## Remove the dominated schemes

    clean_schemes = []
    for r1 in schemes:
        for r2 in schemes:
            if (
                r1.t_e_pair != r2.t_e_pair
                and r1.t_e_pair.time > r2.t_e_pair.time
                and r1.t_e_pair.energy > r2.t_e_pair.energy
            ):
                break
        else:
            clean_schemes.append(r1)

    s: pareto_heuristics.HeuristicResult
    # Sort scheme, time from small to large, then energy from large to small
    clean_schemes.sort(key=lambda s: (s.t_e_pair.time, -s.t_e_pair.energy))

    area = 0.0

    # Get area of all the pareto optima
    prev_scheme = None
    for s in clean_schemes:
        if prev_scheme is None:
            prev_scheme = s
            continue

        if not s.p_crit_dominated_by_all_paths:
            continue

        x = s.t_e_pair.time - prev_scheme.t_e_pair.time
        y = prev_scheme.t_e_pair.energy - s.t_e_pair.energy

        # If x or y is negative, change to zero
        if x < 0 or y < 0:
            print("Negative result when computing area")

        x = max(0, x)
        y = max(0, y)
        area += 0.5 * x * y

        prev_scheme = s

    # Minus the rectangle area between non-optima
    prev_scheme = None
    accumulated_y = 0.0
    for s in clean_schemes:
        if prev_scheme is None:
            prev_scheme = s
            continue

        if not prev_scheme.p_crit_dominated_by_all_paths:
            x = s.t_e_pair.time - prev_scheme.t_e_pair.time
            diff = max(0, accumulated_y * x)
            area -= diff

        if not s.p_crit_dominated_by_all_paths:
            y = prev_scheme.t_e_pair.energy - s.t_e_pair.energy
            accumulated_y += y

        else:
            accumulated_y = 0

        prev_scheme = s

    return area


def write_results_to_latex(
    schemes: list[pareto_heuristics.HeuristicResult], output_path: str
) -> None:
    ## Due to rounding error, some adjacent frequency scheme is actually dominated by
    ## another adjacent frequency scheme, as they are being too close.
    ## Remove the dominated schemes

    clean_schemes = []
    for r1 in schemes:
        for r2 in schemes:
            if (
                r1.t_e_pair != r2.t_e_pair
                and r1.t_e_pair.time > r2.t_e_pair.time
                and r1.t_e_pair.energy > r2.t_e_pair.energy
            ):
                break
        else:
            clean_schemes.append(r1)
    clean_schemes.sort(key=lambda s: (s.t_e_pair.time, -s.t_e_pair.energy))

    xmin = str(clean_schemes[0].t_e_pair.time * 0.95)
    ymax = str(clean_schemes[0].t_e_pair.energy * 1.05 * energy_correction_factor)
    xmax = str(clean_schemes[-1].t_e_pair.time * 1.05)
    ymin = str(clean_schemes[-1].t_e_pair.energy * 0.95 * energy_correction_factor)

    no_switch_schemes = [
        s for s in clean_schemes if s.scheme_type == pareto_heuristics.SchemeType.SINGLE
    ]
    no_switch_schemes.sort(key=lambda s: (s.t_e_pair.time, -s.t_e_pair.energy))

    one_switch_schemes = [
        s for s in clean_schemes if s.scheme_type != pareto_heuristics.SchemeType.SINGLE and s.p_crit_dominated_by_all_paths == True
    ]
    one_switch_schemes.sort(key=lambda s: (s.t_e_pair.time, -s.t_e_pair.energy))

    dominated_schemes = [
        s for s in clean_schemes if s.scheme_type != pareto_heuristics.SchemeType.SINGLE and s.p_crit_dominated_by_all_paths == False
    ]
    dominated_schemes.sort(key=lambda s: (s.t_e_pair.time, -s.t_e_pair.energy))

    no_switch_latex = one_switch_latex = more_than_one_switches_latex = None

    if one_switch_schemes:
        one_switch_latex = [
            "    \\addplot [only marks, draw opacity=0, fill={green!60!white},  mark=*, mark size={{0.25mm}}] coordinates{%"
        ]
        for s in one_switch_schemes:
            one_switch_latex.append(
                f"        ({s.t_e_pair.time},{s.t_e_pair.energy * energy_correction_factor})"
            )
        one_switch_latex.append("    };")
        one_switch_latex.append("    \\addlegendentry{Double Freq}")
        one_switch_latex = "\n".join(one_switch_latex)

    if no_switch_schemes:
        no_switch_latex = [
            "    \\addplot [only marks, draw opacity=0, fill={red!60!white} , mark=*, mark size={{0.25mm}}] coordinates{%"
        ]
        for s in no_switch_schemes:
            no_switch_latex.append(
                f"        ({s.t_e_pair.time},{s.t_e_pair.energy  * energy_correction_factor})"
            )
        no_switch_latex.append("    };")
        no_switch_latex.append("    \\addlegendentry{Single freq}")
        no_switch_latex = "\n".join(no_switch_latex)

    if dominated_schemes:
        dominated_latex = [
            "    \\addplot [only marks, draw opacity=0, fill={yellow!60!white} , mark=*, mark size={{0.25mm}}] coordinates{%"
        ]
        for s in dominated_schemes:
            dominated_latex.append(
                f"        ({s.t_e_pair.time},{s.t_e_pair.energy  * energy_correction_factor})"
            )
        dominated_latex.append("    };")
        dominated_latex.append("    \\addlegendentry{Failed schemes}")
        dominated_latex = "\n".join(dominated_latex)

    figure_code = ""
    if no_switch_latex:
        figure_code = no_switch_latex

    if one_switch_latex:
        figure_code = figure_code + "\n\n" + one_switch_latex

    if dominated_schemes:
        figure_code = figure_code + "\n\n" + dominated_latex

    # Draw indicative stair case parato front
    pareto_front = ["    \\draw[blue]"]
    for s in clean_schemes:
        if s == clean_schemes[-1]:
            pareto_front.append(
                f"        (axis cs: {s.t_e_pair.time},{s.t_e_pair.energy * energy_correction_factor});"
            )
        else:
            pareto_front.append(
                f"        (axis cs: {s.t_e_pair.time},{s.t_e_pair.energy * energy_correction_factor}) -|"
            )
    figure_code = figure_code + "\n\n" + "\n".join(pareto_front)

    output_str = LATEX_FIGURES_TEMPLATE.replace("    $$FIGURES$$", figure_code)
    output_str = output_str.replace("$$XMIN$$", xmin)
    output_str = output_str.replace("$$XMAX$$", xmax)
    output_str = output_str.replace("$$YMIN$$", ymin)
    output_str = output_str.replace("$$YMAX$$", ymax)
    with open(output_path, "w") as f:
        f.write(output_str)


def main():
    """Main function"""
    computed_schemes: list[pareto_heuristics.HeuristicResult]
    ideal_schemes: list[pareto_heuristics.HeuristicResult]
    analysis_time: float
    ilp_calls: int

    # Loop through all result folders, then loop through all pickles
    for d in result_dirs:
        pickle_path = f"{d}/python_pickle"
        latex_output_path = f"{d}/latex"
        log_path = f"{d}/log.txt"

        all_tex_figures: list[str] = []
        _ = subprocess.run(["rm", "-rf", latex_output_path])
        os.makedirs(latex_output_path)

        benchmark_summary = {}
        benchmark_non_dominated_computed_schemes = {}
        benchmark_non_dominated_ideal_schemes = {}

        # ---------- Go through all the results ----------
        for pickle_file in glob.glob(f"{pickle_path}/*.pickle"):
            program_name, sort_logic, _ = os.path.basename(pickle_file).split(".")
            print(program_name, sort_logic)

            if program_name not in benchmark_non_dominated_ideal_schemes:
                benchmark_non_dominated_computed_schemes[program_name] = []
                benchmark_non_dominated_ideal_schemes[program_name] = []

            with open(pickle_file, "rb") as f:
                (
                    computed_schemes,
                    ideal_schemes,
                    analysis_time,
                    ilp_calls,
                ) = pickle.load(f)
            if program_name not in benchmark_summary:
                benchmark_summary[program_name] = {}

            if sort_logic not in benchmark_summary[program_name]:
                benchmark_summary[program_name][sort_logic] = {}
            else:
                print(f"Combination '{program_name}, {sort_logic}' already parsed")
                continue

            pickle_stat = benchmark_summary[program_name][sort_logic]

            ##### Total number of schemes, analysis time, ILP solved #####
            pickle_stat["Analysis time"] = analysis_time
            pickle_stat["ILP solved"] = ilp_calls
            pickle_stat["Total number of schemes"] = len(computed_schemes)

            ##### Number of dominated and non-dominated computed schemes #####
            # Some scheme with 'p_crit_dominated_by_all_paths == True' is actually
            # dominated due to rounding issue. If the type of such a scheme is
            # SchemeType.ADJACENT_PAIR, treat as a non-dominated scheme. If it is
            # SchemeType.NON_ADJACENT_PAIR, treat as dominated scheme.

            non_dominated_computed_schemes: list[pareto_heuristics.HeuristicResult] = []
            dominated_computed_schemes: list[pareto_heuristics.HeuristicResult] = []

            # Exclude skipped schemes when comparing for dominances.
            non_skip_computed_scheme = [
                s for s in computed_schemes if s.p_crit_dominated_by_all_paths is True
            ]

            for r1 in non_skip_computed_scheme:
                for r2 in non_skip_computed_scheme:
                    if (
                        r1.t_e_pair != r2.t_e_pair
                        and r1.t_e_pair.time > r2.t_e_pair.time
                        and r1.t_e_pair.energy > r2.t_e_pair.energy
                        and (
                            r1.scheme_type
                            == pareto_heuristics.SchemeType.NON_ADJACENT_PAIR
                            or (
                                r1.scheme_type
                                == pareto_heuristics.SchemeType.ADJACENT_PAIR
                                and r1.p_crit_dominated_by_all_paths == False
                            )
                        )
                    ):
                        dominated_computed_schemes.append(r1)
                        break
                else:
                    non_dominated_computed_schemes.append(r1)

            # Add all the skipped schemes as dominated schemes
            dominated_computed_schemes.extend(
                [
                    s
                    for s in computed_schemes
                    if s.p_crit_dominated_by_all_paths is False
                ]
            )

            pickle_stat["Non-dominated computed schemes"] = len(
                non_dominated_computed_schemes
            )
            pickle_stat["Dominated computed schemes"] = len(dominated_computed_schemes)

            pickle_stat["Non-dominated single-freq schemes"] = 4

            pickle_stat["Non-dominated computed adjacent-freq schemes"] = len(
                [
                    s
                    for s in non_dominated_computed_schemes
                    if s.scheme_type == pareto_heuristics.SchemeType.ADJACENT_PAIR
                ]
            )

            pickle_stat["Non-dominated computed non-adjacent-freq schemes"] = len(
                [
                    s
                    for s in non_dominated_computed_schemes
                    if s.scheme_type == pareto_heuristics.SchemeType.NON_ADJACENT_PAIR
                ]
            )

            benchmark_non_dominated_computed_schemes[program_name].extend(
                non_dominated_computed_schemes
            )
            ##### Number of dominated and non-dominated ideal schemes #####
            non_dominated_ideal_schemes: list[pareto_heuristics.HeuristicResult] = []
            dominated_ideal_schemes: list[pareto_heuristics.HeuristicResult] = []

            for r1 in ideal_schemes:
                for r2 in ideal_schemes:
                    if (
                        r1.t_e_pair != r2.t_e_pair
                        and r1.t_e_pair.time > r2.t_e_pair.time
                        and r1.t_e_pair.energy > r2.t_e_pair.energy
                        and (
                            r1.scheme_type
                            == pareto_heuristics.SchemeType.NON_ADJACENT_PAIR
                            or (
                                r1.scheme_type
                                == pareto_heuristics.SchemeType.ADJACENT_PAIR
                                and r2.scheme_type
                                == pareto_heuristics.SchemeType.SINGLE
                            )
                        )
                    ):
                        dominated_ideal_schemes.append(r1)
                        break
                else:
                    non_dominated_ideal_schemes.append(r1)

            pickle_stat["Non-dominated ideal schemes"] = len(
                non_dominated_ideal_schemes
            )
            pickle_stat["Dominated ideal schemes"] = len(dominated_ideal_schemes)
            benchmark_non_dominated_ideal_schemes[program_name] = (
                non_dominated_ideal_schemes
            )

            ##### Number of success, misses, and skips #####
            pickle_stat["Number of success"] = len(
                [
                    s
                    for s in non_dominated_computed_schemes
                    if s.p_crit_dominated_by_all_paths == True
                ]
            )
            pickle_stat["Number of misses"] = len(
                [
                    s
                    for s in computed_schemes
                    if s.p_crit_dominated_by_all_paths == False
                ]
            )

            pickle_stat["Number of missed but non-dominated"] = len(
                [
                    s
                    for s in computed_schemes
                    if (
                        s.p_crit_dominated_by_all_paths == False
                        and s in non_dominated_computed_schemes
                    )
                ]
            )

            pickle_stat[
                "Number of skips (dominated even if a complete scheme is found)"
            ] = len(
                [
                    s
                    for s in dominated_computed_schemes
                    if s.p_crit_dominated_by_all_paths != False
                ]
            )

            ##### Computed scheme area / ideal scheme area #####
            computed_schemes_area = compute_scheme_area(
                non_dominated_computed_schemes.copy()
            )
            ideal_schemes_area = compute_scheme_area(non_dominated_ideal_schemes.copy())

            pickle_stat["Ratio"] = (
                (computed_schemes_area - ideal_schemes_area) * 100 / ideal_schemes_area
            )

            # ---------- Generate individual figures ----------
            write_results_to_latex(
                computed_schemes,
                f"{latex_output_path}/{program_name}.{sort_logic}.tex",
            )
            all_tex_figures.append(f"{program_name}.{sort_logic}")

        # ---------- Compute unified schemes ----------
        for program_name in benchmark_non_dominated_computed_schemes.keys():
            non_dominated_computed_schemes = benchmark_non_dominated_computed_schemes[
                program_name
            ]
            # Remove duplicates
            non_dominated_computed_schemes_de_dup = []
            for r1 in non_dominated_computed_schemes:
                is_dup = False
                for r2 in non_dominated_computed_schemes_de_dup:
                    if r1.t_e_pair == r2.t_e_pair:
                        is_dup = True
                        break
                if not is_dup:
                    non_dominated_computed_schemes_de_dup.append(r1)

            non_dominated_ideal_schemes = benchmark_non_dominated_ideal_schemes[
                program_name
            ]

            non_dominated_computed_schemes_final = []
            for r1 in non_dominated_computed_schemes_de_dup:
                for r2 in non_dominated_computed_schemes_de_dup:
                    if (
                        r1.t_e_pair != r2.t_e_pair
                        and r1.t_e_pair.time > r2.t_e_pair.time
                        and r1.t_e_pair.energy > r2.t_e_pair.energy
                        and (
                            r1.scheme_type
                            == pareto_heuristics.SchemeType.NON_ADJACENT_PAIR
                            or (
                                r1.scheme_type
                                == pareto_heuristics.SchemeType.ADJACENT_PAIR
                                and r2.scheme_type
                                == pareto_heuristics.SchemeType.SINGLE
                            )
                        )
                    ):
                        break
                else:
                    non_dominated_computed_schemes_final.append(r1)

            stat = {}
            stat["Total number of schemes"] = benchmark_summary[program_name][
                "size_large_to_small"
            ]["Total number of schemes"]

            stat["Non-dominated computed schemes"] = len(
                non_dominated_computed_schemes_final
            )

            stat["Non-dominated single-freq schemes"] = 4
            stat["Dominated computed schemes"] = benchmark_summary[program_name][
                "size_large_to_small"
            ]["Total number of schemes"] - len(non_dominated_computed_schemes_final)

            stat["Non-dominated computed adjacent-freq schemes"] = len(
                [
                    s
                    for s in non_dominated_computed_schemes_final
                    if s.scheme_type == pareto_heuristics.SchemeType.ADJACENT_PAIR
                ]
            )

            stat["Non-dominated computed non-adjacent-freq schemes"] = len(
                [
                    s
                    for s in non_dominated_computed_schemes_final
                    if s.scheme_type == pareto_heuristics.SchemeType.NON_ADJACENT_PAIR
                ]
            )

            stat["Non-dominated ideal schemes"] = benchmark_summary[program_name][
                "size_large_to_small"
            ]["Non-dominated ideal schemes"]

            stat["Dominated ideal schemes"] = benchmark_summary[program_name][
                "size_large_to_small"
            ]["Dominated ideal schemes"]

            computed_schemes_area = compute_scheme_area(
                non_dominated_computed_schemes_final
            )
            ideal_schemes_area = compute_scheme_area(non_dominated_ideal_schemes)

            stat["Ratio"] = (
                (computed_schemes_area - ideal_schemes_area) * 100 / ideal_schemes_area
            )

            benchmark_summary[program_name]["unified"] = stat

            write_results_to_latex(
                non_dominated_computed_schemes_final,
                f"{latex_output_path}/{program_name}.unified.tex",
            )
            all_tex_figures.append(f"{program_name}.unified")

        # ---------- Generate latex to plot all figures ----------
        all_tex_figures_latex = []
        all_tex_figures.sort()
        for f in all_tex_figures:
            all_tex_figures_latex.append(f"    \\showfig{{\\detokenize{{{f}}}}}")

        with open(f"{latex_output_path}/all_figures.tex", "w") as f:
            f.write(
                LATEX_ALL_FIGURES_TEMPLATE.replace(
                    "$$FIGURES$$", "\n".join(all_tex_figures_latex)
                )
            )

        # ---------- Log statistics of each programs ----------
        with open(log_path, "w") as log:
            all_names = list(benchmark_summary.keys())
            all_names.sort()
            for program_name in all_names:
                #  --- Proigram name ---
                log.write(f"[{program_name}]\n")
                tccfg = tccfgtool.Tccfg(
                    f"{benchmark_path}/{program_name}.TCCFG.mb_clean_compressed.xml"
                )

                # Node count
                log.write(f"    Number of nodes: {len(tccfg.nodes_by_id.keys())}\n")

                # Path count
                path_count = 1
                for thread in tccfg.threads_by_id.values():
                    condition_nodes_in_thd = [
                        n for n in thread.nodes if n.type == tccfgtool.CONDITION
                    ]
                    path_count = path_count * (2 ** len(condition_nodes_in_thd))
                log.write(f"    Number of paths: {path_count}\n")

                # Next longest path length
                processor_param = wcrt_wcec_analyser.ProcessorParameters(
                    (
                        wcrt_wcec_analyser.OperationPoint(1, 1),
                        wcrt_wcec_analyser.OperationPoint(2, 2),
                    ),
                    E=0,
                    dvfs_time_penalty=0,
                )

                b = benchmark_summary[program_name]["size_large_to_small"][
                    "Total number of schemes"
                ]
                b = b - 4
                b = b / 12
                b += 1
                b = int(b)

                ilp = wcrt_wcec_analyser.IlpModel(tccfg, processor_param)
                ilp.solve()
                wcrt = ilp.get_WCRT_WCEC()
                log.write(f"    p_crit (clock cycles): {wcrt}\n")
                p_crit = ilp.get_longest_path()
                exlude_type = (
                    tccfgtool.END,
                    tccfgtool.EOT,
                    tccfgtool.FORK,
                    tccfgtool.KILL,
                    tccfgtool.START,
                )
                log.write(f"    nb(p_crit): {b}\n")

                alg_dict = benchmark_summary[program_name]
                all_alg = list(alg_dict.keys())
                all_alg.sort()
                for alg in all_alg:
                    stat = alg_dict[alg]
                    log.write(f"    ----- {alg} -----\n")
                    for k in stat.keys():
                        log.write(f"        {k}: {stat[k]}\n")
                log.write("\n")


if __name__ == "__main__":
    main()
