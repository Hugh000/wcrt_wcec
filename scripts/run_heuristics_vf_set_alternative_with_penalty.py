"""Generates the Pareto fronts for sets of TCCFGs.

Run heuristic with different sorting algorithms. One sorting algorithm at a time.

- Sort by execution order (forward and reversed)
- Sort by node size (large to small, small to large)
- Sort by random

Results are stored using pickle.

Alternative vf set. Not used in the paper.

"""

import logging
import os
import pickle
import time

import pareto_heuristics
import pareto_heuristics.sorting as sort_alg
import tccfgtool
import wcrt_wcec_analyser

script_dir = os.path.dirname(os.path.realpath(__file__))
script_dir = os.path.dirname(script_dir)
TCCFG_DIR = f"{script_dir}/benchmarks/compressed"
OUT_DIR = f"{script_dir}/results_2016_with_penalty"

def clean_tmp():
    """Clean up ILP temp files"""
    script_dir: str = os.path.dirname(os.path.realpath(__file__))

    temp_files: list[str] = []
    for file in os.listdir(script_dir):
        if file.endswith(".mps") or file.endswith(".sol"):
            temp_files.append(file)

    if temp_files:
        for file in temp_files:
            os.remove(os.path.join(script_dir, file))


def main():
    """Run WCRT WCEC analysis over the set of benchmarks"""
    # ---------- Processor Parameters ----------
    # Delay is 50 cycles at the fastest frequency
    delay = 50/1000.0
    processor_param = wcrt_wcec_analyser.ProcessorParameters(
        (
            wcrt_wcec_analyser.OperationPoint(250, 0.8),
            wcrt_wcec_analyser.OperationPoint(500, 1.0),
            wcrt_wcec_analyser.OperationPoint(750, 1.2),
            wcrt_wcec_analyser.OperationPoint(1000, 1.4),
        ),
        E=0,
        dvfs_time_penalty=delay,
    )

    # ---------- Benchmark locations ----------
    files = [
        "ConvBeltModel.TCCFG.mb_clean_compressed.xml",
        "CruiseControlIEEE.TCCFG.mb_clean_compressed.xml",
        "DrillStation.TCCFG.mb_clean_compressed.xml",
        "ProducerConsumer.TCCFG.mb_clean_compressed.xml",
        "Smokers.TCCFG.mb_clean_compressed.xml",
        "Synthetic3.TCCFG.mb_clean_compressed.xml",
        "Synthetic4.TCCFG.mb_clean_compressed.xml",
        "basic.TCCFG.mb_clean_compressed.xml",
        "channelProtocol.TCCFG.mb_clean_compressed.xml",
        "flasher4.TCCFG.mb_clean_compressed.xml",
        "synchronizer.TCCFG.mb_clean_compressed.xml",
        # "x2y2.TCCFG.mb_clean_compressed.xml",
    ]

    sorting_algs = {
        "exe": sort_alg.execution_order,
        "exe_rev": sort_alg.execution_order_reversed,
        "size_small_to_large": sort_alg.node_size_small_to_large,
        "size_large_to_small": sort_alg.node_size_large_to_small,
        "random": sort_alg.random_order,
    }

    # ---------- Run the heuristics ----------
    logging.basicConfig(
        format="[%(module)s:%(funcName)s] %(message)s", level=logging.INFO
    )

    os.system(f"rm -rf {OUT_DIR}/python_pickle")
    os.makedirs(f"{OUT_DIR}/python_pickle")

    for file in files:
        tccfg = tccfgtool.Tccfg(f"{TCCFG_DIR}/{file}")

        for sort_name, sort_func in sorting_algs.items():
            start = time.time()
            computed_schemes, ideal_schemes, ilp_calls = pareto_heuristics.heuristic(
                tccfg, processor_param, sort_func
            )
            analysis_time = time.time() - start
            clean_tmp()

            tccfg_name = tccfg.name.replace("TCCFG.mb_clean_compressed", "")
            with open(
                f"{OUT_DIR}/python_pickle/{tccfg_name}{sort_name}.pickle",
                "wb",
            ) as f:
                pickle.dump(
                    [
                        computed_schemes,
                        ideal_schemes,
                        analysis_time,
                        ilp_calls,
                    ],
                    f,
                )

    with open(f"{OUT_DIR}/python_pickle/_README.txt", "w") as f:
        f.write(
            "\n".join(
                [
                    "Pickle stores the computed Pareto front,"
                    "with the following structure:",
                    "Tuple[",
                    "    computed_schemes: List[pareto_heuristics.HeuristicResult],",
                    "    ideal_schemes: List[pareto_heuristics.HeuristicResult],",
                    "    analysis_time: float,",
                    "    ILP_calls: int,",
                    "]\n",
                    "The file names use the following convention:",
                    "[program_name].[sorting_algorithm]",
                    "",
                    "[sorting_algorithm]:",
                    '"exe": execution_order',
                    '"exe_rev": execution_order_reversed',
                    '"size_small_to_large": node_size_small_to_large',
                    '"size_large_to_small": node_size_large_to_small',
                    '"random": random_order\n',
                ]
            )
        )


if __name__ == "__main__":
    main()
