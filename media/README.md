# Video and screenshots

- [product-overview.mp4](product-overview.mp4) (4:53, voice and music, subtitles in [product-overview.srt](product-overview.srt)): the problem, the design, the product used live, one failure (the service killed twice while it pays ten refunds), the technology choices, and how it runs on one laptop and at a million messages a day.
- [feature-demo.mp4](feature-demo.mp4) (1:09, captions, light music): two approvers at once, messages out of order, a policy change, off switches, and all models down.
- [refund.gif](refund.gif): the refund scene from the film, 1.5 times faster.
- [screenshots](screenshots): the staff pages on a computer, and on a phone in dark mode (`m-*.png`).
- [fixtures](fixtures): the damage photos and Bangla voice notes used in the videos and in `python -m evals.media`.

**What is real and what is not**
- Every recording is the running product answering live. In the film each live scene is one uncut session, with the phone and the staff screen recorded together; one wait in the crash scene is shown at 3 times speed and says so. The feature demo leaves out some waiting and runs parts up to 1.25 times faster. The slow camera movement was added afterwards.
- Scripts do the typing and clicking, on real pages. The terminal in the crash scene prints what the crash drill prints, when it prints it. Key, tap and message sounds were added at the recorded moments.
- The names of the model and of the wallet provider are replaced on screen, and the shops have neutral names. The customers, orders, photos and voice notes are invented. The photos and voice notes were made with AI.
- The narration is an AI version of the author's voice.

**Make them again:** start the demo stack (`docker compose -p demo -f docker-compose.yml -f docker-compose.demo.yml up --build --wait`).
- Film: `scripts/record_live.py`, then `video/film.py`. The voice, sounds and music come from a DreamStudio project (`video/build.py`), so this part needs that app.
- Feature demo: `scripts/record_features.py`, then `video/more.py`.

**Music** (CC BY): "Undertow", "Intervention" and "Horizons" by Scott Buckley; "Crypto" by Kevin MacLeod.
