"""Methods for applying binary logic in a ILP model. Based on Pulp"""
from collections.abc import Iterable
from collections.abc import Collection
import logging

import pulp

from wcrt_wcec_analyser.meta import dclass

logger: logging.Logger = logging.getLogger(__name__)


def constr_logic_AND(
    ilp_model: pulp.LpProblem, expressions: Collection[dclass.LpTerm], var_name: str
) -> pulp.LpVariable:
    """Combine affine expressions using the AND logic in ILP.

    Apply AND logic to the input expressions, and store the result in a new ILP
    variable. All input expressions must be binary in value. The result is binary. For
    n input expressions, n+1 constraints will be added to the ILP model.

    Args:
        ilp_model (LpProblem): The ILP model.
        expressions (Iterable[LpTerm]): An Iterable of input expressions. The element
            can be either `LpAffineExpression` or `LpVariable`.

        var_name (str): Specify the name for the new variable that holds the result.

    Returns:
        LpVariable: The ILP variable that holds the result.

    """
    result = pulp.LpVariable(name=var_name, cat=pulp.LpBinary)
    if not expressions:
        logger.warning("AND logic with empty expressions")
        return result

    # Used for creating unique constraint names
    constr_counter = 1

    # Upper bound of `result` = min(expressions)
    for exp in expressions:
        ilp_model.addConstraint(result <= exp, f"{var_name}_AND{constr_counter}")
        constr_counter += 1

    # Lower bound of `result` = max(0, sum_of_input_expressions - (num_of_inputs -1))
    num_of_inputs = len(expressions)
    sum_of_inputs = pulp.lpSum(expressions)

    ilp_model.addConstraint(
        sum_of_inputs - (num_of_inputs - 1) <= result, f"{var_name}_AND{constr_counter}"
    )

    return result


def constr_logic_OR(
    ilp_model: pulp.LpProblem, expressions: Iterable[dclass.LpTerm], var_name: str
) -> pulp.LpVariable:
    """Combine affine expressions using the OR logic in ILP.

    Apply AND logic to the input expressions, and store the result in a new ILP
    variable. All input expressions must be binary in value. The result is binary. For
    n input expressions, n+1 constraints will be added to the ILP model.

    Args:
        ilp_model (LpProblem): The ILP model.
        expressions (Iterable[LpTerm]): An iterable of input expressions. The element
            can be either `LpAffineExpression` or `LpVariable`.

        var_name (str): Specify the name for the new variable that holds the result.

    Returns:
        LpVariable: The ILP variable that holds the result.

    """
    result = pulp.LpVariable(name=var_name, cat=pulp.LpBinary)
    if not expressions:
        logger.warning("OR logic with empty expressions")
        return result

    # Used for creating unique constraint names
    constr_counter = 1

    # Upper bound of `result` = sum_of_input_expressions
    sum_of_inputs = pulp.lpSum(expressions)
    ilp_model.addConstraint(result <= sum_of_inputs, f"{var_name}_OR{constr_counter}")
    constr_counter += 1

    # Lower bound of `result` = max(expressions)
    for exp in expressions:
        ilp_model.addConstraint(exp <= result, f"{var_name}_OR{constr_counter}")
        constr_counter += 1

    return result


def constr_sum_to_binary(
    ilp_model: pulp.LpProblem,
    integer: dclass.LpTerm,
    upper_bound_of_int: int,
    var_name: str,
) -> pulp.LpVariable:
    """Convert an positive integer into binary in ILP.

    Convert the integer into binary and store the result in a new ILP variable. The
    input integer must be in the range `0 <= integer <= upper_bound_of_int`. The result
    is `1` if `integer > 0`, and it is `0` if `integer = 0`.

    Args:
        ilp_model (LpProblem): The ILP model.
        integer (LpTerm): Can either be a `LpAffineExpressions` or `LpVariable`
        upper_bound_of_int (int): The upper bound of the integer.
        var_name (str): Specify the name for the new variable that holds the result.

    Returns:
        LpVariable: The ILP variable that holds the result.

    """
    result = pulp.LpVariable(name=var_name, cat=pulp.LpBinary)
    if not integer or not upper_bound_of_int:
        logger.warning("Sum to Binary logic with empty input.")
        return result

    # Upper bound of `result` = integer
    ilp_model.addConstraint(result <= integer, f"{var_name}_bSum1")

    # Lower bound of `result` = integer / upper_bound_of_int
    ilp_model.addConstraint(
        integer * (1 / upper_bound_of_int) <= result, f"{var_name}_bSum2"
    )

    return result
