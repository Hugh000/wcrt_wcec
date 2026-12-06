Pickle stores the computed Pareto front,with the following structure:
Tuple[
    computed_schemes: List[pareto_heuristics.HeuristicResult],
    ideal_schemes: List[pareto_heuristics.HeuristicResult],
    analysis_time: float,
    ILP_calls: int,
]

The file names use the following convention:
[program_name].[sorting_algorithm]

[sorting_algorithm]:
"exe": execution_order
"exe_rev": execution_order_reversed
"size_small_to_large": node_size_small_to_large
"size_large_to_small": node_size_large_to_small
"random": random_order
