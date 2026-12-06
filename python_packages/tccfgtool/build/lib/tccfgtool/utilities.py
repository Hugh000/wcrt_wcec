"""Utilities for TCCFGs."""
from typing import Any
from collections import deque
from collections.abc import Collection
from collections.abc import Iterable
import collections
import logging
import os
import sys

from tccfgtool import builder
from tccfgtool import tccfgclass
from tccfgtool.meta import dclass
from tccfgtool.meta import nodetypes as ntype
import tccfgtool.xmlparser

logger: logging.Logger = logging.getLogger(__name__)


def _correct_node_thread_info(  # pylint: disable=R0912
    nodes: Collection[dclass.TCCFGNode],
) -> None:
    """Corrects nodes with thread ID `null` and `DONTKNOW`.

    Modifies *IN PLACE*.

    Args:
        nodes (Collection[dclass.TCCFGNode]): All TCCFG nodes.

    """
    # Correct `null`.thread.id
    for n in nodes:
        if n.thread.id == "null":
            msg = [f"Correct {n.type} node {n.id} with thread `null` "]

            if n.type == ntype.JOIN:
                for n2 in nodes:
                    if n2.type == ntype.FORK and n2.group_id == n.group_id:
                        n.thread = n2.thread
                        msg.append(f"to `{n2.thread.id}`.")
                        break
                else:
                    msg.append("fail.")

            elif n.type == ntype.COMPUTATION:
                if n.preceding_nodes[0].type != ntype.FORK:
                    n.thread = n.preceding_nodes[0].thread
                    msg.append(f"to `{n.preceding_nodes[0].thread.id}`.")
                elif n.succeeding_nodes[0].type != ntype.JOIN:
                    n.thread = n.succeeding_nodes[0].thread
                    msg.append(f"to `{n.succeeding_nodes[0].thread.id}`.")
                else:
                    msg.append("fail.")

            else:
                msg.append("fail.")

            logger.info("".join(msg))

    # Correct "DONTKNOW" thread by finding consecutive nodes with different thread IDs.
    # Use a depth first search, add the start node to the search queue
    node_pending_for_explore: deque[dclass.TCCFGNode] = collections.deque()
    for n in nodes:
        if n.type == ntype.START:
            node_pending_for_explore.append(n)
            break

    # Perform depth first search
    explored_nodes: set[str] = set()
    corrected_nodes: set[str] = set()
    while node_pending_for_explore:
        n = node_pending_for_explore.pop()
        if n.id in explored_nodes:
            continue
        explored_nodes.add(n.id)

        # Skip fork node as its succeeding nodes always belong to a different thread
        if n.type != ntype.FORK:
            for n2 in n.succeeding_nodes:
                if n2.thread.id != n.thread.id and n2.type != ntype.JOIN:
                    if n2.id in corrected_nodes:
                        logger.info(
                            f"Preceding nodes of {n2.type} node {n2.id} are "
                            "from different threads!"
                        )
                    logger.info(
                        f"Correct {n2.type} node {n2.id} with thread "
                        f"`{n2.thread.id}` to `{n.thread.id}`."
                    )
                    n2.thread = n.thread
                    corrected_nodes.add(n2.id)

        node_pending_for_explore.extend(n.succeeding_nodes)


