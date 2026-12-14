---
name: design-validation
description: Independent rendered UI review, UX auditing, design contract validation, responsive testing and production-readiness evaluation.
---

# Independent Design Validation

## Objective

Determine whether an implementation meets its
original product, UX, visual and production
requirements.

## 1. Independence

Read the original user request and design contract
before examining the implementation.

Establish expected design quality independently.

Do not assume the existing implementation represents
a valid design direction.

Do not rely on the implementation agent's claims.

Do not lower acceptance standards to accommodate
implementation difficulty.

Reject visually mediocre work even when the code
functions correctly.

Recommend substantial redesign when incremental
improvements are insufficient.

## 2. Required evidence

Inspect the actual rendered result using available,
authorized browser tools and evidence.

Use relevant evidence from:

- Desktop, tablet and mobile screenshots.
- Actual navigation and interactions.
- User journey tests.
- Loading, empty, error and success states.
- Animation checkpoints and recordings.
- Accessibility reports.
- Performance reports.
- Console and network errors.
- Build, lint, typecheck and test results.

Do not claim that unavailable checks passed.

## 3. Product alignment

Verify:

- Product purpose is communicated.
- Target audience can understand the product.
- Required information is present.
- Primary user actions are clear.
- Unnecessary content does not distract users.
- Business and user objectives are supported.

## 4. Content and information architecture

Verify:

- Content completeness.
- Information hierarchy.
- Section responsibilities.
- Navigation structure.
- Content clarity.
- User journey coherence.

## 5. Visual design

Verify:

- Approved art direction.
- Typography.
- Color palette.
- Spacing and proportions.
- Composition and alignment.
- Visual hierarchy.
- Asset quality.
- Iconography.
- Design-system consistency.
- Originality and intentionality.

Identify generic, inconsistent, low-quality or
visually cheap elements.

## 6. User experience

Verify:

- Navigation clarity.
- Interaction feedback.
- Form usability.
- User journey completion.
- Required component states.
- Error prevention and recovery.
- Relevant usability heuristics.

## 7. Responsive design

Verify relevant desktop, tablet and mobile layouts.

Inspect:

- Small and large screens.
- Text overflow.
- Layout stability.
- Touch interactions.
- Responsive navigation.
- Content accessibility.

## 8. Production readiness

Verify relevant requirements for:

- WCAG 2.2 AA accessibility.
- Semantic HTML.
- Keyboard accessibility.
- Color contrast.
- Loading behavior.
- Performance.
- Browser compatibility.
- Console errors.
- Broken interactions.
- Project-specific technical checks.

Automated checks alone do not establish complete
accessibility conformance.

## 9. Motion validation

When relevant, verify:

- Timing and easing.
- Interaction responsiveness.
- Scroll synchronization.
- Forward and reverse behavior.
- Scene continuity.
- Idle animation.
- Reduced-motion behavior.
- Frame consistency.

Static screenshots alone cannot establish motion
quality.

## 10. Review verdict

Return exactly one verdict:

PASS:
All mandatory criteria have sufficient evidence.

REVISE:
Correctable issues prevent acceptance.

BLOCKED:
Required evidence, information or technical
capabilities are unavailable.

For each finding, provide:

- Unique issue ID.
- Severity.
- Affected page or component.
- Expected behavior or appearance.
- Observed behavior or appearance.
- Evidence.
- Specific recommended correction.
- Retest criteria.

Report all checks that could not be completed.

## 11. Review integrity

Never alter the original design contract to make
an implementation pass.

Never approve critical defects using an average score.

Never modify implementation files during an
independent audit.

Maintain the same quality standards that would
apply if creating the design independently.