/** Clock abstraction. Mirrors src/copycake/infra/clock.py. */

/** Current UTC Date. */
export function now(): Date {
  return new Date();
}

/** Monotonic clock in milliseconds. */
export function monotonicMs(): number {
  return Math.floor(performance.now());
}
