# ledge9-automations-sdk

Template repository for authoring, validating, and testing **Ledge9 Automations**.

## Structure
- `AGENTS.md` — rules for coding agents authoring automations
- `automation.yaml` — manifest (triggers, required capabilities, outbound policy)
- `workflow.yaml` — bounded declarative steps (`knowledge.search`, `knowledge.answer`, `connector.read`, `llm.draft`, `action.propose`)
- `prompts/*.opf.md` — Open Prompt Format prompts
- `fixtures/` — synthetic trigger events
- `evals/cases.yaml` — expected `ActionProposal` assertions

## Validate packages

Install the validator dependency once:

```sh
python3 -m pip install -r requirements.txt
```

Validate one or more package directories from this repository:

```sh
python3 validate_automation_package.py ../ledge9-private-automations/barbershop/faq-reply \
  ../ledge9-private-automations/barbershop/booking-request \
  ../ledge9-private-automations/barbershop/appointment-reminder \
  ../ledge9-private-automations/barbershop/crm-lead-sync
```

The CLI checks manifest/workflow structure, supported steps and policy values, prompt and fixture paths, trigger matching, and that each eval case asserts the workflow's action proposals for its fixture. It does not execute workflows or contact providers. It exits with status `1` if any package fails.

Run the CLI unit tests with the Python standard library:

```sh
python3 -m unittest discover -s tests -v
```
