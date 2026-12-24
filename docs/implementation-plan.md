# Implementation plan

- [x] **Basics** (2026-12-24): the model, import, export with a chosen subset, lookup, API and web app.
- [x] **MCP tools and a second reader** (2026-12-24): agents search our terms and the outside sources; `check-terms` runs the blind second reading on strata-agent. Tried end to end with a scripted model only. A real reading waits for strata-taxonomy to run beside strata-agent, and for strata-agent's API to take `mcp_servers`.
- [ ] **Deploy**: a service on the shared Postgres ([deploying.md](deploying.md)). Waits for the owner's go-ahead.
- [ ] **The ontology**: see "Left open on purpose" in [overview.md](overview.md). The owner adopted the direction on 2026-12-24 ([master-plan.md](master-plan.md)); tables here wait for the trial on 44 agents terms to be judged.
- [ ] **Editing here, with the repository's files as an export only**: after the ontology.
