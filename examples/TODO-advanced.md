# Development queue

Copy into an application repository, or select a trusted project alias when importing.
Dependencies wait for actual dependency commits to be included in the selected base.

- [ ] Fix employee pagination
  - ID: BUG-101
  - Type: fix
  - Priority: high
  - Acceptance: Editing one employee preserves the current page.

- [ ] Implement approval delegation API
  - ID: FEATURE-101
  - Type: feature
  - Priority: normal

- [ ] Implement approval delegation UI
  - ID: FEATURE-102
  - Type: feature
  - Depends-On: FEATURE-101
  - Acceptance: Use the approved API and existing interface conventions.
