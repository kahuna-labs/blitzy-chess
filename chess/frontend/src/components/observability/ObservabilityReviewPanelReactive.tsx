import { Component, type ReactElement } from "react";
import type {
  IBrowserClientRuntime,
  IObservabilityReviewPanel,
} from "../../contracts/interfaces";
import type {
  DashboardTemplateGetMessage,
  DashboardTemplateResponseMessage,
} from "../../contracts/websocket";
import type { BrowserSocketState } from "../../types/clientRuntime";

interface ObservabilityReviewPanelProps {
  runtime: IBrowserClientRuntime;
  socketState: BrowserSocketState;
}

type ObservabilityReviewPanelState =
  | { kind: "idle" }
  | { kind: "pending"; requestId: string }
  | { kind: "result"; requestId: string; content: string }
  | { kind: "failure"; requestId: string; code: string };

function isDashboardTemplateResponseMessage(
  value: unknown,
): value is DashboardTemplateResponseMessage {
  if (
    typeof value !== "object" ||
    value === null ||
    !("type" in value) ||
    !("request_id" in value) ||
    typeof value.request_id !== "string"
  ) {
    return false;
  }

  if (value.type === "dashboard_template.result") {
    return "content" in value && typeof value.content === "string";
  }

  if (value.type === "dashboard_template.failure") {
    return "code" in value && typeof value.code === "string";
  }

  return false;
}

export class ObservabilityReviewPanel
  extends Component<ObservabilityReviewPanelProps, ObservabilityReviewPanelState>
  implements IObservabilityReviewPanel
{
  state: ObservabilityReviewPanelState = { kind: "idle" };

  private activeRequestId: string | null = null;

  private requestTemplate = (): void => {
    if (
      this.props.socketState !== "ready" ||
      this.state.kind === "pending"
    ) {
      return;
    }

    const requestId = crypto.randomUUID();
    const request: DashboardTemplateGetMessage = {
      type: "dashboard_template.get",
      request_id: requestId,
    };

    this.props.runtime.requestDashboardTemplate(request);
    this.activeRequestId = requestId;
    this.setState({ kind: "pending", requestId });
  };

  // TODO: BrowserClientRuntime must bind its WebSocket response dispatcher to this mounted panel instance.
  handleTemplateResponse(...args: unknown[]): void {
    const [candidate] = args;

    if (!isDashboardTemplateResponseMessage(candidate)) {
      throw new TypeError("Invalid dashboard-template response message.");
    }

    if (candidate.request_id !== this.activeRequestId) {
      return;
    }

    this.activeRequestId = null;

    if (candidate.type === "dashboard_template.result") {
      this.setState({
        kind: "result",
        requestId: candidate.request_id,
        content: candidate.content,
      });
      return;
    }

    this.setState({
      kind: "failure",
      requestId: candidate.request_id,
      code: candidate.code,
    });
  }

  render(): ReactElement {
    const buttonLabel =
      this.state.kind === "failure"
        ? "Retry dashboard template"
        : this.state.kind === "pending"
          ? "Request again"
          : this.state.kind === "result"
            ? "Refresh dashboard template"
            : "Load dashboard template";

    return (
      <section
        aria-labelledby="observability-review-panel-title"
        className="observability-panel"
      >
        <header className="observability-panel__header">
          <p className="eyebrow">Runtime tools</p>
          <h2
            className="observability-panel__title"
            id="observability-review-panel-title"
          >
            Dashboard template
          </h2>
        </header>

        <button
          className="game-button game-button--primary"
          disabled={
            this.props.socketState !== "ready" ||
            this.state.kind === "pending"
          }
          onClick={this.requestTemplate}
          type="button"
        >
          {buttonLabel}
        </button>

        <div aria-live="polite" className="observability-panel__feedback">
          {this.state.kind === "pending" && (
            <p className="stale-state-notice">Loading dashboard template…</p>
          )}

          {this.state.kind === "failure" && (
            <p className="feedback-toast" data-kind="error" role="alert">
              <span className="feedback-toast__icon" aria-hidden="true">!</span>
              Could not load the dashboard template: {this.state.code}
            </p>
          )}

          {this.state.kind === "result" && (
            <pre className="observability-panel__content">
              {this.state.content}
            </pre>
          )}
        </div>
      </section>
    );
  }
}
