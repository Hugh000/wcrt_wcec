"""Utilities for WCRT and WCEC analysis."""
from collections import deque
from collections.abc import Iterable
import collections
import itertools
import logging

from tccfgtool import END
from tccfgtool import EOT
from tccfgtool import FORK
from tccfgtool import JOIN
from tccfgtool import SPAWN_TYPES
from tccfgtool import START
from tccfgtool import KILL

import tccfgtool

from wcrt_wcec_analyser.meta import dclass

logger: logging.Logger = logging.getLogger(__name__)


EOT_KILL_EXE_POSTFIX = "_top"
END_EXE_NAME = "END"


class NodeCostCalculator:
    """Class for calculating the costs of all the nodes in a TCCFG.

    This is an estimation for the Micro-blaze processor produced using 90 nm Logic
    SP-RVT (Low-K) Process.
    * FSD0A A 90 nm Logic SP-RVT Low-K Process. FARADAY Technology Corporation, 2006.

    The calculation includes the timing cost of a node in terms of micro-seconds, cycle
    length of the highest frequency~(Unit time) and processor cycles; or the energy
    consumption of a node in micro-joules.

    All the values are pre-computed for each node/frequency combination. You can modify
    the processor parameters via attributes and call `recompute_energy` to redo the
    calculation.

    Args:
        tccfg (tccfgtool.Tccfg): Input TCCFG.
        processor_param (dclass.ProcessorParameters): Processor parameters.

    Attributes:
        opt_pts (List[OperationPoint]): List of processor operation points.
        dvfs_time_penalty (float): Frequency switching time (μs).
        dvfs_energy_penalty (float): Frequency switching energy penalty (μJ).
        A (float): Activity factor (1 / toggles per clock).
        C (float): Switching capacitance (pF).
        E (float): Internal power consumption per toggle (μW/MHz).
        I_leak (float): Leakage current (μA).
        cell_count (int): Synthesised logic elements on FPGA.

    """

    # ----------Constructor----------
    def __init__(
        self, tg: tccfgtool.Tccfg, processor_param: dclass.ProcessorParameters
    ):
        # ---------- Store variables ---------
        self._tccfg = tg

        # Processor parameters
        self.opt_pts = processor_param.opt_pts
        self.A = processor_param.A
        self.C = processor_param.C
        self.E = processor_param.E
        self.I_leak = processor_param.I_leak
        self.dvfs_time_penalty = processor_param.dvfs_time_penalty
        self.cell_count = processor_param.cell_count

        # Key=NodeFreqPair
        # Value=Time (μs)
        self._node_time_cost: dict[dclass.NodeFreqPair, float] = {}

        # Key=NodeFreqPair
        # Value=Unit time (cycles * (max_freq / f))
        self._node_unit_cost: dict[dclass.NodeFreqPair, float] = {}

        # Key=NodeFreqPair
        # Value=Energy (μj)
        self._node_energy_cost: dict[dclass.NodeFreqPair, float] = {}

        # Key=Frequency (Mhz)
        # Value=Energy cost for switching frequency (μj)
        self._energy_penalty_by_frequency: dict[int, float] = {}

        self.recompute()

    # ---------- Public Functions ----------
    def recompute(self):  # pylint: disable=R0914
        """Re-compute all costs for all nodes and edges.

        Modify the attributes to change the processor specification.

        """

        # Key=a processor frequency (Mhz)
        # Value=energy per cycle at the frequency (μj)
        energy_per_cycle_dict: dict[int, float] = {}

        # Key=a processor frequency (Mhz)
        # Value=energy per μs at the frequency (μj)
        energy_per_micro_second_dict: dict[int, float] = {}

        opt_pts = self.opt_pts
        A = self.A
        C = self.C
        E = self.E
        I_leak = self.I_leak
        cell_count = self.cell_count
        tg = self._tccfg

        freq = [pt.freq for pt in opt_pts]
        freq.sort()
        self._freq = freq

        # Compute the energy consumption at each frequency.
        for pt in opt_pts:
            f = pt.freq
            V = pt.voltage

            # Dynamic power (μW) =
            #   (Activity factor * switching capacitance * V^2  + E)* f
            pwr_dyn = (A * C * V * V + E) * f

            # Static power (μW) = V (V) * static current (μA)
            pwr_static = V * I_leak

            pwr_total = (pwr_dyn + pwr_static) * cell_count  # (μW)
            cycle_length = 1 / (f * 1000000)  # (s). f is Mhz.

            # Energy (uJ) = total power (μW) * time(s)
            energy_per_cycle = pwr_total * cycle_length
            energy_per_micro_second = pwr_total * 0.000001

            energy_per_micro_second_dict[f] = energy_per_micro_second
            energy_per_cycle_dict[f] = energy_per_cycle

        for f in freq:
            # dvfs_time_penalty (μs) * energy_per_second (μJ/μs)
            self._energy_penalty_by_frequency[f] = (
                self.dvfs_time_penalty * energy_per_micro_second_dict[f]
            )

        # Assume penalty consist only static power of lowest frequency
        v_min = min(opt_pts, key=lambda x: x.voltage).voltage
        # Penalty energy (μJ) = V (V) * static current (μA) * (time_penalty(μs)/1000000)
        self.dvfs_energy_penalty = v_min * I_leak * (self.dvfs_time_penalty / 1000000)

        for node_id in tg.nodes_by_id:
            self._compute_cost(node_id, energy_per_cycle_dict)

        # --- Validate the energy consumption.
        # Given f1 < f2 and V1 < V2, the energy per cycle of (f1, V1) should be less
        # than (f1, V2). Unless the static power makes up a overly large portion of
        # total power, which we consider as a flawed processor design.
        flawed_freq_pair: list[tuple[int, int]] = []
        for i in range(len(freq) - 1):
            if energy_per_cycle_dict[freq[i]] >= energy_per_cycle_dict[freq[i + 1]]:
                flawed_freq_pair.append((freq[i], freq[i + 1]))

        if flawed_freq_pair:
            logger.info("-----!!!Flawed processor parameters!!!-----")
            logger.info("Energy per cycle goes down with frequency increase.")
            for pair in flawed_freq_pair:
                logger.info(f"Between frequencies {pair[0]} and {pair[1]}.")

    def get_frequencies(self) -> list[int]:
        """Get a list of currently available frequencies.

        Returns:
            List[int]: A list of available frequencies.

        """
        return self._freq.copy()

    def get_node_time_cost(
        self, node_id: str, f: int, add_penalties: bool = False
    ) -> float:
        """Get the execution time of a node in terms of micro-seconds.

        Args:
            node_id (str): Node ID.
            f (int): Processor frequency~(Mhz).

        Returns:
            float: Execution time of the node (μs).

        Raises:
            ValueError: Invalid node ID and frequency combination.

        """
        node_freq_pair = dclass.NodeFreqPair(node_id, f)
        if node_freq_pair in self._node_time_cost:
            time_cost = self._node_time_cost[node_freq_pair]
            if add_penalties:
                time_cost += self.dvfs_time_penalty
            return time_cost
        logger.critical(
            f"Invalid node ID and frequency combination: {node_id} and {f} Mhz"
        )
        raise ValueError

    def get_node_unit_cost(
        self, node_id: str, f: int, add_penalties: bool = False
    ) -> float:
        """Get the execution time in terms of the cycle length of the max frequency.

        Args:
            node_id (str): Node ID.
            f (int): Processor frequency~(Mhz).

        Returns:
            float: Execution time of the node.

        Raises:
            ValueError: Invalid node ID and frequency combination.

        """
        node_freq_pair = dclass.NodeFreqPair(node_id, f)
        if node_freq_pair in self._node_unit_cost:
            unit_cost = self._node_unit_cost[node_freq_pair]
            if add_penalties:
                unit_cost += self.dvfs_time_penalty / (1 / max(self._freq))
            return unit_cost
        logger.critical(
            f"Invalid node ID and frequency combination: {node_id} and {f} Mhz"
        )
        raise ValueError

    def get_node_energy_cost(
        self, node_id: str, f: int, add_penalties: bool = False
    ) -> float:
        """Get the energy cost of an node in terms of micro-joules.

        Args:
            node_id (str): Node ID.
            f (int): Processor frequency~(Mhz).

        Returns:
            float: Energy consumption of the node (uJ).

        Raises:
            ValueError: Invalid node ID and frequency combination.

        """
        node_freq_pair = dclass.NodeFreqPair(node_id, f)
        if node_freq_pair in self._node_energy_cost:
            energy_cost = self._node_energy_cost[node_freq_pair]
            if add_penalties:
                # TODO: Ignore dynamic power for switching?
                # TODO: Debugging here
                # energy_cost += self._energy_penalty_by_frequency[f]/1.7
                energy_cost += self.dvfs_energy_penalty * 12000
            return energy_cost

        logger.critical(
            f"Invalid node ID and frequency combination: {node_id} and {f} Mhz"
        )
        raise ValueError

    # ---------- Internal functions ----------
    def _compute_cost(self, node_id: str, energy_per_cycle_dict: Dict[int, float]):
        """Compute the time and energy cost of the given node.

        Results are stored in the attributes, no return value.

        Args:
            node_id (str): Node ID
            energy_per_cycle_dict (Dict[int, float]): Energy consumption per cycle for
                each frequency. Key=Frequency value~(Mhz); Value=Energy consumption~(μJ)

        """
        tg = self._tccfg
        freq = self._freq

        max_freq = max(freq)

        node = tg.nodes_by_id[node_id]
        cost_in_cycles = node.cost

        for f in freq:
            # time_cost(μs) = cost_in_cycles / f (Mhz)
            time_cost: float = cost_in_cycles * (1 / f)
            unit_cost: float = (max_freq / f) * cost_in_cycles
            energy_cost: float = energy_per_cycle_dict[f] * cost_in_cycles  # (μJ)

            self._node_time_cost[dclass.NodeFreqPair(node_id, f)] = time_cost
            self._node_unit_cost[dclass.NodeFreqPair(node_id, f)] = unit_cost
            self._node_energy_cost[dclass.NodeFreqPair(node_id, f)] = energy_cost


