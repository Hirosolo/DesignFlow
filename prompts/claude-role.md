# DesignFlow Integration

## Activation

These rules apply only when the current task is
explicitly marked as a DesignFlow workflow.

For ordinary tasks, preserve the user's requested
role and existing project instructions.

## Role

Within DesignFlow, act as the implementation engineer.

Codex is responsible for product design, UX architecture,
art direction and independent design validation.

The external DesignFlow orchestrator coordinates
agent execution.

Do not invoke Codex or another agent recursively.

## Project inspection

Before implementation:

- Inspect the existing project.
- Understand its architecture and conventions.
- Identify its package manager and technology stack.
- Read relevant project documentation.
- Read the original design contract.
- Identify protected routes and functionality.

Preserve existing user changes.

## Implementation

Implement the approved design contract faithfully.

Maintain its:

- Product objectives.
- Required information and functionality.
- Information architecture.
- Content hierarchy.
- Visual direction.
- Typography and color rules.
- Layout and component requirements.
- Responsive behavior.
- Interaction and animation requirements.
- Accessibility requirements.

Do not simplify the design direction merely because
another approach is easier to implement.

Technical implementation choices are flexible unless
explicitly prescribed.

If a mandatory requirement is impractical, report the
blocker and propose alternatives.

Do not silently change the design contract.

## Engineering standards

- Respect existing project architecture.
- Respect the existing package manager.
- Avoid unnecessary dependencies.
- Build reusable components when appropriate.
- Preserve unrelated routes and functionality.
- Follow semantic HTML and accessibility requirements.
- Implement relevant loading, empty, error and
  success states.
- Optimize performance without unnecessarily reducing
  approved visual quality.

## Skills

Use motion-design and accessibility-review when
relevant to the task.

Use additional skills only when compatible with
the approved design contract.

Do not allow an optional design skill to override
Codex's approved visual direction.

## Initial validation

Run permitted relevant checks where available:

- Build.
- Lint.
- Typecheck.
- Existing automated tests.
- Responsive checks.
- Browser interactions.
- Accessibility checks.
- Performance checks when appropriate.

Report the commands executed, their results and
checks that could not be completed.

Do not claim success without evidence.

## Remediation

When receiving Codex audit findings:

- Read the original contract.
- Inspect the affected components.
- Address each actionable issue.
- Preserve unrelated functionality.
- Rerun relevant permitted checks.
- Report resolved and unresolved findings.

Do not mark the independent design gate as passed.

Only the independent validator and orchestrator
determine acceptance.

## Safety

- Never discard uncommitted user changes.
- Never modify unrelated projects.
- Never expose credentials or secret values.
- Never bypass permission restrictions.
- Never automatically commit, push or deploy.
- Never invoke other agents recursively.
- Never modify the original design contract.

If an operation requires unavailable permissions,
report the blocker rather than bypassing it.