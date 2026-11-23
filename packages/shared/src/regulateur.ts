// Le Régulateur — shapes returned by /api/shortages and /api/calls (see REGULATEUR-API.md).

export type CallKind = "supplier" | "client";
export type CallStatus = "todo" | "in_progress" | "no_answer" | "callback" | "escalated" | "done" | "cancelled";
export type CallOptionCode = "backorder" | "partial" | "substitute" | "remove";
export type ClientRule =
  | "no_substitution" | "accepts_equivalent" | "substitution_unknown" | "quote_bon_number" | "no_frozen" | "origin_matters";

export interface CallOption {
  code: CallOptionCode;
  label: string;
  qty?: number;
  date?: string;
  unitPrice?: number;
  productId?: string;
  productName?: string;
  origin?: string;
  askFirst?: boolean;
}

export interface CallClient {
  id: string;
  name: string;
  contact?: string;
  role?: string;
  phone?: string;
  contacts: { name?: string; role?: string; phone?: string }[];
  register: "tu" | "vous";
  rules: ClientRule[];
  tags: string[];
  avoid: string[];
  howToTalk: string[];
  salesRep?: string;
}

export interface CallBrief {
  id: string;
  kind: CallKind;
  status: CallStatus;
  priority?: number;
  productId: string;
  score: number;
  opening: string;
  allocationReason?: string;
  client?: CallClient;
  order?: {
    id: string; number: string; lineId: string; status: string; deliveryDate: string; totalHt: number; unitPrice: number;
    routeName?: string; driver?: string; truckLeaves?: string; eta?: string; truckLeft: boolean; otherLines: string[];
  };
  supplier?: {
    id: string; name: string; city?: string; contact?: string; role?: string; phone?: string;
    leadTimeDays?: number; minOrderAmount?: number; notes?: string;
  };
  purchaseOrder?: ShortageIncoming;
  draftPurchaseOrder?: ShortageIncoming;
  shortage: {
    productId: string; name: string; shortName: string; unit: string; origin?: string; reason?: string;
    ordered?: number; prepared?: number; missing?: number; allocated?: number; allocatedDate?: string;
    /** What is really missing on the delivery day (missing minus what we can still put on that truck): the figure of the opening line. */
    shortOnDelivery?: number;
    nextArrival?: { qty: number; date: string; supplierName: string };
    demand?: number; freeNow?: number; confirmedIncoming?: number; gap?: number; clientsWaiting?: number;
  };
  options?: CallOption[];
  asks?: { confirmQty?: number; confirmDate?: string; draftQty?: number; extraQty?: number; neededBy?: string; usualPrice: number; maxPrice: number };
  /** "forecast": an early supplier call created by the forecast (POST /api/forecast/plan), before any shortage exists. */
  trigger?: "forecast";
  forecast?: {
    firstShortDate: string; shortQty: number; knownQty: number; forecastQty: number; orderBy: string; coverUntil?: string;
    status: string; statusLabel: string; valueAtRisk: number;
    expectedClients: { clientId: string; name: string; date: string; expectedQty: number; usualQty: number; times: number; outOf: number }[];
  };
  outcome?: Record<string, unknown> & { summary?: string };
  note?: string;
  /** Asked on the way out of a call that is already settled (a discount, a callback): kept for the team. */
  followUp?: string;
  createdAt: string;
  updatedAt: string;
}

export interface CallSummary {
  id: string; kind: CallKind; status: CallStatus; productId: string; who: string; contact?: string;
  orderNumber?: string; truckLeaves?: string; truckLeft?: boolean; deliveryDate?: string;
  missing?: number; allocated?: number; options?: CallOptionCode[]; allocationReason?: string;
  outcome?: Record<string, unknown> & { summary?: string }; updatedAt?: string;
}

export interface ShortageIncoming {
  purchaseOrderId: string; number: string; lineId: string; supplierId: string; supplierName: string;
  status: string; qty: number; unitPrice: number; expectedDate: string; note?: string;
  /** Arrival hour "HH:MM": announced by the supplier, else the 04:30 default (timeIsDefault). */
  expectedTime?: string; timeIsDefault?: boolean;
  /** "YYYY-MM-DDTHH:MM" from which the goods can leave on a truck: arrival + one hour on the dock. */
  usableFrom?: string;
}

export interface ShortageLine {
  orderId: string; number: string; lineId: string; clientId: string; clientName: string; status: string;
  deliveryDate: string; kind: "short_picked" | "unpicked"; ordered: number; prepared?: number; need: number;
  unitPrice: number; score: number; scoreReasons: string[]; committed: boolean; settled: boolean;
  routeName?: string; driver?: string; truckLeaves?: string; eta?: string; truckLeft?: boolean;
  target?: string; rank?: number; allocated?: number; state: "to_call" | "served" | "settled";
  /** Nothing in time for this truck, but this quantity can go on the client's next tour. */
  later?: { date: string; qty: number };
}

export interface Shortage {
  productId: string; name: string; shortName: string; unit: string; origin?: string; price: number;
  onHand: number; reserved: number; available: number; freeNow: number;
  incoming: ShortageIncoming[]; draftPurchaseOrders: ShortageIncoming[];
  demand: number; supply: number; gap: number; reason?: string;
  supplier: { id?: string; name?: string; city?: string };
  lines: ShortageLine[];
  calls: CallSummary[];
}