def _remove_unreachable_from_start(
    nodes: Collection[dclass.TCCFGNode], edges: Collection[dclass.TCCFGEdge]
) -> tuple[list[dclass.TCCFGNode], list[dclass.TCCFGEdge]]:
    """Returns nodes and edges that are reachable from the start node.

    Use for cleaning up a TCCFG. Find reachable nodes and edges through a depth first
    search.

    Args:
        nodes (Collection[dclass.TCCFGNode]): All TCCFG nodes.
        edges (Collection[dclass.TCCFGEdge]): All TCCFG edges.

    Returns:
        tuple[list[dclass.TCCFGNode], list[dclass.TCCFGEdge]]: Lists of reachable nodes
            and edges.

    """
    reachable_nodes_id: set[str] = set()
    reachable_edges_id: set[str] = set()

    # Add the start node to the search queue
    node_pending_for_explore: deque[dclass.TCCFGNode] = collections.deque()
    for n in nodes:
        if n.type == ntype.START:
            node_pending_for_explore.append(n)
            break

    # Depth first search to find all nodes reachable from the start node
    while node_pending_for_explore:
        n = node_pending_for_explore.pop()
        if n.id in reachable_nodes_id:
            # Explored before
            continue
        reachable_nodes_id.add(n.id)
        for e in n.outflow_edges:
            reachable_edges_id.add(e.id)

        node_pending_for_explore.extend(n.succeeding_nodes)

    removed_node_count = len(nodes) - len(reachable_nodes_id)
    removed_edge_count = len(edges) - len(reachable_edges_id)
    if removed_node_count:
        logger.info(f"Removed {removed_node_count} unreachable nodes.")
    if removed_edge_count:
        logger.info(f"Removed {removed_edge_count} unreachable edges.")

    return (
        [n for n in nodes if n.id in reachable_nodes_id],
        [e for e in edges if e.id in reachable_edges_id],
    )


def _remove_no_outflow_nodes(
    nodes: Iterable[dclass.TCCFGNode], edges: Iterable[dclass.TCCFGEdge]
) -> tuple[list[dclass.TCCFGNode], list[dclass.TCCFGEdge]]:
    """Remove dead-ends in the TCCFG.

    Use for cleaning up a TCCFG. Remove nodes with no outflow edges, and removed
    associated edges. Preceding nodes of the nodes being removed are also checked.

    Args:
        nodes (Collection[dclass.TCCFGNode]): All TCCFG nodes.
        edges (Collection[dclass.TCCFGEdge]): All TCCFG edges.

    Returns:
        tuple[list[dclass.TCCFGNode], list[dclass.TCCFGEdge]]: Lists of updated nodes
            and edges.

    """
    nodes_with_no_outflow: deque[dclass.TCCFGNode] = collections.deque()
    nodes_to_be_removed: set[str] = set()
    edges_to_be_removed: set[str] = set()

    for n in nodes:
        if not n.outflow_edges:
            nodes_with_no_outflow.append(n)

    while nodes_with_no_outflow:
        n = nodes_with_no_outflow.pop()
        if n.type == ntype.END or n.type == ntype.KILL:
            continue
        logger.info(f"Remove {n.type} node {n.id} from thread {n.thread.id}")
        nodes_to_be_removed.add(n.id)
        for e in n.inflow_edges:
            edges_to_be_removed.add(e.id)
            e.source_node.outflow_edges.remove(e)
            e.source_node.succeeding_nodes.remove(n)

        # Preceding node with no outflow after the removal will also be a dead end
        new_problem_nodes = [p_n for p_n in n.preceding_nodes if not p_n.outflow_edges]
        nodes_with_no_outflow.extend(new_problem_nodes)
    if nodes_to_be_removed:
        logger.info(f"Removed dead-end nodes: {len(nodes_to_be_removed)}")
    if edges_to_be_removed:
        logger.info(f"Removed dead-end edges: {len(edges_to_be_removed)}")

    return (
        [n for n in nodes if n.id not in nodes_to_be_removed],
        [e for e in edges if e.id not in edges_to_be_removed],
    )


