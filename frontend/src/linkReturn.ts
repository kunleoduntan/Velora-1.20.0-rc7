export type LinkReturnTicket = { ticket: string; original: string };
/** A newly saved record may return only to the exact requesting field, if untouched. */
export function matchesLinkReturn(pending: LinkReturnTicket | null, message: {ticket?: string}, value: string, readOnly: boolean): pending is LinkReturnTicket {
  return !!pending && !!message.ticket && pending.ticket === message.ticket && value === pending.original && !readOnly;
}
