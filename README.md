# ledge9-automations-sdk

Template repository for authoring, validating, and testing **Ledge9 Automations**.

## Structure
- `AGENTS.md` — rules for coding agents authoring automations
- `automation.yaml` — manifest (triggers, required capabilities, outbound policy)
- `workflow.yaml` — bounded declarative steps (`knowledge.search`, `knowledge.answer`, `connector.read`, `llm.draft`, `action.propose`)
- `prompts/*.opf.md` — Open Prompt Format prompts
- `fixtures/` — synthetic trigger events
- `evals/cases.yaml` — expected `ActionProposal` assertions
