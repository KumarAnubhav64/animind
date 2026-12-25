# Grounded topic coverage for Director storyboards

## Problem

The Director chooses how many scenes a topic needs. In a Default-workflow run on the compound-interest topic below, it planned two scenes and stopped after year one. The topic explicitly asked for the extra $1 earned on interest, the year-three formula and a comparison with simple interest. The Producer reviews feasibility, but it never saw the topic, so it couldn't detect missing content. Nothing downstream can recover content the storyboard dropped.

> Explain compound interest with $100 at 10% per year. Show the extra $1 earned on the first year's interest and derive the year-three formula and comparison with simple interest. Make the worked calculation the centerpiece of a short visual explainer.

## Method

The Producer review now runs a coverage check before its feasibility review (`backend/app/agents/coverage.py`).

1. **Extract.** On the first review, an LLM lists up to six things the topic explicitly asks the video to show, derive or compare. Style requests such as "short" are excluded.
2. **Ground.** For each requirement, the LLM names the covering scene and copies a 4 to 15 word quote from its narration. Code then checks that the normalized quote actually appears in that scene's narration. A requirement counts as covered only when the quote matches. The model can't approve a gap by asserting coverage.
3. **Freeze.** The requirement list is stored in workflow state after the first review. Later rounds only ground the same list, so the checklist can't drift between rounds.
4. **Revise with a keep-list.** Each gap becomes a revision directive. The directives also name the requirements that are already covered, so the Director doesn't fix one gap by dropping another.
5. **Record.** Each Producer review records `topic_coverage = [grounded, total]` in its node-run summary.

A storyboard with gaps skips the feasibility call and goes straight back to the Director. When the revision budget runs out, production continues with the best storyboard, and the remaining gaps stay in the record.

| Decision | Reason |
|---|---|
| Ground every requirement in a verbatim quote, checked by code | An LLM judge alone can say "covered" without evidence. String containment is deterministic and auditable. |
| Check narration, not visual descriptions | Narration is what the viewer hears, and the pacing pipeline binds visual beats to it. |
| Freeze the checklist after the first extraction | In the first live run, re-extraction drifted: round two added "present the worked calculation as centerpiece", a style request. |
| Send the covered items back as a keep-list | Without one, revision two fixed two gaps but dropped the extra $1, which revision three restored (Groq run, 3 Producer rounds). |

## Observations so far (gpt-oss-120b on Groq, before the checklist was frozen)

| Run | Scenes | Topic requests covered in the final storyboard | Notes |
|---|---|---|---|
| Before coverage check | 2 | Extra $1 and year three missing; simple-interest comparison missing | Director plan stopped at year one |
| Coverage check, unfrozen checklist | 3 | Year-three formula still missing after 3 rounds | Requirements drifted; revisions regressed one previously covered item |

## Equation camera rule

The Director could request `close_up` shots, but it marked every shot `wide` in the first run, so no zoom happened. A wide shot that highlights a term now renders as a close-up. An explicit pan stays a pan and retains the highlight. The Director is also asked to give equation shots their own scenes so the Spec Coder and visual reviewer agree on what the equation kit will draw.

## Next measurements

- Compound interest on DeepSeek V4.1 Flash, Default and Direct code: coverage per round, blocking layout defects measured afterwards, and frame review.
- A held-out topic set with explicit requests, to report the grounded-coverage rate with and without the check.

## Simulated student review

After the coverage check passes, a smaller model (GPT-6 Luna on Coarena) plays a learner at the project's audience level. It reads only the storyboard's narration and visual plan, and returns up to four doubts plus a one-sentence explanation of each frozen topic requirement. Each doubt must quote the scene that caused it; code drops doubts whose quote isn't in that scene. Grounded doubts and unexplained requirements go back to the Director as revision notes and share the Producer's revision budget. Each review records `student_review = {doubts, raw_doubts, understood: [k, n]}`.

Control check on the compound-interest topic (same student model, same three requirements):

| Storyboard | Grounded doubts | Requirements the student could explain |
|---|---|---|
| Coarena Default storyboard, 4 scenes, coverage 4/4 | 0 | 3/3 |
| First Groq storyboard, 2 scenes, stopped at year one | 2 | 0/3 |

The doubts on the weak storyboard named real gaps ("How does the earlier interest make the next year's interest $1 larger?", "How would I extend this expression to year three?"). Two storyboards are only a sanity check; a held-out set is needed before claiming the student review improves learning.

## Default workflow retry

The fresh run kept the Coarena model configuration (DeepSeek V4.1 Flash for planning, coding and repair, GPT-6 Luna for simulated student review, and Gemini 3.8 Flash for vision). Coarena returned a daily-quota error before generating a storyboard. Gateway substitution was disabled for this retry.

We replayed the four scenes from the earlier Coarena Default storyboard using the Default Spec Coder, the equation kit, and local Kokoro narration. The saved simple-interest equation ended in an equals sign, so the replay supplies the `130` result already stated in that scene's narration. The other shot terms and narration come from the saved storyboard. All four chapters passed the Spec Coder's framing check. The complete 95-second MP4 decodes with audio and video. It shows the extra dollar, the compounded balance of `133.10`, and the `3.10` difference. This replay exercises compilation and rendering of the saved plan. It provides no result for fresh storyboard generation or live vision review.

- [Compound interest replay](../../backend/media/compound-interest-default-retry/compound-interest-default.mp4)