def _remove_single_threaded_par(nodes: Iterable[dclass.TCCFGNode]) -> None:
    """Remove single threaded fork and join.

    Convert single-threaded fork and join into computation nodes, and change the thread
    of nodes in their child threads (child.thread = fork.thread). Modify *IN PLACE*.

    Args:
        nodes (Collection[dclass.TCCFGNode]): All TCCFG nodes.

    """
    single_thd_forks: list[dclass.TCCFGNode] = []

    for n in nodes:
        if n.type in ntype.SPAWN_TYPES and len(n.succeeding_nodes) < 2:
            single_thd_forks.append(n)
            if n.type != ntype.FORK:
                logger.info(f"Error, Single-threaded {n.type} node {n.id}")
            else:
                logger.info(
                    f"Found single-threaded {n.type} node {n.id}, "
                    f"spawns thread {n.succeeding_nodes[0].thread.id}."
                )

    for fork in single_thd_forks:
        child_thd_id = fork.succeeding_nodes[0].thread.id
        group_id = fork.group_id

        logger.info(f"Convert fork node {fork.id} into a computation node.")
        fork.type = ntype.COMPUTATION
        fork.spawned_threads_as_nodes = []
        fork.group_id = "-1"

        logger.info(
            f"Convert all nodes in the child thread "
            f"{child_thd_id} to thread {fork.thread.id}."
        )
        for n in nodes:
            if n.thread.id == child_thd_id:
                n.thread = fork.thread

        for n in nodes:
            if n.type == ntype.JOIN and n.group_id == group_id:
                if n.thread.id != fork.thread.id:
                    logger.info(
                        f"join node {n.id} "
                        f"and fork node {fork.id} belongs to the same group "
                        f"{group_id} but different threads."
                    )

                else:
                    logger.info(
                        f"Convert paired join node {n.id} into a computation node."
                    )
                    n.type = ntype.COMPUTATION
                    n.group_id = "-1"

                break
        else:
            logger.info(
                f"Cannot find the paired join for "
                f"single-threaded fork node {fork.id}."
            )


def _final_check(nodes: Iterable[dclass.TCCFGNode]):
    for n in nodes:
        # Check thread ID
        if n.thread.id == "null" or n.thread.id == "DONTKNOW":
            logger.warning(
                f"Unable to correct node with thread ID `{n.thread.id}`:", n.id,
            )

        # Check preceding and succeeding nodes
        if n.type == ntype.FORK:
            if any(n.thread.id == n2.thread.id for n2 in n.succeeding_nodes):
                logger.warning(
                    f"Child thread has same thread ID as the fork node: {n.id}."
                )

            if any(
                n.thread.id != n2.thread.id
                for n2 in n.preceding_nodes
                if n2.type != ntype.FORK
            ):
                logger.warning(f"Preceding node belongs to a different thread: {n.id}.")

        elif n.type == ntype.JOIN:
            if any(n.thread.id == n2.thread.id for n2 in n.preceding_nodes):
                logger.warning(
                    f"Child thread has same thread ID as the join node: {n.id}."
                )

            if any(
                n.thread.id != n2.thread.id
                for n2 in n.succeeding_nodes
                if n2.type != ntype.JOIN
            ):
                logger.warning(
                    f"Succeeding node belongs to a different thread: {n.id}."
                )

        else:
            if any(
                n.thread.id != n2.thread.id
                for n2 in n.preceding_nodes
                if n2.type != ntype.FORK
            ):
                logger.warning(f"Preceding node belongs to a different thread: {n.id}.")

            if any(
                n.thread.id != n2.thread.id
                for n2 in n.succeeding_nodes
                if n2.type != ntype.JOIN
            ):
                logger.warning(
                    f"Succeeding node belongs to a different thread: {n.id}."
                )


