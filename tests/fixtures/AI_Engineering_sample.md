# AI Engineering Concepts: From Prompts to Harnesses

## Introduction: Four Ideas for Building Reliable AI Systems

Building with AI models is no longer just about writing a good prompt. Reliable systems depend on four layers of skill. First, prompt engineering: how you instruct the model and shape its output. Second, context management: what the model sees, and what it loses along the way. Third, harness engineering: everything around the model that keeps it safe and effective. And fourth, agentic frameworks: the toolkits that help you assemble all of it. This video walks through each of the four, with practical examples.

# Topic 1: Prompt Engineering

## System prompts need explicit criteria

A system prompt holds the fixed instructions the model follows for every input. The most common mistake in production prompts is vagueness. Phrases like "be conservative", "only report high-confidence findings" or "use your best judgment" do not improve precision.

Give explicit categories instead: what to flag and what to skip. For a code review bot, that might mean reporting bugs and security issues while skipping style preferences. Define severity levels with concrete code examples, not prose. A critical issue is unsanitized user input in a SQL query. A minor issue is inconsistent naming, like userName versus user_name.

Here is a real-world scenario. One category in a code review pipeline had a 40 percent false-positive rate, and that made people distrust every category. The fix was to switch that category off, refine its prompt with examples, and then switch it back on.

One more point: a model's own confidence ratings are not reliable. Use them to route findings to human reviewers, never as a substitute for clear criteria.

## Few-shot prompting

Worked examples, each showing an input, the desired output and the reasoning, are among the most effective techniques for consistent, well-formatted output. Use them when formatting is inconsistent, when judgment on ambiguous cases varies, or when fields come back empty even though the data exists in narrative text.

Keep it small: a handful of targeted examples, typically two to four, each with its reasoning, aimed at the cases that actually fail. Few-shot examples also reduce hallucination during extraction and cut false positives in review.

Consider a bot for a fishmonger that misses "twelve kilos of hake at nine pounds a kilo" when it appears in plain text. The fix is a few examples that show how to extract quantities and prices from narrative sentences.

## Matching the problem to the technique

Different failures call for different techniques, so it pays to match them carefully.

If the output format is inconsistent, use few-shot examples. If the JSON is malformed, use tool calling with a JSON schema. If the model fabricates values that are missing, make those schema fields nullable. If the wrong tool is selected, improve the tool descriptions first, then add few-shot examples. If the model misses information buried in narrative text, show it examples of narrative extraction. And if a sum does not match its total, add a validation-and-retry loop.

## Structured output

There are two levels of reliability. The stronger one is tool calling with a JSON schema. Prompt-based JSON comes second.

Tool calling removes syntax errors, but not semantic ones. You can still get wrong sums, values in the wrong field, or fabricated data.

The tool choice setting has three modes. In auto mode, the model may reply in plain text. In any mode, it must call some tool. And when you name a specific tool, it must call that one.

Good schema design helps too. Make fields nullable, so the model can return null instead of inventing a value. Add an "unclear" option to enumerated fields. And use "other" plus a detail string for categories outside your list.

Finally, check the current API documentation. Strict schema enforcement and output format settings now exist, and some newer models reject forced tool choice.

# Topic 2: Context Management

## Managing the context window

The context window is everything the model reads in one request: instructions, conversation history, tool results and documents. Managing it well is a skill of its own.

Beware the summarization trap. "Refund of $247.83 for order number 8891, placed March 3rd" can get summarized into "Customer wants a refund for a recent order." The exact details are gone. The fix is a persistent case-facts block: amounts, dates and IDs that sit in every prompt, outside the summarized history.

Models also suffer from "lost in the middle": they underweight material in the middle of long inputs. Put a summary of key findings at the top, and use clear section headers.

Trim tool results too. An order lookup might return forty or more fields when a refund needs about five.

And use prompt caching. Put static content first, followed by a cache breakpoint. A cached prefix lasts about five minutes, and a single request can have at most four breakpoints.

## Escalation and ambiguity

When should an AI agent hand a case to a human? There are three valid reasons.

