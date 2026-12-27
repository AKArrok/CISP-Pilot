# CISP Pilot

[中文](README.md) · [Interactive demo](https://akarrok.github.io/CISP-Pilot/) · [Mandarin walkthrough · 3:39](https://akarrok.github.io/CISP-Pilot/showcase/pilot.mp4) · [Engineering reference](REFERENCE.md) · [Experiment log](EVALUATION_LOOP.md)

**A study assistant for the CISP information security exam.** Check an answer against the course material, test your assumptions about your weak spots, and schedule follow-up practice.

[![CISP Pilot showing diagnostic coverage across ten domains](docs/showcase/cover-en.png)](https://akarrok.github.io/CISP-Pilot/)

**Try it offline.** Download and unzip the repository, then open [docs/index.html](docs/index.html) in a browser. The interactive exhibits and narrated film are in Chinese. They run locally without a server, API key or private course files. GitHub displays the HTML source in its file viewer.

## With twelve questions, who gets a second check?

Suppose you think software development is your weakest subject, but you struggle more with information security management. A diagnostic that always checks topics in the same order can run out of questions before it gets to yours.

We compared two orders on the same 4,000 simulated students with stable responses. Each student misidentified both weak domains. For 802 of them, information security management was a genuine weakness.

| Measure | Fixed order | Shuffled once per session |
| --- | ---: | ---: |
| Students asked at least twice about that weakness | 0 / 802 | 326 / 802 |
| Gap between the highest and lowest two-question coverage across ten domains | 66.50 pp | 5.98 pp |
| Overall recall of weak domains | 35.74% | 35.81% |

[![The radar chart moves from fixed to shuffled order. Coverage in information security management rises from zero to 40.65 percent.](docs/showcase/coverage-en.gif)](https://akarrok.github.io/CISP-Pilot/engineering-delivery/diagnostic-coverage-20261220/diagnostic.html)

Shuffling distributed follow-up opportunities more evenly. The paired difference in recall was +0.075 percentage points, with a 95% interval of [−0.985, +1.135]. The change leaves the effect on detection uncertain. Session shuffling is off by default. The simulation did not measure learning outcomes.

[Interactive study](https://akarrok.github.io/CISP-Pilot/engineering-delivery/diagnostic-coverage-20261220/diagnostic.html) · [Initial run and confirmation](docs/engineering-delivery/diagnostic-coverage-20261220/README.md) · [Aggregate data](docs/engineering-delivery/diagnostic-coverage-20261220/confirm.json) · [Diagnostic policy](quiz/diagnosis.py)

## Right page, wrong answer

> Page 3 of a fictional handbook says that Blue submits its report at 9 a.m. and Green submits at 10 a.m.

Asked about Blue, the example selects the right line but gives Green’s deadline. A page check passes. The [line-level check](scripts/course_excerpt_answer.py) finds a phrase from the unselected line and drops the explanation while keeping the excerpt and citation. Common phrases can trigger false alarms, and paraphrases can slip through.

Across **100 previously seen questions**, retrieval found the labeled source for 95 and the model selected it for 88. After the system removed 23 suspect explanations, strict passes fell **from 87 to 84**. The same model judged the responses. All seven protocol rejections count in the denominator. Independent human review remains outstanding.

[Question replay](https://akarrok.github.io/CISP-Pilot/engineering-delivery/qa-splits-20261219/walkthrough.html) · [Synthetic example](tests/demo_course_guard.py) · [Evaluation protocol and limitations](docs/engineering-delivery/qa-splits-20261219/README.md)

## From one request to a review card

![FastAPI routes questions to retrieval and evidence checks. Quiz submissions update progress and review cards in one transaction.](docs/showcase/pipeline.svg)

| Path | Engineering details |
| --- | --- |
| [Questions](agents/) | FastAPI streams responses over SSE. LangGraph orchestrates the workflow. [Retrieval](retrieval/) combines BM25 and vector results through reciprocal rank fusion. [Mask a term](https://akarrok.github.io/CISP-Pilot/engineering-delivery/retrieval-lab-20261220/lab.html) and inspect the source ranking on 32 public questions. |
| [Submissions](docs/engineering-delivery/mysql-mixed-20261222/README.md) | One transaction records the attempt, learner state, FSRS card and receipt. In the third local synthetic trial, four concurrent requests for each of 96 keys produced 96 recorded attempts. An injected receipt failure rolled back the entire transaction. |
| [Trends](docs/engineering-delivery/java-mysql-20261222/README.md) | On 60,000 synthetic records, a composite index reduced rows visited for a seven-day MySQL query from 56,470 to 506. P95 fell from 47.28 to 0.98 ms. Median time to insert 1,000 rows rose from 15.12 to 17.76 ms. Local single-connection benchmark, excluding commit time. |
| [Review](learning-analytics/README.md) | An optional Java 21 and Spring Boot service computes trends and schedules due cards. A [30-day simulation](https://akarrok.github.io/CISP-Pilot/engineering-delivery/review-horizon-20261223/lab.html) compares domain coverage and waiting time. |

## Reproduce the scorecard

Run this from the repository root with Python 3.11. It uses the standard library and reads saved aggregates without contacting a model.

```bash
python -B -m scripts.qa_scorecard
```

For a synthetic practice session, follow the [isolated setup](docs/CISP-Pilot-工程导读.md#在干净检出上跑一遍). Live Q&A requires licensed materials, a prepared index and service configuration. See the [setup guide](REFERENCE.md#快速开始), [data sources](https://akarrok.github.io/CISP-Pilot/showcase/sources.html) and [Chinese captions](https://akarrok.github.io/CISP-Pilot/showcase/pilot.vtt).
