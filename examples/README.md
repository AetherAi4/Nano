# examples/

Runnable, host-integration Python scripts — distinct from
[`nano/examples/`](../nano/examples/), which is the `.nano`/IR conformance
corpus (the language test suite). Nothing here is part of the language
contract; these are demonstrations of how a host application wires Nano's
pieces together.

## provenance_signing_demo.py

Wraps a toy risk engine with [`ProvenanceGate`](../nano/bridge/provenance.py)
so every decision-gate decision — approved or rejected — is signed via
[Protocol-C](https://github.com/AetherAI3/PROTOCOL-C) into an append-only,
independently verifiable audit log, with zero changes to the strategy or the
decision itself.

Requires the optional dependency:

```bash
pip install git+https://github.com/AetherAI3/PROTOCOL-C.git   # not yet on PyPI
```

Run from the repo root (`pip install -e .` first, or `PYTHONPATH=.`):

```bash
python examples/provenance_signing_demo.py
```

See [`nano/bridge/provenance.py`](../nano/bridge/provenance.py) and the
[Provenance paper](../docs/papers/04-provenance.md) for how a production deployment wires this in.

## assetfeed_mention_spike.py

Host side of the
[`volume/mention_spike_halt`](../nano/library/volume/mention_spike_halt.nano)
rule. It reads daily mention counts for one coin or stock from the
[AssetFeed API](https://assetfeed.com/market-data/api?utm_source=github&utm_medium=pr&utm_campaign=integrations&utm_content=Nano), computes `MENTION_RATIO`
and evaluates the rule. It asks for 7 days. Counts can arrive late, so it takes
the latest day it receives (UTC), which may be older than yesterday, and compares
it with the mean of the 5 days before. The output names the day it judged.
It places no order and notifies nobody; calling a person is up to your
application.

It needs an API key in `ASSETFEED_API_KEY` and nothing beyond the standard
library. Run from the repo root (`pip install -e .` first, or `PYTHONPATH=.`):

```bash
python examples/assetfeed_mention_spike.py bitcoin
python examples/assetfeed_mention_spike.py AAPL --class stock
```

Exit code 0 means the rule stayed silent, 3 means it proposed `PAUSE`, and 2
means the check could not be done (no key, a failed request, a missing day, or nothing
newer than a week). Do
not read 2 as a quiet day.
