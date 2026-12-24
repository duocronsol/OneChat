# Issue conversation retention (P1)

Five release phases:
1. Add archive, purge and retention-hold metadata, settings and admin validation; preserve resolved terminal status and existing issue ACL.
2. Implement permission-scoped archive/restore/bulk APIs, audit events, pagination and content search; exclude archived/purged issues from normal lists and counts. Restore means unarchive, never reopen a terminal issue.
3. Extend the existing issue inbox and shared toolbar, and Data retention settings; preserve all contact/internal and existing issue workflows.
4. Schedule bounded archive and optional purge jobs, verify ownership, eligible resolved-only state, history analytics and attachment safety; add regression tests.
5. Submit reviewed PR, require checks, merge and deploy Portal with backup, clean Git tree, migration/build and service/HTTP checks.

Defaults: archive after 7 days, agents may archive own resolved issues, purge disabled, 365 days after archive if enabled. Retention hold exempts an issue from automatic destruction. Only verified issues are processed. No legacy-review rows or open/pending issues may be archived or purged. Resolution remains terminal per AGENTS.md: new work gets a new issue, restoring an archive only changes visibility.