def create_tccfg(  # pylint: disable=R0912,R0915
    nodes: Iterable[dclass.TCCFGNode],
    edges: Iterable[dclass.TCCFGEdge],
    variables: Iterable[dclass.TCCFGVariable],
    tccfg_name: str,
    output_dir: str,
) -> None:
    """Create a TCCFG with given nodes, edges, and variables.

    Args:
        nodes (Iterable[dclass.TCCFGNode]): Nodes in the TCCFG.
        edges (Iterable[dclass.TCCFGEdge]): Edges in the TCCFG.
        variables (Iterable[dclass.TCCFGVariable]): Variables in the TCCFG.
        tccfg_name (str): Name of the TCCFG.
        output_dir (str): Output directory.

    """
    new_tccfg = builder.Builder(tccfg_name)

    for n in nodes:
        node_info: dict[str, Any] = {}
        node_info["node_id"] = n.id
        node_info["node_type"] = n.type

        if isinstance(n.thread, dclass.TCCFGThread):
            node_info["thread_id"] = n.thread.id
        else:
            node_info["thread_id"] = n.thread

        node_info["cost"] = n.cost
        node_info["group_id"] = n.group_id

        spawn_node_ids: list[str] = []
        if n.spawned_threads_as_nodes:
            for spawn_node in n.spawned_threads_as_nodes:
                if isinstance(spawn_node, str):
                    spawn_node_ids.append(spawn_node)
                elif isinstance(spawn_node, dclass.TCCFGNode):
                    spawn_node_ids.append(spawn_node.id)
            node_info["spawn"] = ",".join(spawn_node_ids)

        if n.asm_code:
            node_info["asm_code"] = n.asm_code
        if n.instr_addr:
            node_info["instr_addr"] = ",".join([str(addr) for addr in n.instr_addr])
        if n.c_code:
            node_info["c_code"] = n.c_code

        new_tccfg.add_node(**node_info)

    e: dclass.TCCFGEdge
    for e in edges:
        edge_info: dict[str, Any] = {}
        edge_info["edge_id"] = e.id
        if isinstance(e.source_node, str):
            edge_info["source_node_id"] = e.source_node
        elif isinstance(e.source_node, dclass.TCCFGNode):
            edge_info["source_node_id"] = e.source_node.id

        if isinstance(e.target_node, str):
            edge_info["target_node_id"] = e.target_node
        elif isinstance(e.target_node, dclass.TCCFGNode):
            edge_info["target_node_id"] = e.target_node.id

        if e.condition:
            edge_info["condition"] = e.condition
        if e.assignment:
            edge_info["assignment"] = e.assignment
        if e.bound:
            edge_info["bound"] = e.bound
        if e.highlight:
            edge_info["highlight"] = e.highlight

        new_tccfg.add_edge(**edge_info)

    v: dclass.TCCFGVariable
    for v in variables:
        var_info: dict[str, Any] = {}
        var_info["name"] = v.name
        var_info["data_type"] = v.data_type
        var_info["variable_type"] = v.variable_type
        if v.initial_value:
            var_info["initial_value"] = v.initial_value
        if v.minimum:
            var_info["minimum"] = v.minimum
        if v.maximum:
            var_info["maximum"] = v.maximum

        new_tccfg.add_variable(**var_info)

    new_tccfg.write(output_dir)


def clean_up_tccfg(xml_path: str, output_dir: str) -> None:
    """Clean up a TCCFG.

    Args:
        xml_path (str): Path to the TCCFG in XML format.
        output_dir(str): Output path to the TCCFG in XML format.

    Raises:
        IOError: The file is not found.
        ElementTree.ParseError: File cannot be parsed.

    """
    file_name = os.path.splitext(os.path.basename(xml_path))[0]

    logger.info(f"Reading XML: {file_name}")
    nodes, edges, variables = tccfgtool.xmlparser.read_tccfg_xml_raw(xml_path)
    logger.info(f"Nodes count: {len(nodes)}, Edges count: {len(edges)}")

    # Create thread objects with ID only
    all_thread_ids = {n.thread for n in nodes}
    threads = [dclass.TCCFGThread(id) for id in all_thread_ids]  # type: ignore

    # Create dictionaries for easier access
    nodes_by_id: dict[str, dclass.TCCFGNode] = {n.id: n for n in nodes}
    thread_by_id: dict[str, dclass.TCCFGThread] = {t.id: t for t in threads}

    # Link nodes and edges
    for e in edges:
        if e.source_node in nodes_by_id and e.target_node in nodes_by_id:
            nodes_by_id[e.source_node].outflow_edges.append(e)  # type:ignore
            nodes_by_id[e.target_node].inflow_edges.append(e)  # type:ignore

            e.source_node = nodes_by_id[e.source_node]  # type:ignore
            e.target_node = nodes_by_id[e.target_node]  # type:ignore

            e.source_node.succeeding_nodes.append(e.target_node)
            e.target_node.preceding_nodes.append(e.source_node)
        else:
            logger.info(f"Skip edge with non-exist source/target node: {e.id}")

    # Set nodes' threads
    for n in nodes:
        n.thread = thread_by_id[n.thread]  # type: ignore

    logger.info(f"Nodes count: {len(nodes)}, Edges count: {len(edges)}")

    logger.info(f"Correcting thread info...")
    _correct_node_thread_info(nodes)

    logger.info(f"Removing Unreachable nodes and edges...")
    nodes, edges = _remove_unreachable_from_start(nodes, edges)

    logger.info(f"Removing nodes with no outflow edge...")
    nodes, edges = _remove_no_outflow_nodes(nodes, edges)

    logger.info(f"Removing PAR with single thread...")
    _remove_single_threaded_par(nodes)

    logger.info(f"Convert kill nodes with succeeding nodes into computation nodes...")
    for kill in [n for n in nodes if n.type == ntype.KILL]:
        if kill.succeeding_nodes:
            logger.info(f"Converting kill node {kill.id} into a computation node.")
            kill.type = ntype.COMPUTATION

    logger.info(f"Remaining nodes: {len(nodes)}, Remaining edges: {len(edges)}")
    create_tccfg(nodes, edges, variables, file_name + "_clean", output_dir)


