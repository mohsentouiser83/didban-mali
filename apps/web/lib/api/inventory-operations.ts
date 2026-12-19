import { apiRequest } from './client';
import type { Journal } from './journals';

export type Lot = { id: string; item_id: string; lot_code: string; expires_on: string | null };
export type Reservation = { id: string; order_id: string; order_line_id: string; item_id: string; warehouse_id: string; branch_id: string | null; lot_id: string | null; quantity: string; consumed_quantity: string; status: string; version: number };
export type ReservationInput = Omit<Reservation,'id'|'consumed_quantity'|'status'|'version'>;
type MovementInput = { document_id: string; line_id: string; document_date: string; item_id: string; branch_id: string | null; lot_id: string | null; quantity: string };
type Movement = { id: string; posting_sequence: number; quantity: string; value_irr: string };
type MovementPair = { outbound: Movement; inbound: Movement };
export type BranchTransferInput={transfer_id:string;source_warehouse_id:string;destination_warehouse_id:string;item_id:string;lot_id:string|null;document_date:string;quantity:string;clearing_account_id:string;reference:string};
export type BranchTransferStage=Omit<BranchTransferInput,'document_date'>&{stage:'dispatch'|'receipt'|'loss';source_branch_id:string;destination_branch_id:string;value_irr:string;dispatch_journal_id:string|null;dispatched_quantity?:string|null;reason?:string|null;journal:Journal};
export type PromotionalIssueInput = {issue_id:string;warehouse_id:string;item_id:string;lot_id:string|null;document_date:string;quantity:string;expense_account_id:string;reference:string};
export type PromotionalIssue = PromotionalIssueInput & {value_irr:string;journal:Journal};
export type LinkedPurchaseCostInput = {correction_id: string; receipt_line_id: string; document_date: string; amount_irr: string; clearing_account_id: string; reference: string; counterparty_id: string | null; returned_freight?: boolean; returned_expense_account_id?: string | null; returned_claim_account_id?: string | null; returned_claim_counterparty_id?: string | null; returned_claim_irr?: string; returned_evidence?: string};
export type LinkedPurchaseCost = LinkedPurchaseCostInput & {returned_share_irr?: string | null; plan_digest: string; member_count: number; journal: Journal};
const root = (id: string) => `/api/companies/${id}/inventory`;
export const inventoryOperationsApi = {
  linkedCosts:(id:string,offset:number,signal?:AbortSignal)=>apiRequest<LinkedPurchaseCost[]>(`${root(id)}/linked-purchase-costs?limit=26&offset=${offset}`,{signal}),
  prepareLinkedCost:(id:string,body:LinkedPurchaseCostInput)=>apiRequest<LinkedPurchaseCost[]>(`${root(id)}/linked-purchase-costs`,{method:'POST',body}),
  postLinkedCost:(id:string,rows:LinkedPurchaseCost[])=>apiRequest<LinkedPurchaseCost[]>(`${root(id)}/linked-purchase-costs/${rows[0].correction_id}/post`,{method:'POST',body:{approvals:rows.map(row=>({journal_id:row.journal.id,version:row.journal.version,digest:row.journal.digest}))}}),
  promotionalIssues:(id:string,offset:number,signal?:AbortSignal)=>apiRequest<PromotionalIssue[]>(`${root(id)}/promotional-issues?limit=26&offset=${offset}`,{signal}),
  preparePromotionalIssue:(id:string,body:PromotionalIssueInput)=>apiRequest<PromotionalIssue>(`${root(id)}/promotional-issues`,{method:'POST',body}),
  postPromotionalIssue:(id:string,record:PromotionalIssue)=>apiRequest<PromotionalIssue>(`${root(id)}/promotional-issues/${record.journal.id}/post`,{method:'POST',body:{version:record.journal.version,digest:record.journal.digest}}),
  branchTransfers:(id:string,offset:number,signal?:AbortSignal)=>apiRequest<BranchTransferStage[]>(`${root(id)}/branch-transfers?limit=26&offset=${offset}`,{signal}),
  branchTransferStages:(id:string,transferId:string,signal?:AbortSignal)=>apiRequest<BranchTransferStage[]>(`${root(id)}/branch-transfers?limit=200&posted_only=true&transfer_id=${encodeURIComponent(transferId)}`,{signal}),
  prepareBranchDispatch:(id:string,body:BranchTransferInput)=>apiRequest<BranchTransferStage>(`${root(id)}/branch-transfers/dispatch`,{method:'POST',body}),
  prepareBranchReceipt:(id:string,dispatchId:string,document_date:string,quantity:string)=>apiRequest<BranchTransferStage>(`${root(id)}/branch-transfers/${dispatchId}/receipt`,{method:'POST',body:{document_date,quantity}}),
  prepareBranchLoss:(id:string,dispatchId:string,body:{document_date:string;reason:string;expense_account_id:string})=>apiRequest<BranchTransferStage>(`${root(id)}/branch-transfers/${dispatchId}/loss`,{method:'POST',body}),
  postBranchTransfer:(id:string,record:BranchTransferStage)=>apiRequest<BranchTransferStage>(`${root(id)}/branch-transfers/${record.journal.id}/post`,{method:'POST',body:{version:record.journal.version,digest:record.journal.digest}}),
  lots: (id: string, itemId: string, signal?: AbortSignal) => apiRequest<Lot[]>(`${root(id)}/lots?item_id=${encodeURIComponent(itemId)}`, { signal }),
  createLot: (id: string, body: Omit<Lot,'id'>) => apiRequest<Lot>(`${root(id)}/lots`, { method: 'POST', body }),
  reservations: (id: string, order: string, signal?: AbortSignal) => apiRequest<Reservation[]>(`${root(id)}/reservations?order_id=${encodeURIComponent(order)}`, { signal }),
  reserve: (id: string, body: ReservationInput) => apiRequest<Reservation>(`${root(id)}/reservations`, { method: 'POST', body }),
  releaseReservation: (id: string, record: Reservation) => apiRequest<Reservation>(`${root(id)}/reservations/${record.id}/release`, { method: 'POST', body: {version:record.version} }),
  changeState: (id: string, action: 'quarantine'|'release', body: MovementInput & { warehouse_id: string }) => apiRequest<MovementPair>(`${root(id)}/${action}`, { method: 'POST', body }),
  transfer: (id: string, body: MovementInput & { source_warehouse_id: string; destination_warehouse_id: string }) => apiRequest<MovementPair>(`${root(id)}/transfers`, { method: 'POST', body }),
  receive: (id: string, body: MovementInput & { transit_warehouse_id: string; destination_warehouse_id: string }) => apiRequest<MovementPair>(`${root(id)}/transfers/receive`, { method: 'POST', body }),
};
