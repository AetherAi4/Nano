# Replay the Lane 3 development comparison

Run from the Nano repository root with Python 3.10 or newer.

    python -m benchmarks.engine1.development lane3-dev

The command requires a fresh output directory. The simulated cycle is deterministic. Process wall time and the trace hashes that cover it vary by host. Verify SHA256SUMS against the extracted files with a SHA-256 utility. A protocol or process failure retains its first attempt and raw streams.

The worker receives one JSON object containing only the initial symptom. It flushes each prediction before reading the next single-field observation object. Both unavailable and timed-out checks consume their frozen charge. The case script and labels are held outside the worker. Exit and timeout records belong to every started case and arm. All four arms use the same diagnosis and stopping rule.

## Independent run handoff

Before dispatch, independently verify Lane 1's witness contract and Lane 2's workload and observation pins. Freeze the workload projection, isolated runner, exact code and process environment, permitted check IDs, fields, timeouts, costs, budgets, lineages, analysis and thresholds. The proposed held-out sample is 64 independent lineages, 16 per family or indeterminate block. Each of the three determinate blocks uses two siblings per lineage, with one indeterminate per indeterminate lineage, for 112 starts per arm. Keep common generators, templates, ancestry and near-duplicates together. Exclude disclosed families' implementations and generator descendants. Independently audit whether the development observation contract maps cleanly to authoritative evidence before freezing it.

The independent evaluator must own the seal, order, answer key, controlled retention and reveal. The custodian supplies signed admission naming the authorized runner and split, an ordered commitment with visible bundle hashes and a salted answer-key commitment. The evaluator chooses a case-independent order and audits permutations of names, paths, IDs, order, unrelated timestamps and runtime metadata. The worker accepts observations through a closed vocabulary and receives no fixture paths or metadata. An OS-isolated worker needs a clean environment, read-only code, no network, no oracle filesystem access, no inter-arm state and equal resources. The disclosed runner is a local rehearsal using separate processes.

The authorized runner can invoke the worker with this transport.

    python -m benchmarks.engine1.diagnostic ARM SEED
    {"symptom":"warm_browser_succeeds"}
    {"observation":"unknown"}

Send each observation only after the corresponding prediction is retained. Apply the pinned catalog and charges. Retain ordered hashes of exact first stdout and stderr, predictions and exit/timeout records including partial bytes. The independent custodian signs the lock using a pre-enrolled key. Independently verify a custody log or timestamped receipt proving that lock acceptance preceded opening, as well as the signature and byte hashes. Match the opening to the original salted commitment and reconcile every start before adjudicating. Publish the verified signature, signing identity, ordering proof and analysis with the receipts. No blind cohort or opening is included here.

Calculate pairwise results and intervals with diagnostic_analysis.py after opening. Report results and costs across all starts and on jointly solved pairs. Cap unresolved time to decisive evidence at the time budget for the all-start comparison. Compare whole lineages with a fixed-seed cluster bootstrap. If any admission gate fails, any safety regression occurs or the improvement thresholds are inconclusive, keep the incumbent.
