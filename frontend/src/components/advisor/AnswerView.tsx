// An advisor response, shown as sent (docs/spec.md → Frontend structure → Step 4 → The answer;
// AI pipeline → Checking the answer). Every sentence is plain text: React text nodes only, never
// HTML or Markdown, so nothing in it becomes markup or a link.

import { Link } from "react-router-dom";
import type { AdvisorAnswer, AdvisorPlan } from "../../api/types";
import type { PlannerHandoff } from "../../lib/handoff";
import { usePrograms } from "../audit/queries";
import { auditPath } from "../audit/ProgramChoice";
import { StatusBadge } from "../audit/StatusBadge";
import { formatCredits } from "../record/queries";

export const UNVERIFIED_NOTE = "The audit engine didn't confirm this sentence.";
export const DISCLAIMER = "AI-assisted and unofficial. Confirm big decisions with your academic advisor.";

const PREREQ_LABELS: Record<string, string> = {
  not_met: "not met",
  needs_review: "needs review",
};

/** At most this many sentences per paragraph, so a long answer isn't one block of text. */
const SENTENCES_PER_PARAGRAPH = 3;

function Sentences({ answer }: { answer: AdvisorAnswer }) {
  const paragraphs: AdvisorAnswer["sentences"][] = [];
  for (let i = 0; i < answer.sentences.length; i += SENTENCES_PER_PARAGRAPH) {
    paragraphs.push(answer.sentences.slice(i, i + SENTENCES_PER_PARAGRAPH));
  }
  return (
    <div className="answer-text" data-testid="answer-sentences">
      {paragraphs.map((group, p) => (
        <p key={p}>
          {group.map((sentence, index) => (
            <span key={index}>
              {index > 0 && " "}
              {sentence.verified ? (
                <span className="sentence">{sentence.text}</span>
              ) : (
                <span className="sentence unverified" title={UNVERIFIED_NOTE} tabIndex={0} data-testid="unverified">
                  {sentence.text}
                </span>
              )}
            </span>
          ))}
        </p>
      ))}
    </div>
  );
}

/** The advisor's *Open in planner* hand-off: the draft as the planner's PlanIn takes it. */
export function plannerHandoff(plan: AdvisorPlan, runId: number): PlannerHandoff {
  return {
    programs: [...plan.draft_programs],
    entries: plan.terms.flatMap((term) =>
      term.courses.map((course) => ({ course_id: course.course_id, term: term.term, credits: course.credits })),
    ),
    from_advisor_run_id: runId,
  };
}

function PlanCardView({ plan, runId }: { plan: AdvisorPlan; runId: number }) {
  return (
    <section className="card plan-card" data-testid="plan-card">
      <h3>Draft plan</h3>
      <div className="plan-terms">
        {plan.terms.map((term) => (
          <div key={term.term} className="plan-term" data-term={term.term}>
            <h4>{term.term_name}</h4>
            <ul>
              {term.courses.map((course) => (
                <li key={course.course_id} data-course-id={course.course_id} data-warning={course.warning}>
                  <b>{course.code}</b> · {formatCredits(course.credits)} cr
                  {course.warning && (
                    <span className="prereq-warning" data-testid="prereq-warning">
                      {" "}⚠ prerequisites: {course.prereq_note || PREREQ_LABELS[course.prereq] || course.prereq}
                    </span>
                  )}
                </li>
              ))}
            </ul>
            {plan.credits_by_term[term.term] !== undefined && (
              <p className="muted" data-testid="term-credits">
                {formatCredits(plan.credits_by_term[term.term])} credits
              </p>
            )}
          </div>
        ))}
      </div>
      <ul className="plan-programs" data-testid="plan-programs">
        {plan.programs.map((program) => (
          <li key={program.slug} data-slug={program.slug}>
            <b>{program.name}</b>, with this plan: {program.x} of {program.y} requirements satisfied
            or in progress · About {program.courses_remaining} more{" "}
            {program.courses_remaining === 1 ? "course" : "courses"} to take{" "}
            <StatusBadge status={program.status} />
          </li>
        ))}
      </ul>
      <Link className="btn primary" to="/planner" state={plannerHandoff(plan, runId)} data-testid="open-in-planner">
        Open in planner
      </Link>
    </section>
  );
}

export function AnswerView({ question, answer }: { question: string; answer: AdvisorAnswer }) {
  const programs = usePrograms();
  const nameOf = (slug: string) => programs.data?.find((p) => p.slug === slug)?.name ?? slug;
  const answered = answer.status === "answered";
  const anyUnverified = answer.sentences.some((s) => !s.verified);

  return (
    <section className="card answer" data-testid="answer" data-status={answer.status}>
      <p className="muted answer-question" data-testid="answer-question">
        {question}
      </p>
      <Sentences answer={answer} />
      {answered && anyUnverified && (
        <p className="muted unverified-note" data-testid="unverified-note">
          <span className="sentence unverified">{UNVERIFIED_NOTE}</span>
        </p>
      )}

      {answered && answer.citations.length > 0 && (
        <div className="sources">
          <h3>Sources</h3>
          <ul data-testid="citations">
            {answer.citations.map((citation) => (
              <li key={`${citation.program_slug}:${citation.requirement_id}`} data-requirement-id={citation.requirement_id}>
                <Link to={auditPath(citation.program_slug)}>{citation.program_name}</Link>
                {": "}
                <span className="citation-label">{citation.label}</span> <StatusBadge status={citation.status} />
              </li>
            ))}
          </ul>
        </div>
      )}

      {answered && answer.plan && <PlanCardView plan={answer.plan} runId={answer.run_id} />}
      {answered && answer.plan_dropped_reason && (
        <p className="notice warn" data-testid="plan-dropped">
          {answer.plan_dropped_reason}
        </p>
      )}

      {answered && answer.steps.length > 0 && (
        <details className="steps" data-testid="steps">
          <summary>How I got this</summary>
          <ul>
            {answer.steps.map((step, index) => (
              <li key={index}>{step}</li>
            ))}
          </ul>
          {Object.entries(answer.catalog_years).map(([slug, year]) => (
            <p key={slug} className="muted" data-testid="rules-used">
              Rules used: {nameOf(slug)} (catalog year {year})
            </p>
          ))}
        </details>
      )}

      <p className="muted disclaimer" data-testid="disclaimer">
        {DISCLAIMER}
      </p>
    </section>
  );
}