One: the customer explicitly asks for a human. Escalate immediately. Two: a policy gap, where the policy is silent on the situation. A policy violation is different. It has a clear answer, so the agent should handle it itself. Three: there has been no meaningful progress after a real attempt.

Two triggers are unreliable: customer sentiment, and the model's own confidence scores.

For ambiguous matches, such as three customer records named John Smith, ask for more identifiers. Never pick one by recency.

Here is a scenario. A support agent's first-contact resolution was 55 percent against an 80 percent target. The fix was explicit escalation criteria plus few-shot examples in the system prompt. The lesson: optimize the prompt before making architectural changes.

## Error propagation in multi-agent systems

When one agent fails inside a multi-agent system, the way the failure travels matters.

An access failure, like a timeout or a permissions problem, may be worth retrying. A valid empty result is different. It is the answer, so do not retry it.

Report errors with structure: the failure type, which is transient, validation, business or permission; what was attempted; any partial results; and possible alternatives.

Avoid two anti-patterns. Silent suppression is the worst. Killing the whole pipeline over a single failure is the other. Subagents should retry transient failures themselves and pass upward only what they cannot resolve.

Finally, add coverage notes to the final output, for example: "This section is limited because a price list was unavailable."

## Exploring a large codebase

Long exploration sessions have a telltale symptom of context degradation: the agent starts saying "typical patterns" instead of naming the specific classes it actually found.

Several fixes help. Start scratchpad files early, so findings are written down. Delegate to subagents, whose main value is context isolation. Inject a summary between phases to avoid a cold start. And use the compact command proactively, before the context fills up.

For crash recovery, keep a state manifest recording explored paths, findings, the current phase, next steps and open questions.

Notice that this is an attention problem, not a token-limit problem.

## Calibrating human review

Beware the aggregate-metric trap. An extraction system showed 97 percent overall accuracy, but that hid 60.1 percent on handwritten receipts, 72.4 percent on scans and just 45.2 percent on international formats.

Use stratified random sampling, including high-confidence items, to catch new error patterns. Calibrate confidence per field. For example, a 0.90 confidence on dates was right 94 percent of the time, but a 0.90 on amounts was right only 82 percent of the time. Order the review queue dynamically so the most uncertain item goes first.

The sequence matters: measure by segment, calibrate, set thresholds, sample, and only then reduce human review.

## Information provenance

Every claim should map back to its source, using five fields: the claim, the URL, the document name, an excerpt and the date. Attribution most often gets lost at the synthesis step.

When sources conflict, show both values with their sources and dates. Never pick the latest one, and never average them. Different dates can explain different numbers, so an apparent contradiction may really be a trend.

Format the output by content type: tables for numbers, prose for narrative, and lists for technical details.

# Topic 3: Harness Engineering

## Bridge: From the model to everything around it

So far we have covered how to instruct a model and how to manage what it sees. Topic 3 steps back to look at everything around the model, a discipline called harness engineering.

## What a harness is

A harness is everything around the agent except the model itself: constraints, tools, feedback loops and observability. The idea is summed up as: agent equals model plus harness. The phrase was popularized by LangChain in early 2026, and was later formalized in an article on Martin Fowler's site.

It helps to see three eras. Prompt engineering dominated 2022 to 2024, context engineering rose in 2025, and harness engineering has emerged in 2026. The prompt shapes what the agent tries. Context shapes what it knows. The harness shapes what it can and cannot do.

A harness does not make the model smarter. It builds a closed-loop working system around it.

## The five layers of a Claude Code harness

A Claude Code harness has five layers.

First, memory: what the agent knows, held in files like CLAUDE.md. Second, tools: what it can reach, configured through settings and MCP servers. Third, permissions: what it is allowed to do, set with allow and deny rules. Fourth, hooks: what is enforced at runtime, through pre-tool and post-tool hooks. And fifth, observability: what you can see afterward, through logs, cost tracking and self-checks.

Most developers only have the first layer. A sensible build order is memory first, then hooks, then tools, permissions and observability.
## Practices that work

Every line in a CLAUDE.md file should trace back to a real agent mistake, not an aspiration. Mitchell Hashimoto's AGENTS.md file for the Ghostty project is a well-known example.