def get_eot_end_kill_execution_name(node: tccfgtool.TCCFGNode) -> str:
    """Return a name for the ILP variable denoting the execution of an EOT, End or kill.

    Return the node ID for other node type.

    Args:
        node(tccfgtool.TCCFGNode): A TCCFG node.

    Returns:
        str: Name for the ILP variable.

    """
    if node.type == EOT or node.type == KILL:
        return f"{node.id}{EOT_KILL_EXE_POSTFIX}"

    if node.type == END:
        return END_EXE_NAME

    return node.id


def get_node_outflow_edge_upper_bound(node_type: str) -> int | None:
    """Get the upper bound of the out flow edge of a node type.

    The outflow edge of EOT, start and join nodes are at most active once (Return `1`).
    Other edges has no upper bound (Return None).

    """
    upper_bound: int | None
    if node_type in (EOT, START, JOIN):
        upper_bound = 1
    else:
        upper_bound = None

    return upper_bound


def get_execution_edge_name(node: tccfgtool.TCCFGNode) -> list[str]:
    """Return all edge IDs which denote the execution of the given node.

    Use to find out which edge is affected when changing the frequency of a node. This
    will be the ID of the first outflow edge for a spawn node, the execution name for a
    EOT or END node (their outflow edges do not denote their execution), and the IDs of
    all the outflow edges for other node type.

    Args:
        node (tccfgtool.TCCFGNode): A TCCFG node.

    Returns:
        List[str]: List of edge IDs/names

    """
    if node.type in (EOT, END, KILL):
        edge_ids: list[str] = [get_eot_end_kill_execution_name(node)]
    elif node.type in SPAWN_TYPES:
        edge_ids = [node.outflow_edges[0].id]
    else:
        edge_ids = [edge.id for edge in node.outflow_edges]

    return edge_ids


