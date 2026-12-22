import { apiRequest } from './client';
export type ShipmentInput = { reference:string;carrier:string;transport_reference:string;opened_on:string;evidence:string };
export type Shipment = ShipmentInput&{number?:string|null;id:string;order_id:string;version:number};
export type ShipmentEventKind='dispatched'|'arrived'|'customs_filed'|'customs_cleared'|'receipt_linked'|'cancelled';
export type ShipmentEvent={kind:ShipmentEventKind;occurred_on:string;reference:string;evidence:string;receipt_id:string|null;version:number};
export type ShipmentDetail=Shipment&{events:ShipmentEvent[]};
export type CostBasis='value'|'quantity'|'weight';
export type CostInput={cost_date:string;branch_id:string|null;counterparty_id:string|null;source_document_id?:string|null;basis:CostBasis;amount_irr:string;reference:string};
export type PurchaseCost=CostInput&{id:string;status:'unprepared'|'draft'|'posted';journal_id:string|null;journal_number:string|null;version:number|null;digest:string|null;evidence:string|null;lines:{receipt_line_id:string;layer_id:string;basis_amount:string;allocated_irr:string;remaining_share_irr:string;consumed_share_irr:string}[]};
const shipments=(id:string,order:string)=>`/api/companies/${id}/trade/purchase/orders/${order}/shipments`;
const costs=(id:string)=>`/api/companies/${id}/inventory/purchase-costs`;
export const purchaseOperationsApi={
  shipments:(id:string,order:string,signal?:AbortSignal)=>apiRequest<Shipment[]>(shipments(id,order),{signal}),
  shipment:(id:string,order:string,shipment:string,signal?:AbortSignal)=>apiRequest<ShipmentDetail>(`${shipments(id,order)}/${shipment}`,{signal}),
  createShipment:(id:string,order:string,body:ShipmentInput,key:string)=>apiRequest<Shipment>(shipments(id,order),{method:'POST',body,headers:{'Idempotency-Key':key}}),
  appendEvent:(id:string,order:string,shipment:string,body:ShipmentEvent)=>apiRequest<ShipmentEvent>(`${shipments(id,order)}/${shipment}/events`,{method:'POST',body}),
  createCost:(id:string,body:CostInput,key:string)=>apiRequest<PurchaseCost>(costs(id),{method:'POST',body,headers:{'Idempotency-Key':key}}),
  prepareCost:(id:string,record:PurchaseCost,evidence:string,lines:string[])=>apiRequest<PurchaseCost>(`${costs(id)}/${record.id}/posting`,{method:'PUT',body:{version:record.version,evidence,lines:lines.map((receipt_line_id)=>({receipt_line_id}))}}),
  postCost:(id:string,record:PurchaseCost)=>apiRequest<PurchaseCost>(`${costs(id)}/${record.id}/posting/post`,{method:'POST',body:{version:record.version,digest:record.digest}}),
  listCosts:(id:string,offset:number,signal?:AbortSignal,sourceDocument?:string)=>apiRequest<PurchaseCost[]>(`${costs(id)}?${new URLSearchParams({limit:"26",offset:String(offset),...(sourceDocument?{source_document_id:sourceDocument}:{})})}`,{signal}),
};
