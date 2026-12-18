# Dependent work

Run inside your application repository or select a trusted project alias.

- [ ] Add the approval delegation API
  - ID: DELEGATION-API
  - Type: feature
  - Priority: high

- [ ] Add the approval delegation interface
  - ID: DELEGATION-UI
  - Type: feature
  - Depends-On: DELEGATION-API

- [ ] Fix an unrelated translation
  - ID: TRANSLATION
  - Type: fix

The translation can run independently. The interface waits until the API task
finishes and its committed branch is an ancestor of the interface task's chosen
base. An MR alone does not satisfy this dependency. Merge through your normal
review process and update the local base; the scheduler then creates the dependent
worktree from that base. No branch is merged automatically. Squash merges need
manual integration verification; the conservative ancestry check does not infer
equivalence. Stacked branches are not enabled.
