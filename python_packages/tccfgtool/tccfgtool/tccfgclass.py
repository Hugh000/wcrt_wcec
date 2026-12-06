"""Parser for TCCFGs."""
from collections.abc import Collection
import logging
import os

import tccfgtool.xmlparser
from tccfgtool.meta import dclass
from tccfgtool.meta import nodetypes as ntype

logger: logging.Logger = logging.getLogger(__name__)

# ---------- TCCFG parser ----------
class Tccfg:
    """Read a TCCFG XML into a Python object.

    Args:
        xml_path (str): Path to the TCCFG in XML format.

    Attributes:
        name (str): Name of the TCCFG.
        main_thread (TCCFGThread): The main thread.
        start_node (TCCFGNode): The start node.
        end_node (Optional[TCCFGNode]): The end node. `None` if it does not exist.
        threads_in_priority (List[TCCFGThread]): Threads ordered by their global
            priority. The smaller the index higher the priority. Parent threads are
            assumed to have lower priority than their child threads.

        nodes_by_id (Dict[str, TCCFGNode]): Dictionary containing all the nodes.
            Key=Node ID; Value=TCCFG node.

        edges_by_id (Dict[str, TCCFGEdge]): Dictionary containing all the edges.
            Key=Edge ID; Value=TCCFG edge.

        variables_by_name (Dict[str, TCCFGVariable]): Dictionary containing all the
            variable appeared in the TCCFG. Key=Variable name; Value=TCCFG variable.

        fork_join_pairs_by_node_id (Dict[str, ForkJoinPair]): Dictionary containing all
            fork join pairs. Key=Node ID of a fork or join node; Value=A pair of fork
            and join nodes.

        abort_pairs_by_node_id (Dict[str, AbortPair]):Dictionary containing
            all abort start and end pairs. Key=Node ID of an abort start or abort end
            node; Value=A pair of abort start and abort end nodes.

        threads_by_id (Dict[str, TCCFGThread]): Dictionary containing all the
            thread information. Key=Thread ID; Value=TCCFG thread.

    Raises:
        IOError: The file is not found.
        ElementTree.ParseError: File cannot be parsed.

    """

    # ---------- Constructor ----------
    def __init__(self, xml_path: str) -> None:
        # ---------- TCCFG meta data ----------
        # Name of the TCCFG
        self.name: str = os.path.splitext(os.path.basename(xml_path))[0]
        self.main_thread: dclass.TCCFGThread
        self.start_node: dclass.TCCFGNode
        self.end_node: dclass.TCCFGNode | None = None
        self.threads_in_priority: list[dclass.TCCFGThread]

        # ---------- Dictionaries for storing data ----------
        self.nodes_by_id: dict[str, dclass.TCCFGNode]
        self.edges_by_id: dict[str, dclass.TCCFGEdge]
        self.variables_by_name: dict[str, dclass.TCCFGVariable]
        self.fork_join_pairs_by_node_id: dict[str, dclass.ForkJoinPair] = {}
        self.abort_pairs_by_node_id: dict[str, dclass.AbortPair] = {}
        self.threads_by_id: dict[str, dclass.TCCFGThread]

        # ---------- Read the XML file ----------
        logger.info(f"Parsing TCCFG '{self.name}'...")
        nodes, edges, variables, threads = tccfgtool.xmlparser.read_tccfg_xml(xml_path)

        self.nodes_by_id = {n.id: n for n in nodes}
        self.edges_by_id = {e.id: e for e in edges}
        self.variables_by_name = {v.name: v for v in variables}
        self.threads_by_id = {t.id: t for t in threads}
        for n in nodes:
            if n.type == ntype.START:
                self.start_node = n
                self.main_thread = n.thread
            elif n.type == ntype.END:
                self.end_node = n

        self._find_fork_join_pairs()
        self._find_abort_pairs()
        self.threads_in_priority = self._generate_thread_priority_list()
        self._check_tccfg_model()

        logger.info(f"Finished parsing TCCFG '{self.name}'.")

        # ---------- Frequently used meta data ----------
        self.all_eot_edge_ids: set[str] = {
            edge.id
            for edge in self.get_all_edges()
            if edge.source_node.type == ntype.EOT
        }

    # ---------- Public methods ----------
    def get_all_nodes(self) -> Collection[dclass.TCCFGNode]:
        """Get all the nodes in the TCCFG.

        Returns:
            Collection[dclass.TCCFGNode]: All nodes in the TCCFG.

        """
        return self.nodes_by_id.values()

    def get_all_edges(self) -> Collection[dclass.TCCFGEdge]:
        """Get all the nodes in the TCCFG.

        Returns:
            Collection[dclass.TCCFGNode]: All nodes in the TCCFG.

        """
        return self.nodes_by_id.values()

    def get_all_edges(self) -> Collection[dclass.TCCFGEdge]:
        """Get all the nodes in the TCCFG.

        Returns:
            Collection[dclass.TCCFGNode]: All edges in the TCCFG.

        """
        return self.edges_by_id.values()

    def get_all_variables(self) -> Collection[dclass.TCCFGVariable]:
        """Get all the variables in the TCCFG.

        Returns:
            Collection[dclass.TCCFGVariable]: All variables in the TCCFG.

        """
        return self.variables_by_name.values()

    def get_all_threads(self) -> Collection[dclass.TCCFGThread]:
        """Get all the threads in the TCCFG.

        Returns:
            Collection[dclass.TCCFGNode]: All Threads in the TCCFG.

        """
        return self.threads_by_id.values()

    def get_all_fork_join_pairs(self) -> Collection[dclass.ForkJoinPair]:
        """Get all the fork and join pairs in the TCCFG.

        Returns:
            Collection[dclass.ForkJoinPair]: All the fork and join pairs.

        """
        return self.fork_join_pairs_by_node_id.values()

    def get_all_abort_pairs(self) -> Collection[dclass.AbortPair]:
        """Get all the abort start and end pairs in the TCCFG.

        Returns:
            Collection[dclass.ForkJoinPair]: All the abort start and end pairs.

        """
        return self.abort_pairs_by_node_id.values()

    def get_all_eot_edge_id(self) -> set[str]:
        """Get all EOT edge IDs.

        Returns:
            Set[str]: Set of all EOT edge IDs.

        """
        return self.all_eot_edge_ids

    # ---------- internal functions ----------

    def _find_fork_join_pairs(self) -> None:
        """Called by the constructor.

        Pair all fork and join nodes, and store them in the
        `fork_join_pairs_by_node_id` attribute.

        Raises:
            ValueError: There is unpaired join node.

        """
        # Key=Group ID, Value=Fork node that belong to the group
        fork_by_group_id: dict[str, dclass.TCCFGNode] = {}
        all_fork = [n for n in self.get_all_nodes() if n.type == ntype.FORK]
        for fork in all_fork:
            if fork.group_id in fork_by_group_id:
                logger.critical(
                    f"Fork nodes {fork_by_group_id[fork.group_id]} and "
                    f"{fork.id} have the same group ID `{fork.group_id}`."
                )
                raise ValueError

            fork_by_group_id[fork.group_id] = fork

        all_join = [n for n in self.get_all_nodes() if n.type == ntype.JOIN]
        for join in all_join:
            if join.group_id not in fork_by_group_id:
                logger.critical(
                    f"Join node {join.id} of group "
                    f"{join.group_id} does not have a paired fork node."
                )
                raise ValueError

            fork = fork_by_group_id.pop(join.group_id)

            pair = dclass.ForkJoinPair(fork, join)
            self.fork_join_pairs_by_node_id[fork.id] = pair
            self.fork_join_pairs_by_node_id[join.id] = pair

        # Processes fork which do not have a paired join
        for fork in fork_by_group_id.values():
            pair = dclass.ForkJoinPair(fork)
            self.fork_join_pairs_by_node_id[fork.id] = pair

    def _find_abort_pairs(self) -> None:
        """Called by the constructor.

        Pair all abort start and abort end nodes, and store them in the
        `abort_pairs_by_node_id` attribute.

        Raises:
            ValueError: There is unpaired abort start or end node.

        """
        # Key=Group ID, Value=Abort start node that belong to the group
        abort_start_by_group_id: dict[str, dclass.TCCFGNode] = {}
        abort_types = (
            (ntype.STRONG_ABORT_START, ntype.STRONG_ABORT_END),
            (ntype.WEAK_ABORT_START, ntype.WEAK_ABORT_END),
        )

        for START, END in abort_types:
            for abort_start in [n for n in self.get_all_nodes() if n.type == START]:

                if abort_start.group_id in abort_start_by_group_id:
                    logger.critical(
                        "Abort start nodes "
                        f"{abort_start_by_group_id[abort_start.group_id]} and "
                        f"{abort_start.id} "
                        f"have the same group ID `{abort_start.group_id}`."
                    )
                    raise ValueError

                abort_start_by_group_id[abort_start.group_id] = abort_start

            for abort_end in [n for n in self.get_all_nodes() if n.type == END]:
                if abort_end.group_id not in abort_start_by_group_id:
                    logger.critical(
                        f"Abort end node {abort_end.id} of group "
                        f"{abort_end.group_id} does not have "
                        "a paired abort start node."
                    )
                    raise ValueError

                abort_start = abort_start_by_group_id.pop(abort_end.group_id)

                pair = dclass.AbortPair(abort_start, abort_end)
                self.abort_pairs_by_node_id[abort_start.id] = pair
                self.abort_pairs_by_node_id[abort_end.id] = pair

            if abort_start_by_group_id:
                messages = ["Abort start node(s) without a paired abort end node."]
                for abort_start in abort_start_by_group_id.values():
                    messages.append(f"Abort start node ID {abort_start.id}")
                logger.critical("\n".join(messages))
                raise ValueError

    def _check_tccfg_model(self) -> None:
        """Called by constructor to check the correctness of the TCCFG.

        - All EOT, abort end, start and join nodes must have exactly one outflow edge.
        - All abort start nodes must have exactly two outflow edges.
        - All thread must have an spawn edge.
        - All node must have at least one inflow and one outflow edges. Except the
          start and end nodes.

        Raises:
            ValueError: If any aforementioned requirement is violated.

        """

        def outflow_mismatch_message(error_node: dclass.TCCFGNode) -> str:
            """Return error message for wrong number of outflow edges.


            Args:
                error_node (dclass.TCCFGNode): Node with wrong number of outflow edges.

            Returns:
                str: Error message.

            """
            return (
                f"`{error_node.type}` node `{error_node.id}` "
                f"has {len(error_node.outflow_edges)} outflow edge(s).\n"
            )

        single_outflow_type = (
            ntype.EOT,
            ntype.START,
            ntype.JOIN,
            ntype.STRONG_ABORT_END,
            ntype.WEAK_ABORT_END,
        )
        two_outflow_type = (ntype.STRONG_ABORT_START, ntype.WEAK_ABORT_START)

        error_messages: list[str] = []

        for node in [n for n in self.get_all_nodes() if n.type in single_outflow_type]:
            if len(node.outflow_edges) != 1:
                error_messages.append(outflow_mismatch_message(node))

        for node in [n for n in self.get_all_nodes() if n.type in two_outflow_type]:
            if len(node.outflow_edges) != 2:
                error_messages.append(outflow_mismatch_message(node))

        for thread in self.get_all_threads():
            if not thread.spawn_edge:
                error_messages.append(f"Thread `{thread.id}` has no spawn edge.\n")

        for node in self.get_all_nodes():
            if not node.inflow_edges and node.type != ntype.START:
                error_messages.append(
                    f"Node `{node.id}` of type `{node.type}` has no inflow edge.\n"
                )
            if (
                not node.outflow_edges
                and node.type != ntype.END
                and node.type != ntype.KILL
            ):
                error_messages.append(
                    f"Node `{node.id}` of type {node.type} has no outflow edge.\n"
                )

        if error_messages:
            messages = "".join(error_messages)
            messages = "The TCCFG is incorrect.\n" + messages
            logger.critical(messages)
            raise ValueError

    def _generate_thread_priority_list(
        self, parent_thread: dclass.TCCFGThread = None
    ) -> List[dclass.TCCFGThread]:
        """Called by the constructor.

        Recursive. Call without argument to generate a list of all the threads ordered
        by their priority. The lower the index, the higher the priority. Assuming
        parent threads have lower priority than their child threads.

        Args:
            parent_thread (dclass.TCCFGThread, optional): Thread to be explored. Default
                is the main thread.

        Returns:
            List[dclass.TCCFGThread]: A list containing the parent thread and its nested
                child threads that are ordered by their priority.

        """
        if not parent_thread:
            parent_thread = self.main_thread

        threads_in_priority: list[dclass.TCCFGThread] = []
        for node in [n for n in parent_thread.nodes if n.type in ntype.SPAWN_TYPES]:
            for thread in node.spawned_threads:
                threads_in_priority.extend(self._generate_thread_priority_list(thread))

        threads_in_priority.append(parent_thread)
        return threads_in_priority
