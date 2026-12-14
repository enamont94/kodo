"""Role selection and bounded, read-only specialist passes."""

import re

from . import gateway, store


def roles(prompt, size):
    experts = []
    if size > 15 or len(prompt) > 240:
        experts.append("Architect")
    if re.search(
        r"(?i)css|style|dashboard|design|couleur|écran|page|mobile|interface|responsive|layout|composant|bouton",
        prompt,
    ):
        experts.append("Designer")
    return experts


def implement(j, cfg, files, errors, guard):
    notes = []
    for role in roles(j["prompt"], len(files)):
        guard()
        answer = gateway.generate(j, cfg, files, errors, role)
        notes.append(gateway.clean(answer["advice"])[:800])
        store.event(j["id"], role + " · " + notes[-1])
    guard()
    return gateway.generate(j, cfg, files, errors, advice=notes)


def verify(j, cfg, files):
    if not cfg.get("acceptance_review", cfg.get("local", True)):
        return
    answer = gateway.generate(j, cfg, files, "", "QA Engineer")
    if answer.get("accepted") is not True:
        raise ValueError(
            "Critères non satisfaits · " + gateway.clean(answer["advice"])[:600]
        )
    store.event(j["id"], "QA Engineer · " + gateway.clean(answer["advice"])[:600])
