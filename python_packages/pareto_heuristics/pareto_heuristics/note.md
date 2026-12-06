B1
if B2:
    B3
else:
    B4
    B5
B6
B7

Two paths:
P1: B1 → B2 → B3 → B6 → B7 (p_crit)
P2: B1 → B2 → B4 → B5 → B6 → B7

A scheme S:
B1@f_high → B2@f_high → B3@f_high → B6@f_high → B7@f_low (one switch)
B1@f_high → B2@f_high → B4@f_low → B5@f_low → B6@f_high → B7@f_low (three switches)

Assuming P1 and P2 are close in clock cycles, but ncc(B3) > ncc(B4) + ncc(B5).
The two extra switches in the P2 makes it dominated by P1 under scheme S.
However, if both B4 and B5 are set to f_high, the number of switches in P2 will
become one, and it will dominate P1.

Our algorithm does this in two steps, changing the frequency of B4, then B5.
When our algorithm change B4 to f_high, the WCEC analysis will still return P2
as the longest path for WCEC, since there are still two switches in P2, and we
take this as an 'invalid' move, and revert the change. Then, continue to B5. Our
algorithm will not able to set both B4 and B5 to f_high, regardless of the
sorting algorithm.

Need to check whether the move of B4 actually cause P3 to overshot after the WCEC analysis.
