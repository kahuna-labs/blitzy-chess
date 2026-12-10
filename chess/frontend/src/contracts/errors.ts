export type FailureClass =
  | "external_input"
  | "configuration"
  | "resource_initialization"
  | "worker"
  | "transport"
  | "artifact_io"
  | "timeout";

export interface RuntimeFailure {
  class: FailureClass;
  operation: string;
  message: string;
  correlationId?: string;
}

export type FailureHandlingContract = {
  propagate(failure: RuntimeFailure): void;
  logStructured(
    failure: RuntimeFailure,
    context: { correlationId?: string },
  ): void;
  recover(
    failure: RuntimeFailure,
  ): "retry_by_user" | "degrade" | "preserve_state" | "fail_operation";
};
