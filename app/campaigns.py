"""Campaigns stored as plain folders, one per campaign.

    <data dir>/<campaign id>/
        campaign.json          name, kind, created
        config.toml            snapshot of the experiment config, taken at creation
        log.jsonl              what happened, one event per line (shown in the Log pane)
        round-1/plan.json      the runs as issued (with the model's predictions)
        round-1/sheet.xlsx     the run sheet given to the lab
        round-1/upload.xlsx    a filled-in sheet waiting for review (temporary)
        round-1/results.xlsx   the confirmed filled-in sheet

Deleting a campaign moves its folder to <data dir>/_deleted/ (nothing is
erased), from where it can be restored.

The data dir defaults to data/private/campaigns (git-ignored: institute data
is never committed). The config is copied at creation so that later edits to
the TOML cannot change a campaign that is already running.

Two kinds of campaign:
    bo         rounds of Bayesian optimization; each round sees only the
               confirmed results of this campaign's earlier rounds
    classical  one round: the classical design (e.g. Box-Behnken)
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from engine.classical import classical_design
from engine.config import ExperimentConfig, load_config
from engine.interface import Run
from engine.runsheet import SheetResults, read_results, write_run_sheet

KINDS = {"bo": "Bayesian optimization", "classical": "Classical design"}


class CampaignError(ValueError):
    """Something the person has to fix; the message says what and how."""


@dataclass
class Round:
    number: int
    folder: Path
    runs: list[Run]
    issued_at: str
    results: SheetResults | None = None  # confirmed results
    upload: SheetResults | None = None  # waiting for review

    @property
    def sheet(self) -> Path:
        return self.folder / "sheet.xlsx"

    @property
    def measured(self) -> dict[str, Run]:
        return {str(r["run_id"]): r for r in self.results.measured} if self.results else {}

    @property
    def status(self) -> str:
        """waiting (no results yet), partial, or complete."""
        if not self.results:
            return "waiting"
        return "complete" if len(self.measured) == len(self.runs) else "partial"


@dataclass
class Event:
    at: str
    level: str  # info | check | error
    text: str


@dataclass
class Campaign:
    id: str
    folder: Path
    name: str
    kind: str
    created_at: str
    cfg: ExperimentConfig
    rounds: list[Round] = field(default_factory=list)

    @property
    def kind_label(self) -> str:
        return KINDS[self.kind]

    @property
    def history(self) -> list[Run]:
        """Every confirmed measured run, in round order."""
        return [r for rnd in self.rounds for r in rnd.measured.values()]

    @property
    def n_runs(self) -> int:
        return sum(len(r.runs) for r in self.rounds)

    def events(self, limit: int = 200) -> list[Event]:
        """Newest first."""
        path = self.folder / "log.jsonl"
        if not path.is_file():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
        return [Event(**json.loads(line)) for line in reversed(lines) if line.strip()]

    def round(self, number: int) -> Round:
        for r in self.rounds:
            if r.number == number:
                return r
        raise CampaignError(f"{self.name} has no round {number}")

    def next_step(self) -> str:
        """What the person should do now: issue, upload, or done."""
        if not self.rounds:
            return "issue"
        last = self.rounds[-1]
        if last.status == "waiting":
            return "upload"
        return "done" if self.kind == "classical" else "issue"


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "campaign"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)

    # ---- reading -------------------------------------------------------

    def list(self) -> list[Campaign]:
        if not self.root.is_dir():
            return []
        found = [self.get(p.name) for p in sorted(self.root.iterdir()) if self._is_campaign(p)]
        return sorted(found, key=lambda c: c.created_at)

    def get(self, campaign_id: str) -> Campaign:
        folder = self.root / campaign_id
        if not self._is_campaign(folder) or folder.parent != self.root:
            raise CampaignError(f"no campaign called {campaign_id!r}")
        meta = json.loads((folder / "campaign.json").read_text(encoding="utf-8"))
        cfg = load_config(folder / "config.toml")
        c = Campaign(campaign_id, folder, meta["name"], meta["kind"], meta["created_at"], cfg)
        numbers = sorted(
            int(p.name.split("-")[1]) for p in folder.glob("round-*") if (p / "plan.json").is_file()
        )
        for n in numbers:
            rf = folder / f"round-{n}"
            plan = json.loads((rf / "plan.json").read_text(encoding="utf-8"))
            rnd = Round(n, rf, plan["runs"], plan["issued_at"])
            if (rf / "results.xlsx").is_file():
                rnd.results = read_results(cfg, rf / "results.xlsx")
            if (rf / "upload.xlsx").is_file():
                rnd.upload = read_results(cfg, rf / "upload.xlsx")
            c.rounds.append(rnd)
        return c

    def log(self, campaign_id: str, text: str, level: str = "info") -> None:
        folder = self.root / campaign_id
        if not self._is_campaign(folder):
            return
        line = json.dumps({"at": _now(), "level": level, "text": text})
        with (folder / "log.jsonl").open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    @staticmethod
    def _is_campaign(folder: Path) -> bool:
        return (folder / "campaign.json").is_file() and (folder / "config.toml").is_file()

    # ---- creating ------------------------------------------------------

    def create(self, name: str, kind: str, config_path: Path) -> Campaign:
        name = name.strip()
        if not name:
            raise CampaignError("Give the campaign a name.")
        if kind not in KINDS:
            raise CampaignError(f"Unknown campaign type {kind!r}.")
        try:
            load_config(config_path)
        except (OSError, ValueError) as e:
            raise CampaignError(f"The experiment file could not be read: {e}") from e
        base = _slug(name)
        cid, i = base, 2
        while (self.root / cid).exists():
            cid, i = f"{base}-{i}", i + 1
        folder = self.root / cid
        folder.mkdir(parents=True)
        shutil.copyfile(config_path, folder / "config.toml")
        meta = {"name": name, "kind": kind, "created_at": _now(), "config_source": str(config_path)}
        (folder / "campaign.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        self.log(cid, f"campaign created from {config_path.name}")
        return self.get(cid)

    def issue_round(self, campaign_id: str) -> Round:
        """Plan the next round and write its run sheet."""
        c = self.get(campaign_id)
        step = c.next_step()
        if step == "upload":
            raise CampaignError(
                f"Round {c.rounds[-1].number} has no results yet. Upload its sheet first, "
                "so the next round can learn from it."
            )
        if step == "done":
            raise CampaignError("The classical design is a single round and it is already issued.")
        n = len(c.rounds) + 1
        cfg = c.cfg
        if c.kind == "classical":
            runs = classical_design(
                cfg.spec,
                method=cfg.design.method,
                center_points=cfg.design.center_points,
                decimals={f.name: f.decimals for f in cfg.factors},
            )
            method = cfg.design.method
        else:
            from engine.bo import check_history_is_fair, check_history_ranges, recommend

            history = c.history
            if check_history_is_fair(history):
                raise CampaignError("This campaign holds classical-design runs; it cannot do BO.")
            check_history_ranges(cfg, history)
            runs = recommend(cfg, history, round_no=n)
            method = f"Bayesian optimization, round {n}"
        folder = c.folder / f"round-{n}"
        folder.mkdir()
        write_run_sheet(cfg, runs, folder / "sheet.xlsx", method)
        plan = {"issued_at": _now(), "method": method, "n_history": len(c.history), "runs": runs}
        (folder / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
        what = "design made" if c.kind == "classical" else f"round {n} planned"
        self.log(campaign_id, f"{what}: {len(runs)} runs from {len(c.history)} results")
        return self.get(campaign_id).round(n)

    # ---- results -------------------------------------------------------

    def stage_upload(self, campaign_id: str, number: int, data: bytes) -> None:
        """Keep a filled-in sheet for review, or raise CampaignError saying what is wrong.

        Only the last round takes uploads: later rounds were planned from the
        earlier results, so those must not change any more.
        """
        c = self.get(campaign_id)
        rnd = c.round(number)
        if rnd is not c.rounds[-1]:
            raise CampaignError(
                f"Round {number + 1} was planned from round {number}'s results, "
                f"so they cannot change any more."
            )
        path = rnd.folder / "upload.xlsx"
        path.write_bytes(data)
        try:
            res = read_results(c.cfg, path)
        except Exception as e:  # not an xlsx, wrong sheet name, edited key row ...
            path.unlink()
            raise CampaignError(
                "This file is not a run sheet from this tool, or its first two rows were "
                f"changed. Upload the sheet downloaded for round {number}. ({e})"
            ) from e
        errors = self._match_round(c, rnd, res)
        if errors:
            path.unlink()
            raise CampaignError(" ".join(errors))
        self.log(
            campaign_id,
            f"round {number} sheet uploaded: {len(res.measured)} of {len(rnd.runs)} measured, "
            "not saved yet",
        )
        for problem in res.problems:
            self.log(campaign_id, problem, "check")
        if res.pending:
            self.log(campaign_id, f"no result for {', '.join(res.pending)}", "check")

    @staticmethod
    def _match_round(c: Campaign, rnd: Round, res: SheetResults) -> list[str]:
        planned = {str(r["run_id"]) for r in rnd.runs}
        seen = {str(r["run_id"]) for r in res.measured} | set(res.pending)
        if seen == planned:
            if c.kind == "bo" and res.measured:
                from engine.bo import check_history_ranges

                try:
                    check_history_ranges(c.cfg, res.measured)
                except ValueError as e:
                    return [f"{e}."]
            return []
        for other in c.rounds:
            if other is not rnd and seen == {str(r["run_id"]) for r in other.runs}:
                return [
                    f"This is the sheet for round {other.number}, not round {rnd.number}. "
                    f"Upload it under round {other.number}."
                ]
        if any(s.startswith(("BBD-", "CCD-")) for s in seen) and c.kind == "bo":
            return [
                "This is a classical-design sheet. The Bayesian-optimization campaign must not "
                "see classical results, or the comparison is not fair."
            ]
        extra = sorted(seen - planned)
        missing = sorted(planned - seen)
        msg = f"The runs in this sheet do not match round {rnd.number}."
        if extra:
            msg += f" Not in this round: {', '.join(extra[:6])}."
        if missing:
            msg += f" Missing: {', '.join(missing[:6])}."
        return [msg]

    def confirm_upload(self, campaign_id: str, number: int) -> None:
        rnd = self.get(campaign_id).round(number)
        upload = rnd.folder / "upload.xlsx"
        if not upload.is_file():
            raise CampaignError(f"There is no uploaded sheet waiting for round {number}.")
        upload.replace(rnd.folder / "results.xlsx")
        self.log(campaign_id, f"round {number} results saved")

    def discard_upload(self, campaign_id: str, number: int) -> None:
        upload = self.get(campaign_id).round(number).folder / "upload.xlsx"
        if upload.is_file():
            upload.unlink()
            self.log(campaign_id, f"round {number} upload discarded")

    def remove_results(self, campaign_id: str, number: int) -> None:
        """Take back confirmed results; only for the last round (later rounds learned from it)."""
        c = self.get(campaign_id)
        rnd = c.round(number)
        if rnd is not c.rounds[-1]:
            raise CampaignError(
                f"Round {number + 1} was planned from these results, so they cannot be removed."
            )
        results = rnd.folder / "results.xlsx"
        if results.is_file():
            results.replace(rnd.folder / f"removed-{datetime.now():%Y%m%dT%H%M%S}.xlsx")
            self.log(campaign_id, f"round {number} results removed (file kept as a backup)")

    # ---- managing campaigns ----------------------------------------------

    def rename(self, campaign_id: str, name: str) -> None:
        """Change the label only; the folder, config and results stay as they are."""
        c = self.get(campaign_id)
        name = name.strip()
        if not name:
            raise CampaignError("Give the campaign a name.")
        if name == c.name:
            return
        path = c.folder / "campaign.json"
        meta = json.loads(path.read_text(encoding="utf-8"))
        meta["name"] = name
        path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        self.log(campaign_id, f"renamed from {c.name!r} to {name!r}")

    @property
    def trash(self) -> Path:
        return self.root / DELETED

    def delete(self, campaign_id: str, confirm: str = "") -> None:
        """Move a campaign to the deleted folder; nothing is erased.

        A campaign that already has runs needs its name typed as confirmation,
        so a stray click cannot hide lab results.
        """
        c = self.get(campaign_id)
        if c.rounds and confirm.strip() != c.name:
            raise CampaignError(f"Type the campaign name {c.name!r} to delete it.")
        self.log(campaign_id, "campaign deleted (moved to the deleted list)")
        self.trash.mkdir(parents=True, exist_ok=True)
        c.folder.replace(self.trash / f"{campaign_id}{STAMP_SEP}{datetime.now():%Y%m%dT%H%M%S}")

    def deleted(self) -> list[DeletedCampaign]:
        """Deleted campaigns, most recently deleted first."""
        if not self.trash.is_dir():
            return []
        bin_ = Store(self.trash)
        out = []
        for folder in self.trash.iterdir():
            if not self._is_campaign(folder) or STAMP_SEP not in folder.name:
                continue
            c = bin_.get(folder.name)
            stamp = folder.name.rsplit(STAMP_SEP, 1)[1]
            try:
                at = datetime.strptime(stamp, "%Y%m%dT%H%M%S").isoformat(sep=" ")
            except ValueError:
                at = stamp
            out.append(
                DeletedCampaign(
                    folder.name, c.name, c.kind_label, at, len(c.rounds), len(c.history)
                )
            )
        return sorted(out, key=lambda d: d.deleted_at, reverse=True)

    def restore(self, entry: str) -> str:
        """Bring a deleted campaign back; returns its id."""
        src = self.trash / entry
        if src.parent != self.trash or not self._is_campaign(src) or STAMP_SEP not in entry:
            raise CampaignError("That campaign is not in the deleted list any more.")
        base = entry.rsplit(STAMP_SEP, 1)[0]
        cid, i = base, 2
        while (self.root / cid).exists():
            cid, i = f"{base}-{i}", i + 1
        src.replace(self.root / cid)
        self.log(cid, "campaign restored from the deleted list")
        return cid


DELETED = "_deleted"
STAMP_SEP = "--deleted-"


@dataclass
class DeletedCampaign:
    entry: str  # folder name inside the deleted folder
    name: str
    kind_label: str
    deleted_at: str
    n_rounds: int
    n_results: int
