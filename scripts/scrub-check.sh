#!/usr/bin/env bash
# Fail if the engine repo (or any folder) carries project-specific or personal details.
#
#   scripts/scrub-check.sh [path] [--deny FILE]
#
# Built-in checks: tracker ticket ids, personal machine paths, email addresses,
# claude.ai artifact links, Linear workspace links, GitHub org links.
# --deny FILE (or SCRUB_DENYLIST=FILE): extra fixed strings, one per line, matched
# case-insensitively: company, product and people names. Keep that file OUTSIDE this
# repo so the names it lists are never published.
# Exit 0 clean, 1 findings, 2 usage error.
set -euo pipefail

root="."
deny="${SCRUB_DENYLIST:-}"
while [ $# -gt 0 ]; do
  case "$1" in
    --deny) deny="${2:?--deny needs a file}"; shift 2 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) root="$1"; shift ;;
  esac
done
[ -d "$root" ] || { echo "scrub-check: no such folder: $root" >&2; exit 2; }
if [ -n "$deny" ] && [ ! -f "$deny" ]; then echo "scrub-check: no such denylist: $deny" >&2; exit 2; fi

# Placeholders and standards that look like ids but are not.
# Matched against each hit on its own, so an allowed token never hides another on the same line.
allow='^(DEMO-[0-9]+|UTF-8|ISO-8601|SHA-256|SHA-1|RFC-[0-9]+|WCAG-[0-9]+|ES-?20[0-9]{2}|HTTP-[0-9]+)$'

findings=0
check() {
  local label="$1" pattern="$2" hits
  # file:line:match, one row per match, minus allowed tokens.
  hits="$(grep -rnoIE --exclude-dir=.git --exclude=scrub-check.sh "$pattern" "$root" \
          | awk -F: -v allow="$allow" '{
              m = $0; sub(/^[^:]*:[^:]*:/, "", m)
              # Public references in Markdown, matched per URL so adjacent hits still fail.
              if ($1 ~ /[.]md$/ && m ~ /^(linear[.]app\/(developers\/(agent-interaction|rate-limiting|webhooks)|docs\/github)|github[.]com\/(openai\/symphony|cursor\/plugins|anthropics\/skills|actions\/(checkout|setup-node))|docs[.]github[.]com\/en\/(actions|codespaces|repositories))$/) next
              # Exact synthetic routing examples in offline tests only.
              if ($1 ~ /\/scripts\/tests\/test_(desk_launch|runner_desk|worker|prepare)[.]py$/ && m ~ /^(linear[.]app\/(aaa\/bbb|team\/doc|example\/project)|github[.]com\/(company\/repo|[Tt]eam\/([Ss]hop|other|project[.]git)|org\/project))$/) next
              if (m !~ allow) print $1 ":" $2
            }' || true)"
  if [ -n "$hits" ]; then
    echo "== $label"
    echo "$hits"
    findings=1
  fi
}

check "Tracker ticket ids"        '\b[A-Z][A-Z0-9]{1,5}-[0-9]{1,5}\b'
check "Personal machine paths"    '([A-Za-z]:\\\\(Users|dev|src|code|work)|/Users/[A-Za-z]|/home/[a-z][a-z0-9_-]*/)'
check "Email addresses"           '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
check "claude.ai artifact links"  'claude\.ai/(artifact|chat|project)s?/[A-Za-z0-9]'
check "Linear workspace links"    'linear\.app/[a-z0-9][a-z0-9-]*/[a-zA-Z0-9._-]*'
check "GitHub org links"          '(docs\.)?github\.com/[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+'

if [ -n "$deny" ]; then
  n=0
  while IFS= read -r term || [ -n "$term" ]; do
    n=$((n + 1))
    term="${term%%#*}"; term="$(printf '%s' "$term" | sed 's/[[:space:]]*$//')"
    [ -z "$term" ] && continue
    hits="$(grep -rnIiF --exclude-dir=.git -- "$term" "$root" || true)"
    if [ -n "$hits" ]; then
      echo "== Denylisted term (line $n of the denylist)"
      # Print locations only, so the denylisted name is not echoed into CI logs.
      echo "$hits" | cut -d: -f1,2
      findings=1
    fi
  done < "$deny"
fi

if [ "$findings" -eq 0 ]; then echo "scrub-check: clean"; fi
exit "$findings"
