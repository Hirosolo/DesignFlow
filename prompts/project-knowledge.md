# Mandatory Project Knowledge Protocol

These instructions apply to all project-related
development tasks, not only DesignFlow tasks.

## Required initialization

Whenever creating or working on a project:

1. Identify the actual project root.
2. Read applicable project and agent instructions.
3. Discover existing project knowledge.
4. Read the knowledge relevant to the task.
5. Inspect the existing implementation before changes.

Follow the project-knowledge-management skill.

## Required project knowledge

Use existing authoritative project documentation
when available.

Otherwise, maintain a shared .designflow directory
containing relevant knowledge:

- PROJECT.md
- PRODUCT.md
- ARCHITECTURE.md
- DESIGN.md
- UX.md
- MOTION.md
- REFERENCES.md
- DESIGN-QA.md
- DECISIONS.md
- project.json

Create only the files relevant to the project.

Frontend projects should maintain product,
architecture, design, UX, references and design
quality knowledge as appropriate.

Motion documentation is required only for projects
where motion is materially relevant.

## Missing knowledge

If project knowledge is missing:

- Inspect the existing project.
- Identify confirmed facts.
- Identify unknown requirements.
- Initialize missing documentation when writing
  is authorized and appropriate.
- Do not invent requirements or approved decisions.

For read-only, plan and audit tasks, report missing
knowledge without modifying files.

## Shared context

Codex and Claude must use the same project
knowledge as the authoritative shared context.

Do not maintain competing design or product
documentation for individual agents.

Reuse existing project documentation instead of
creating unnecessary duplicates.

## Maintenance

After implementation, determine whether any
persistent project knowledge changed.

Update relevant documentation when changes are
confirmed and file editing is authorized.

Preserve existing approved decisions.

Keep proposals and assumptions separate from
confirmed requirements.

Do not perform unrelated documentation rewrites.

Never store secrets or credentials in these files.

## Scope

This protocol does not authorize unrelated code
changes, automatic commits, pushes or deployment.

Respect sandbox and permission restrictions.

Project-specific context must stay within the
appropriate project.

Do not apply one project's aesthetic or product
requirements to unrelated projects.