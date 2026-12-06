Problem with attaching delay to nodes:

Consider the critical path B1 -> B2 -> B3
if B1:
    B2
B3

B3 and B2 at f2, B1 at f1

Both B2 and B3 has delay since they have different frequency with their preceding node. Thus, two delays in B1 -> B2 -> B3.


Currently, delays are attached to edges. An edge has delay if its target and source node have different frequencies, with the following exception:
    1. Outflow edges of EOT, fork, END and kill has no delay.
    2. Inflow edges of join has no delay.