Remember: memory is advice, hooks are enforcement. A pre-tool hook that exits with code 2 blocks the call, for example to stop a DROP TABLE command in production.

Route each fix to the right place. Dangerous actions go to hooks. Repeatable workflows go to commands. Style rules go to CLAUDE.md.

Have the agent self-verify with a done checklist before marking anything complete. Commit the harness to version control. And follow five principles: constraint, context, completion, verification and observability. Keep instructions modular, track features in a feature list file, and end each session in a clean state.

## Evidence that harnesses matter

On the Terminal Bench 2.0 benchmark, with 89 tasks, LangChain raised its score from 52.8 percent to 66.5 percent through harness changes alone.

More compute did not help: the maximum reasoning budget scored 53.9 percent, while the high setting scored 63.6 percent.

OpenAI reported its Codex agent wrote about a million lines of production code in five months, with no human-written lines, inside a tightly constrained harness.

And the Stack Overflow 2025 survey found that 84 percent of developers use AI tools, but only 29 percent trust the output.

## Anthropic's long-running-app harness

Anthropic described a harness for building long-running applications: a planner, a generator and an evaluator, inspired by generative adversarial networks. The evaluator uses Playwright to click through the running app, just like a user would.

The design addresses several failure modes: context anxiety, lenient self-evaluation, an evaluator that talks itself out of real bugs, stubbed features that only look finished, and generic "AI slop" designs.

Its techniques include sprint contracts, where the team agrees what "done" means before each sprint. They also include context resets instead of compaction, explicit grading criteria for design, originality, craft and functionality, and few-shot calibration of the evaluator.

The results are striking. A retro game maker cost nine dollars and took twenty minutes when built solo, but its core feature was broken. The full harness cost about two hundred dollars and took six hours, and it worked. A music-app build took three hours fifty minutes and cost about 125 dollars.

The lesson: strip scaffolding away as models improve, one piece at a time. Context resets were dropped with Opus 4.5, and sprints with Opus 4.6. The space of useful harness designs shifts rather than shrinks.

# Topic 4: Agentic Frameworks

## Bridge: Choosing the toolkit

With the foundations in place, the last question is practical: what do you build it with? That is where agentic frameworks come in.

## What a framework provides

Agentic frameworks are software toolkits that simplify the creation of autonomous AI agents, with prebuilt parts for perception, reasoning, action and memory.

They help in several ways. They break goals into tasks. They keep memory across sessions. They coordinate multiple agents. They connect to tools and APIs. They offer reusable modules. They handle self-correction and retries. And they let you scale from a simple assistant to an enterprise system.

## Ten frameworks to know in 2026

Here are ten frameworks, grouped by what they do best.

For workflows and multi-agent teams: LangGraph for stateful workflows with human-in-the-loop and persistent memory. AutoGen for conversational multi-agent systems, with a no-code studio. CrewAI for teams of agents, with a visual editor and tracing. And OpenAI Agents, with an Agents SDK, a visual builder and MCP support.

For documents and retrieval: LlamaIndex for document-centric RAG across more than ninety file types. And Haystack for production RAG pipelines and context engineering.

For specialized needs: SuperAGI for business agents in CRM and sales. Semantic Kernel for C#, Python and Java apps, with plugins. AutoAgent for zero-code workflows created from natural language. And DSPy for declarative signatures and prompt optimization.

## How to choose, and best practices

When choosing a framework, weigh five criteria: autonomy, planning and memory; performance at scale; multi-agent coordination; security and governance, including access control and audit logs; and tool integration.

Then follow some best practices. Prototype in synthetic environments first. Give tools explicit preconditions and postconditions. Use shared, versioned, scoped memory. Assign role archetypes, such as planner, researcher and reviewer, each with limited tools. And log reasoning and tool choices, so you can understand what happened afterward.

## Conclusion: Putting It Together

Reliable AI systems are built in layers. Write explicit prompts and use structured output. Manage context so critical facts survive. Wrap the model in a harness that enforces what matters. And choose a framework that fits your needs. Start small, measure by segment, and add structure only where the failures are real.
