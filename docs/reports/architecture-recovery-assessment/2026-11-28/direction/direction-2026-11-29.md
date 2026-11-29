---
doc_status: draft
updated: '2026-11-29'
---

# Spec Kitty: architectural direction debrief (from the human architect, 2026-11-29; verbatim)

1. Product intent

Spec Kitty is a domain-agnostic system for effective work coordination and execution.

Coll. example: A system for doing shit effectively.

Software development is one application of its capabilities, not the defining domain. Writing, board game creation, research, cooking, and organisational coordination should be equally legitimate applications.

The architecture must support customisation without requiring modifications to the core execution machinery.

2. Architectural decomposition

Capability | Responsibility | Coll. example
Mission Engine | Work coordination and progression | Doing shit effectively
Charter | Governance, guidance, and behavioural definitions | How shit ought to be done
Events | Historical record and communication | What shit actually happened
Workspace infrastructure | Persistence, isolation, versioning, and integration | Where the fuck shit goes
Harness adaptation | Contextual translation and materialisation | How we tell things to do shit
Execution providers | Delegated execution | Actually doing the shit
Presentation | Interpretation and interaction | Making sense of the shit

These are logical responsibilities. Their packaging and deployment boundaries remain to be determined.

Coordinate through contracts, collaborate through events, specialise through configuration.

3. Mission and WP lifecycle

Both mission phases and WP lifecycles are configurable FSMs defined through Charter mission types.

The existing nine-state software development WP lifecycle is a reference configuration, not a universal domain requirement.

The engine interprets state machines without possessing intrinsic knowledge of specific mission types, phases, states, or domain-specific verification activities.

Stable execution semantics do not require stable lifecycle definitions.

4. Transition execution

Transitions can require actions and verifications.

These are generic executions, provisioned through Charter's existing "asset" kind. They may comprise:

- Prompt instructions.
- Simple commands.
- Executable code in any language.
- Delegated agent or human activities.

The FSM dispatches execution requests through Events and awaits correlated outcomes before acknowledging transition validity.

Executors report outcomes. The FSM determines whether progression is warranted.

Waiting is a logical condition, not a blocked thread.

Distinguish lifecycle state from pending transition execution. Do not introduce domain states merely to represent infrastructure activities.

Coll. example: A writing WP requests progression from Done to Review. Transition assets perform spellcheck, autoformatting, and content delivery validation.

If verification fails:

"Fuck off, do your job before bothering the reviewer."

No writing-specific implementation should be required within the mission engine.

Distinguish verification failure from execution or infrastructure failure. Refusing a transition does not imply automatic reversal of previously executed side effects.

5. Prompt composition and harness adaptation

Mission phases and WP steps may have associated prompt template files.

Prefer thin placeholder replacement and section aggregation over elaborate templating languages.

Charter supplies governed, harness-agnostic guidance. Harness adaptation translates that guidance into native representations, accounting for the capabilities and idiosyncrasies of individual harnesses.

Charter determines what applies. The adapter determines how to express it. The harness executes it.

Unsupported governance semantics must not be silently discarded.

6. Recursive composition

Missions are recursive in intent.

A WP is fundamentally a collection of tasks to execute. Its granularity is not predefined. Its fulfilment may itself comprise a complete mission execution.

The mechanics remain fundamentally identical across levels.

Coll. example: Turtles all the way down.

An organisation may represent:

- Department PI deliverable.
- Epics.
- Features, stories, and tasks.
- Associated external issue tracker records.

An independent author may represent:

- Campaign.
- Drafting, editing, and reviewing activities.

Coll. example: An organisation defines "Product Increment 5: Build a fucking rocket sofa" as its department PI deliverable, decomposes it into fifty epics, and links those to its existing Jira clusterfuck.

An independent author defines "Write book chapter 5" as a campaign.

Both must be supportable by the same engine.

Organisational terminology and hierarchy mappings are not intrinsic properties of the engine. Organisations may impose restrictions through governance.

There is no intrinsic requirement for a particular semantic nesting depth or mandatory campaign, epic, or equivalent organisational layer.

The hierarchy is policy. The terminology is presentation. The mechanics are universal.

7. Presentation independence

Events already provides mission state readout capabilities.

External presentation layers should consume authoritative state and determine how to represent it, including terminology, hierarchy, aggregation, and level of detail.

Jira, graphical interfaces, CLI commands, and collaborative assistants are interaction surfaces, not alternative authoritative domain models.

Presentation layers may deliberately restrict the capabilities exposed to particular users. Such restrictions must not unnecessarily constrain the underlying execution engine.

Genuine organisational restrictions must be enforced through governance rather than solely through presentation.

The visual representation need never limit the depth of capabilities of the system.

8. Infrastructure independence

Git was a tactical solution providing existing versioning, collaboration, distribution, and workspace capabilities.

It is not an intrinsic requirement of the mission domain.

Retain Git as the reference infrastructure provider without requiring the immediate construction of alternative providers.

The "kitty-specs" and "kitty-ops" conventions were intentional: keep decisions and development documentation next to the code.

Preserve that intent while making physical storage configurable. Records must remain durable, shared, traceable, and committed/pushed in Git-backed deployments.

Users have reported dissatisfaction with development documentation cluttering implementation PR diffs. Configurable storage should accommodate this concern without sacrificing documentation integrity or traceability.

Possible arrangements include colocated directories, separate refs, and separate repositories. These remain candidates, not selected implementations.

9. Architectural assurance

Product Promises should capture externally observable capabilities independently of implementation.

Candidate architectural fitness criteria:

- Introduce a mission type without modifying the mission engine.
- Execute a non-software mission without software-specific lifecycle assumptions.
- Change organisational hierarchy and terminology without modifying execution semantics.
- Delegate WP fulfilment recursively to another mission.
- Recover pending progression from authoritative events.
- Introduce a presentation surface without introducing a competing state model.
- Change artefact storage arrangements without changing mission coordination semantics.

Mission progression must remain derivable from the authoritative event ledger. Do not introduce competing authoritative operational state stores.

10. Requested response

Reconcile this architectural direction with the existing reconnaissance, recovery assessment, extension findings, revised remediation plan, and relevant service contracts.

This document establishes intended architectural direction. It does not authorise implementation.

Provide:

1. Existing capabilities that already support this direction.
2. Implementation mechanisms that obstruct it.
3. Decisions in the recovery plan requiring revision.
4. Missing or inadequate service contracts.
5. Existing Product Promises requiring extension or clarification.
6. Architectural contradictions, hidden assumptions, and credible failure scenarios.
7. Questions requiring product owner or architectural judgement.

In particular, examine:

- Recursive delegation and acceptance semantics.
- Identity and authority.
- Transition correlation and concurrent requests.
- Event durability and recovery.
- Execution side effects, retries, and cancellation.
- Configuration versioning.
- Presentation-independent state readout.
- Configurable artefact persistence.

Distinguish essential complexity from complexity introduced by historical implementation decisions.

Do not assume that every existing mechanism must survive.

Do not invent new infrastructure merely because the proposed architecture permits it.

Identify remediation activities that may become unnecessary under the clarified architectural direction, rather than merely adapting the existing remediation plan.

Sometimes the friction isn't an obstacle to overcome, but a sign you need to stop outright.

Challenge the design. Preserve the intent.

Coll. example: Bring questions, not another fucking framework.
