"""Web tool: one workbench page per campaign, laid out in four panes.

    Runs (top left)       the run table of each round, one tab per round
    Campaign (top right)  factors, responses, settings
    Log (bottom left)     what happened, newest first: plans, uploads, checks, refusals
    Output (bottom right) the plate and the progress chart

Every action is a plain form post that redirects back to the workbench, so the
tool works without JavaScript; the small script in the page only switches tabs.
"""

from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.campaigns import KINDS, CampaignError, Store
from app.config import REPO_ROOT, get_settings
from app.i18n import LANGS, message, pick, translator
from app.views import best, plate, progress, run_table

HERE = Path(__file__).resolve().parent

app = FastAPI(title="P37 DoE Assistant", version="0.1.0")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals["zip"] = zip
# Changes whenever a static file changes, so browsers never keep an old stylesheet or script.
templates.env.globals["asset_v"] = str(
    int(max(p.stat().st_mtime for p in (HERE / "static").iterdir()))
)


def store() -> Store:
    return Store(get_settings().data_dir)


def experiment_files() -> list[str]:
    """Experiment configs a campaign can start from (repo-relative)."""
    return sorted(
        str(p.relative_to(REPO_ROOT)) for p in (REPO_ROOT / "experiments").rglob("*.toml")
    )


def _back(campaign_id: str) -> RedirectResponse:
    return RedirectResponse(f"/c/{campaign_id}", status_code=303)


def _workbench(
    request: Request,
    campaign_id: str | None,
    dialog: str | None = None,
    error: str | None = None,
):
    """The workbench page; `dialog` opens one of its dialogs, showing `error` in it."""
    s = store()
    campaigns = s.list()
    c = s.get(campaign_id) if campaign_id else None
    lang = pick(request.cookies.get(LANG_COOKIE))
    ctx = {
        "lang": lang,
        "langs": LANGS,
        "_": translator(lang),
        "msg": lambda text: message(text, lang),
        "campaigns": campaigns,
        "c": c,
        "kinds": KINDS,
        "experiments": experiment_files(),
        "deleted": s.deleted(),
        "dialog": dialog or ("new-campaign" if not campaigns else None),
        "dialog_error": error,
    }
    if c:
        ctx |= {
            "plate": plate(c),
            "best": best(c),
            "tables": [run_table(c, r) for r in c.rounds],
            "progress": progress(c),
            "events": c.events(),
        }
    return templates.TemplateResponse(
        request, "workbench.html", ctx, status_code=400 if error else 200
    )


LANG_COOKIE = "p37_lang"


@app.get("/lang/{code}")
def set_language(request: Request, code: str):
    """Switch the interface language and go back to the page it was switched on."""
    back = request.query_params.get("next", "/")
    if not back.startswith("/") or back.startswith("//"):
        back = "/"
    resp = RedirectResponse(back, status_code=303)
    resp.set_cookie(LANG_COOKIE, pick(code), max_age=365 * 24 * 3600, samesite="lax")
    return resp


@app.exception_handler(CampaignError)
def campaign_error(request: Request, exc: CampaignError):
    """A link to a campaign or round that does not exist: back to the start."""
    return RedirectResponse("/", status_code=303)


@app.get("/health")
def health() -> dict[str, object]:
    settings = get_settings()
    return {"status": "ok", "llm_enabled": settings.llm_enabled}


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    campaigns = store().list()
    if campaigns:
        return _back(campaigns[-1].id)
    return _workbench(request, None)


@app.get("/c/{campaign_id}", response_class=HTMLResponse)
def workbench(request: Request, campaign_id: str):
    return _workbench(request, campaign_id)


@app.post("/campaigns")
def create_campaign(
    request: Request,
    name: Annotated[str, Form()] = "",
    kind: Annotated[str, Form()] = "bo",
    experiment: Annotated[str, Form()] = "",
    current: Annotated[str, Form()] = "",
):
    current_id = current or None
    if experiment not in experiment_files():
        return _workbench(
            request, current_id, "new-campaign", "Choose one of the listed experiment files."
        )
    try:
        c = store().create(name, kind, REPO_ROOT / experiment)
    except CampaignError as e:
        return _workbench(request, current_id, "new-campaign", str(e))
    return _back(c.id)


def _act(campaign_id: str, action) -> RedirectResponse:
    """Run an action; a refusal goes to the campaign's log instead of an error page."""
    s = store()
    s.get(campaign_id)  # unknown campaign -> handler above
    try:
        action(s)
    except (CampaignError, ValueError) as e:
        s.log(campaign_id, f"refused: {e}", "error")
    return _back(campaign_id)


@app.post("/c/{campaign_id}/rounds")
def issue_round(campaign_id: str):
    return _act(campaign_id, lambda s: s.issue_round(campaign_id))


@app.get("/c/{campaign_id}/rounds/{number}/sheet")
def download_sheet(campaign_id: str, number: int):
    rnd = store().get(campaign_id).round(number)
    return FileResponse(
        rnd.sheet,
        filename=f"{campaign_id}-round-{number}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.post("/c/{campaign_id}/rounds/{number}/upload")
async def upload_results(campaign_id: str, number: int, sheet: Annotated[UploadFile, File()]):
    data = await sheet.read()

    def stage(s: Store) -> None:
        if not data:
            raise CampaignError("no file chosen")
        s.stage_upload(campaign_id, number, data)

    return _act(campaign_id, stage)


@app.post("/c/{campaign_id}/rounds/{number}/confirm")
def confirm_upload(campaign_id: str, number: int):
    return _act(campaign_id, lambda s: s.confirm_upload(campaign_id, number))


@app.post("/c/{campaign_id}/rounds/{number}/discard")
def discard_upload(campaign_id: str, number: int):
    return _act(campaign_id, lambda s: s.discard_upload(campaign_id, number))


@app.post("/c/{campaign_id}/rounds/{number}/remove")
def remove_results(campaign_id: str, number: int):
    return _act(campaign_id, lambda s: s.remove_results(campaign_id, number))


@app.post("/c/{campaign_id}/rename")
def rename_campaign(request: Request, campaign_id: str, name: Annotated[str, Form()] = ""):
    try:
        store().rename(campaign_id, name)
    except CampaignError as e:
        return _workbench(request, campaign_id, "rename", str(e))
    return _back(campaign_id)


@app.post("/c/{campaign_id}/delete")
def delete_campaign(request: Request, campaign_id: str, confirm: Annotated[str, Form()] = ""):
    try:
        store().delete(campaign_id, confirm)
    except CampaignError as e:
        return _workbench(request, campaign_id, "delete", str(e))
    return RedirectResponse("/", status_code=303)


@app.post("/deleted/{entry}/restore")
def restore_campaign(entry: str):
    try:
        cid = store().restore(entry)
    except CampaignError:
        return RedirectResponse("/", status_code=303)
    return _back(cid)
