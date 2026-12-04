"""Run both real-response demos in sequence, propagating failure.

The workday demo drives the original intake/edit/review/sign flow; the paper
sample demo starts both print stations on demand and drives assembly, merge
and hand-over over real HTTP.
"""
import unittest

from tests import demo_paper_samples, test_workday


def main():
    workday = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(test_workday.WorkdayTests)
    )
    if not workday.wasSuccessful():
        return 1
    demo_paper_samples.main()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
