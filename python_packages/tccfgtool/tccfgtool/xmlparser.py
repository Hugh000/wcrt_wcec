"""Functions for reading a TCCFG XML into Python."""
from typing import Any
from xml.etree import ElementTree
import logging

from tccfgtool.meta import dclass
from tccfgtool.meta import nodetypes as ntype
from tccfgtool.meta import xmltags

logger: logging.Logger = logging.getLogger(__name__)


def _check_and_convert_edge_info(edge_info: dict[str, Any]) -> dict[str, Any]:
    """Check and convert edge information.

    Check and convert edge information into python data type. Try to convert "null" to
    None.

    Args:
        edge_info (dict[str, str]): Key=Attribute name of `TCCFGEdge`; Value=string
            from XML.

    Returns:
        dict[str, Any]: Processed edge information.

    Raises:
        ValueError: The edge has missing information.

    """
    if not all(edge_info.values()):
        for edge_property in [k for k in edge_info if edge_info[k] is None]:
            logger.critical(f"Edge {edge_info.get('id')} is missing {edge_property}")
        raise ValueError

    # Replaces "null" with None
    if edge_info.get("condition") == "null":
        edge_info["condition"] = None
    if edge_info.get("assignment") == "null":
        edge_info["assignment"] = None
    if edge_info.get("bound") == "null":
        edge_info["bound"] = None
    return edge_info


def _check_and_convert_node_info(node_info: dict[str, Any]) -> dict[str, Any]:
    """Check and convert node information.

    Check and convert node information into python data type. Try to convert cost and
    instruction address to int, convert "null" to None, and check whether the node type
    is valid. Raise exception if fail.

    Args:
        node_info (dict[str, Any]): Key=Attribute name of `TCCFGNode`; Value=string
            from XML.

    Returns:
        dict[str, Any]: Processed node information.

    Raises:
        ValueError: The node has missing or incorrect information.

    """
    if not all(node_info.values()):
        for node_property in [k for k in node_info if node_info[k] is None]:
            logger.critical(f"Node {node_info.get('id')} is missing {node_property}")
        raise ValueError

    if node_info.get("type") not in ntype.ALL_NODE_TYPE:
        logger.critical(
            f"Node {node_info.get('id')} has unknown type `{node_info.get('type')}`"
        )
        raise ValueError

    try:
        node_info["cost"] = int(node_info.get("cost"))  # type: ignore
    except ValueError:
        logger.exception(
            f"Node {node_info.get('id')} has an invalid cost `{node_info.get('cost')}`"
        )
        raise

    try:
        instr_addr: Any = node_info.get("instr_addr")
        if instr_addr == "null":
            node_info["instr_addr"] = None
        else:
            instr_addr = node_info.get("instr_addr").split(",")  # type: ignore
            node_info["instr_addr"] = tuple([int(addr) for addr in instr_addr])
    except ValueError:
        logger.exception(
            f"Node {node_info.get('id')} has an invalid instruction address "
            f"`{node_info.get('instr_addr')}`"
        )
        raise

    if node_info.get("asm_code") == "null":
        node_info["asm_code"] = None

    if node_info.get("c_code") == "null":
        node_info["c_code"] = None

    if node_info.get("asm_code") == "null":
        node_info["asm_code"] = None

    return node_info


def _read_nodes_from_xml(xml: ElementTree.ElementTree) -> list[dclass.TCCFGNode]:
    """Reads node information from the XML.

    Args:
        xml (ElementTree.ElementTree): XML tree of the TCCFG.

    Returns:
        list[dclass.TCCFGNode]: List of TCCFG nodes.

    Raises:
        ValueError: A node has missing or incorrect information.

    """
    nodes: list[dclass.TCCFGNode] = []

    for node_element in xml.iterfind(xmltags.NODE_TAG):
        node_info: dict[str, Any] = {}

        # Node ID
        tag = node_element.find(xmltags.NODE_ID_TAG)
        node_info["id"] = tag.text if tag is not None else None

        # Node type
        tag = node_element.find(xmltags.NODE_TYPE_TAG)
        node_info["type"] = tag.text if tag is not None else None

        # Node's thread
        tag = node_element.find(xmltags.NODE_THREAD_ID_TAG)
        thread_id: str | None = tag.text if tag is not None else None
        node_info["thread"] = thread_id

        # Node cost
        tag = node_element.find(xmltags.NODE_COST_TAG)
        node_info["cost"] = tag.text if tag is not None else None

        # The spawn tag. Contain a list of node IDs for fork and abort start nodes. It
        # is `null` for the rest.
        tag = node_element.find(xmltags.NODE_SPAWN_TAG)
        spawn: str | None = tag.text if tag is not None else None
        if spawn is not None and spawn != "null":
            node_info["spawned_threads_as_nodes"] = [
                node_id.strip() for node_id in spawn.split(",")
            ]

        # The group ID. Use for paring fork/join, and abort start/end.
        tag = node_element.find(xmltags.NODE_GROUP_ID_TAG)
        node_info["group_id"] = tag.text if tag is not None else None

        # Assembly code
        tag = node_element.find(xmltags.NODE_ASM_TAG)
        node_info["asm_code"] = tag.text if tag is not None else None

        # Instruction address
        tag = node_element.find(xmltags.NODE_INSTR_ADDR_TAG)
        node_info["instr_addr"] = tag.text if tag is not None else None

        # C code
        tag = node_element.find(xmltags.NODE_C_CODE_TAG)
        node_info["c_code"] = tag.text if tag is not None else None

        # Check whether the data is valid and map "null" to None
        node_info = _check_and_convert_node_info(node_info)
        nodes.append(dclass.TCCFGNode(**node_info))

    return nodes


