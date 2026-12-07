# Role template: specialist

`engine-setup` copies this into `.engine/roles/<name>.md` when the project needs a role the core does not have (for example a migration checker, a UI checker, a data-eval runner). Fill every heading; delete none.

# Role: <name>

**Why it exists:** <one line, tied to something in the spec or the repo>
**When the coordinator starts it:** <the trigger: ticket label, file path, checkpoint, stage>
**Model tier and effort:** <tier from config.yaml> / <effort>
**Reads:** <its load list>
**May do:** <actions>
**Never:** merge, deploy, edit tickets outside its section, quote real data, <anything else>
**Hands back:** <what, to whom, in what format>
