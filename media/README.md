# Video and screenshots

- [feature-demo.mp4](feature-demo.mp4) (3:58, captions, no sound): thirteen features working in the real app, including the failure case: the service is killed twice while ten refunds are being paid. `refund.gif` is a shortened piece of it.
- `product-overview.mp4` (4:40, **not exported yet**, with `product-overview.srt`): the problem, the design, the running product, one failure (the service killed twice while ten refunds are being paid), the technology choices, and how it runs on one laptop and at a million messages a day.
- [screenshots](screenshots): the staff pages on a computer, and on a phone in dark mode (`m-*.png`).
- [fixtures](fixtures): the damage photos and Bangla voice notes used in the video and in `python -m evals.media`.

**What is real and what is not**
- Every screen recording is the running product answering live. The narrated film shortens the waiting time; the feature demo runs at normal speed, except the policy part (up to 1.3 times). The dark panels print what the recording script really sent and received. The names of the model and of the wallet provider are replaced on screen, and the shops have neutral names.
- The customers, orders, photos and voice notes are invented. The photos and voice notes were made with AI.
- The narration is an AI version of the author's voice.

**Make it again:** start the demo stack (`docker compose -p demo -f docker-compose.yml -f docker-compose.demo.yml up --build --wait`), record with `scripts/record.py` and `scripts/record_features.py`, and join the feature demo with `scripts/feature_demo.py`. For the narrated film, use the scripts in [video](../video): `compose.py`, `build.py` (needs DreamStudio) and `finish.py`.

**Music** (CC BY): "Undertow", "Intervention" and "Horizons" by Scott Buckley; "Crypto" by Kevin MacLeod.
