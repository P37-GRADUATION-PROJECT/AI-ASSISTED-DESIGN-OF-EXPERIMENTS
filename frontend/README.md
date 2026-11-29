# frontend

The user interface is server-rendered from the FastAPI app: one Jinja template
(`app/templates/workbench.html`), one stylesheet (`app/static/app.css`) and a
small script for tabs (`app/static/bench.js`). No JavaScript framework, no
build step, no external downloads, so it runs offline on a lab laptop
(decision D-008).

Run it with `make run` and open http://127.0.0.1:8000.

## Layout

A fixed four-pane workbench, in the spirit of RStudio: the page does not
scroll, each pane does, and any pane can be maximized.

| Pane | Tabs | What it holds |
| --- | --- | --- |
| Runs (top left) | one per round | the run table; download the sheet, upload results, save or discard an upload |
| Campaign (top right) | Factors, Responses, Settings | the experiment as the campaign copied it |
| Log (bottom left) | Log | what happened, newest first: plans, uploads, checks, refusals |
| Output (bottom right) | Plate, Progress | runs as wells on a plate; the result per run with the best so far |

Rules the interface keeps:

- Model predictions are never shown; they stay in each round's `plan.json`.
- An uploaded sheet is shown in the run table (hatched) until it is saved or
  discarded; checks from reading it go to the Log.
- A refused action (wrong sheet, value far outside a range, a round planned
  too early) is written to the Log instead of an error page.

On the plate, a measured well goes from the brown of unbound assay dye (lowest
result so far) to the blue of bound dye (highest).

## Languages

English (default) and Turkish, switched with EN / TR at the right of the
toolbar; the choice is kept in a cookie. Labels live in `app/i18n.py` (`TR`,
keyed by the English text); log lines and refusals are stored in English and
translated when shown (`MESSAGES`). `tests/test_i18n.py` fails if a template
label has no Turkish text. Names from the experiment file (factor labels,
response names, units) and the Excel run sheet are not translated.
