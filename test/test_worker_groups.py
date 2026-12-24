"""In the complete suite a module's tests share one xdist worker (`--dist loadgroup`), so its module
and run-wide fixtures are built, or waited for, once per run rather than once per worker.

Reader: whoever changes how this adapter's tests are spread over the suite's workers.
"""


def test_this_module_runs_in_its_own_modules_group(request) -> None:
    """test/conftest.py marks each test with its group as it collects, which xdist then deals by."""
    assert request.node.get_closest_marker("xdist_group").args == (request.node.nodeid.split("::")[0],)
