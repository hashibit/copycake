/** ID generation — ULID-based unique IDs. Mirrors src/copycake/infra/ids.py. */

import { monotonicFactory } from 'ulidx';

const ulid = monotonicFactory();

/** Generate a new ULID string. */
export function newId(): string {
  return ulid();
}
