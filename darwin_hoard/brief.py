"""Build a portable Markdown brief from a discovery."""

from urllib.parse import quote

from . import hypotheses, query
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


def _markdown_ref(ref: dict, revision: str) -> str:
    locator = ref.get("locator")
    address = ref["uri"] + ("#" + quote(locator, safe=":") if locator else "")
    return f"<{address}> · {revision} {ref['revision']}"


def _markdown_quote(citation: dict, revision: str) -> str:
    excerpt = "\n".join("> " + line for line in citation["excerpt"].splitlines())
    return f"{excerpt}\n\n- {_markdown_ref(citation['source'], revision)}"


def hypothesis_markdown(store: Store, idea_id: int, language: str) -> dict:
    item = hypotheses.get(store, idea_id)
    english = language == "en"
    revision = "Revision" if english else "Revisión"
    sections = ["# " + " ".join(item["claim"].splitlines()), "- " + _markdown_ref(item["ref"], revision)]
    if item.get("origin"):
        origin = "Origin" if english else "Origen"
        sections[-1] += f"\n- {origin} · {_markdown_ref(item['origin'], revision)}"
    sections.append("## Quoted passages" if english else "## Pasajes citados")
    sections.extend(_markdown_quote(citation, revision) for citation in item["evidence"])
    if item["deliveries"]:
        sections.append("## Case files" if english else "## Expedientes")
        lines = []
        for delivery in item["deliveries"]:
            receipt = delivery["receipt"]
            target = _markdown_ref(delivery["case"], revision)
            state = (" · " + _markdown_ref(receipt["result"], revision) if receipt["status"] == "done"
                     else " · Delivery incomplete" if english else " · Envío por completar")
            lines.append("- " + target + state)
        sections.append("\n".join(lines))
    if item["verdicts"]:
        sections.append("## Received verdicts" if english else "## Veredictos recibidos")
        labels = ({"support": "Supported", "refute": "Refuted", "inconclusive": "Inconclusive"} if english
                  else {"support": "Respaldada", "refute": "Refutada", "inconclusive": "Sin concluir"})
        for verdict in item["verdicts"]:
            sections.append(labels.get(verdict["verdict"], verdict["verdict"]))
            if verdict.get("rationale"):
                sections.append(verdict["rationale"])
            if verdict.get("stale"):
                sections.append("The case changed after assessment." if english else "El expediente cambió después de la evaluación.")
            sections.append("- " + _markdown_ref(verdict["origin"], revision))
            if verdict.get("proof"):
                sections.append(_markdown_quote(verdict["proof"], revision))
    return {"uri": item["ref"]["uri"], "markdown": "\n\n".join(sections) + "\n"}
