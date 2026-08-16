# Adding a workflow

Reuse YAML validation, path/hash identity, isolated state/log/report directories, queries and tests. Replace the model-specific MPH assets, Java API operations, parameter contract, result schema, acceptance gates and verified reference case.

The safe sequence is: manually verify a baseline → define inputs/outputs → implement Java operations → register Python adapter → test a fixture → run one real regression → add only bounded/discrete campaign cases. An electric-motor thermal model, for example, would use its own loss and cooling inputs and thermal gates; it must not inherit RF modal checks.

Public code uses relative fixtures, explicit CLI options or environment discovery. Do not commit local absolute paths, model files, COMSOL preferences, credentials, or generated evidence.