def compress_computation_nodes(
    xml_path: str, output_path: str, MAX_comp_node_in_block: int = 30
) -> None:
    """Compress sequence of computation nodes in a TCCFG.

    Args:
        xml_path (str): Path of the input XML.
        output_path (str): Output directory. XML will retain the same name +
            "_compressed".
    """
    tccfg = tccfgclass.Tccfg(xml_path)
    node_queue: deque[dclass.TCCFGNode] = collections.deque()
    node_queue.append(tccfg.start_node)
    logger.info(f"Compressing TCCFG `{tccfg.name}`.")
    logger.info(f"Nodes in original TCCFG: {len(tccfg.get_all_nodes())}")

    new_tccfg = builder.Builder(tccfg.name + "_compressed")

    processed_node_ids: set[str] = set()

    new_node_id_by_org_id: dict[str, str] = {tccfg.start_node.id: "1"}
    node_id_counter = 2
    edge_id_counter = 1
    node_cost = 0
    computation_id = None
    computation_node_count = 0

    while node_queue:
        current_node: dclass.TCCFGNode = node_queue.pop()
        logger.debug(f"Reach node {current_node.id}")
        if current_node.id in processed_node_ids:
            logger.critical("Reach a processed node.")
            sys.exit()
        processed_node_ids.add(current_node.id)

        if current_node.type == ntype.COMPUTATION:
            node_cost += current_node.cost
            computation_node_count += 1
            # Record the first node of a chain of computation nodes
            if computation_id is None:
                computation_id = current_node.id

            next_node = current_node.succeeding_nodes[0]
            if (
                computation_node_count <= MAX_comp_node_in_block
                and next_node.type == ntype.COMPUTATION
                and len(next_node.preceding_nodes) == 1
            ):
                node_queue.append(current_node.succeeding_nodes[0])
                continue

            # Last computation node in a chain
            computation_node_count = 0
            new_id_for_current_node = new_node_id_by_org_id[computation_id]
            computation_id = None

        else:
            node_cost = current_node.cost
            new_id_for_current_node = new_node_id_by_org_id[current_node.id]

        for node in current_node.succeeding_nodes:
            if node.id in new_node_id_by_org_id:
                target_node_id = new_node_id_by_org_id[node.id]
            else:
                target_node_id = new_node_id_by_org_id[node.id] = str(node_id_counter)
                node_queue.appendleft(node)
                node_id_counter += 1

            new_tccfg.add_edge(
                edge_id=str(edge_id_counter),
                source_node_id=new_id_for_current_node,
                target_node_id=target_node_id,
            )
            edge_id_counter += 1

        if current_node.type in ntype.SPAWN_TYPES:
            spawn_tag = ",".join(
                [
                    new_node_id_by_org_id[n.id]
                    for n in current_node.spawned_threads_as_nodes
                ]
            )
        else:
            spawn_tag = "null"

        new_tccfg.add_node(
            node_id=new_id_for_current_node,
            node_type=current_node.type,
            thread_id=current_node.thread.id,
            cost=node_cost,
            group_id=int(current_node.group_id),
            spawn=spawn_tag,
        )
        node_cost = 0

    logger.info(f"Nodes in compressed TCCFG: {node_id_counter}")
    new_tccfg.write(output_path)
