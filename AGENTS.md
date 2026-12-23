# Ledge9 Automation Package Agent Guide

This repository is the template for authoring **Ledge9 Automations**.

## Rules for Agents

1. **Declarative steps only**: `workflow.yaml` may only use `knowledge.search`, `knowledge.answer`, `connector.read`, `llm.draft`, and `action.propose`.
2. **Never bypass Ledge9 ActionGateway**: Outbound writes must be emitted as `action.propose` steps with an explicit `capability` and `risk_level`.
3. **Prompts use Open Prompt Format**: Keep all prompts in `prompts/*.opf.md` (`format: opf/0.2` or `opf/0.3`).
4. **User-connected credentials only**: Never hardcode tokens or env secrets in automation packages; capabilities bind to user-connected accounts at install time.
5. **Always include fixtures & evals**: Every automation must include synthetic fixtures in `fixtures/` and assertions in `evals/cases.yaml`.
6. **Run the package validator**: Before completing a package, run `python3 validate_automation_package.py <package-directory>` and resolve every reported error.
