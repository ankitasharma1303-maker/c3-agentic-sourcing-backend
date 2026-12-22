"""Draft -> edit -> approve workflow for the tender context (Module 2).
In-memory stand-in for the PostgreSQL tables proposed in the design. Approved versions are immutable
snapshots with a checksum, so later steps and reports can be reproduced from stored versions."""
import copy
import hashlib
import json
import uuid
from datetime import datetime, timezone
from app.models import TenderContext, ReviewStatus, ALL_PATHS
from app.extraction import assess


class NotFound(Exception): pass
class WrongState(Exception): pass
class UnknownPath(Exception): pass
class NotReady(Exception):
    def __init__(self, reasons): super().__init__("; ".join(reasons)); self.reasons = reasons


class TenderStore:
    def __init__(self, clock=None):
        self._clock = clock or (lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
        self._items = {}

    def _event(self, rec, event, by, **details):
        rec["audit"].append({"event": event, "by": by, "at": self._clock(), **details})

    def _get(self, draft_id):
        if draft_id not in self._items:
            raise NotFound(draft_id)
        return self._items[draft_id]

    def create_draft(self, ctx: TenderContext, actor="system", minimum_confidence=.85):
        draft_id = uuid.uuid4().hex[:12]
        rec = {"id": draft_id, "state": "draft", "version": 1, "context": ctx,
               "approved": [], "audit": [], "minimum_confidence": minimum_confidence}
        self._items[draft_id] = rec
        self._event(rec, "draft_created", actor, version=1)
        return self.view(draft_id)

    def view(self, draft_id):
        r = self._get(draft_id)
        return {"draft_id": r["id"], "state": r["state"], "version": r["version"],
                "approved_versions": [a["version"] for a in r["approved"]],
                "context": r["context"], "audit": list(r["audit"])}

    def edit(self, draft_id, edits, editor):
        r = self._get(draft_id)
        if r["state"] != "draft":
            raise WrongState("Approved versions cannot be edited; create a new version.")
        data = r["context"].model_dump(mode="json")
        before = {}
        for e in edits:
            if e.path not in ALL_PATHS:
                raise UnknownPath(e.path)
            if e.path == "requested_items":
                before[e.path] = data["requested_items"]; data["requested_items"] = e.value
            else:
                g, k = e.path.split(".")
                before[e.path] = data[g][k]; data[g][k] = e.value
            data["evidence"][e.path] = f"Manual edit by {editor}"
            data["field_confidence"][e.path] = 1.0
        new = TenderContext.model_validate(data, context={"strict_dates": True})  # may raise ValidationError
        r["context"] = assess(new, r["minimum_confidence"])
        self._event(r, "draft_edited", editor, changes=[{"path": e.path, "before": before[e.path], "after": e.value} for e in edits])
        return self.view(draft_id)

    def approve(self, draft_id, approver):
        r = self._get(draft_id)
        if r["state"] != "draft":
            raise WrongState("This version is already approved.")
        ctx = assess(r["context"], r["minimum_confidence"])
        reasons = []
        if ctx.missing_required():
            reasons.append("Missing required fields: " + ", ".join(ctx.missing_required()))
        reasons += ["Dates out of order: " + p for p in ctx.timeline.order_problems()]
        if reasons:
            raise NotReady(reasons)
        ctx.review_status = ReviewStatus.approved
        snapshot = json.dumps(ctx.model_dump(mode="json"), sort_keys=True)
        checksum = hashlib.sha256(snapshot.encode()).hexdigest()
        rec = {"version": r["version"], "checksum": checksum, "approved_by": approver,
               "approved_at": self._clock(), "snapshot": snapshot}
        r["approved"].append(rec)
        r["state"] = "approved"
        self._event(r, "approved", approver, version=r["version"], checksum=checksum)
        return {"draft_id": r["id"], "version": rec["version"], "checksum": checksum,
                "approved_by": approver, "approved_at": rec["approved_at"]}

    def get_approved(self, draft_id, version=None):
        r = self._get(draft_id)
        if not r["approved"]:
            raise NotFound("no approved version")
        rec = r["approved"][-1] if version is None else next((a for a in r["approved"] if a["version"] == version), None)
        if rec is None:
            raise NotFound(f"version {version}")
        return {"draft_id": r["id"], "version": rec["version"], "checksum": rec["checksum"],
                "approved_by": rec["approved_by"], "approved_at": rec["approved_at"],
                "context": json.loads(rec["snapshot"])}

    def new_version(self, draft_id, editor):
        r = self._get(draft_id)
        if r["state"] != "approved":
            raise WrongState("A new version can only start from an approved version.")
        ctx = TenderContext.model_validate(json.loads(r["approved"][-1]["snapshot"]))
        ctx.review_status = ReviewStatus.needs_review
        r["context"] = ctx
        r["version"] += 1
        r["state"] = "draft"
        self._event(r, "new_version_started", editor, version=r["version"])
        return self.view(draft_id)
