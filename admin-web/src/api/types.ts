export type Access = "admin" | "officer" | null;

export interface OpsMe {
  access: Access;
  user: { id: string; full_name: string; role: string; district: string; province: string };
  capabilities: Record<
    | "manage_directory"
    | "assign_drivers"
    | "manage_officer_access"
    | "create_requests"
    | "upload_documents"
    | "record_consent"
    | "record_readings",
    boolean
  >;
}

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export type DeliveryStatus = "REQUESTED" | "ASSIGNED" | "COLLECTED" | "IN_TRANSIT" | "DELIVERED" | "CANCELLED";

export const STATUS_LABELS: Record<DeliveryStatus, string> = {
  REQUESTED: "Requested",
  ASSIGNED: "Assigned",
  COLLECTED: "Collected",
  IN_TRANSIT: "In transit",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export const STATUS_ORDER: DeliveryStatus[] = ["REQUESTED", "ASSIGNED", "COLLECTED", "IN_TRANSIT", "DELIVERED"];

export interface Alert {
  code: string;
  severity: "critical" | "warning" | "info";
  message: string;
}

export interface DeliveryRow {
  id: string;
  reference_code: string;
  status: DeliveryStatus;
  status_label: string;
  farmer: string;
  farmer_name: string;
  recipient: string | null;
  produce: string;
  quantity: string;
  unit: string;
  collection_district: string;
  delivery_district: string;
  pickup: string;
  destination: string;
  preferred_date: string | null;
  requested_delivery_date: string | null;
  driver_name: string | null;
  cold_chain_required: boolean;
  channel: string;
  alerts: Alert[];
  created_at: string;
}

export interface TimelineEvent {
  id: string;
  kind: string;
  from_status: string;
  to_status: string;
  message: string;
  actor_name: string | null;
  actor_role: string;
  on_behalf_of_farmer: boolean;
  occurred_at: string;
  recorded_at: string;
}

export interface DeliveryDocument {
  id: string;
  kind: "POD" | "PRCN";
  kind_label: string;
  reference: string;
  issued_by: string;
  original_filename: string;
  content_type: string;
  size_bytes: number | null;
  sha256: string;
  notes: string;
  uploaded_by_name: string | null;
  uploaded_by_role: string;
  created_at: string;
  notice: string;
  download_url: string;
}

export interface Reading {
  id: string;
  temperature_c: string;
  read_at: string;
  source: string;
  source_label: string;
  location_note: string;
  recorded_by_name: string | null;
  recorded_at: string;
  in_range: boolean | null;
  verified: false;
}

export interface Consent {
  id: string;
  method: string;
  method_label: string;
  scopes: string[];
  statement_read: string;
  language: string;
  consent_given_at: string;
  officer_name: string;
  sms_status: string | null;
}

export interface SmsRecord {
  id: string;
  recipient_role: string;
  purpose: string;
  channel: string;
  status: "PENDING" | "SENT" | "DELIVERED" | "FAILED" | "SKIPPED";
  recipient_phone: string;
  body: string;
  sent_at: string | null;
  provider_reason: string;
  created_at: string;
}

export interface DeliveryDetail extends DeliveryRow {
  farmer_phone: string;
  buyer: string | null;
  buyer_name: string;
  buyer_phone: string;
  recipient_phone: string | null;
  inquiry: string | null;
  inquiry_summary: { id: string; status: string; listing_reference: string } | null;
  collection_province: string;
  delivery_province: string;
  transport_cost_zmw: string | null;
  cost_payer: string;
  cost_payer_label: string;
  driver: string | null;
  driver_phone: string | null;
  vehicle: { registration: string; description: string; has_refrigeration: boolean } | null;
  transporter: string | null;
  transporter_name: string | null;
  min_temperature: string | null;
  max_temperature: string | null;
  cold_chain_provider: string | null;
  cold_chain_provider_name: string | null;
  cold_chain_provider_role: string;
  reading_interval_minutes: number;
  channel_label: string;
  notes: string;
  cancellation_reason: string;
  created_by_name: string | null;
  assigned_at: string | null;
  collected_at: string | null;
  in_transit_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  events: TimelineEvent[];
  documents: DeliveryDocument[];
  temperature_readings: Reading[];
  consents: Consent[];
  notifications: SmsRecord[];
  allowed_transitions: DeliveryStatus[];
  can_assign: boolean;
  can_edit: boolean;
  notices: { prcn: string; temperature: string };
  unsupported: Record<string, string>;
}

export interface Dashboard {
  counts: {
    requested: number;
    assigned: number;
    collected: number;
    in_transit: number;
    in_progress: number;
    completed: number;
    cancelled: number;
    total: number;
    needs_attention: number;
  };
  collections_today: number;
  attention: {
    id: string;
    reference_code: string;
    status: DeliveryStatus;
    produce: string;
    farmer_name: string;
    collection_district: string;
    preferred_date: string | null;
    alerts: Alert[];
  }[];
  generated_at: string;
}

export interface FarmerRecord {
  id: string;
  farmer_id: string;
  full_name: string;
  phone_number: string;
  province: string;
  district: string;
  camp: string;
  village: string;
  primary_crop: string;
  is_verified: boolean;
  verification_status: string;
}

export interface BuyerRecord {
  id: string;
  user_id: string;
  display_name: string;
  full_name: string;
  phone_number: string;
  buyer_type_label: string;
  province: string;
  district_text: string;
  area: string;
}

export interface Transporter {
  id: string;
  name: string;
  kind: string;
  contact_name: string;
  phone_number: string;
  email: string;
  registration_number: string;
  offers_cold_chain: boolean;
  service_area: string;
  province: string;
  district: string;
  notes: string;
  is_active: boolean;
  driver_count: number;
}

export interface DriverRecord {
  id: string;
  full_name: string;
  phone_number: string;
  email: string;
  province: string;
  district: string;
  is_active: boolean;
  transporter_name: string | null;
  active_deliveries: number;
  profile: {
    transporter: string | null;
    licence_number: string;
    vehicle_registration: string;
    vehicle_description: string;
    vehicle_capacity_kg: number | null;
    has_refrigeration: boolean;
    is_available: boolean;
  } | null;
}

export interface MarketplaceDeal {
  id: string;
  status: string;
  listing_reference: string;
  produce_name: string;
  unit: string;
  listing_quantity: string;
  quantity_wanted: string | null;
  buyer_id: string;
  buyer_name: string;
}

export interface AuditEntry {
  id: number;
  timestamp: string;
  actor_name: string;
  action: string;
  object_type: string;
  object_repr: string;
  changes: Record<string, [string, string]> | null;
}

export interface Officer {
  id: string;
  full_name: string;
  email: string;
  district: string;
  province: string;
  has_access: boolean;
}
