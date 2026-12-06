"""Module for generating and processing TCCFGs in XML format."""
import errno
import logging
import os

from xml.dom import minidom

from tccfgtool.meta import xmltags

logger: logging.Logger = logging.getLogger(__name__)


class Builder:
    """Class for generating custom TCCFGs in XML format.

    Args:
        tccfg_name (str): Name of the constants.

    """

    def __init__(self, tccfg_name: str) -> None:
        self._tccfg_name = tccfg_name
        self._doc = minidom.getDOMImplementation().createDocument(
            None, xmltags.TCCFG_ROOT_TAG, None
        )

        self._root = self._doc.documentElement

    def add_node(  # pylint: disable=R0913
        self,
        node_id: str,
        node_type: str,
        thread_id: str,
        cost: int,
        group_id: int = -1,
        spawn: str = "null",
        asm_code: str = "null",
        instr_addr: int | str = "null",
        c_code: str = "null",
    ) -> None:
        """Add a node to the TCCFG.

        Args:
            node_id (str): Node ID.
            node_type (str): Node type.
            thread_id (str): Thread ID of the node.
            cost (int): Execution cost in terms of processor cycles.
            group_id (int, optional): Group ID for pairing fork/join and abort
                start/abort end. Default is -1.

            spawn (str, optional): List of spawned nodes in  order of their spawning
                priority. Nodes are separated by comma (i.e., ","). Default is "null".

            asm_code (int, optional): ASM code of the node. Default is "null".
            instr_addr (Union[int, str], optional): Instruction address. Default is 0.
            c_code (str, optional): Corresponding C code. Default is "null".

        """
        doc = self._doc
        node = doc.createElement(xmltags.NODE_TAG)

        # Node ID tag
        tag = doc.createElement(xmltags.NODE_ID_TAG)
        tag.appendChild(doc.createTextNode(node_id))
        node.appendChild(tag)

        # Execution cost tag
        tag = doc.createElement(xmltags.NODE_COST_TAG)
        tag.appendChild(doc.createTextNode(str(cost)))
        node.appendChild(tag)

        # Node type tag
        tag = doc.createElement(xmltags.NODE_TYPE_TAG)
        tag.appendChild(doc.createTextNode(node_type))
        node.appendChild(tag)

        # Spawn tag
        tag = doc.createElement(xmltags.NODE_SPAWN_TAG)
        tag.appendChild(doc.createTextNode(spawn))
        node.appendChild(tag)

        # GroupID tag
        tag = doc.createElement(xmltags.NODE_GROUP_ID_TAG)
        tag.appendChild(doc.createTextNode(str(group_id)))
        node.appendChild(tag)

        # ThreadID tag
        tag = doc.createElement(xmltags.NODE_THREAD_ID_TAG)
        tag.appendChild(doc.createTextNode(str(thread_id)))
        node.appendChild(tag)

        # ASMcode, InstructionAddress and Ccode tags
        tag = doc.createElement(xmltags.NODE_ASM_TAG)
        tag.appendChild(doc.createTextNode(asm_code))
        node.appendChild(tag)

        tag = doc.createElement(xmltags.NODE_INSTR_ADDR_TAG)
        tag.appendChild(doc.createTextNode(str(instr_addr)))
        node.appendChild(tag)

        tag = doc.createElement(xmltags.NODE_C_CODE_TAG)
        tag.appendChild(doc.createTextNode(c_code))
        node.appendChild(tag)

        self._root.appendChild(node)

    def add_edge(  # pylint: disable=R0913
        self,
        edge_id: str,
        source_node_id: str,
        target_node_id: str,
        condition: str = "null",
        assignment: str = "null",
        bound: str = "null",
        highlight: bool = False,
    ) -> None:
        """Add an edge to the TCCFG.

        Args:
            edge_id (str): Edge ID.
            source_node_id (str): Edge source node ID.
            target_node_id (str): Edge target node ID.
            condition (str, optional): Condition on the edge. Default is "null".
            assignment (str, optional): Variable assignment on the edge. Default is
                "null".

            highlight (bool, optional): Whether highlighting the edge in Sid's viewer.
                Default is False.

        """
        doc = self._doc
        edge = doc.createElement(xmltags.EDGE_TAG)

        # ID tag
        tag = doc.createElement(xmltags.EDGE_ID_TAG)
        tag.appendChild(doc.createTextNode(edge_id))
        edge.appendChild(tag)

        # Source tag
        tag = doc.createElement(xmltags.EDGE_SOURCE_TAG)
        tag.appendChild(doc.createTextNode(source_node_id))
        edge.appendChild(tag)

        # Target tag
        tag = doc.createElement(xmltags.EDGE_TARGET_TAG)
        tag.appendChild(doc.createTextNode(target_node_id))
        edge.appendChild(tag)

        # Condition tag
        tag = doc.createElement(xmltags.EDGE_CONDITION_TAG)
        tag.appendChild(doc.createTextNode(condition))
        edge.appendChild(tag)

        # Assignment tag
        tag = doc.createElement(xmltags.EDGE_ASSIGNMENT_TAG)
        tag.appendChild(doc.createTextNode(assignment))
        edge.appendChild(tag)

        # Bound tag
        tag = doc.createElement(xmltags.EDGE_BOUND_TAG)
        tag.appendChild(doc.createTextNode(bound))
        edge.appendChild(tag)

        # Highlight tag
        tag = doc.createElement(xmltags.EDGE_HIGHLIGHT_TAG)
        if highlight is False:
            tag.appendChild(doc.createTextNode("false"))
        else:
            tag.appendChild(doc.createTextNode("true"))
        edge.appendChild(tag)

        self._root.appendChild(edge)

    def add_variable(  # pylint: disable=R0913
        self,
        name: str,
        data_type: str,
        variable_type: str,
        initial_value: str = "null",
        minimum: str = "null",
        maximum: str = "null",
        group: str = "null",
    ) -> None:
        """Add an variable to the TCCFG.

        Args:
            name (str): Variable name.
            data_type (str): Variable data type (int, float, char ...).
            variable_type (str): Variable type (input, output or internal).
            initial_value (Optional[str]): Initial value. Default is "null".
            minimum (Optional[str]): Minimum value. Default is "null".
            maximum (Optional[str]): Maximum value. Default is "null".
            group (Optional[str]): Variable group. Default is "null".

        """
        doc = self._doc
        var = doc.createElement(xmltags.VAR_TAG)

        # Name tag
        tag = doc.createElement(xmltags.VAR_NAME_TAG)
        tag.appendChild(doc.createTextNode(name))
        var.appendChild(tag)

        # Data type tag
        tag = doc.createElement(xmltags.VAR_DATA_TYPE_TAG)
        tag.appendChild(doc.createTextNode(data_type))
        var.appendChild(tag)

        # Variable type tag
        tag = doc.createElement(xmltags.VAR_TYPE_TAG)
        tag.appendChild(doc.createTextNode(variable_type))
        var.appendChild(tag)

        # Initial value tag
        tag = doc.createElement(xmltags.VAR_INIT_TAG)
        tag.appendChild(doc.createTextNode(initial_value))
        var.appendChild(tag)

        # Minimum tag
        tag = doc.createElement(xmltags.VAR_MIN_TAG)
        tag.appendChild(doc.createTextNode(minimum))
        var.appendChild(tag)

        # Maximum tag
        tag = doc.createElement(xmltags.VAR_MAX_TAG)
        tag.appendChild(doc.createTextNode(maximum))
        var.appendChild(tag)

        # Group tag
        tag = doc.createElement(xmltags.VAR_GROUP_TAG)
        tag.appendChild(doc.createTextNode(group))
        var.appendChild(tag)

        self._root.appendChild(var)

    def write(self, folder="./TCCFG/") -> None:
        """Write the TCCFG into a XML file.

        Args:
            folder (str, optional): Output directory. Default is "./TCCFG/".

        """
        if not os.path.exists(os.path.dirname(folder)):
            try:
                os.makedirs(os.path.dirname(folder))
            except OSError as exc:  # Guard against race condition
                if exc.errno != errno.EEXIST:
                    raise

        path = folder + self._tccfg_name + ".xml"
        with open(path, "w") as file:
            self._doc.writexml(
                file, indent="\t", addindent="\t", newl="\n", encoding="UTF-8"
            )

        path = os.path.abspath(path)
        logger.info("New TCCFG at %s", path)
