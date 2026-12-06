"""
All possible values of the `NODE_TYPE_TAG` tag in a TCCFG XML. Also includes other
useful categories.
"""
EOT = "EOT"
COMPUTATION = "computation"
CONDITION = "condition"
FORK = "fork"
START = "start"
JOIN = "join"
STRONG_ABORT_START = "Strong_Abort_Start"
STRONG_ABORT_END = "Strong_Abort_End"
WEAK_ABORT_START = "Weak_Abort_Start"
WEAK_ABORT_END = "Weak_Abort_End"
END = "end"
KILL = "kill"

ALL_NODE_TYPE = (
    EOT,
    COMPUTATION,
    CONDITION,
    FORK,
    START,
    JOIN,
    STRONG_ABORT_START,
    STRONG_ABORT_END,
    WEAK_ABORT_START,
    WEAK_ABORT_END,
    END,
    KILL,
    "jump",
    "fooJump",
)

CONVENTIONAL_NODE = (COMPUTATION, CONDITION, "jump", "fooJump")
SPAWN_TYPES = (FORK, STRONG_ABORT_START, WEAK_ABORT_START)
TERMINATE_TYPES = (JOIN, STRONG_ABORT_END, WEAK_ABORT_END)

# Preserving theses nodes when building an EOT tree
EOT_TREE_KEY_NODES = [FORK, JOIN, EOT, END]

# Name of the global tick thread (A thread detached from the main TCCFG).
GLOBAL_TICK_THREAD_NAME = "GlobalTick_function"

# Ignore the nodes from these threads
SKIP_NODE_TYPE = (GLOBAL_TICK_THREAD_NAME, "DONTKNOW")