def get_source_node_by_edge_name(
    tccfg: tccfgtool.Tccfg, edge_name: str
) -> tccfgtool.TCCFGNode:
    """Returns the source node of the given edge ID or execution name of EOT/END.

    Args:
        tccfg (tccfgtool.Tccfg): The TCCFG.
        edge_name (str): The ILP variable name, either a edge ID or an execution name
            of EOT/END.

    Returns:
        tccfgtool.TCCFGNode: An TCCFG node.

    Raises:
        RuntimeError: Execution name for End node present, but no End node in TCCFG

    """
    if edge_name == END_EXE_NAME:
        if tccfg.end_node is None:
            logger.critical(
                "Execution name for End node present, but no End node in TCCFG."
            )
            raise RuntimeError
        return tccfg.end_node

    if edge_name.endswith(EOT_KILL_EXE_POSTFIX):
        edge_name = edge_name[: -len(EOT_KILL_EXE_POSTFIX)]
        return tccfg.nodes_by_id[edge_name]

    return tccfg.edges_by_id[edge_name].source_node


def edge_names_to_nodes(
    tccfg: tccfgtool.Tccfg, edge_names: Iterable[str]
) -> list[tccfgtool.TCCFGNode]:
    """Map edge names to TCCFG nodes (i.e., source nodes).

    Can handles names for edge's avatars in a ILP model.

    Args:
        tccfg (tccfgtool.Tccfg): TCCFG.
        edge_names (Iterable[str]): Edge names (Edge IDs and edge avatar names).

    Returns:
        List[tccfgtool.TCCFGNode]: Corresponding TCCFG nodes.

    Raises:
        RuntimeError: A node executes more than once.

    """
    nodes_in_solution: list[tccfgtool.TCCFGNode] = []
    all_eot_edge_ids = tccfg.get_all_eot_edge_id()

    for name in edge_names:
        # Skip EOT edges, because it represents EOT bottom. EOT top is represented
        # by an alternative name. See `get_eot_end_kill_execution_name()`
        if name in all_eot_edge_ids:
            continue

        source_node = get_source_node_by_edge_name(tccfg, name)
        # Spawn node has multiple outflow edges, append only one copy.
        if source_node.type in SPAWN_TYPES and source_node in nodes_in_solution:
            continue

        if source_node in nodes_in_solution:
            logger.critical(
                f"Node executes more than once:\n {source_node}\n"
                f"Active edges: {edge_names}\n"
            )
            raise RuntimeError
        nodes_in_solution.append(source_node)

    return nodes_in_solution


