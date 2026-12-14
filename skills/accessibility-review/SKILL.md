---
name: accessibility-review
description: WCAG 2.2 AA, semantic HTML, keyboard navigation, accessible forms and inclusive responsive interface design.
---

# Accessibility and Inclusive Interface Design

## Objective

Build interfaces that can be used by people with
different abilities, devices and interaction methods.

Target WCAG 2.2 AA where applicable.

## Semantic structure

Verify:

- Appropriate semantic HTML.
- Logical heading hierarchy.
- Accessible control names.
- Appropriate labels.
- Meaningful alternative text.
- Correct native control and ARIA usage.

Prefer native HTML semantics.

## Keyboard interaction

Verify:

- Keyboard access to interactive elements.
- Logical focus order.
- Visible focus indicators.
- No unintended keyboard traps.
- Appropriate dialog focus management.
- Keyboard-compatible navigation.

## Visual accessibility

Verify:

- Text and non-text contrast.
- Readable typography.
- Content reflow and scaling.
- Appropriate interaction target sizes.
- Information is not communicated by color alone.

## Forms and interface states

Verify:

- Accessible labels and instructions.
- Clear validation messages.
- Error identification and recovery.
- Loading, success and error feedback.
- Accessible announcements when required.

## Motion accessibility

Verify:

- Reduced-motion preferences are respected.
- Non-essential motion can be reduced.
- Motion does not prevent content access.
- Flashing and distracting effects are controlled.

## Testing

Use appropriate available tools:

- axe-core.
- Playwright.
- Keyboard interaction tests.
- Browser accessibility inspection.
- Manual verification.

Automated accessibility testing cannot establish
complete WCAG conformance.

Report automated results, manually verified criteria,
untested criteria and remaining issues separately.

Never claim complete accessibility compliance
without sufficient evidence.