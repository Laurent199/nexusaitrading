# Project agent notes

## Verification

- Python tests: the globally installed `web3` pytest plugin is broken in this environment. Run tests with plugin autoload disabled, e.g.
  `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest ...`
- Async pytest suites additionally need `-p pytest_asyncio.plugin`, e.g.
  `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -p pytest_asyncio.plugin integrations/mt5/python_bridge/tests/test_close_position.py -q`
- Frontend production verification: `npm run build:web`.
- `npm run lint:web` currently has pre-existing `react-hooks/set-state-in-effect` violations in several components; do not treat those as introduced by unrelated changes without checking the diff.
