# Sample files for the data contract

Two files that break the `machine_hours` contract in different ways. Both hold one production day of synthetic data.

- `machine_hours_after_upgrade.csv`: the source system was upgraded and three columns were renamed. The values are fine. A rename can be proposed, and a person approves it.
- `machine_hours_unit_change.csv`: moisture now arrives as a fraction (0.47) where the contract says percent (47). The column names are right and the values are wrong. No rename fixes that, so the file waits for a person.

Try them with `python scripts/load_source.py machine_hours data/samples/<file>`.
