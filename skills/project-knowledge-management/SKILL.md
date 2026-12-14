---
name: project-knowledge-management
description: Required for project creation, project inspection, development, implementation, redesign, maintenance, auditing and project handover. Establishes and maintains shared project-specific knowledge for all development agents.
---

# Project Knowledge Management

## Objective

Ensure that every project maintains accurate,
persistent and shared knowledge.

Agents must understand the project before making
decisions or implementing changes.

Project knowledge must be stored in the project
rather than relying on individual agent conversations.

## 1. Activation

Apply this procedure to every project-related task,
including tasks outside the DesignFlow orchestrator.

This includes:

- Creating a new project.
- Opening an existing project.
- Implementing a feature.
- Fixing bugs.
- Redesigning an interface.
- Optimizing performance.
- Reviewing implementation.
- Auditing production readiness.
- Preparing a project handover.

Do not apply this procedure to unrelated general
questions or tasks without a project.

## 2. Discover the project root

Identify the actual project or repository root.

Inspect relevant evidence such as:

- Git repository structure.
- Package manifests.
- README files.
- Existing documentation.
- Agent instruction files.
- Framework configuration.
- Source code structure.

Respect monorepo boundaries and application-specific
context.

Never initialize project documentation inside an
arbitrary terminal directory.

Do not modify unrelated repositories.

## 3. Discover existing knowledge

Before implementation, inspect:

- AGENTS.md
- CLAUDE.md
- README.md
- Existing architecture documentation.
- Existing product documentation.
- Existing design-system documentation.
- .designflow/ knowledge files.
- Other relevant project-specific instructions.

Do not assume that missing .designflow files means
the project lacks documentation.

Reuse existing authoritative documentation instead
of duplicating it.

## 4. Standard project knowledge structure

Use the following default structure when no
equivalent documentation exists:

.designflow/
    PROJECT.md
    PRODUCT.md
    ARCHITECTURE.md
    DESIGN.md
    UX.md
    MOTION.md
    REFERENCES.md
    DESIGN-QA.md
    DECISIONS.md
    project.json

PROJECT.md:

- Project overview.
- Current project status.
- Important entry points.
- Development conventions.
- Relevant documentation index.

PRODUCT.md:

- Product purpose.
- Value proposition.
- Target audience.
- User needs.
- Business objectives.
- Required information and functionality.

ARCHITECTURE.md:

- Technology stack.
- Package manager.
- Application structure.
- Important modules.
- Dependencies.
- Development and testing procedures.
- Protected functionality.

DESIGN.md:

- Approved visual identity.
- Typography.
- Colors.
- Spacing.
- Composition.
- Design system.
- Visual constraints.

UX.md:

- Information architecture.
- Navigation.
- User journeys.
- Content hierarchy.
- Interaction behavior.
- Component states.

MOTION.md:

- Animation principles.
- Duration and easing.
- Scroll behavior.
- Transitions.
- Reduced-motion behavior.
- Performance constraints.

REFERENCES.md:

- Approved websites.
- Reference assets.
- Visual design references.
- Interaction references.
- Specific approved patterns.

DESIGN-QA.md:

- Acceptance criteria.
- Required validation.
- Known issues.
- Approved exceptions.

DECISIONS.md:

- Important approved decisions.
- Decision rationale.
- Affected project areas.
- Superseded decisions.

project.json:

- Machine-readable project configuration.
- Package manager.
- Framework.
- Development commands.
- Validation commands.
- Protected paths.
- Workflow configuration.

## 5. Initialize new projects

When creating a new project and file creation
is authorized:

- Establish the project purpose and constraints.
- Create relevant project knowledge files.
- Document the actual technology stack.
- Record confirmed user requirements.
- Establish an initial documentation index.
- Identify unresolved decisions.

For frontend projects, initialize relevant design,
UX and validation knowledge.

Create motion documentation only when motion is
relevant.

Do not generate unnecessary design documentation
for backend-only projects, libraries or scripts.

Do not invent product requirements.

## 6. Existing projects

When working on an existing project:

- Inspect the project first.
- Locate existing knowledge.
- Read relevant knowledge before editing.
- Identify missing or outdated information.
- Initialize missing documentation when writing
  is authorized and appropriate to the task.
- Preserve existing user-authored documentation.

Do not change established product requirements
without explicit authorization.

If project knowledge is missing during a read-only
task, report the missing context without writing.

## 7. Knowledge accuracy

Distinguish between:

- Confirmed facts.
- Observed implementation details.
- User-approved decisions.
- Proposed decisions.
- Assumptions.
- Unknown information.

Never present assumptions as confirmed requirements.

Do not infer intended product behavior solely
from existing implementation.

When documentation and implementation conflict,
identify the discrepancy.

Do not silently replace approved requirements
with whatever the current code happens to do.

## 8. Read-before-work protocol

Before making project changes:

1. Locate the project root.
2. Read applicable agent instructions.
3. Read the project knowledge index.
4. Read documents relevant to the task.
5. Inspect the affected implementation.
6. Identify constraints and protected functionality.
7. Proceed only with sufficient understanding.

Do not load every document unnecessarily.

Use focused context for small tasks.

## 9. Knowledge maintenance

After completing a task, evaluate whether it changed:

- Product requirements.
- Architecture.
- Technology choices.
- Development procedures.
- Design system.
- UX architecture.
- Motion behavior.
- Acceptance criteria.
- Approved project constraints.

Update only the relevant knowledge when changes
are confirmed and documentation edits are authorized.

Do not rewrite documents merely because a task
was completed.

Avoid stale or duplicated information.

## 10. Learning from feedback

Classify user feedback as:

- Global preference.
- Project-specific decision.
- Task-specific correction.
- Temporary experiment.

Only approved persistent decisions should become
long-term project knowledge.

Do not convert a one-time correction into a
permanent global rule.

Do not automatically promote project-specific
aesthetics into global design standards.

Record unresolved proposals separately from
approved decisions.

## 11. Multi-agent cooperation

Project knowledge must remain independent of any
individual AI provider.

Both Codex and Claude must read the same
authoritative project documentation.

AGENTS.md and CLAUDE.md may contain agent-specific
instructions, but they should reference shared
project knowledge rather than duplicating it.

Do not create competing product or design
specifications for different agents.

During DesignFlow:

- Codex establishes proposed product, UX and
  design requirements.
- Claude implements the approved design contract.
- Codex independently validates the result.
- The orchestrator preserves the original contract.
- Approved knowledge is maintained after handover.

## 12. Safety

- Preserve existing user changes.
- Never discard uncommitted changes.
- Respect read-only and plan modes.
- Never write outside authorized project boundaries.
- Never store credentials in project knowledge.
- Never overwrite approved decisions silently.
- Never commit, push or deploy automatically.
- Never invoke another AI agent recursively.

Documentation is not permission to expand the
requested implementation scope.