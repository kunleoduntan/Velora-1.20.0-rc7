/** Form-owned pending child fetches. A table has at most one active linked-field read.
 * Tickets are never reused, including across form navigation and resets. */
export class ChildFetches {
  private serial = 0;
  private active = new Map<string, number>();
  get size() { return this.active.size; }
  pending(table: string) { return this.active.has(table); }
  begin(table: string): number | undefined {
    if (this.pending(table)) return;
    const ticket = ++this.serial;
    this.active.set(table, ticket);
    return ticket;
  }
  valid(table: string, ticket: number) { return this.active.get(table) === ticket; }
  finish(table: string, ticket: number) {
    if (!this.valid(table, ticket)) return false;
    this.active.delete(table);
    return true;
  }
  reset() { this.active.clear(); }
}
/** Conservative identity guard: never write to an array slot whose row has changed. */
export function canApplyChildFetch(current: Record<string, unknown> | undefined, expected: Record<string, unknown> | undefined, field: string, value: unknown) {
  return !!current && current === expected && Object.is(current[field], value);
}
