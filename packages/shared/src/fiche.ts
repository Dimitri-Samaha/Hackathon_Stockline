/** Fiche relation — one living sheet per client and per supplier (API: FICHES.md, backend: services/fiches.py). */

export type PartyType = "client" | "supplier";
export type FicheSectionId = "talk" | "values" | "irritants" | "negotiation" | "commitments" | "opportunities" | "risks";
/** Where a line comes from: learned from a call, from the history, typed by a person, the house notes, or computed from the ERP. */
export type FicheOrigin = "call" | "history" | "manual" | "context" | "computed";
export type CallMood = "satisfied" | "neutral" | "irritated" | "angry";

export interface FicheEvidence {
  kind: "call" | "event" | "context" | "manual";
  ref?: string;
  /** The sentence that was said (call) or written (history), checked by the ERP before the line was accepted. */
  quote?: string;
  label?: string;
  at?: string;
}

export interface FicheItem {
  id: string;
  section: FicheSectionId;
  text: string;
  /** The numbers or the note behind the line. */
  why?: string;
  origin: FicheOrigin;
  status: "active" | "retired";
  strength?: number;
  seen?: number;
  firstSeenAt?: string;
  lastSeenAt?: string;
  previousText?: string;
  evidence?: FicheEvidence[];
}

export interface FicheKpi { label: string; value: string; hint?: string; tone?: "success" | "warning" | "destructive" }

export interface CallAnalysis {
  at: string; summary?: string; outcome?: string; mood?: CallMood; engine?: string; model?: string; ficheVersion?: number;
  added: number; reinforced: number; revised: number; retired: number; rejected: number;
}

export interface CallRecordSummary {
  id: string;
  partyType?: PartyType; partyId?: string; partyName?: string;
  direction: "inbound" | "outbound";
  agent: string;
  /** true: the voice agent made the call; false: a salesperson (imported). */
  byAgent: boolean;
  contact?: string;
  purpose?: string; purposeLabel: string;
  callId?: string; orderId?: string;
  startedAt: string; endedAt?: string;
  status: "live" | "ended" | "analysed";
  analysis?: CallAnalysis;
  turnCount: number; actionCount: number;
}

export interface CallTurn { speaker: "us" | "them" | "note"; text: string; at?: string }
export interface CallRecord extends CallRecordSummary {
  turns: CallTurn[];
  actions: { tool: string; ok: boolean; summary?: string; at?: string }[];
}

export interface FicheChange { id?: string; section?: FicheSectionId; text?: string; before?: string; reason?: string; quote?: string; op?: string }
export interface FicheChangelogEntry {
  version: number; at: string; source: "call" | "history" | "manual"; title: string; recordId?: string; summary?: string;
  engine?: string; model?: string; by?: string;
  added: FicheChange[]; reinforced: FicheChange[]; revised: FicheChange[]; retired: FicheChange[];
  /** Operations the ERP refused, with the reason (most often: the quote was never said). */
  rejected: FicheChange[];
}

export interface Fiche {
  partyType: PartyType; partyId: string; name: string; city?: string;
  contact?: { name?: string; role?: string; phone?: string };
  /** 0 until something was learned or corrected. */
  version: number;
  updatedAt?: string;
  historyPassAt?: string;
  /** « À savoir avant de décrocher ». */
  brief: string;
  briefSource: "call" | "auto";
  kpis: FicheKpi[];
  signals: Record<string, unknown>;
  sections: { id: FicheSectionId; label: string; items: FicheItem[] }[];
  calls: CallRecordSummary[];
  changelog: FicheChangelogEntry[];
  basis: { calls: number; events: number; learned: number; orders12m: number };
}

export interface FicheApplyResult { entry: FicheChangelogEntry; version: number; changed: number }
