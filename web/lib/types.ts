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

export interface Communication {
  nhtsa_id: number;
  document_id: string;
  kind: "extension" | "campaign";
  /** "text" means NHTSA filed it as an ordinary bulletin and we judged it a program from its wording. */
  kind_source: "type" | "text";
  excerpt: string;
  communicated_on: string | null;
  added_on: string;
  components: string | null;
  record_url: string;
  search_url: string;
}

export interface OtherCommunications {
  total: number;
  by_component: { component: string; count: number }[];
}

export interface VehicleCommunications {
  free_repairs: Communication[];
  other_communications: OtherCommunications;
}

export interface VehicleLookup {
  vehicle: { make: string; model: string; year: number; make_key: string; model_key: string };
  recalls: Recall[];
  complaints: ComplaintSummary;
  complaint_spikes: ComplaintSpike[];
  notice: RecallNotice;
  free_repairs: Communication[];
  other_communications: OtherCommunications;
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

export interface ServiceType {
  value: string;
  label: string;
}

export type IntervalStatus = "ok" | "due_soon" | "overdue" | "no_history" | "needs_km";

export interface IntervalState {
  id: number;
  service_type: string;
  label: string | null;
  every_km: number | null;
  every_months: number | null;
  last_done_on: string | null;
  last_done_km: number | null;
  due_on: string | null;
  due_km: number | null;
  status: IntervalStatus;
}

export interface Maintenance {
  estimated_km: { km: number; as_of: string; km_per_day: number | null } | null;
  intervals: IntervalState[];
}

export interface ServiceLog {
  id: number;
  service_type: string;
  label: string | null;
  serviced_on: string;
  km: number | null;
  notes: string | null;
}

export interface OdometerReading {
  id: number;
  km: number;
  read_on: string;
}
