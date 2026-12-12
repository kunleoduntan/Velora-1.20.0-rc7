# PMSOne legacy migration review — Alpha 4

This is a field-level review guide for selected source DocTypes, not a data importer. The original Frappe database/export is not included in the source archive. Preserve the original export, calculate its SHA-256 digest independently, record it and the legacy identifier in PMS Legacy Record Evidence after reviewing the native target. A digest entered in the form is not automatically computed or verified by PMSOne; the operator must compare the original evidence. Never use a migration evidence document to create financial charges, change historical rates or bypass submission rules.

| Legacy type | Supported source fields / native treatment | Review or exclude |
|---|---|---|
| Room | room_number, room_type, floor → native equivalents after master mapping; branch → Hospitality Property after confirmed mapping | company → framework context; current_reservation, room_status, housekeeping_status → controlled reconstruction; building, out_of_order_reason require review |
| Reservation | guest, arrival_date, departure_date, reservation_rooms → validated native references and dates; branch → property | total_amount recomputed for new reservations only; preserve old amount as evidence, never substitute current price for historical rates. Existing status, amended_from, adults/children, market_segment, travel_agent, corporate_customer, folio require separate mapping/reconciliation |
| Rate Plan | rate_plan_name, room_type, is_active, base_rate, min_stay, max_stay, seasons → native equivalents after policy/UOM/currency/date review | meal_plan, cancellation_policy, closed_to_arrival/departure → policy/rate restriction review; do not overwrite historical room-night rates |
| Check In | reservation, room, notes → native references; check_in_time → action_date using verified property business date | guest, adults, children, ID fields, deposit_amount require independent operational/privacy/financial review; do not re-submit old check-ins blindly |
| Check Out | reservation, room → native references; notes → operational_checkout_note; check_out_time → verified business date | folio, balance_settled, payment_entry, settlement_account, payment_amount, payment_mode require ERP settlement reconciliation, not recreated posting |
| Room Move | reservation, from_room, to_room, reason → native references; move_time → verified property business date | guest, notes and historical allocation changes require review; no blind replay |
| Guest Feedback | reservation, rating, comments → reservation, rating, feedback only with verified property/date | NPS, cleanliness/service/food sub-scores, source and guest data remain unmapped; not equivalent import |
| Channel Booking Log | channel + external_booking_id + reservation → reviewed channel mapping + external_reference + native reservation | raw_payload retained securely outside PMSOne; hash and review only; received_on conversion needs business date review; no automatic API acceptance |
| Linen Transaction | item/qty/transaction_date → reviewed custody description, quantity and date only for actual dispatch/return evidence | source/target warehouse, stock_entry and stock valuation belong to ERP; do not recreate stock movement using custody records |

## Mandatory reconciliation before bulk migration

1. Freeze and back up the legacy source, inventory exports, company/property and currency mappings; retain immutable record IDs and source digests.
2. Review target metadata and master links, and compare totals, statuses, counts, date ranges, duplicates and exceptions. Do not treat the native evidence form as a bulk loader.
3. Use a staging copy and native permissions. Do not re-submit historical folio, cashier, room-night or inventory transactions unless the original posting/operational state and correction process are independently qualified.
4. Alpha 1 missing nightly rates remain blocked pending an independently verified historical migration process; no guessed allocation, averaging or current rate backfill.
5. Obtain operational and finance sign-off on migrated data and reconcile opening balances through VeloraERP's supported native accounting processes. PostgreSQL migration and recovery must be separately qualified.
