export interface Recall {
  id: number;
  source: "NHTSA" | "TC";
  campaign_number: string;
  make: string;
  model: string;
  year_from: number;
  year_to: number;
  component: string | null;
  summary: string | null;
  consequence: string | null;
  remedy: string | null;
  manufacturer_campaign_number: string | null;
  units_affected: number | null;
  recall_date: string | null;
  official_url: string;
}

export interface ComplaintSummary {
  total: number;
  crashes: number;
  fires: number;
  injuries: number;
  deaths: number;
  latest_received: string | null;
  top_components: { component: string; count: number }[];
}

export interface ComplaintSpike {
  system: string;
  period: string;
  count: number;
  baseline_mean: number;
  limited_history: boolean;
  note: string | null;
}

export interface VehicleLookup {
  vehicle: { make: string; model: string; year: number; make_key: string; model_key: string };
  recalls: Recall[];
  complaints: ComplaintSummary;
  complaint_spikes: ComplaintSpike[];
}

export interface DecodedVin {
  vin: string;
  make: string;
  model: string;
  model_year: number;
  trim: string | null;
  check_digit_valid: boolean;
  warnings: string[];
  make_key: string;
  model_key: string;
}

export interface RecallNotice {
  disclaimer: string;
  vin_checks: { label: string; url: string | null; how: string }[];
}

export interface VinRecalls {
  vehicle: DecodedVin;
  recalls: Recall[];
  notice: RecallNotice;
}

export interface Vehicle {
  id: number;
  vin: string | null;
  make: string;
  model: string;
  model_year: number;
  nickname: string | null;
  recall_count: number;
  recalls_needing_attention: number;
}

export type MatchStatus = "needs_attention" | "fixed" | "not_applicable";

export interface MatchedRecall extends Recall {
  status: MatchStatus;
  note: string | null;
  also_published_as: { id: number; source: "NHTSA" | "TC"; campaign_number: string }[];
}

export interface VehicleRecalls {
  vehicle_id: number;
  recalls: MatchedRecall[];
  notice: RecallNotice;
}

export interface EmailPreferences {
  emails_enabled: boolean;
  email_recalls: boolean;
  email_reminders: boolean;
  email_spikes: boolean;
}

export const vehicleName = (v: Pick<Vehicle, "make" | "model" | "model_year">) =>
  `${v.model_year} ${v.make} ${v.model}`;
