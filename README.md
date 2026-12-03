# Abducer demonstration

Abducer keeps a scientific inquiry as typed records. A **claim** carries one or
more alternative **support sets**, each bound to exact versions of the evidence it
cites. An **investigation** records unfinished work with a scope and a return
condition. A small runtime owns this bookkeeping; a language model writes the
scientific content.

This package lets you inspect the inquiries recorded for the paper and run the
runtime yourself, in a browser on your own machine:

- step through a recorded thermal, lattice or optical inquiry, checkpoint by checkpoint;
- **withdraw any observation** and watch the runtime compute which claims lost every support set;
- submit six edits to the runtime and read its verbatim response;
- **re-run a recorded evidence round** through the inquiry loop, with the recorded model
  responses or with a model of your own.

Model output on screen is recorded unless you run a round with your own model. Runtime
consequences are computed when you ask, by the functions the evaluation used. Nothing
calls a language model, needs an account or an API key, or uses the network after
installation, unless you enter a key in *Run a round*.

**Video:** a 145-second captioned walkthrough,
[abducer-demo-silent.mp4](https://github.com/jmeadows17/abducer-demo/releases/download/naacl2027-demo/abducer-demo-silent.mp4) (13 MB).

## Install and run

Python 3.11 or later. Either route takes about two minutes.

```bash
# with uv
git clone --branch naacl2027-demo https://github.com/jmeadows17/abducer-demo.git abducer-demo && cd abducer-demo
uv run abducer-demo
```

```bash
# with pip only
git clone --branch naacl2027-demo https://github.com/jmeadows17/abducer-demo.git abducer-demo && cd abducer-demo
python3 -m venv .venv && .venv/bin/pip install . && .venv/bin/abducer-demo
```

The command serves the app at <http://127.0.0.1:7860> and opens it in your browser.
Use `--port N` for another port and `--no-browser` to stop it opening a window.
The tag's source archive (zip) from the repository page works the same way without git.
On Windows, use `.venv\Scripts\pip` and `.venv\Scripts\abducer-demo`.

## A two-minute tour

0. **Start.** A three-step introduction to one problem; the steps are shown at the top right.
   *The problem*: a gas, two measurements, and two different mixtures that fit both yet predict
   different answers. Each mixture is drawn on a temperature axis: a circle per population, its
   area the share of particles, and a mark at the average temperature, which is the same for both. Press *Apply the fourth-power measurement*: one mixture no longer fits, and the
   recorded model conclusion is shown. Press *Withdraw it and inspect support*: the runtime, on your
   machine, flags the four conclusions whose every argument used that measurement, and the page
   checks the result against the recorded step. *Back* returns one step; *Skip to the support map*
   goes straight to the last. The switch at the top left changes to the chain of springs, where a
   repeated measurement is withdrawn and nothing is flagged. Titles are our plain summaries; click a
   grey code (such as `c07`) for the model's exact words.
1. **Inquiry.** The thermal walkthrough of the paper's Section 4. The track under the tabs shows the
   three rounds, the evidence event that opens each, and the steps inside each (runtime steps in blue).
   Press *Next* to follow it: the first assessment's claims, the added Measurement 3 (`m03`),
   investigation `i01` opening with its return condition, the derivation bound to it,
   and its resolution. Switch from *Map* to *Timeline* to see every conclusion's status at every step.
2. **Withdraw evidence.** Press *Gas · withdraw Measurement 3*. The runtime flags `c07`, `c10`,
   `c11` and `c12`, and the result is compared, field by field, with the checkpoint the
   evaluation recorded. Below it is what the model did next.
   Then press *Springs · withdraw Measurement 4*: nothing is flagged, because each conclusion has a second argument
   (support set) that does not use measurement 4. Tick *Measurement 3* as well and both are flagged.
   Any other combination works too; those were never recorded, so only the runtime's part is shown.
3. **Run a round.** Press *Run the round*. The inquiry loop the evaluation used runs on your machine
   with the recorded model responses, and the page checks that every checkpoint and every request
   equals the evaluation's. To use a live model, choose *Your own model* and give an
   OpenAI-compatible endpoint, a model name and a key (3 to 6 calls, 76,000 to 141,000 tokens per
   round in the evaluation). The key is sent only to that endpoint and is not stored.
4. **Runtime rules.** Six edits, one accepted and five rejected, each with the runtime's own message.
5. **Retained and reset.** The lattice answers of three methods after `m04` is withdrawn.

## What is recorded and what is live

| On screen | Source |
|---|---|
| Questions and evidence ledgers | Recorded task input |
| Claims, support arguments, investigations, activities, answers | Recorded model output |
| Statuses after a recorded evidence step | Recorded runtime output |
| Withdraw evidence tab | Computed now by `seed_work` |
| Runtime rules tab | Computed now by `materialize_assessment` |
| Run a round tab | `run_ordinary_inquiry`, run now; model text recorded, or from your model |
| Retained and reset tab | Recorded answers and checks; exact substitution precomputed |

Every panel carries one of these labels.

## Limits

- The runtime flags claims that lost every support set and rejects assessments that break
  its rules. It does not judge whether a claim is true, and nothing here is certified correct.
- The lattice comparison is two repetitions with one model. Direct answering was also correct
  there, and retained state regressed on the optical problem. It is not evidence that typed
  records caused the difference.
- Alternative support sets appear only in the lattice runs; investigations only in the thermal
  walkthrough and one GPT-5.6 optical run.
- *Run a round* re-runs recorded rounds only, with their recorded charter. New questions need
  the full research runtime, which is not included. With your own model the result can differ
  from the record, and the endpoint path was tested against a local stand-in server, not
  against every provider.

## Contents

```
agentic/discovery/   the six runtime modules the app calls (inquiry.py holds the rules)
app/demo/            the Gradio app: records.py, runtime.py, live.py, views.py, app.py
app/data/            14 recorded runs, copied from the evaluation archive
app/export_records.py  how app/data was built (needs the full archive)
app/tests/           checks that the runtime reproduces every recorded evidence update, and that
                     the inquiry loop reproduces two recorded rounds, checkpoint by checkpoint
```

Run the checks with `uv run pytest`, or `.venv/bin/pip install pytest && .venv/bin/pytest`.

`app/data/` holds 3 rounds for each run: the round's task (`request.json`), every
checkpoint (`artifacts/inquiry/`), the work states and final result (`artifacts/ordinary/`)
and the record's own result with digests (`result.json`). Checkpoints are byte-identical
to the evaluation's; the tests verify their digests. Model invocation archives and the
rest of the evaluation archive are not included.

## Licence

First-party code and records are MIT licensed, © 2026 Idiap Research Institute
(`LICENSES/MIT.txt`). Third-party packages keep their own licences. The interface was
developed with AI coding assistants.
