# DesignFlow Skill Selection (as implemented in src/designflow/skills.py)

Skills are selected per workflow, per agent role and per request. Only selected skills are sent, once each,
with their YAML frontmatter stripped. Agents are told not to re-read skill files from disk.

| Skill | Codex planning | Codex review | Claude implementation |
|---|---|---|---|
| professional-ui-design | FULL always; LIGHTWEIGHT/AUDIT when the request is about design, layout, type, hero, style | – | – |
| design-validation | – | FULL, LIGHTWEIGHT, AUDIT; ENGINEERING only when the UI changes | – |
| motion-design | when the request mentions motion/scroll/3D/animation | same, or when the plan sets `motion_required` | same |
| accessibility-review | FULL, AUDIT, or accessibility wording | same | same |
| project-knowledge-management | – | – | FULL, or documentation/knowledge wording |

ENGINEERING tasks get no design skills unless the plan says the interface changes.

## Optional third-party skills (design-taste-frontend, impeccable, unslop)

Listed in `skills/registry.json`. They are 12–32 KB each and opinionated, so they are **never** loaded by
default. A project opts in by naming them in `.designflow/runtime.json` → `"approvedSkills"`, after someone has
read the SKILL.md. Even then a skill is only sent when the request matches its `triggers`, never to the review
stage outside AUDIT, and never for ENGINEERING. The approved design contract, the user request and the safety
rules take priority over optional aesthetic advice.

## Global instructions

If `~/.codex/AGENTS.md` (or `~/.claude/CLAUDE.md`) already contains the `DESIGNFLOW` and `PROJECT-KNOWLEDGE`
blocks, the orchestrator does not paste `prompts/codex-role.md` / `prompts/project-knowledge.md` again.

Do not install external skills automatically. Check source, license, maintenance and compatibility first.
