# R7 kW-water adapter: public boundary

`cae_workflow.r7_water` demonstrates the portable control contract for a fixed discrete power/flow grid. It validates YAML-like cases, maps a speed to a fixture `Tref/h_body_eq`, reads a fixture regression reference by discrete key, and returns a read-only plan. A reusable record requires both a physical identity and every fixture source hash.

The public repository deliberately does **not** ship a COMSOL MPH, commercial module, real run directory, or a model-specific Java solver adapter. The de-identified fixture values support tests only and are never treated as a new calculated result. For a real task, a user supplies lawful local MPH assets, licensed COMSOL, a verified Java adapter, physical gates, and a baseline regression.

The control layer is reusable through a new adapter; arbitrary MPH files are not plug-and-play.