def _read_edges_from_xml(xml: ElementTree.ElementTree) -> list[dclass.TCCFGEdge]:
    """Reads edges from the XML.

    Args:
        xml (ElementTree.ElementTree): XML tree of the TCCFG.

    Returns:
        list[dclass.TCCFGEdge]: List of TCCFG edges.

    Raises:
        ValueError: A edge has missing or incorrect information.

    """
    edges: list[dclass.TCCFGEdge] = []

    for edge_element in xml.iterfind(xmltags.EDGE_TAG):
        edge_info: dict[str, Any] = {}

        # Edge ID
        tag = edge_element.find(xmltags.EDGE_ID_TAG)
        edge_info["id"] = tag.text if tag is not None else None

        # Source node
        tag = edge_element.find(xmltags.EDGE_SOURCE_TAG)
        edge_info["source_node"] = tag.text if tag is not None else None

        # Target node
        tag = edge_element.find(xmltags.EDGE_TARGET_TAG)
        edge_info["target_node"] = tag.text if tag is not None else None

        # Condition on the edge
        tag = edge_element.find(xmltags.EDGE_CONDITION_TAG)
        edge_info["condition"] = tag.text if tag is not None else None

        # Variable value assignment on the edge
        tag = edge_element.find(xmltags.EDGE_ASSIGNMENT_TAG)
        edge_info["assignment"] = tag.text if tag is not None else None

        # Bound on the edge. That is, maximum number of pass though per tick.
        tag = edge_element.find(xmltags.EDGE_BOUND_TAG)
        edge_info["bound"] = tag.text if tag is not None else None

        # Check whether the data is valid and map "null" to None
        edge_info = _check_and_convert_edge_info(edge_info)
        edges.append(dclass.TCCFGEdge(**edge_info))

    return edges


def _read_variables_from_xml(
    xml: ElementTree.ElementTree,
) -> list[dclass.TCCFGVariable]:
    """Reads variables from the XML.

    Args:
        xml (ElementTree.ElementTree): XML tree of the TCCFG.

    Returns:
        list[dclass.TCCFGVariable]: A list of TCCFG variables.

    Raises:
        ValueError: Variable has missing information.

    """
    variables: list[dclass.TCCFGVariable] = []

    for variable_tag in xml.iterfind(xmltags.VAR_TAG):
        variable_info: dict[str, Any] = {}

        # Variable name
        tag = variable_tag.find(xmltags.VAR_NAME_TAG)
        variable_info["name"] = tag.text if tag is not None else None

        # Variable data type (int, float, char ...)
        tag = variable_tag.find(xmltags.VAR_DATA_TYPE_TAG)
        variable_info["data_type"] = tag.text if tag is not None else None

        # Variable type (input, output or internal)
        tag = variable_tag.find(xmltags.VAR_TYPE_TAG)
        variable_info["variable_type"] = tag.text if tag is not None else None

        # Initial value
        tag = variable_tag.find(xmltags.VAR_INIT_TAG)
        variable_info["initial_value"] = tag.text if tag is not None else None

        # Minimum value
        tag = variable_tag.find(xmltags.VAR_MIN_TAG)
        variable_info["minimum"] = tag.text if tag is not None else None

        # Maximum value
        tag = variable_tag.find(xmltags.VAR_MAX_TAG)
        variable_info["maximum"] = tag.text if tag is not None else None

        # Variable group
        tag = variable_tag.find(xmltags.VAR_GROUP_TAG)
        variable_info["group"] = tag.text if tag is not None else None

        # Check whether the data is valid and map "null" to None
        if not all(variable_info.values()):
            for var_property in [k for k in variable_info if variable_info[k] is None]:
                logger.critical(
                    f"Variable {variable_info.get('name')} is missing {var_property}"
                )
            raise ValueError

        # Replaces "null" with None
        if variable_info.get("initial_value") == "null":
            variable_info["initial_value"] = None
        if variable_info.get("minimum") == "null":
            variable_info["minimum"] = None
        if variable_info.get("maximum") == "null":
            variable_info["maximum"] = None
        if variable_info.get("group") == "null":
            variable_info["group"] = None

        variables.append(dclass.TCCFGVariable(**variable_info))
    return variables


