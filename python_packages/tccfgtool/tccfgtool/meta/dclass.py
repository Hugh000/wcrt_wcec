"""Data classes for storing information in a TCCFG."""
from __future__ import generators
from __future__ import division
from __future__ import absolute_import
from __future__ import print_function
from __future__ import annotations  # Do not evaluate annotation

from typing import NamedTuple

import dataclasses


def _shortName(obj):
    """Returns the short name of a TCCFG data class."""
    return f"{obj.__class__.__name__.replace('TCCFG', '')}_{obj.id}"


def _longName(obj):
    """Returns the long name of a TCCFG data class"""

    attribute_str = ", ".join(
        [f"{attr_name}={value.__repr__()}" for attr_name, value in obj.__dict__.items()]
    )
    return f"{obj.__class__.__name__}({attribute_str})"


@dataclasses.dataclass
class TCCFGNode:
    """Data class for a TCCFG node.

    Attributes:
        id (str): Node ID.
        type (str): Node type.
        thread (TCCFGThread): Thread which the node belongs to.
        cost (int): Execution cost in processor cycles.
        spawned_threads (List[TCCFGThread]): Thread in their spawning order. The list
            is empty if this is not a fork or abort start node. Default is an empty
            list.

        spawned_threads_as_edges (List[TCCFGEdge]): Edges in their spawning order
            (outflow edges that spawn the threads). The list is empty if this is not a
            fork or abort start node. Default is an empty list.

        spawned_threads_as_nodes (List[TCCFGNode]): Nodes in their spawning order
            (first node of the spawned threads). The list is empty if this is not a
            fork or abort start node. Default is an empty list.


        group_id (str): Group ID. Default is "-1".
        asm_code (Optional[str]): Associated assembly code. Default is None.
        instr_addr (Optional[Tuple[int, ...]]): Addresses of the assembly code.
            Default is None.

        c_code (Optional[str]): Associated C code. Default is None.
        inflow_edges (List[TCCFGEdge]): Inflow edges. Default is an empty list.
        outflow_edges (List[TCCFGEdge]): Outflow edges. Default is an empty list.
        preceding_nodes (List[TCCFGNode]): Preceding nodes. Default is an empty list.
        succeeding_nodes (List[TCCFGNode]): Succeeding nodes. Default is an empty list.

    """

    id: str
    type: str
    thread: "TCCFGThread"
    cost: int
    spawned_threads: List["TCCFGThread"] = dataclasses.field(default_factory=list)
    spawned_threads_as_edges: List["TCCFGEdge"] = dataclasses.field(
        default_factory=list
    )
    spawned_threads_as_nodes: List["TCCFGNode"] = dataclasses.field(
        default_factory=list
    )
    group_id: str = "-1"
    asm_code: str | None = None
    instr_addr: tuple[int, ...] | None = None
    c_code: str | None = None
    inflow_edges: List["TCCFGEdge"] = dataclasses.field(default_factory=list)
    outflow_edges: List["TCCFGEdge"] = dataclasses.field(default_factory=list)
    preceding_nodes: List["TCCFGNode"] = dataclasses.field(default_factory=list)
    succeeding_nodes: List["TCCFGNode"] = dataclasses.field(default_factory=list)

    def __repr__(self):
        """Called as an object in a container."""
        return _shortName(self)

    def __str__(self):
        """Called as an object."""
        return _longName(self)


@dataclasses.dataclass
class TCCFGEdge:
    """Data class for a TCCFG edge.

    Attributes:
        id (str): Edge ID.
        source_node (TCCFGNode): The source node.
        target_node (TCCFGNode): The target node.
        condition (Optional[str]): Condition on the edge. Default is None.
        assignment (Optional[str]): Assignment on the edge. Default is None.
        bound (Optional[str]): Maximum edge activation per tick. Default is None.
        highlight (bool): Highlight tag in the XML. Not used. Deflate is False.

    """

    id: str
    source_node: TCCFGNode
    target_node: TCCFGNode
    condition: str | None = None
    assignment: str | None = None
    bound: str | None = None
    highlight: bool = False

    def __repr__(self):
        """Called as an object in a container."""
        return _shortName(self)

    def __str__(self):
        """Called as an object."""
        return _longName(self)


@dataclasses.dataclass
class TCCFGThread:
    """Data class for a TCCFG thread.

    Attributes:
        id (str): Thread ID.
        nodes (List[TCCFGNode]): Nodes belonging to this thread.
        eots (List[TCCFGNode]): EOT nodes belonging to this thread.
        eot_edges (List[TCCFGEdge]): Outflow edges of the EOT nodes belonging to this
            thread.

        spawn_edge (TCCFGEdge): Outflow flow edge of the spawn node which spawns this
            thread. The outflow edge of the start node spawns the main thread.

        terminate_edge (List[TCCFGEdge]): The edges in the thread that point to a join
            or end node.

        parent_thread (TCCFGThread): The thread that spawn this thread.
        direct_child_threads (List[TCCFGThread]): Threads directly spawned by this
            thread.

        nested_child_thread(List[TCCFGThread]): Threads spawned by this thread and this
            thread's child threads.

    """

    id: str
    nodes: List[TCCFGNode] = dataclasses.field(default_factory=list)
    eots: List[TCCFGNode] = dataclasses.field(default_factory=list)
    eot_edges: List[TCCFGEdge] = dataclasses.field(default_factory=list)
    spawn_edge: TCCFGEdge = None  # type: ignore
    terminate_edges: List[TCCFGEdge] = dataclasses.field(default_factory=list)
    parent_thread: TCCFGThread = None  # type: ignore
    direct_child_threads: List[TCCFGThread] = dataclasses.field(default_factory=list)
    nested_child_threads: List[TCCFGThread] = dataclasses.field(default_factory=list)

    def __repr__(self):
        """Called as an object in a container."""
        return _shortName(self)

    def __str__(self):
        """Called as an object."""
        return _longName(self)


class TCCFGVariable(NamedTuple):
    """Named Tuple for a TCCFG variable.

    Attributes:
        name (str): Variable name.
        data_type (str): Variable data type (int, float, char ...).
        variable_type (str): Variable type (input, output or internal).
        initial_value (Optional[str]): Initial value. Default is None.
        minimum (Optional[str]): Minimum value. Default is None.
        maximum (Optional[str]): Maximum value. Default is None.
        group (Optional[str]): Group. Default is None.

    """

    name: str
    data_type: str
    variable_type: str
    initial_value: str | None
    minimum: str | None
    maximum: str | None
    group: str | None


@dataclasses.dataclass
class ForkJoinPair:
    """Data class for a fork and join pair.

    Attributes:
        fork_id (str): ID of the fork node.
        join_id (Optional[str]): ID of the fork node. None if it does not exist.
            Default is None.

    """

    fork: TCCFGNode
    join: TCCFGNode | None = None


@dataclasses.dataclass
class AbortPair:
    """Data class for an abort start and abort end pair.

    Attributes:
        start_id (str): ID of the abort start node.
        end_id (str): ID of the abort end node.

    """

    start: TCCFGNode
    end: TCCFGNode
