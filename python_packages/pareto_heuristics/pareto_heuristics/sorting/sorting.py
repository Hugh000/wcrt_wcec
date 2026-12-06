"""Functions for sorting a list of TCCFG nodes."""
import random

import tccfgtool


def execution_order(
    list_of_nodes: list[tccfgtool.TCCFGNode],
) -> list[tccfgtool.TCCFGNode]:
    """Sort nodes based on execution order.

    Assuming input nodes are in execution order.

    Args:
        list_of_nodes (List[tccfgtool.TCCFGNode]): Input nodes.

    Returns:
        List[tccfgtool.TCCFGNode]: Sorted nodes.

    """
    return list_of_nodes


def execution_order_reversed(
    list_of_nodes: list[tccfgtool.TCCFGNode],
) -> list[tccfgtool.TCCFGNode]:
    """Sort nodes based on reversed execution order.

    Assuming input nodes are in execution order.

    Args:
        list_of_nodes (List[tccfgtool.TCCFGNode]): Input nodes.

    Returns:
        List[tccfgtool.TCCFGNode]: Sorted nodes.

    """
    list_of_nodes.reverse()
    return list_of_nodes


def node_size_small_to_large(
    list_of_nodes: list[tccfgtool.TCCFGNode],
) -> list[tccfgtool.TCCFGNode]:
    """Sort nodes by node cost, from small to large.

    Args:
        list_of_nodes (List[tccfgtool.TCCFGNode]): Input nodes.

    Returns:
        List[tccfgtool.TCCFGNode]: Sorted nodes.

    """
    list_of_nodes.sort(key=lambda x: x.cost)
    return list_of_nodes


def node_size_large_to_small(
    list_of_nodes: list[tccfgtool.TCCFGNode],
) -> list[tccfgtool.TCCFGNode]:
    """Sort nodes by node cost, from large to small.

    Assuming input nodes are in execution order.

    Args:
        list_of_nodes (List[tccfgtool.TCCFGNode]): Input nodes.

    Returns:
        List[tccfgtool.TCCFGNode]: Sorted nodes.

    """
    list_of_nodes.sort(key=lambda x: x.cost, reverse=True)
    return list_of_nodes


def random_order(
    list_of_nodes: list[tccfgtool.TCCFGNode],
) -> list[tccfgtool.TCCFGNode]:
    """Sort nodes randomly.

    Args:
        list_of_nodes (List[tccfgtool.TCCFGNode]): Input nodes.

    Returns:
        List[tccfgtool.TCCFGNode]: Sorted nodes.

    """
    random.shuffle(list_of_nodes)
    return list_of_nodes