def _replace_node_edge_raw_data(
    nodes_by_id: dict[str, dclass.TCCFGNode],
    edges_by_id: dict[str, dclass.TCCFGEdge],
    threads_by_id: dict[str, dclass.TCCFGThread],
) -> None:
    """Replace the raw data from XML (str) with respective python objects.

    Changes the attributes of the node and edge objects. Modifications are done
    *in-place*.

    Args:
        nodes_by_id (dict[str, dclass.TCCFGNode]): Key=node ID; Value=TCCFG node.
        edges_by_id (dict[str, dclass.TCCFGEdge]): Key=edge ID; Value=TCCFG edge.
        threads_by_id (dict[str, dclass.TCCFGThread]): Key=thread ID; Value=TCCFG
            thread.

    Raises:
        ValueError: The TCCFG has mistakes.

    """
    # Replace the source and target nodes of edges, and fill the inflow and outflow
    # edges of nodes.
    for edge in edges_by_id.values():
        if edge.source_node in nodes_by_id and edge.target_node in nodes_by_id:
            nodes_by_id[edge.source_node].outflow_edges.append(edge)  # type:ignore
            nodes_by_id[edge.target_node].inflow_edges.append(edge)  # type:ignore

            edge.source_node = nodes_by_id[edge.source_node]  # type:ignore
            edge.target_node = nodes_by_id[edge.target_node]  # type:ignore

            edge.source_node.succeeding_nodes.append(edge.target_node)
            edge.target_node.preceding_nodes.append(edge.source_node)
        else:
            logger.critical(f"Source/Target node of Edge {edge.id} is not found.")
            raise ValueError

    # Replace nodes' threads
    for node in nodes_by_id.values():
        node.thread = threads_by_id[node.thread]  # type:ignore

    for node in nodes_by_id.values():
        node.spawned_threads_as_nodes = [
            nodes_by_id[n] for n in node.spawned_threads_as_nodes  # type:ignore
        ]
        node.spawned_threads_as_edges = [
            n.inflow_edges[0] for n in node.spawned_threads_as_nodes
        ]
        node.spawned_threads = [n.thread for n in node.spawned_threads_as_nodes]


