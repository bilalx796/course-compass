// Screen 5, Advisor (docs/spec.md → Screens → What each screen shows; Frontend structure → Step 4).
// The page writes no answer text, number or status of its own: the response is shown as sent.

import { useMutation } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { useLocation } from "react-router-dom";
import { ask, MAX_QUESTION } from "../api/advisor";
import { isApiError, isHandledElsewhere, type ApiError } from "../api/errors";
import { currentGeneration } from "../auth/session";
import { AnswerView } from "../components/advisor/AnswerView";
import { SummaryCard } from "../components/advisor/SummaryCard";
import { usePrograms } from "../components/audit/queries";
import { setLastAnswer, useLastAnswer } from "../components/advisor/lastAnswer";
import { messageOf } from "../components/record/queries";
import { readAdvisorHandoff } from "../lib/handoff";

export const EXAMPLES = [
  "What do I still need for my declared major?",
  "Which certificate am I closest to finishing?",
  "What should I take next semester?",
] as const;

export const GATEWAY_MESSAGE =
  "The advisor didn't answer in time. Your question is still here: try again, or ask something narrower.";
export const ASK_TIMEOUT_MESSAGE =
  "The advisor took too long to answer. Your question is still here: try again.";

/** The counter shows from here on. */
const COUNTER_FROM = 900;

/** Nginx's gateway timeout (or the API unreachable behind it): not the API's JSON error. */
function isGatewayError(error: ApiError): boolean {
  return [502, 503, 504].includes(error.status) && error.code === "bad_response";
}

/** The failed asks that also show the summary card: no reply in time, or a question limit. */
function failureShowsSummary(error: unknown): boolean {
  if (isHandledElsewhere(error) || !isApiError(error)) return false;
  return error.code === "timeout" || error.status === 429 || isGatewayError(error);
}

/** The message under the box for a failed ask (Step 4 → Outcomes), or null when shown elsewhere. */
function askErrorMessage(error: unknown): string | null {
  if (isHandledElsewhere(error)) return null; // stale, or user_mismatch (the account notice)
  if (isApiError(error)) {
    if (error.status === 401) return null; // the expiry: the guard sends to /signin
    if (error.code === "timeout") return ASK_TIMEOUT_MESSAGE;
    if (isGatewayError(error)) return GATEWAY_MESSAGE;
    if (error.status === 422 && error.fields?.question) return error.fields.question;
  }
  return messageOf(error);
}

function useElapsedSeconds(running: boolean): number {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (!running) return;
    setSeconds(0);
    const started = Date.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [running]);
  return seconds;
}

export function AdvisorPage() {
  const location = useLocation();
  // The Audit hand-off fills the box; nothing is sent.
  const [draft, setDraft] = useState(() => readAdvisorHandoff(location.state)?.question ?? "");
  const last = useLastAnswer();
  usePrograms(); // loaded early, so "Rules used" can name programs as soon as an answer arrives

  const askMutation = useMutation({
    // Never retried: mutations don't retry (Signed-in state → Retries).
    mutationFn: async (question: string) => {
      const startedIn = currentGeneration();
      const answer = await ask(question);
      return { question, answer, startedIn };
    },
    onSuccess: ({ question, answer, startedIn }) => {
      if (!setLastAnswer({ question, answer }, startedIn)) return; // a late answer: dropped
      if (answer.status === "answered") setDraft(""); // the question moves into the answer
    },
  });

  const pending = askMutation.isPending;
  const elapsed = useElapsedSeconds(pending);
  const trimmed = draft.trim();
  const tooLong = trimmed.length > MAX_QUESTION;
  const errorMessage = askMutation.isError ? askErrorMessage(askMutation.error) : null;
  // The summary card follows the latest ask only: a failed one, else the kept last answer.
  const summaryAfterError = askMutation.isError && failureShowsSummary(askMutation.error);
  const summaryAfterAnswer =
    !pending && !askMutation.isError && last !== undefined && last.answer.status !== "answered";

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (pending || trimmed === "" || tooLong) return;
    askMutation.mutate(trimmed);
  }

  return (
    <main className="page advisor-page">
      <header className="page-head">
        <div>
          <h1>Advisor</h1>
          <p className="muted">
            Ask about your plan. Answers use your record, and every number comes from the audit engine.
          </p>
        </div>
      </header>

      <form className="card ask-form" onSubmit={onSubmit} data-testid="ask-form" noValidate>
        <label htmlFor="question" className="visually-hidden">
          Your question
        </label>
        <textarea
          id="question"
          name="question"
          rows={3}
          value={draft}
          placeholder="Ask a question about your degree plan"
          onChange={(event) => setDraft(event.target.value)}
          disabled={pending}
        />
        {trimmed.length >= COUNTER_FROM && (
          <p className={tooLong ? "form-error" : "muted"} data-testid="question-counter">
            {trimmed.length} / {MAX_QUESTION}
          </p>
        )}
        <div className="ask-actions">
          <button type="submit" className="btn primary" disabled={pending || trimmed === "" || tooLong}>
            Ask
          </button>
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              className="btn example"
              data-testid="example"
              disabled={pending}
              onClick={() => setDraft(example)} // fills the box only; never sends
            >
              {example}
            </button>
          ))}
        </div>
        {pending && (
          <p className="muted" role="status" data-testid="thinking">
            Thinking… this can take up to a minute ({elapsed} s)
          </p>
        )}
        {errorMessage && (
          <p className="form-error" role="alert" data-testid="ask-error">
            {errorMessage}
          </p>
        )}
      </form>

      {summaryAfterError && <SummaryCard />}
      {last && <AnswerView question={last.question} answer={last.answer} />}
      {summaryAfterAnswer && <SummaryCard />}
    </main>
  );
}
