"""Test utilities module"""
import unittest

import wcrt_wcec_analyser
from pareto_heuristics import utilities


class TestFreqDivider(unittest.TestCase):
    """Test frequency dividers in `pareto_heuristics.utilities`."""

    def setUp(self):
        self.processor_param = wcrt_wcec_analyser.ProcessorParameters(
            (
                wcrt_wcec_analyser.OperationPoint(350, 0.8),
                wcrt_wcec_analyser.OperationPoint(700, 1.0),
                wcrt_wcec_analyser.OperationPoint(1050, 1.2),
                wcrt_wcec_analyser.OperationPoint(1400, 1.4),
            ),
            E=0,
            dvfs_time_penalty=0,
        )

    def test_adjacent_freq_pair(self):
        """Test generated pair of adjacent frequencies."""
        pair: wcrt_wcec_analyser.ProcessorParameters
        for index, pair in enumerate(
            utilities.divide_into_adjacent_freq_pair(self.processor_param)
        ):
            self.assertEqual(pair.A, self.processor_param.A)
            self.assertEqual(pair.C, self.processor_param.C)
            self.assertEqual(pair.E, self.processor_param.E)
            self.assertEqual(pair.I_leak, self.processor_param.I_leak)
            self.assertEqual(
                pair.dvfs_time_penalty, self.processor_param.dvfs_time_penalty
            )
            self.assertEqual(pair.cell_count, self.processor_param.cell_count)
            self.assertEqual(pair.opt_pts[0], self.processor_param.opt_pts[index])
            self.assertEqual(pair.opt_pts[1], self.processor_param.opt_pts[index + 1])

    def test_non_adjacent_freq_pair(self):
        for pair in utilities.divide_into_non_adjacent_freq_pair(self.processor_param):
            self.assertEqual(pair.A, self.processor_param.A)
            self.assertEqual(pair.C, self.processor_param.C)
            self.assertEqual(pair.E, self.processor_param.E)
            self.assertEqual(pair.I_leak, self.processor_param.I_leak)
            self.assertEqual(
                pair.dvfs_time_penalty, self.processor_param.dvfs_time_penalty
            )
            self.assertEqual(pair.cell_count, self.processor_param.cell_count)

            index_1 = self.processor_param.opt_pts.index(pair.opt_pts[0])
            index_2 = self.processor_param.opt_pts.index(pair.opt_pts[1])

            self.assertNotEqual(index_1, index_2 + 1)
            self.assertNotEqual(index_1, index_2 - 1)
            self.assertNotEqual(index_1, index_2)


if __name__ == "__main__":
    unittest.main()