def arrange_edges_in_execution_order(  #  pylint: disable=R
    tccfg: tccfgtool.Tccfg, edge_name_in_solution: list[str]
) -> list[tccfgtool.TCCFGNode]:
    """Arrange the list of edges in their execution order.

    For edges which executes N times should have N instances in the input collection
    `edge_name_in_solution`. The ordering is done by emulating the program execution.
    Starting from the highest priority thread to the lowest, and start from an active
    EOT edge or the start node, and guided by the active edges in the solution. Threads
    with no active EOT edge are skipped.

    Args:
        tccfg (tccfgtool.Tccfg): The TCCFG.
        edge_name_in_solution (Iterable[str]): Edge IDs and execution name for EOT and
            End nodes in the ILP solver solution.

    Returns:
        List[tccfgtool.TCCFGNode]: Nodes in their execution order.

    Raises:
        RuntimeError: A node executes more than once, or thread has more than one
            active EOT nodes.

    """
    nodes_in_order: list[tccfgtool.TCCFGNode] = []
    # A FILO queue for emulating the path execution
    execution_emulation_queue: deque[tccfgtool.TCCFGNode] = collections.deque()

    # --- Convert edge IDs into TCCFG nodes ---
    nodes_in_solution = edge_names_to_nodes(tccfg, edge_name_in_solution)

    # --- Prepare for execution emulation---
    #
    # NOTE: Assuming each edge can occur at most once.
    #
    # Append EOT edges based on the thread priority. Add the active start node, or the
    # target nodes of active EOT edges to queue~(mutual exclusive).
    threads_with_computation: list[tccfgtool.TCCFGThread] = []
    if tccfg.start_node in nodes_in_solution:
        execution_emulation_queue.append(tccfg.start_node)

    else:
        for thread in tccfg.threads_in_priority:
            resuming_nodes = [
                edge.target_node
                for edge in thread.eot_edges
                if edge.id in edge_name_in_solution
            ]

            if len(resuming_nodes) > 1:
                logger.critical(
                    f"Thread has more than one active EOT nodes.\n"
                    f"{[thread, resuming_nodes]}"
                )
                raise RuntimeError

            if len(resuming_nodes) == 1:
                node = resuming_nodes[0]
                if node.type != JOIN:
                    threads_with_computation.append(thread)

                # Handle special case where two EOT edges points to a join node
                if node.type == JOIN and node in execution_emulation_queue:
                    pass
                else:
                    execution_emulation_queue.appendleft(node)

        # Remove inappropriate join nodes. An EOT edge may point to a join node and add
        # it to the queue. However, this might be too early. For example, PAR(T1, T2);
        # T1 may resume directly to the join, but the join should execute after T2.

        for _ in range(len(execution_emulation_queue)):
            node = execution_emulation_queue.pop()
            if node.type == JOIN:
                fork = tccfg.fork_join_pairs_by_node_id[node.id].fork
                threads_under_fork_node = itertools.chain(
                    fork.spawned_threads,
                    *[t.nested_child_threads for t in fork.spawned_threads],
                )
                if any(
                    thread in threads_with_computation
                    for thread in threads_under_fork_node
                ):
                    continue

            execution_emulation_queue.appendleft(node)

    # --- Execution emulation ---
    local_switch_node_type = (EOT, END, KILL)
    while execution_emulation_queue:
        executing_node: tccfgtool.TCCFGNode = execution_emulation_queue.pop()
        nodes_in_order.append(executing_node)

        if executing_node in nodes_in_solution:
            nodes_in_solution.remove(executing_node)
        else:
            logger.critical(
                "Emulation attempt to execute a node not in the "
                f"ILP solution: {executing_node.id}"
            )
            raise ValueError

        if executing_node.type in SPAWN_TYPES:
            # Spawn node. Append subsequent nodes in reversed order (Because we use
            # `execution_emulation_queue` as FILO queue.)
            if executing_node.type == FORK:
                # Fork node. All subsequent node must execute.
                if not all(
                    node in nodes_in_solution
                    for node in executing_node.spawned_threads_as_nodes
                ):
                    logger.critical(
                        "Not all subsequent nodes of a active fork is in "
                        "the ILP solution.\n"
                        f"Fork node: {executing_node.id}\n"
                    )
                    raise ValueError
                #
                spawned_nodes = list(executing_node.spawned_threads_as_nodes)
                spawned_nodes.reverse()

            else:
                # Abort nodes. First thread always execute, but the second thread may
                # or may not execute.
                spawned_nodes = []
                if executing_node.spawned_threads_as_nodes[0] in nodes_in_solution:
                    spawned_nodes.append(executing_node.spawned_threads_as_nodes[0])
                else:
                    logger.critical(
                        "First thread is not spawned for an abort start "
                        "node in the ILP solution:"
                        f"{executing_node.spawned_threads_as_nodes[0].id}\n"
                    )
                    raise ValueError
                if executing_node.spawned_threads_as_nodes[1] in nodes_in_solution:
                    spawned_nodes.append(executing_node.spawned_threads_as_nodes[1])

                spawned_nodes.reverse()

            execution_emulation_queue.extend(spawned_nodes)
            continue
        elif executing_node.type in local_switch_node_type:
            continue

        else:
            # Computation, condition, abort end, join, and start nodes
            active_outflow_edges = [
                edge
                for edge in executing_node.outflow_edges
                if edge.id in edge_name_in_solution
            ]

            if not active_outflow_edges:
                # No active succeeding node is only possible if it is a join node
                if executing_node.succeeding_nodes[0].type != JOIN:
                    logger.critical(
                        "No active succeeding node.\n"
                        f"Executing node: {executing_node.id}\n"
                        f"succeeding nodes: {executing_node.succeeding_nodes}\n"
                    )
                    raise RuntimeError
                # Continue for an inactive succeeding join node
                continue

            elif len(active_outflow_edges) > 1:
                logger.critical(
                    f"{executing_node.type} node has more than one active "
                    "outflow edge.\n"
                    f"Executing node: {executing_node.id}\n"
                    f"active outflow edges: {active_outflow_edges}\n"
                )
                raise RuntimeError

            # There is one succeeding node
            succeeding_node = active_outflow_edges[0].target_node
            if succeeding_node.type == JOIN:
                if succeeding_node not in nodes_in_solution:
                    # Join node does not execute, or already executed in this tick.
                    # See `Delay_test2`
                    continue

                # Do not append the join node if the next node in queue is in a sibling
                # threads of the current thread.
                if execution_emulation_queue:
                    join_id = succeeding_node.id
                    fork = tccfg.fork_join_pairs_by_node_id[join_id].fork
                    threads_under_fork_node = itertools.chain(
                        fork.spawned_threads,
                        *[t.nested_child_threads for t in fork.spawned_threads],
                    )

                    next_active_thread = execution_emulation_queue[-1].thread

                    if next_active_thread in threads_under_fork_node:
                        continue

            execution_emulation_queue.append(succeeding_node)

    # --- Post analysis check ---
    if nodes_in_solution:
        logger.critical(
            "There are left over nodes after execution emulation "
            "for an ILP solution."
        )
        raise RuntimeError

    return nodes_in_order
