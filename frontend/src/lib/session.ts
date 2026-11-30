import { AxiosError } from "axios"

// Responses from GET /users/me meaning the stored token can never work again:
// expired/forged (401), forbidden (403), user deleted (404), inactive (400).
// Anything else (network failure, 5xx) is the server's problem, not the
// session's, and must not log the user out (#46).
const DEAD_SESSION_STATUSES = new Set([400, 401, 403, 404])

export function isDeadSessionError(error: unknown): boolean {
  return (
    error instanceof AxiosError &&
    DEAD_SESSION_STATUSES.has(error.response?.status ?? 0)
  )
}

// Thrown by the _layout guard when /users/me fails for a non-session reason,
// so its error screen can tell "server down" apart from errors raised by any
// child page, which bubble to the same errorComponent.
export class ServerUnreachableError extends Error {
  constructor(readonly reason: unknown) {
    super("Could not load the current user")
    this.name = "ServerUnreachableError"
  }
}
