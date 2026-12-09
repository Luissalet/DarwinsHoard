"""Build a portable Markdown brief from a discovery."""

from . import query
from .errors import DarwinError
from .hoard_link import fam_open
from .store import Store

_STATE_EN = {
    "pendiente": "Pending", "investigando": "In progress", "debatida": "Discussed",
    "aceptada": "Accepted", "aplazada": "Deferred", "descartada": "Dismissed",
    "cubierta": "Already covered", "sin_implementar": "Not implemented",
    "parcial": "Partial", "integrada": "Integrated", "sustituida": "Superseded",
    "documentada": "Documented", "probada": "Tested", "recomprobar": "Needs retest",
    "desconocida": "Unknown",
}
_STATE_ES = {"investigando": "En marcha", "cubierta": "Ya cubierta"}


def _state(value: str, english: bool) -> str:
    labels = _STATE_EN if english else _STATE_ES
    return labels.get(value, value.replace("_", " ").capitalize())


def _origin(source: dict) -> str:
    family_uri = (source.get("meta") or {}).get("family_uri") or ""
    if family_uri:
        for reference in fam_open.find_uris(source["summary"] or ""):
            if reference["uri"] == family_uri:
                return source["summary"][reference["start"]:reference["end"]]
    return family_uri or source["url"] or ""


def markdown(store: Store, source_id: int, language: str) -> dict:
    item = query.genealogy(store, source_id=source_id)
    if not item:
        raise DarwinError("not_found", "No such discovery.")
    english = language == "en"
    source = item["source"]
    uri = f"hoard://darwin/source/{source_id}"
    title = source["title"] or source["repo"] or ("Discovery" if english else "Hallazgo")
    sections = ["# " + " ".join(title.splitlines())]
    if source["summary"]:
        sections.append(source["summary"])
    links = [f"- Darwin · <{uri}>"]
    if origin := _origin(source):
        links.append(f"- {'Source' if english else 'Origen'} · <{origin}>")
    sections.append("\n".join(links))
    references = (source.get("meta") or {}).get("family_references", [])
    if references:
        lines = ["## Family references" if english else "## Referencias de familia", ""]
        for reference in references:
            address = reference["address"]
            name = " ".join(reference["title"].splitlines())
            text = f"{name} · " if name and name != address else ""
            lines.append(f"- {text}<{address}>")
        sections.append("\n".join(lines))
    no_app = "No app" if english else "Sin app"
    if item["proposals"]:
        lines = ["## Proposals" if english else "## Propuestas", ""]
        for proposal in item["proposals"]:
            target = proposal["target"] or no_app
            state = _state(proposal["state"], english)
            lines.append(f"- [{target}](hoard://darwin/proposal/{proposal['id']}) · {state}")
            if proposal["reason"]:
                lines.extend(f"  {line}" for line in proposal["reason"].splitlines())
        sections.append("\n".join(lines))
    if item["deliveries"]:
        lines = ["## Deliveries" if english else "## Entregas", ""]
        for delivery in item["deliveries"]:
            target = delivery["target"] or no_app
            impl = _state(delivery["implementation"], english)
            proof = _state(delivery["verification"], english)
            line = f"- [{target}](hoard://darwin/delivery/{delivery['id']}) · {impl} · {proof}"
            if delivery["commit_sha"]:
                line += " · " + delivery["commit_sha"]
            lines.append(line)
        sections.append("\n".join(lines))
    return {"uri": uri, "markdown": "\n\n".join(sections) + "\n"}
