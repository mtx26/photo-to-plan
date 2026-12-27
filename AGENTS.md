# photo-to-plan — shared instructions for agents

Photos, official outlines and known sizes → one adjustment → an exact plan. See [docs/design.md](docs/design.md).

- **Generic.** No address, plan, photo or measure of a real place in this repository, its tests, its issues or its history. Tests use invented grounds and the invented site of `examples/`.
- **Standard formats** in: GeoJSON, world files, ESRI ASCII grids, JPEG, PNG. No country, survey office or service in the code.
- Decision order: REUSE → REPLACE → SIMPLIFY → IMPLEMENT. Standard library first; Pillow is the only dependency, and optional.
- Every threshold is a documented setting with a default (`site.SETTINGS`), never a value in the code.
- What an AI does with the tools shows on the page by itself: a new tool shows its work there too.
- A fix starts with a test that reproduces the defect. A result on invented photos proves nothing about real ones: say which was run.
- `site`, `camera`, `walk` and `ground` are also used by other programs that read the plan: a change there keeps older files readable.
- Documentation and issues in English, changed with the code. Diagrams in Mermaid, in `docs/`.
- Commits and pull request titles: English Conventional Commits.
