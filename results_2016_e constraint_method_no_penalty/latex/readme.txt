Processor:
A, Activity factor (1 / toggles per clock): 0.5
C, Switching capacitance (pF): 0.081616
E, Internal power consumption per toggle (μW/MHz): 0
I_leak, Leakage current (μA): 1.0
dvfs_time_penalty, Frequency switching time (μs): 0

pwr_dyn = (A * C * V * V + E)
pwr_static = V * I_leak

4 operating points:
350Mhz, 0.8v
700Mhz, 1.0v
1050Mhz, 1.2v
1400Mhz, 1.4v
