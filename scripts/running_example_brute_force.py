# Node costs
B3_cycles = 90
B4_cycles = 30
B5_cycles = 100

# DVFS settings
operating_points = [
    # Frequency (MHz), Microjoule per cycle
    (1400, 0.485),
    (1050, 0.359),
    (700, 0.253),
    (350, 0.170),
]


def calculate_wcrt_wcec(dvfs_scheme: tuple[int, int, int]) -> tuple[float, float]:
    """
    Compute the WCRT and WCEC of the running example of a given scheme.

    Args:
        dvfs_scheme (tuple[int, int, int]): Operating point indexes, for B3, B4 and B5.

        Returns:
        tuple[float, float]: WCRT (µs) and WCEC (µJ)
    """
    B3_time = B3_cycles / operating_points[dvfs_scheme[0]][0]
    B4_time = B4_cycles / operating_points[dvfs_scheme[1]][0]
    B5_time = B5_cycles / operating_points[dvfs_scheme[2]][0]

    B3_energy = B3_cycles * operating_points[dvfs_scheme[0]][1]
    B4_energy = B4_cycles * operating_points[dvfs_scheme[1]][1]
    B5_energy = B5_cycles * operating_points[dvfs_scheme[2]][1]

    wcrt = max(B3_time + B4_time, B5_time)
    wcec = max(B3_energy + B4_energy, B5_energy)

    return wcrt, wcec


def scheme_generator():
    scheme = [0, 0, 0]
    final_scheme = [3, 3, 3]
    while scheme != final_scheme:
        yield scheme
        # Increment the count
        for i in range(3):
            scheme[i] += 1
            if scheme[i] > 3:
                scheme[i] = 0
            else:
                break
    yield final_scheme


if __name__ == "__main__":
    all_schemes: list[tuple[float, float]] = []
    single_freq_schemes: list[tuple[float, float]] = []
    multi_freq_schemes: list[tuple[float, float]] = []

    for s in scheme_generator():
        wcrt_wcec = calculate_wcrt_wcec(s)
        if wcrt_wcec in all_schemes:
            continue

        all_schemes.append(wcrt_wcec)
        if s[0] == s[1] == s[2]:
            single_freq_schemes.append(wcrt_wcec)
        else:
            multi_freq_schemes.append(wcrt_wcec)

    non_dominated_schemes: list[tuple[float, float]] = []
    dominated_schemes: list[tuple[float, float]] = []
    for s1 in multi_freq_schemes:
        for s2 in all_schemes:
            # Exist a scheme dominates s1
            if s2[0] < s1[0] and s2[1] < s1[1]:
                dominated_schemes.append(s1)
                break
        else:
            non_dominated_schemes.append(s1)

    single_freq_schemes.sort(key=lambda x: (x[0], -x[1]))
    non_dominated_schemes.sort(key=lambda x: (x[0], -x[1]))
    dominated_schemes.sort(key=lambda x: (x[0], -x[1]))
    print("------Single frequency------")
    for s in single_freq_schemes:
        print(s)

    print("------Non Dominated------")
    for s in non_dominated_schemes:
        print(s)

    print("------Dominated------")
    for s in dominated_schemes:
        print(s)

    all_optima = single_freq_schemes + non_dominated_schemes
    all_optima.sort(key=lambda x: (x[0], -x[1]))
    print("------All optima------")
    for s in all_optima:
        print(s)

    print("------Mid points between optima for creating staircase Pareto front------")
    for i, s in enumerate(all_optima):
        print(s)
        if i != len(all_optima) - 1:
            print(
                f"({all_optima[i+1][0]}, {s[1]})",
            )
