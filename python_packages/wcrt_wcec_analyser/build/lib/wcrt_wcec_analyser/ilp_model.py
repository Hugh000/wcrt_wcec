"""ILP model for WCRT and WCEC analysis. Based on the PulP package."""
from typing import Any
from collections.abc import Iterable
import itertools
import logging

import pulp

from tccfgtool import CONVENTIONAL_NODE
from tccfgtool import END
from tccfgtool import EOT
from tccfgtool import FORK
from tccfgtool import JOIN
from tccfgtool import KILL
from tccfgtool import SPAWN_TYPES
from tccfgtool import START
from tccfgtool import STRONG_ABORT_START
from tccfgtool import WEAK_ABORT_START
import tccfgtool

from wcrt_wcec_analyser import ilp_logic as logic
from wcrt_wcec_analyser import utilities as ult
from wcrt_wcec_analyser.meta import dclass

logger: logging.Logger = logging.getLogger(__name__)


class IlpModel:
    """Create the ILP model for a TCCFG with DVFS modelling using PuLP.

    We assuming DVFS point are only assigned at the beginning of nodes. Because we are
    not always able to assign at the end of nodes. Consider the following example:

    1:branch B2 if x
    2:B1
    3:jump to B3
    4:B2
    5:B3

    It is technically useless to insert a DVFS point after a jump node/instruction
    (e.g., the edge from 3 to 5).

    The modelling technique is similar to IPET. The costs of nodes are assigned to the
    outflow edge. Currently the ILP model only allow two DVFS operation points (f_high
    and f_low).

    Other assumptions:
    - No reincarnation.
    - No instantaneous loop. Each edge can active at most once per tick.
    - All nodes have a DVFS control point, initialised to f_low. No DVFS is not
      implemented.

    See NOTE in the code for details of using these assumptions.

    Args:
        tccfg (Union[tccfgtool.Tccfg, str]): Input TCCFG. Either a `tccfgtool.Tccfg`
            object or a path to a TCCFG xml.

        processor_param (data_classes.ProcessorParameters): Parameters of the processor.

    """

    @property
    def model_cost_type(self):
        """ILP model state, solving for either TIME (WCRT) or ENERGY (WCEC)."""
        return self._model_cost_type

    # ---------- Constructor ----------
    def __init__(
        self,
        tccfg: tccfgtool.Tccfg | str,
        processor_param: dclass.ProcessorParameters,
    ) -> None:
        if len(processor_param.opt_pts) > 2:
            logger.critical("Current ILP formulation allows at most two frequencies.")
            raise ValueError

        # ---------- Instance attributes ----------
        # The PuLP model
        self._ilp_model: pulp.LpProblem

        # Input TCCFG
        self.tccfg: tccfgtool.Tccfg
        if isinstance(tccfg, str):
            tccfg = tccfgtool.Tccfg(tccfg)

        if isinstance(tccfg, tccfgtool.Tccfg):
            self.tccfg = tccfg
        else:
            logging.critical(
                "Need a `tccfgtool.Tccfg` object or a path to the TCCFG xml (str)."
            )
            raise TypeError

        # ILP model state
        self._model_cost_type: dclass.CostType

        # Node cost calculator
        self.node_cost_calculator: ult.NodeCostCalculator
        self.node_cost_calculator = ult.NodeCostCalculator(tccfg, processor_param)
        self.available_freq = self.node_cost_calculator.get_frequencies()

        # Dictionary for ILP variables
        #
        # Key=Tuple of an edge ID and a processor frequency (Mhz)
        # Value=The corresponding ILP variable
        self._ILPvar_by_EdgeFreqPair: dict[dclass.EdgeFreqPair, pulp.LpVariable]
        self._ILPvar_by_EdgeFreqPair = {}

        # DVFS table that stores the assigned frequencies for each node.
        #
        # Key=node ID; Value=Frequency of the node (Mhz) or None for no assignment
        self._freq_by_node_id: dict[str, int | None] = {}

        self._build_ilp_model()

    # ---------- Public functions ----------
    def get_longest_path(self, sort_node: bool = False) -> list[tccfgtool.TCCFGNode]:
        """Return the critical path for WCRT or WCEC.

        The return path is for the WCRT or WCEC depending on the node cost in
        consideration. Use 'convert_cost_to_energy' and 'convert_cost_to_time' to
        change.

        Args:
            sort_node (bool, optional): Sort nodes into execution order.

        Returns:
            List[tccfgtool.TCCFGNode]: a list of edges in their execution order.

        Raises:
            RuntimeError: Solver Status is not optimal.

        """
        ilp_model = self._ilp_model
        ILPvar = self._ILPvar_by_EdgeFreqPair

        if ilp_model.status == pulp.LpStatusNotSolved:
            self.solve()

        if ilp_model.status != pulp.LpStatusOptimal:
            logger.critical(
                f"Solver Status is not optimal: {pulp.LpStatus[ilp_model.status]}"
            )
            raise RuntimeError

        edge_name_in_solution: list[str] = []
        for ef_pair, var in ILPvar.items():
            if var.varValue != 0:
                edge_name_in_solution.extend([ef_pair.id] * int(var.varValue))

            if var.varValue > 1:
                logger.warning(f"Edge has a value greater than '1': {ef_pair}")

        if sort_node:
            nodes_in_solution = ult.arrange_edges_in_execution_order(
                self.tccfg, edge_name_in_solution
            )
        else:
            nodes_in_solution = ult.edge_names_to_nodes(
                self.tccfg, edge_name_in_solution
            )

        return nodes_in_solution

    def set_node_freq(self, node_id: str, new_freq: int | None) -> None:
        """Set the frequency at a node.

        Args:
            node_id (str): Node ID.
            new_freq (Optional[int]): New frequency. Use None for no DVFS.

        Raises:
            NotImplementedError: No DVFS is not implemented yet
            ValueError: Given frequency is invalid.

        """
        # ----- Validate the new frequency -----
        if new_freq not in self.available_freq and new_freq is not None:
            logger.warning(
                f"Fail to set frequency to Node {node_id}. "
                f" {new_freq}Mhz is not one of "
                f"the available frequencies {self.available_freq}."
            )
            return

        if new_freq is None:
            logger.critical(
                "Modelling of frequency pass through is not implemented. "
                "All nodes must have a concrete frequency."
            )
            raise NotImplementedError

        if len(self.available_freq) == 1 or new_freq == self._freq_by_node_id[node_id]:
            logger.debug(f"Node {node_id} is already at {new_freq} Mhz.")
            return

        logger.debug(f"Setting node {node_id} to frequency {new_freq} Mhz")
        # Find all nodes with the same address
        node = self.tccfg.nodes_by_id[node_id]

        # TODO: Ignoring shared nodes
        # affected_nodes = [
        #     n for n in self.tccfg.get_all_nodes() if n.instr_addr == node.instr_addr
        # ]
        # affected_nodes = [node]

        # ----- Setting the frequency -----
        #
        # The execution of a node is denoted by its outflow edges. Each edge has one
        # avatar correspond to each frequency.
        #
        # Find all affected ILP variables/edges
        f_high = max(self.available_freq)
        f_low = min(self.available_freq)

        self._freq_by_node_id[node.id] = new_freq
        execution_edge_ids: list[str] = ult.get_execution_edge_name(node)

        # Setting to None, Restore upper bound to both f_low and f_high
        if new_freq is None:
            for id_, f in itertools.product(execution_edge_ids, self.available_freq):
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(id_, f)]
                var.upBound = ult.get_node_outflow_edge_upper_bound(node.type)

            # TODO: Add constraint to follow the frequency of the preceding node
            return

        # Setting to either f_low or f_high, set the upper bound of the inactive
        # frequency to `0`.
        if new_freq == f_low:
            inactive_freq = f_high
        elif new_freq == f_high:
            inactive_freq = f_low
        else:
            logger.critical(
                f"Invalid frequency {new_freq}\n"
                f"Available frequencies are {(f_low, f_high)}"
            )
            raise ValueError

        for id_ in execution_edge_ids:
            var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(id_, new_freq)]
            var.upBound = ult.get_node_outflow_edge_upper_bound(node.type)

            var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(id_, inactive_freq)]
            var.upBound = 0

        # ----- Append/remove delay -----
        obj = self._ilp_model.objective
        node_cal = self.node_cost_calculator

        for edge in node.inflow_edges + node.outflow_edges:
            source_node = edge.source_node
            target_node = edge.target_node

            # Skip edges with EOT, END , KILL and FORK source node, edges with JOIN
            # target node.
            if (
                source_node.type
                in (tccfgtool.END, tccfgtool.EOT, tccfgtool.FORK, tccfgtool.KILL)
                or target_node.type == tccfgtool.JOIN
            ):
                continue

            source_node_freq = self.get_node_freq(edge.source_node.id)
            target_node_freq = self.get_node_freq(edge.target_node.id)
            has_delay = source_node_freq != target_node_freq

            # Since EOT, END and KILL nodes are skipped (whose execution is denoted by
            # an alternative edge, and their outflow edge has no cost), the fork nodes
            # are skiped (only the first outflow edge has cose). we can safely assume
            # the cost of the remaingin edge is assocuated with its source node.
            if self.model_cost_type == dclass.CostType.TIME:
                # Update edge for f_high
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(edge.id, f_high)]
                obj[var] = node_cal.get_node_time_cost(
                    edge.source_node.id, f_high, has_delay
                )

                # Update edge for f_low
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(edge.id, f_low)]
                obj[var] = node_cal.get_node_time_cost(
                    edge.source_node.id, f_low, has_delay
                )

            elif self.model_cost_type == dclass.CostType.ENERGY:
                # Update edge for f_high
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(edge.id, f_high)]
                obj[var] = node_cal.get_node_energy_cost(
                    edge.source_node.id, f_high, has_delay
                )

                # Update edge for f_low
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(edge.id, f_low)]
                obj[var] = node_cal.get_node_energy_cost(
                    edge.source_node.id, f_low, has_delay
                )

    def get_node_freq(self, node_id: str) -> int | None:
        """Get current frequency of a node.

        Args:
            node_id (str): Node ID.

        Returns:
            Optional[int]: Frequency (Mhz), or None if no frequency assigned (No DVFS).

        """
        return self._freq_by_node_id[node_id]

    def convert_cost_to_time(self) -> None:
        """Change the node cost for computing the WCRT.

        TODO: Reset all frequency to f_low or f_high before calling. This function DO
        NOT consider delay.

        """
        if self._model_cost_type == dclass.CostType.TIME:
            return
        logger.debug("Convert cost to time")
        self._model_cost_type = dclass.CostType.TIME

        tccfg = self.tccfg
        node_cal = self.node_cost_calculator

        for edge in tccfg.get_all_edges():
            source_node = edge.source_node

            for f in self.available_freq:
                cost = node_cal.get_node_time_cost(source_node.id, f)
                if source_node.type in (FORK, STRONG_ABORT_START, WEAK_ABORT_START):
                    if source_node.spawned_threads_as_edges:
                        if edge.id != source_node.spawned_threads_as_edges[0].id:
                            # For spawning nodes, add cost to the first outflow edge
                            cost = 0.0
                    else:
                        logger.critical(
                            f"Node {source_node.id} of type "
                            f"{source_node.type} is missing spawn information."
                        )
                        raise ValueError
                elif source_node.type == EOT:
                    # EOT execution is denoted by an extra variable created by
                    # `self._create_eot_end_variables`. The original edge carries no
                    # cost.
                    cost = 0.0
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(edge.id, f)]
                self._ilp_model.objective[var] = cost

        target_node_type = (EOT, END, KILL)
        for node in [n for n in tccfg.get_all_nodes() if n.type in target_node_type]:
            exe_name = ult.get_eot_end_kill_execution_name(node)
            for f in self.available_freq:
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(exe_name, f)]
                cost = node_cal.get_node_time_cost(node.id, f)
                self._ilp_model.objective[var] = cost

    def convert_cost_to_energy(self) -> None:
        """Change the node cost for computing the WCEC.

        TODO: Reset all frequency to f_low or f_high before calling. This function DO
        NOT consider delay.

        """
        if self._model_cost_type == dclass.CostType.ENERGY:
            return

        logger.debug("Convert cost to energy")
        self._model_cost_type = dclass.CostType.ENERGY

        tccfg = self.tccfg
        node_cal = self.node_cost_calculator

        for edge in tccfg.get_all_edges():
            source_node = edge.source_node

            for f in self.available_freq:
                cost = node_cal.get_node_energy_cost(source_node.id, f)
                if source_node.type in (FORK, STRONG_ABORT_START, WEAK_ABORT_START):
                    if source_node.spawned_threads_as_edges:
                        if edge.id != source_node.spawned_threads_as_edges[0].id:
                            # For spawning nodes, add cost to the first outflow edge
                            cost = 0.0
                    else:
                        logger.critical(
                            f"Node {source_node.id} of type "
                            f"{source_node.type} is missing spawn information."
                        )
                        raise ValueError
                elif source_node.type == EOT:
                    # EOT execution is denoted by an extra variable created by
                    # `self._create_eot_end_variables`. The original edge carries no
                    # cost.
                    cost = 0.0
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(edge.id, f)]
                self._ilp_model.objective[var] = cost

        target_node_type = (EOT, END, KILL)
        for node in [n for n in tccfg.get_all_nodes() if n.type in target_node_type]:
            exe_name = ult.get_eot_end_kill_execution_name(node)
            for f in self.available_freq:
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(exe_name, f)]
                cost = node_cal.get_node_energy_cost(node.id, f)
                self._ilp_model.objective[var] = cost

    def solve(self) -> None:
        """Solve the ILP model."""
        self._ilp_model.solve()

    def get_WCRT_WCEC(self) -> float:
        """Return the WCRT/WECE value.

        The return value is the WCRT or WCEC depending on the node cost in
        consideration. Use 'convert_cost_to_energy' and 'convert_cost_to_time' to
        change.

        Returns:
            Optional[float]: WCRT in micro-seconds or WCEC in micros-Joules.

        Raises:
            RuntimeError: Solver Status is not optimal.

        """
        ilp_model = self._ilp_model
        if ilp_model.status == pulp.LpStatusNotSolved:
            self.solve()

        if ilp_model.status != pulp.LpStatusOptimal:
            logger.critical(
                f"Solver Status is not optimal: {pulp.LpStatus[ilp_model.status]}"
            )
            raise RuntimeError

        return ilp_model.objective.value()

    def force_node_execution(self, node_id: str):
        node = self.tccfg.nodes_by_id[node_id]
        lhs = self._get_avatar_sum(node.outflow_edges)
        rhs = 1
        self._ilp_model.addConstraint(lhs == rhs, name="Force node execution")

    def pop_force_node_execution_constr(self):
        del self._ilp_model.constraints["Force node execution"]

    # ---------- Internal functions ----------
    def _build_ilp_model(self):
        """Build ilp_model with DVFS modelling using PuLP."""
        tccfg = self.tccfg

        self._model_cost_type = dclass.CostType.TIME

        self._build_baseline_model()

        # TODO: Add constraint to select frequency.
        # --- Create ILP constraints for each node based on its type ---
        for node in tccfg.get_all_nodes():
            if node.type in CONVENTIONAL_NODE:
                self._add_conventional_node_constr(node)
            elif node.type in (EOT, END, KILL):
                self._add_eot_end_kill_constr(node)
            elif node.type == FORK:
                self._add_fork_constr(node)
            elif node.type == JOIN:
                self._add_join_constr(node)
            elif node.type == START:
                pass
            else:
                logger.critical(
                    f"Cannot recognise the node type "
                    f"`{node.type}`. Node ID: {node.id}."
                )
                raise ValueError

        self._create_eot_constr()
        self._initialise_dvfs_table()

    def _build_baseline_model(self) -> pulp.LpProblem:
        """Called by `self._build_ilp_model`

        Create the baseline ILP model with only variables and objective function, and
        store the model in `self._ilp_model`. A pointer to the model is also returned.

        The costs of the nodes are carried by their outflow edge(s). Except for EOT and
        End nodes, where the original outflow edges have zero costs, and an extra
        variable is created for each node to carry the cost. These extra variables can
        be accessed via `self._ILPvar_by_EdgeFreqPair`. The edge ID is computed by
        `_get_eot_end_execution_name`.

        This is a work around to allow EOT nodes to execute without activating its
        subsequent node; And to allow the End node execute.

        The costs of fork, strong/weak abort start nodes are carried by their first
        outflow edge, since the first edge always takes place. Other outflow edges have
        zero cost.

        Returns:
            pulp.LpProblem: The baseline ILP model.

        """
        ilp_model = self._ilp_model = pulp.LpProblem(self.tccfg.name, pulp.LpMaximize)
        ilp_model.sense = pulp.LpMaximize

        ilp_model.objective = pulp.lpSum(
            self._create_variables_for_edges() + self._create_eot_end_kill_variables()
        )

        return ilp_model

    def _create_variables_for_edges(self) -> list[pulp.LpAffineExpression]:
        """Called by `self._build_baseline_model`.

        Creates Variables to represent every edge and frequency combination.

        Returns:
            List[pulp.LpAffineExpression]: Objective function terms of the variables.

        """
        tccfg = self.tccfg
        node_cal = self.node_cost_calculator
        obj: list[pulp.LpAffineExpression] = []

        for edge in tccfg.get_all_edges():
            source_node = edge.source_node
            upper_bound = ult.get_node_outflow_edge_upper_bound(source_node.type)

            for f in self.available_freq:
                cost = node_cal.get_node_time_cost(source_node.id, f)

                if source_node.type in (FORK, STRONG_ABORT_START, WEAK_ABORT_START):
                    if source_node.spawned_threads_as_edges:
                        if edge.id != source_node.spawned_threads_as_edges[0].id:
                            # For spawning nodes, add cost to the first outflow edge
                            cost = 0.0
                    else:
                        logger.critical(
                            f"Node {source_node.id} of type "
                            f"{source_node.type} is missing spawn information."
                        )
                        raise ValueError
                elif source_node.type == EOT:
                    # EOT execution is denoted by an extra variable created by
                    # `self._create_eot_end_variables`. The original edge carries no
                    # cost.
                    cost = 0.0

                v = pulp.LpVariable(
                    name=f"{edge.id}_{f}Mhz",
                    lowBound=0,
                    upBound=upper_bound,
                    cat=pulp.LpInteger,
                )
                obj.append(cost * v)
                self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(edge.id, f)] = v

        return obj

    def _create_eot_end_kill_variables(self) -> list[pulp.LpAffineExpression]:
        """Called by `self._build_baseline_model`.

        Creates extra ILP variables for EOT, End and kill nodes to represent their
        execution.

        Returns:
            List[pulp.LpAffineExpression]: Objective function terms of the extra
                variables.

        """
        tccfg = self.tccfg
        node_cal = self.node_cost_calculator

        obj: list[pulp.LpAffineExpression] = []

        target_node_type = (EOT, END, KILL)
        for node in [n for n in tccfg.get_all_nodes() if n.type in target_node_type]:
            exe_name = ult.get_eot_end_kill_execution_name(node)
            for f in self.available_freq:
                v = pulp.LpVariable(name=f"{exe_name}_{f}Mhz", cat=pulp.LpBinary)
                cost = node_cal.get_node_time_cost(node.id, f)
                obj.append(cost * v)
                self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(exe_name, f)] = v

        return obj

    def _initialise_dvfs_table(self):
        """Called by `self._create_ilp_model` to initialise the DVFS table.

        The frequencies of nodes are initialised to f_low.

        """
        f_high = max(self.available_freq)
        f_low = min(self.available_freq)

        for node in self.tccfg.get_all_nodes():
            self._freq_by_node_id[node.id] = f_low
            for edge_id in ult.get_execution_edge_name(node):
                var = self._ILPvar_by_EdgeFreqPair[dclass.EdgeFreqPair(edge_id, f_high)]
                var.upBound = 0

    def _get_avatar_sum(
        self, edges: tccfgtool.TCCFGEdge | Iterable[tccfgtool.TCCFGEdge]
    ) -> pulp.LpAffineExpression:
        """Get a sum of all the  avatars of a edge or a list of edges.

        Args:
            edge (Union[tccfgtool.TCCFGEdge, Iterable[tccfgtool.TCCFGEdge]]): A single
                TCCFG edge, or a list of TCCFG edges.

        Returns:
            pulp.LpAffineExpression: Sum of all the avatars of the edge.

        """
        ILPvar = self._ILPvar_by_EdgeFreqPair

        if not isinstance(edges, Iterable):
            edges = [edges]

        return pulp.lpSum(
            [
                ILPvar[dclass.EdgeFreqPair(edge.id, f)]
                for edge, f in itertools.product(edges, self.available_freq)
            ]
        )

    def _add_conventional_node_constr(self, node: tccfgtool.TCCFGNode):
        """Create the ILP constraint for a conventional node.

        - ILP constraint
            sum inflow = sum outflow

        Args:
            node (tccfgtool.TCCFGNode): A TCCFG node

        """
        lhs = self._get_avatar_sum(node.inflow_edges)
        rhs = self._get_avatar_sum(node.outflow_edges)
        self._ilp_model.addConstraint(lhs == rhs, name=f"{node.id}")

    def _add_eot_end_kill_constr(self, node: tccfgtool.TCCFGNode):
        """Create the ILP constraint for an EOT, End or kill node.

        - ILP constraint
            sum inflow = execution_variables

        Args:
            node (tccfgtool.TCCFGNode): A TCCFG node

        """
        ILPvar = self._ILPvar_by_EdgeFreqPair

        exe_name = ult.get_eot_end_kill_execution_name(node)

        lhs = self._get_avatar_sum(node.inflow_edges)
        rhs = pulp.lpSum(
            [ILPvar[dclass.EdgeFreqPair(exe_name, f)] for f in self.available_freq]
        )

        self._ilp_model.addConstraint(lhs == rhs, name=f"{node.id}")

    def _add_fork_constr(self, node: tccfgtool.TCCFGNode):
        """Create the ILP constraint for a fork node.

        - ILP constraint
        for each outflow edge:
            sum inflow = outflow edge

        Args:
            node (tccfgtool.TCCFGNode): A TCCFG Node.

        """
        lhs = self._get_avatar_sum(node.inflow_edges)

        for edge in node.outflow_edges:
            rhs = self._get_avatar_sum(edge)
            self._ilp_model.addConstraint(lhs == rhs, name=f"{node.id}_fork_{edge.id}")

    def _is_join_executable(self, join_node: tccfgtool.TCCFGNode) -> bool:
        """Check whether a join node is executable.

        This method checks the construction of the TCCFG. A join node is executable
        only if all its child threads can reaches it.

        Args:
            join_node (tccfgtool.TCCFGNode): A join node.

        Returns:
            bool: True if the join node is executable. False otherwise.

        Raises:
            ValueError: Join node has more than one outflow edge, or more threads
                joined than forked.

        """
        if join_node.type != JOIN:
            logger.warning(
                "Check a non-join node in `_is_join_executable`. Something wrong?"
            )
            return False

        if len(join_node.outflow_edges) != 1:
            logger.critical(
                f"Join node must have exactly one outflow edge:\n"
                f"Join: {join_node.id}"
            )
            raise ValueError

        fork_node = self.tccfg.fork_join_pairs_by_node_id[join_node.id].fork

        spawned_threads_id = set(thread.id for thread in fork_node.spawned_threads)
        joined_threads_id = set(node.thread.id for node in join_node.preceding_nodes)

        if not spawned_threads_id.issuperset(joined_threads_id):
            logger.critical(
                f"The set of spawned threads is not a super set of "
                "joined thread\n"
                f"Fork: {fork_node}\n"
                f"Join: {join_node}\n"
                f"spawned_threads_id: {spawned_threads_id}\n"
                f"joined_threads_id: {joined_threads_id}"
            )
            raise ValueError

        if len(spawned_threads_id) > len(joined_threads_id):
            logger.debug(f"Join can never be active: {join_node.id}")
            return False

        return True

    def _get_binary_sum_for_threads(
        self, join_node: tccfgtool.TCCFGNode
    ) -> Dict[str, dclass.LpTerm]:
        """Called by `self._add_join_constr` to compute the binary sum of child threads.

        A binary sum is a binary variable/affine express in ILP which denotes whether a
        child thread reaches the join node.

        This is captured through inflow edges of the join node. However, a child thread
        may have more than one edge that lead to the join node. In this case, we sum
        all these edges and convert the sum into binary value in ILP. For child threads
        that only have one edge that leads to the join node, the binary sum is simply
        the sum of all the avatars of the edge.

        Returns a dictionary containing the binary sum for each child thread of the
        join node.

        Args:
            join_node (tccfgtool.TCCFGNode): A join node.

        Returns:
            Dict[str, dclass.LpTerm]: Key=Child thread ID; Value=Binary sum of the
                child thread.

        """
        ilp_model = self._ilp_model
        ILPvar = self._ILPvar_by_EdgeFreqPair

        # Key=Thread ID (str)
        # Value=List of edge, that is from the given thread to the join node.
        # (i.e., the join node is the target node of the edge).
        inflow_of_join_by_thread: dict[str, list[tccfgtool.TCCFGEdge]] = {}

        # Key=Thread ID (str)
        # Value = Binary ILP variable that represent whether there is any edge from
        # the thread that reaches the join node.
        binary_sum_by_thread: dict[str, dclass.LpTerm] = {}

        # Count edges from each threads
        for edge in join_node.inflow_edges:
            source_thread_id = edge.source_node.thread.id

            if source_thread_id in inflow_of_join_by_thread:
                inflow_of_join_by_thread[source_thread_id].append(edge)
            else:
                inflow_of_join_by_thread[source_thread_id] = [edge]

        # Sum edges from each thread and convert it to binary.
        for thread_id, edges_to_join in inflow_of_join_by_thread.items():
            sum_ = pulp.LpAffineExpression()
            for edge, f in itertools.product(edges_to_join, self.available_freq):
                sum_ += ILPvar[dclass.EdgeFreqPair(edge.id, f)]

            if len(edges_to_join) > 1:
                binary_sum: dclass.LpTerm = logic.constr_sum_to_binary(
                    ilp_model,
                    sum_,
                    len(edges_to_join),
                    f"{thread_id}_reaches_{join_node.id}",
                )

            else:
                binary_sum = sum_

            binary_sum_by_thread[thread_id] = binary_sum

        return binary_sum_by_thread

    def _add_join_constr(self, join_node: tccfgtool.TCCFGNode):
        """Create the ILP constraints for a join node.

        This approach is based on expressing the relationship of edges using logic in
        the ILP model (e.g., AND and OR). This approach usually generates more ILP
        constraints compared to `self._join_constr_UB` but does not have requirement on
        the objective function.

        Args:
            join_node (tccfgtool.TCCFGNode): A join node.

        """
        ilp_model = self._ilp_model

        if not self._is_join_executable(join_node):
            lhs = self._get_avatar_sum(join_node.outflow_edges)
            ilp_model += lhs == 0, f"{join_node.id}_never_active"
            return

        # Modelling the execution of a join is essentially delivering the value of it
        # outflow edge from the values of other edges.
        #
        # A Join node executes in two scenarios: `fork_scenario` and `resume_scenario`.
        # The two scenarios are mutually exclusive and `join` = `fork_scenario` OR
        # `resume_scenario`.

        # --- `fork_scenario` ---
        # The `fork_scenario` is when forking and joining occur in the same tick, where
        # the inflow of the fork is greater than zero, and all inflow edges of the join
        # node are `1`. Inflow edges that are from the same thread are combined.
        #
        # - ILP constraint
        #   fork_scenario = sum_of_fork_inflow AND all_join_inflow_active
        #

        # Formulating 'sum_of_fork_inflow'
        fork_node = self.tccfg.fork_join_pairs_by_node_id[join_node.id].fork
        sum_of_fork_inflow = self._get_avatar_sum(fork_node.inflow_edges)

        # Formulating 'all_join_inflow_active'
        # NOTE: Assuming there is no reincarnation. Each thread can reach the join
        # node at most once per tick. Naturally, the sum is binary in value.
        #
        # Use `binary_sum_by_thread = self._get_binary_sum_for_threads(join_node)`
        # to handle cases with reincarnation.

        binary_sum_by_thread: dict[str, dclass.LpTerm] = {}
        for thread in fork_node.spawned_threads:
            binary_sum_by_thread[thread.id] = self._get_avatar_sum(
                [
                    edge
                    for edge in join_node.inflow_edges
                    if edge.source_node.thread.id == thread.id
                ]
            )

        all_join_inflow_active = logic.constr_logic_AND(
            ilp_model, binary_sum_by_thread.values(), f"{join_node.id}_inflow_active"
        )

        # Finalise `fork_scenario`
        fork_scenario = logic.constr_logic_AND(
            ilp_model,
            [sum_of_fork_inflow, all_join_inflow_active],
            f"{join_node.id}_fork_scenario",
        )

        # --- `resume_scenario` part 1 ---
        # The `resume_scenario` is when joining occurs in a later tick after
        # forking, where all resuming child thread reaches the join node.
        #
        # All child thread must be in one of the following two state:
        #   1) The thread was terminated in the past. There is no active
        #      EOT edge (i.e., execution) in this tick.
        #   2) The thread is alive at the beginning of the tick (i.e.,
        #      resuming from one of the EOT edges) but it reaches the join
        #      node (i.e., it terminates in this tick).
        #
        # NOTE: Assuming there is no reincarnation. Any active EOT edge in the child
        # threads implies there is no active EOT edge in the parent thread, and thus
        # inflow of the fork is zero, and `fork_scenario` is 0. As a result, it is not
        # necessary to consider the spawning edge of the child threads. This is
        # guaranteed by the mutual exclusion of EOT edges.
        #
        # - ILP constraints
        #   For each nested thread Tn:
        #       Thd_state = !thread_alive OR thread_reach_join
        #   resume_scenario = AND(all_thd_states)
        #
        all_thd_states: list[pulp.LpVariable] = []

        for direct_child in fork_node.spawned_threads:
            # Formulating 'thread_reach_join'
            thread_reach_join = binary_sum_by_thread[direct_child.id]

            # Formulating 'thread_alive'
            # thread_alive = sum(EOT_edges_in_thread)
            for thread in [direct_child] + direct_child.nested_child_threads:
                if not thread.eot_edges:
                    # Skip child thread with no EOT.
                    # E.g., for these threads, it is not possible to be
                    # alive in subsequence instances of the concurrent
                    # execution. (`Thd_state` is always true)
                    continue

                thread_is_alive = self._get_avatar_sum(thread.eot_edges)

                thd_state = logic.constr_logic_OR(
                    ilp_model,
                    [1 - thread_is_alive, thread_reach_join],
                    f"{join_node.id}_{thread.id}",
                )
                all_thd_states.append(thd_state)

        # Formulating `thd_condition`
        if not all_thd_states:
            # No thread has EOT node. `resume_scenario` is not possible.
            resume_scenario: dclass.LpTerm | None = None
        else:
            resume_scenario = logic.constr_logic_AND(
                ilp_model, all_thd_states, f"{join_node.id}_resume_scenario"
            )

        # --- `resume_scenario` part 2 ---
        # In `resume_scenario`, at least one thread must be resuming from an EOT (i.e.,
        # having an active EOT edge). This part prevents the join node to execute when
        # no child thread is alive (i.e., all threads are in state 2).
        #
        # - ILP constraint
        #   has_active_thread = OR(all_EOT_edges_in_all_child_threads)
        #
        if resume_scenario is not None:
            all_nested_child_threads = itertools.chain(
                fork_node.spawned_threads,
                *[thread.nested_child_threads for thread in fork_node.spawned_threads],
            )
            all_EOT_edges = itertools.chain(
                *[thread.eot_edges for thread in all_nested_child_threads]
            )

            # NOTE: Using `constr_sum_to_binary` instead of `constr_logic_OR`. It should
            # have the same effect but generate less constraint.
            has_active_thread: dclass.LpTerm | None = logic.constr_sum_to_binary(
                ilp_model,
                self._get_avatar_sum(all_EOT_edges),
                len(self.tccfg.threads_by_id.values()),
                f"{join_node.id}_has_active_thread",
            )
        else:
            has_active_thread: dclass.LpTerm | None = None

        # --- Finalise the logic of the join node ---
        # - ILP constraint
        #   join_outflow = fork_scenario OR (resume_scenario AND has_active_thread)
        if resume_scenario is None or has_active_thread is None:
            join_logic = fork_scenario
        else:
            resume_scenario_fin = logic.constr_logic_AND(
                ilp_model,
                [resume_scenario, has_active_thread],
                f"{join_node.id}_resume_scenario_fin",
            )

            # NOTE: Using `constr_sum_to_binary` instead of `constr_logic_OR`. It should
            # have the same effect but generate less constraint.
            join_logic = logic.constr_logic_OR(
                ilp_model, [fork_scenario, resume_scenario_fin], join_node.id
            )

        ilp_model.addConstraint(
            self._get_avatar_sum(join_node.outflow_edges) == join_logic, join_node.id
        )

    def _create_eot_constr(self) -> None:
        """Called by the constructor.

        Create constraints to model the mutual exclusion between active EOT edges from
        a global view (i.e., not orientated around a single node).

        """
        # The formulation has two parts: EOT1 and EOT2.
        # --- EOT1 ---
        # EOT1 captures the conflicts between:
        # 1) the EOT edges within the same thread (at most one can be active), and
        # 2) the EOT edges in a parent threads and each of child thread
        #
        # First, find all the leaf threads (i.e., threads at the bottom level of the
        # thread spawning hierarchy), and traverse from them back to the main thread to
        # create groups. One ILP constraint will be created for each group.
        #
        # For example: void main(){PAR(T1, T2); PAR(T3, T4); EOT;}
        #
        # The leaf threads are T1, T2, T3 and T4, assuming they all have EOTs.
        # Traversing back from leaf threads to the main thread creates four groups
        # (main, T1), (main, T2), (main, T3) and (main, T4). At most one EOT edge can
        # be active in each group. The outflow of the start node should be considered an
        # EOT edge here. The formulation is as follows:
        #
        # sum EOT_edges(threads_in_a_group) <= 1
        #
        def traverse_to_root(
            thread: tccfgtool.TCCFGThread,
        ) -> list[tccfgtool.TCCFGThread]:
            """Traverse through the spawning hierarchy from the given thread to main.

            Return a list of all threads encountered, including the given thread and
            the main thread.

            Args:
                thread (tccfgtool.TCCFGThread): Starting thread.

            Returns:
                List[tccfgtool.TCCFGThread]: List of threads encountered. Ordered from
                    the given thread to the main thread.

            """
            thread_group: list[tccfgtool.TCCFGThread] = [thread]
            while thread.parent_thread:
                thread_group.append(thread.parent_thread)
                thread = thread.parent_thread
            return thread_group

        tccfg = self.tccfg

        # Generate groups
        #
        # For optimality, we only consider leaf threads with at least one EOT node. In
        # our formulation, a leaf thread:
        #
        # 1) has at least one EOT node, and
        # 2) it has no child thread, or all its child threads have no EOT node.
        #
        leaf_threads: list[tccfgtool.TCCFGThread] = []
        for thread in tccfg.get_all_threads():
            if thread == tccfg.main_thread or any(
                t in thread.nested_child_threads for t in leaf_threads
            ):
                # A thread is not at the bottom level of the thread spawning hierarchy
                # if it spawns a leaf thread.
                continue
            if thread.eots and (
                not thread.direct_child_threads
                or all(not t.eots for t in thread.nested_child_threads)
            ):
                leaf_threads.append(thread)

        if not leaf_threads:
            logger.debug(
                "No thread has EOT node (Exclude the main thread)."
                " No constraints for EOT edge conflicts."
            )
            return

        # Finalise EOT1
        eot1_groups = [traverse_to_root(t) for t in leaf_threads]

        for index, group in enumerate(eot1_groups):
            # Also add the outflow the start node as it is a starting point for a
            # control flow.
            eot_edges_in_group = itertools.chain(
                *[t.eot_edges for t in group], tccfg.start_node.outflow_edges
            )
            self._ilp_model.addConstraint(
                pulp.lpSum(self._get_avatar_sum(eot_edges_in_group)) <= 1,
                f"EOT1_G{index}",
            )

        # --- EOT2 ---
        # We can consider the same example: void main(){PAR(T1, T2); PAR(T3, T4); EOT;}
        #
        # EOT edges in T1 and T2 are mutually exclusive from the EOT edges in T3 and
        # T4. The formulation to capture EOT2 is as follows:
        #
        # For threads that has more than one spawn nodes:
        #   sum_to_binary(sum EOT_edges(threads_under_PAR_1))
        #   + sum_to_binary(sum EOT_edges(threads_under_PAR_2)) + ... <= 1
        #
        for thread in tccfg.get_all_threads():
            spawn_nodes = [n for n in thread.nodes if n.type in SPAWN_TYPES]

            if len(spawn_nodes) > 1:
                eot2_groups: list[Any] = []

                for node in spawn_nodes:
                    threads_under_spawn_node = itertools.chain(
                        node.spawned_threads,
                        *[t.nested_child_threads for t in node.spawned_threads],
                    )
                    eot_edges = list(
                        itertools.chain(
                            *[t.eot_edges for t in threads_under_spawn_node]
                        )
                    )
                    # Skip spawn node with no EOT edges inside
                    if eot_edges:
                        eot2_groups.append([eot_edges, node])

                # Create EOT2 constraints only if a thread has more than one spawn
                # nodes and more than one spawn nodes have EOT edges inside.
                binary_sum_of_spawn_nodes: list[dclass.LpTerm] = []
                if len(eot2_groups) > 1:
                    for eot_edges, node in eot2_groups:
                        binary_sum = logic.constr_sum_to_binary(
                            self._ilp_model,
                            pulp.lpSum(self._get_avatar_sum(eot_edges)),
                            len(eot_edges),
                            f"EOT2_{thread.id}_{node.id}",
                        )
                        binary_sum_of_spawn_nodes.append(binary_sum)

                    self._ilp_model.addConstraint(
                        pulp.lpSum(binary_sum_of_spawn_nodes) <= 1, f"EOT2_{thread.id}"
                    )