def _generate_thread_info(
    nodes_by_id: dict[str, dclass.TCCFGNode],
    threads_by_id: dict[str, dclass.TCCFGThread],
) -> None:
    """Generates thread based information from nodes.

    Changes the attributes of the thread objects. Modifications are done
    *in-place*.

    Args:
        nodes_by_id (dict[str, dclass.TCCFGNode]): Key=node ID; Value=TCCFG node.
        threads_by_id (dict[str, dclass.TCCFGThread]): Key=thread ID; Value=TCCFG
            thread.

    Raises:
        ValueError: Same instance of a thread being spawn multiple times.

    """

    def get_nested_child_threads(
        thread: dclass.TCCFGThread,
    ) -> list[dclass.TCCFGThread]:
        """Get all the child threads of a threads, including the nested ones.

        Recursive. If the main thread is given, the function will explore the
        hierarchy top down, and generate all the direct and nested child threads
        information for all the threads.

        Args:
            thread (dclass.TCCFGThread): Parent thread.

        Returns:
            list[dclass.TCCFGThread]: Nested child threads.

        """
        # `thread.nested_child_threads` is None if unexplored
        if thread.nested_child_threads:
            return thread.nested_child_threads

        direct_child: list[dclass.TCCFGThread] = []
        for node in [n for n in thread.nodes if n.type in ntype.SPAWN_TYPES]:
            direct_child.extend(node.spawned_threads)

        nested_child: list[dclass.TCCFGThread] = []
        for thd in direct_child:
            thd.parent_thread = thread
            nested_child.extend(get_nested_child_threads(thd))

        # Record the result to reduce repeated analysis
        thread.direct_child_threads = direct_child
        thread.nested_child_threads = direct_child + nested_child

        return direct_child + nested_child

    # Fills `TCCFGThread.nodes`
    for node in nodes_by_id.values():
        node.thread.nodes.append(node)

    # Fills `TCCFGThread.eots` and `TCCFGThread.eot_edges`
    for thread in threads_by_id.values():
        thread.eots = [n for n in thread.nodes if n.type == ntype.EOT]
        # EOT should only has one outflow edge
        thread.eot_edges = [node.outflow_edges[0] for node in thread.eots]

    # Fills `TCCFGThread.spawn_edge`
    for node in [n for n in nodes_by_id.values() if n.type in ntype.SPAWN_TYPES]:
        for edge in node.outflow_edges:
            thread = edge.target_node.thread
            if thread.spawn_edge is None:
                thread.spawn_edge = edge
            else:
                logger.critical(
                    f"Thread instance of `{thread.id}` being "
                    " spawned multiple times\n"
                    f"Spawned by edges `{thread.spawn_edge.id}` and `{edge.id}`."
                )
                raise ValueError

    for node in nodes_by_id.values():
        if node.type == ntype.START:
            main_thread = node.thread
            node.thread.spawn_edge = node.outflow_edges[0]
            break

    # Fill `TCCFGThread.terminate_edges`
    for node in [n for n in nodes_by_id.values() if n.type in ntype.TERMINATE_TYPES]:
        terminate_edges = node.inflow_edges
        for edge in terminate_edges:
            thread = edge.source_node.thread
            thread.terminate_edges.append(edge)

    for node in nodes_by_id.values():
        if node.type == ntype.END:
            node.thread.terminate_edges.extend(node.inflow_edges)

    # Fill `TCCFGThread.direct_child_threads`, `TCCFGThread.nested_child_threads`
    # and `TCCFGThread.parent_thread`.
    get_nested_child_threads(main_thread)


def read_tccfg_xml_raw(
    xml_path: str,
) -> tuple[
    list[dclass.TCCFGNode], list[dclass.TCCFGEdge], list[dclass.TCCFGVariable],
]:
    """Read a TCCFG XML without processing. Attributes are strings.

    Args:
        xml_path (str): Path to the TCCFG in XML format.

    Returns:
        tuple[list[dclass.TCCFGNode], list[dclass.TCCFGEdge],
            list[dclass.TCCFGVariable]]: List of all nodes, edges, variables and
            threads in the TCCFG.

    Raises:
        ValueError: The TCCFG has missing or incorrect information
        IOError: The file is not found.
        ElementTree.ParseError: File cannot be parsed.

    """
    try:
        xml = ElementTree.parse(xml_path)
    except IOError:
        logger.critical(f"File is not found: {xml_path}")
        raise
    except ElementTree.ParseError:
        logger.critical(f"File can not be parsed: {xml_path}")
        raise

    # Read raw values from the XML
    nodes = _read_nodes_from_xml(xml)
    edges = _read_edges_from_xml(xml)
    variables = _read_variables_from_xml(xml)

    return nodes, edges, variables


def read_tccfg_xml(
    xml_path: str,
) -> tuple[
    list[dclass.TCCFGNode],
    list[dclass.TCCFGEdge],
    list[dclass.TCCFGVariable],
    list[dclass.TCCFGThread],
]:
    """Read a TCCFG XML and process to store in data classes.

    Assuming the TCCFG is valid.

    Args:
        xml_path (str): Path to the TCCFG in XML format.

    Returns:
        tuple[list[dclass.TCCFGNode], list[dclass.TCCFGEdge],
            list[dclass.TCCFGVariable], list[dclass.TCCFGThread]]: List of all nodes,
            edges, variables and threads in the TCCFG.

    Raises:
        ValueError: The TCCFG has missing or incorrect information
        IOError: The file is not found.
        ElementTree.ParseError: File cannot be parsed.

    """
    nodes, edges, variables = read_tccfg_xml_raw(xml_path)

    # Create empty thread data classes
    all_thread_ids = {n.thread for n in nodes}
    threads = [dclass.TCCFGThread(id) for id in all_thread_ids]  # type: ignore

    # Create dictionaries for easier access
    nodes_by_id: dict[str, dclass.TCCFGNode] = {n.id: n for n in nodes}
    edges_by_id: dict[str, dclass.TCCFGEdge] = {e.id: e for e in edges}
    threads_by_id: dict[str, dclass.TCCFGThread] = {t.id: t for t in threads}

    _replace_node_edge_raw_data(nodes_by_id, edges_by_id, threads_by_id)
    _generate_thread_info(nodes_by_id, threads_by_id)

    return nodes, edges, variables, threads
